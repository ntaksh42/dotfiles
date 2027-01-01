#!/usr/bin/env node
// Waits until a pull request is merged, or until something needs attention.
// Works for GitHub and Azure DevOps; the host is read from origin.
//
// Usage: node wait-pr.mjs <PR number> [--head <sha>] [--timeout <minutes, default 20>]
// --head: ignore results until the host shows this commit as the PR head.
// Exit codes: 0 merged (or checks passed without auto-merge), 1 a check failed,
//             2 usage or host error, 3 conflict or behind the base branch,
//             4 timeout, 5 closed, or merged without the --head commit,
//             6 only a person can continue (approval etc.), 7 no check started,
//             8 review comments need an answer (the last line of other results counts them too).
import { parseArgs } from "node:util";
import { azure, currentRepo, errorText, gh, git, isMain, MACHINE_POLICIES, pullRequestUrl } from "./host.mjs";
import { readComments } from "./review-comments.mjs";

// The judge functions return { wait: text } to keep waiting, or { code, text }.
// final: no need to see the same result twice.
const PASSED = new Set(["SUCCESS", "NEUTRAL", "SKIPPED"]);

function ended({ merged, closed, prHead, head, url }) {
  if (merged && head && prHead !== head) return { code: 5, final: true, text: `merged without ${head.slice(0, 8)}: ${url}` };
  if (merged) return { code: 0, final: true, text: `merged: ${url}` };
  if (closed) return { code: 5, final: true, text: `closed without merging: ${url}` };
  if (head && prHead !== head) return { wait: `waiting for the host to show ${head.slice(0, 8)}` };
  return null;
}

export function judgeGithub(pr, head) {
  const end = ended({ merged: pr.state === "MERGED", closed: pr.state === "CLOSED", prHead: pr.headRefOid, head, url: pr.url });
  if (end) return end;
  if (pr.mergeable === "CONFLICTING") return { code: 3, text: `conflicts with the base branch: ${pr.url}` };

  // A rerun can leave the older result in the list, so keep the newest of each check.
  // Only within one run: push and pull_request runs have checks with the same name.
  const latest = new Map();
  for (const check of pr.statusCheckRollup ?? []) {
    const name = check.context ?? [check.workflowName, check.name].filter(Boolean).join(" / ");
    const key = `${name} ${/\/runs\/(\d+)/.exec(check.detailsUrl ?? "")?.[1] ?? ""}`;
    // A queued check may have no start time yet, but it is the newest.
    const time = check.status && check.status !== "COMPLETED" ? "~" : check.startedAt ?? "";
    if (!latest.has(key) || time >= latest.get(key).time) latest.set(key, { ...check, name, time });
  }
  const all = [...latest.values()];
  // A newer run cancels the older one of the same workflow.
  const superseded = (check) => check.conclusion === "CANCELLED" &&
    all.some((other) => other.name === check.name && other.time > check.time);
  const checks = all.filter((check) => !superseded(check)).map((check) => ({
    name: check.name,
    url: check.detailsUrl ?? check.targetUrl ?? "",
    result: check.state
      ? (["PENDING", "EXPECTED"].includes(check.state) ? "" : check.state)
      : (check.status === "COMPLETED" ? check.conclusion : ""),
  }));
  if (!checks.length) return { code: 7, text: `no check has started: ${pr.url}` };
  const running = checks.filter((check) => !check.result);
  if (running.length) return { wait: `${running.length} of ${checks.length} checks running` };
  const failed = checks.filter((check) => !PASSED.has(check.result));
  if (failed.length) {
    return { code: 1, text: [`checks failed: ${pr.url}`,
      ...failed.map((check) => `- ${check.name}: ${check.result} ${check.url}`)].join("\n") };
  }
  if (pr.mergeStateStatus === "BEHIND") return { code: 3, text: `behind the base branch: ${pr.url}` };
  if (["REVIEW_REQUIRED", "CHANGES_REQUESTED"].includes(pr.reviewDecision)) {
    return { code: 6, text: `checks passed, review needed (${pr.reviewDecision}): ${pr.url}` };
  }
  if (!pr.autoMergeRequest) return { code: 0, text: `checks passed, auto-merge is off: ${pr.url}` };
  return { wait: "checks passed, waiting for the merge" };
}

export function judgeAzure(pr, evaluations, head, url) {
  const end = ended({ merged: pr.status === "completed", closed: pr.status === "abandoned",
    prHead: pr.lastMergeSourceCommit?.commitId, head, url });
  if (end) return end;
  if (pr.mergeStatus === "conflicts") return { code: 3, text: `conflicts with the base branch: ${url}` };

  const policies = evaluations
    .filter(({ configuration, status }) => configuration.isEnabled && status !== "notApplicable")
    .map(({ configuration, status, context }) => ({
      status,
      blocking: configuration.isBlocking,
      machine: MACHINE_POLICIES.has(configuration.type.id),
      name: configuration.settings?.displayName || configuration.settings?.statusName || configuration.type.displayName,
      build: context?.buildId ? ` build ${context.buildId}` : "",
    }));
  const describe = (items) => items.map((item) => `- ${item.name}: ${item.status}${item.build}`);
  // Optional builds count too: nobody else reports that they failed.
  const machine = policies.filter((item) => item.machine);
  const failed = machine.filter((item) => ["rejected", "broken"].includes(item.status));
  if (failed.length) return { code: 1, text: [`checks failed: ${url}`, ...describe(failed)].join("\n") };
  const running = machine.filter((item) => item.status !== "approved");
  if (running.length) return { wait: `${running.length} of ${machine.length} checks running` };
  const people = policies.filter((item) => item.blocking && !item.machine && item.status !== "approved");
  if (people.length) return { code: 6, text: [`a person has to act: ${url}`, ...describe(people)].join("\n") };
  if (pr.autoCompleteSetBy) return { wait: "policies passed, waiting for the merge" };
  if (!machine.length) return { code: 7, text: `no check is set: ${url}` };
  return { code: 0, text: `checks passed, auto-complete is off: ${url}` };
}

