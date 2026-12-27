#!/usr/bin/env node
// Creates or updates an Azure DevOps pull request, with an image in its description.
//
// Usage: node azure-pr.mjs create --title <text> --body-file <md> [--image <png>]
//                                 [--target <branch>] [--work-items <id,id>] [--draft]
//        node azure-pr.mjs update <PR number> [--title <text>] [--body-file <md>] [--image <png>]
//        node azure-pr.mjs auto-complete <PR number> [--strategy noFastForward|squash|rebase|rebaseMerge]
//        node azure-pr.mjs find [<branch>]       list the branch's active PRs
//        node azure-pr.mjs show <PR number>      print title, branches, state and description
//        node azure-pr.mjs work-item <id>        print a work item and its comments
// The body refers to the image as ./<file name>; it is replaced with the uploaded URL.
// Exit codes: 0 done, 1 the PR exists but the image or description failed, 2 usage or host error.
import { readFileSync } from "node:fs";
import { basename, extname } from "node:path";
import { parseArgs } from "node:util";
import { azure, currentRepo, defaultBranch, errorText, git, isMain, pullRequestUrl, repoPath } from "./host.mjs";

const MAX_DESCRIPTION = 4000;
const STRATEGIES = ["noFastForward", "squash", "rebase", "rebaseMerge"];
const version = "api-version=7.1";

export function checkBody(body, image) {
  if (image && !body.includes(`(./${basename(image)})`)) {
    throw new Error(`the body does not refer to ./${basename(image)}`);
  }
  if (body.length > MAX_DESCRIPTION) {
    throw new Error(`the body has ${body.length} characters; Azure DevOps accepts ${MAX_DESCRIPTION}`);
  }
}

export function insertImage(body, image, url) {
  const result = body.replaceAll(`(./${basename(image)})`, () => `(${url})`);
  if (result.length > MAX_DESCRIPTION) {
    throw new Error(`with the image URL the body has ${result.length} characters; Azure DevOps accepts ${MAX_DESCRIPTION}`);
  }
  return result;
}

async function describe(repo, id, body, image) {
  let description = body;
  if (image) {
    // Attachment names are unique within a PR, so an update needs a new one.
    const name = `${basename(image, extname(image))}-${Date.now()}${extname(image)}`;
    const { url } = await azure(repo, `${repoPath(repo)}/pullRequests/${id}/attachments/${encodeURIComponent(name)}?${version}`,
      { method: "POST", binary: readFileSync(image) });
    description = insertImage(body, image, url);
  }
  await azure(repo, `${repoPath(repo)}/pullrequests/${id}?${version}`, { method: "PATCH", body: { description } });
}

async function main(args) {
  const { positionals: [command, target], values } = parseArgs({
    args,
    allowPositionals: true,
    options: {
      title: { type: "string" }, "body-file": { type: "string" }, image: { type: "string" },
      target: { type: "string" }, "work-items": { type: "string" }, draft: { type: "boolean" },
      strategy: { type: "string" },
    },
  });
  const usage = (text) => { throw new Error(`usage: ${text} (see the top of azure-pr.mjs)`); };
  if (!["create", "update", "auto-complete", "find", "show", "work-item"].includes(command)) usage("unknown command");
  if (["update", "auto-complete", "show", "work-item"].includes(command) && !/^\d+$/.test(target ?? "")) usage("a number is needed");
  if (values.image && !values["body-file"]) usage("--image needs --body-file");
  if (values.strategy && !STRATEGIES.includes(values.strategy)) usage(`--strategy is one of ${STRATEGIES.join(", ")}`);
  const workItems = values["work-items"]?.split(",") ?? [];
  if (!workItems.every((id) => /^\d+$/.test(id))) usage("--work-items takes numbers");

  const repo = currentRepo();
  if (repo.host !== "azure") throw new Error("origin is not Azure DevOps");
  const body = values["body-file"] && readFileSync(values["body-file"], "utf8");
  if (body) checkBody(body, values.image);

  if (command === "create") {
    if (!values.title || !body) usage("create needs --title and --body-file");
    const pr = await azure(repo, `${repoPath(repo)}/pullrequests?${version}`, {
      method: "POST",
      body: {
        title: values.title,
        // The image can only be uploaded once the PR exists.
        description: values.image ? body.replaceAll(/!\[([^\]]*)\]\(\.\/[^)]*\)/g, "$1") : body,
        sourceRefName: `refs/heads/${git("branch", "--show-current")}`,
        targetRefName: `refs/heads/${values.target ?? defaultBranch()}`,
        isDraft: Boolean(values.draft),
        workItemRefs: workItems.map((id) => ({ id })),
      },
    });
    console.log(pullRequestUrl(repo, pr.pullRequestId));
    if (values.image) {
      try {
        await describe(repo, pr.pullRequestId, body, values.image);
      } catch (error) {
        console.error(`the PR was created, but the image was not added: ${errorText(error)}`);
        return 1;
      }
    }
  } else if (command === "update") {
    if (!values.title && !body) usage("nothing to update");
    if (body) await describe(repo, target, body, values.image);
    if (values.title) {
      await azure(repo, `${repoPath(repo)}/pullrequests/${target}?${version}`, { method: "PATCH", body: { title: values.title } });
    }
    console.log(pullRequestUrl(repo, target));
  } else if (command === "auto-complete") {
    const { authenticatedUser } = await azure(repo, "/_apis/connectionData");
    const pr = await azure(repo, `${repoPath(repo)}/pullrequests/${target}?${version}`, {
      method: "PATCH",
      body: {
        autoCompleteSetBy: { id: authenticatedUser.id },
        ...(values.strategy && { completionOptions: { mergeStrategy: values.strategy } }),
      },
    });
    if (!pr.autoCompleteSetBy) throw new Error("Azure DevOps did not set auto-complete");
    console.log(`auto-complete is on: ${pullRequestUrl(repo, target)}`);
  } else if (command === "find") {
    const ref = encodeURIComponent(`refs/heads/${target ?? git("branch", "--show-current")}`);
    const { value } = await azure(repo,
      `${repoPath(repo)}/pullrequests?searchCriteria.sourceRefName=${ref}&searchCriteria.status=active&${version}`);
    console.log(JSON.stringify(value.map((pr) =>
      ({ number: pr.pullRequestId, title: pr.title, url: pullRequestUrl(repo, pr.pullRequestId) })), null, 2));
  } else if (command === "show") {
    const pr = await azure(repo, `${repoPath(repo)}/pullrequests/${target}?${version}`);
    console.log(JSON.stringify({ title: pr.title, source: pr.sourceRefName, target: pr.targetRefName, status: pr.status,
      mergeStatus: pr.mergeStatus, autoComplete: Boolean(pr.autoCompleteSetBy), description: pr.description }, null, 2));
  } else {
    const item = await azure(repo, `wit/workitems/${target}?${version}`);
    const { comments } = await azure(repo, `wit/workItems/${target}/comments?api-version=7.1-preview.4`);
    const fields = Object.fromEntries(["System.Title", "System.State", "System.WorkItemType", "System.Description",
      "Microsoft.VSTS.Common.AcceptanceCriteria", "Microsoft.VSTS.TCM.ReproSteps"].map((name) => [name, item.fields[name]]));
    console.log(JSON.stringify({ ...fields,
      comments: comments.map((comment) => ({ by: comment.createdBy?.displayName, text: comment.text })) }, null, 2));
  }
  return 0;
}

if (isMain(import.meta.url)) {
  try {
    process.exitCode = await main(process.argv.slice(2));
  } catch (error) {
    console.error(errorText(error));
    process.exitCode = 2;
  }
}
