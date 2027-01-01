#!/usr/bin/env node
// Lists the review comments that still need an answer, and answers them.
// The output is kept short on purpose: an agent reads all of it.
//
// Usage: node review-comments.mjs list <PR number>
//        node review-comments.mjs reply <PR number> <id> --body <text> [--done]
//        node review-comments.mjs done <PR number> <id>
// done: resolves a thread, or marks a comment outside a thread as read.
// Exit codes: 0 done, 2 usage or host error.
import { parseArgs } from "node:util";
import { azure, currentRepo, errorText, gh, isMain, repoPath } from "./host.mjs";

// The agent uses the account of its user, so the author does not tell them apart.
const MARK = "<!-- impl -->";
const MAX_ITEMS = 20;
const MAX_TEXT = 1200;
const WRITERS = new Set(["OWNER", "MEMBER", "COLLABORATOR"]);
const version = "api-version=7.1";

export function shorten(text) {
  // Review bots put long logs and prompts for other agents in these.
  let clean = text.replace(/<!--[\s\S]*?-->/g, "");
  // Innermost first, so that text between two blocks is kept.
  for (let before; before !== clean;) {
    before = clean;
    clean = clean.replace(/<details(?:(?!<details)[\s\S])*?<\/details>/gi, "[details omitted]");
  }
  clean = clean.replace(/\n{3,}/g, "\n\n").trim();
  return clean.length > MAX_TEXT ? `${clean.slice(0, MAX_TEXT)}\n[cut, ${clean.length} characters in all]` : clean;
}

const COMMENT = "author{__typename login} authorAssociation body isMinimized viewerDidAuthor";
const QUERY = `query($owner:String!,$name:String!,$number:Int!){repository(owner:$owner,name:$name){pullRequest(number:$number){
  reviewThreads(last:100){totalCount nodes{id isResolved isOutdated path line
    first:comments(first:1){totalCount nodes{${COMMENT} state url}} last:comments(last:30){nodes{${COMMENT} state url}}}}
  comments(last:100){totalCount nodes{id url ${COMMENT} reactionGroups{content viewerHasReacted}}}
  reviews(last:100){totalCount nodes{id url state ${COMMENT} reactionGroups{content viewerHasReacted}}}
  reviewRequests(first:20){nodes{requestedReviewer{__typename ... on Bot{login}}}}
}}}`;

const isBot = (comment) => comment.author?.__typename === "Bot";
const trusted = (comment) => comment.viewerDidAuthor || isBot(comment) || WRITERS.has(comment.authorAssociation);
const line = (comment) => ({ by: comment.author?.login ?? "ghost", text: comment.body });

// Returns { items, hidden, botNotes, older, waitingFor }. hidden: comments by people without write
// access. botNotes: bot comments outside threads. older: what the query did not reach.
export function readGithub(pr) {
  const items = [];
  let hidden = 0;
  let botNotes = 0;
  const add = (item, comments) => {
    const shown = comments.filter(trusted);
    if (shown.length) items.push({ ...item, comments: shown.map(line) });
    else hidden += 1;
  };
  for (const thread of pr.reviewThreads.nodes) {
    if (thread.isResolved) continue;
    const visible = (comment) => comment.state !== "PENDING" && !comment.isMinimized;
    const [first] = thread.first.nodes;
    const recent = thread.last.nodes.filter(visible);
    const all = visible(first) && !recent.some((comment) => comment.url === first.url) ? [first, ...recent] : recent;
    if (!all.length) continue;
    // A stranger's reply must not reopen a thread that was answered.
    const latest = recent.filter(trusted).at(-1);
    if (latest?.viewerDidAuthor && latest.body.includes(MARK)) continue;
    const readable = all.filter(trusted);
    const comments = readable.length > 4 ? [readable[0], ...readable.slice(-3)] : readable;
    add({ id: thread.id, url: first.url, omitted: readable.length - comments.length,
      place: `${thread.path}${thread.line ? `:${thread.line}` : ""}${thread.isOutdated ? " (outdated)" : ""}` }, comments);
  }
  // Outside threads, bots mostly post summaries and deploy notices, so those are only counted.
  for (const comment of [...pr.reviews.nodes, ...pr.comments.nodes]) {
    if (!comment.body.trim() || comment.state === "PENDING" || comment.isMinimized) continue;
    if (comment.viewerDidAuthor && comment.body.includes(MARK)) continue;
    if (comment.reactionGroups?.some((group) => group.content === "EYES" && group.viewerHasReacted)) continue;
    if (isBot(comment) && comment.state !== "CHANGES_REQUESTED") botNotes += 1;
    else add({ id: comment.id, url: comment.url, place: "PR" }, [comment]);
  }
  const waitingFor = pr.reviewRequests.nodes.map((node) => node.requestedReviewer)
    .filter((reviewer) => reviewer?.__typename === "Bot").map((reviewer) => reviewer.login);
  const older = [pr.reviewThreads, pr.comments, pr.reviews]
    .reduce((sum, { totalCount, nodes }) => sum + Math.max(0, totalCount - nodes.length), 0);
  return { items, hidden, botNotes, older, waitingFor };
}