const BOT_REVIEW_MINUTES = 10;

// Adds the review comments to a result. Reading them here costs the agent nothing
// until there is something to answer.
export function withComments(result, { items, botNotes, waitingFor, error }, { autoMerge, minutes }) {
  if (error) {
    const note = `review comments could not be read: ${error}`;
    return result.wait ? { wait: `${result.wait}; ${note}` } : { ...result, text: `${result.text}\n${note}` };
  }
  const open = !result.final && [0, 6, 7].includes(result.code);
  if (!items.length) {
    if (open && waitingFor.length && minutes < BOT_REVIEW_MINUTES) {
      return { wait: `waiting for the review by ${waitingFor.join(", ")}` };
    }
    return open && botNotes ? { ...result, text: `${result.text}\n${botNotes} bot comments outside review threads, not read` } : result;
  }
  const text = `${result.text ?? result.wait}\n${items.length} review comments to answer`;
  // With auto-merge the PR merges as soon as the checks pass, so do not wait for them.
  // Without it, comments and failed checks are fixed in one go.
  if (open || (result.wait && autoMerge)) return { code: 8, text, key: `8 ${items.map((item) => item.id)}` };
  return result.wait ? result : { ...result, text };
}

// "Update branch" or a bot can add commits on top of head; that PR still contains it.
function resolveHead(head, prHead) {
  if (!head || !prHead || head === prHead) return head;
  try {
    git("fetch", "--quiet", "origin", prHead);
    git("merge-base", "--is-ancestor", head, prHead);
    return prHead;
  } catch {
    return head;
  }
}

async function read(repo, number, head) {
  if (repo.host === "github") {
    const pr = gh("pr", "view", number, "--repo", `${repo.owner}/${repo.name}`, "--json",
      "state,mergeable,mergeStateStatus,reviewDecision,headRefOid,autoMergeRequest,statusCheckRollup,url");
    return { result: judgeGithub(pr, resolveHead(head, pr.headRefOid)), autoMerge: Boolean(pr.autoMergeRequest) };
  }
  const pr = await azure(repo, `git/pullrequests/${number}?api-version=7.1`);
  const artifact = encodeURIComponent(`vstfs:///CodeReview/CodeReviewId/${pr.repository.project.id}/${number}`);
  const { value } = await azure(repo, `policy/evaluations?artifactId=${artifact}&api-version=7.1-preview.1`);
  return { result: judgeAzure(pr, value, resolveHead(head, pr.lastMergeSourceCommit?.commitId), pullRequestUrl(repo, number)),
    autoMerge: Boolean(pr.autoCompleteSetBy) };
}

async function readWithComments(repo, number, head, minutes) {
  const { result, autoMerge } = await read(repo, number, head);
  if (result.wait && !autoMerge) return result;
  const comments = await readComments(repo, number).catch((error) => ({ error: errorText(error) }));
  return withComments(result, comments, { autoMerge, minutes });
}

async function main() {
  let parsed;
  try {
    parsed = parseArgs({
      allowPositionals: true,
      options: { head: { type: "string" }, timeout: { type: "string", default: "20" } },
    });
  } catch { /* reported below */ }
  const [number] = parsed?.positionals ?? [];
  const { head, timeout: minutes } = parsed?.values ?? {};
  if (!/^\d+$/.test(number ?? "") || !(Number(minutes) > 0) || (head !== undefined && !/^[0-9a-f]{40}$/.test(head))) {
    console.error("Usage: node wait-pr.mjs <PR number> [--head <full sha>] [--timeout <minutes>]");
    return 2;
  }

  const repo = currentRepo();
  const started = Date.now();
  const deadline = started + Number(minutes) * 60_000;
  let last = "";
  let suspect = "";
  let errors = 0;
  for (;;) {
    let status;
    try {
      const result = await readWithComments(repo, number, head, (Date.now() - started) / 60_000);
      errors = 0;
      const early = result.code === 7 && Date.now() - started < 3 * 60_000;
      if (result.wait || early) {
        suspect = "";
        status = result.wait ?? result.text;
      } else if (result.final || suspect === (result.key ?? result.text)) {
        console.log(result.text);
        return result.code;
      } else {
        // The host updates a PR a little after a push or a rerun, and workflows do
        // not all start at once, so a result counts when two polls in a row agree.
        suspect = result.key ?? result.text;
        status = `checking again: ${result.text.split("\n")[0]}`;
      }
    } catch (error) {
      // One failed request must not end a long wait; repeated ones are real.
      errors += 1;
      status = `request failed: ${errorText(error)}`;
      if (errors >= 3) {
        console.log(status);
        return 2;
      }
    }
    if (status !== last) console.log(status);
    last = status;
    if (Date.now() > deadline) {
      console.log(`timed out after ${minutes} minutes: ${status}`);
      return 4;
    }
    await new Promise((done) => setTimeout(done, 15_000));
  }
}

if (isMain(import.meta.url)) {
  try {
    process.exitCode = await main();
  } catch (error) {
    console.error(errorText(error));
    process.exitCode = 2;
  }
}