export function readAzure(threads) {
  const items = [];
  for (const thread of threads) {
    if (thread.isDeleted || !["active", "pending"].includes(thread.status)) continue;
    const comments = thread.comments.filter((comment) => comment.commentType !== "system" && !comment.isDeleted && comment.content);
    if (!comments.length || comments.at(-1).content.includes(MARK)) continue;
    const shown = comments.length > 4 ? [comments[0], ...comments.slice(-3)] : comments;
    const at = thread.threadContext;
    const row = at?.rightFileStart?.line;
    items.push({ id: String(thread.id), place: at?.filePath ? `${at.filePath}${row ? `:${row}` : ""}` : "PR",
      omitted: comments.length - shown.length,
      comments: shown.map((comment) => ({ by: comment.author?.displayName, text: comment.content })) });
  }
  return { items, hidden: 0, botNotes: 0, older: 0, waitingFor: [] };
}

export function format({ items, hidden, botNotes, older, waitingFor }) {
  const lines = [`${items.length} comments to answer`];
  for (const item of items.slice(0, MAX_ITEMS)) {
    lines.push("", `## ${item.id} ${item.place}${item.url ? ` ${item.url}` : ""}`);
    item.comments.forEach((comment, index) => {
      if (index === 1 && item.omitted) lines.push(`[${item.omitted} replies omitted]`);
      lines.push(`${comment.by}: ${shorten(comment.text)}`);
    });
  }
  if (items.length > MAX_ITEMS) lines.push("", `${items.length - MAX_ITEMS} more: answer these, then list again`);
  if (hidden) lines.push("", `${hidden} not shown: written by people without write access`);
  if (botNotes) lines.push("", `${botNotes} not shown: written by bots outside review threads`);
  if (older) lines.push("", `${older} older comments were not read`);
  if (waitingFor.length) lines.push("", `review requested from a bot: ${waitingFor.join(", ")}`);
  return lines.join("\n");
}

const threadsPath = (repo, number) => `${repoPath(repo)}/pullRequests/${number}/threads`;

export async function readComments(repo, number) {
  if (repo.host === "azure") return readAzure((await azure(repo, `${threadsPath(repo, number)}?${version}`)).value);
  const { data } = gh("api", "graphql", "-f", `query=${QUERY}`, "-f", `owner=${repo.owner}`, "-f", `name=${repo.name}`,
    "-F", `number=${number}`);
  return readGithub(data.repository.pullRequest);
}

const mutate = (name, input, fields) => {
  const variables = Object.entries(input).filter(([, value]) => value !== undefined);
  const declared = variables.map(([key]) => `$${key}:${key === "body" ? "String" : "ID"}!`).join(",");
  const passed = variables.map(([key]) => `${key}:$${key}`).join(",");
  const extra = name === "addReaction" ? ",content:EYES" : "";
  return gh("api", "graphql", "-f", `query=mutation(${declared}){${name}(input:{${passed}${extra}}){${fields}}}`,
    ...variables.flatMap(([key, value]) => ["-f", `${key}=${value}`]));
};

async function reply(repo, number, id, text) {
  const body = `${text}\n\n${MARK}`;
  if (repo.host === "azure") {
    await azure(repo, `${threadsPath(repo, number)}/${id}/comments?${version}`,
      { method: "POST", body: { content: body, parentCommentId: 1, commentType: "text" } });
  } else if (id.startsWith("PRRT_")) {
    mutate("addPullRequestReviewThreadReply", { pullRequestReviewThreadId: id, body }, "comment{id}");
  } else {
    const { id: subjectId } = gh("pr", "view", number, "--repo", `${repo.owner}/${repo.name}`, "--json", "id");
    mutate("addComment", { subjectId, body }, "clientMutationId");
  }
}

async function done(repo, number, id) {
  if (repo.host === "azure") {
    await azure(repo, `${threadsPath(repo, number)}/${id}?${version}`, { method: "PATCH", body: { status: "fixed" } });
  } else if (id.startsWith("PRRT_")) {
    mutate("resolveReviewThread", { threadId: id }, "thread{id}");
  } else {
    mutate("addReaction", { subjectId: id }, "clientMutationId");
  }
}

async function main(args) {
  const { positionals: [command, number, id], values } = parseArgs({
    args, allowPositionals: true, options: { body: { type: "string" }, done: { type: "boolean" } },
  });
  if (!["list", "reply", "done"].includes(command) || !/^\d+$/.test(number ?? "") ||
      (command !== "list" && !/^\w[\w-]*$/.test(id ?? "")) || (command === "reply" && !values.body?.trim())) {
    throw new Error("usage: list <PR> | reply <PR> <id> --body <text> [--done] | done <PR> <id>");
  }
  const repo = currentRepo();
  if (command === "list") {
    console.log(format(await readComments(repo, number)));
    return;
  }
  if (command === "reply") await reply(repo, number, id, values.body);
  // A comment outside a thread has no other sign that it was answered.
  const note = repo.host === "github" && !id.startsWith("PRRT_");
  if (command === "done" || values.done || note) {
    try {
      await done(repo, number, id);
    } catch (error) {
      if (command === "done") throw error;
      throw new Error(`the reply was posted, do not post it again; only run "done": ${errorText(error)}`);
    }
  }
  console.log("ok");
}

if (isMain(import.meta.url)) {
  try {
    await main(process.argv.slice(2));
  } catch (error) {
    console.error(errorText(error));
    process.exitCode = 2;
  }
}
