#!/usr/bin/env node
// Finds the memo that impl keeps about this repository on this machine.
//
// Usage: node repo-memo.mjs                 print the facts below as JSON
//        node repo-memo.mjs stamp <file>... record the files the memo was based on
// Facts: host, default branch, main checkout, memo path, whether it exists, which
// recorded files changed on the default branch since, and the merge gate. The gate
// is read from the host every time, because merging depends on it.
// Exit codes: 0 done, 2 usage, git or host error.
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";
import { azure, currentRepo, defaultBranch, errorText, gh, git, isMain, MACHINE_POLICIES } from "./host.mjs";

export function memoPaths(repo, home = homedir()) {
  // Not CLAUDE_CONFIG_DIR: every profile on the machine shares one memo.
  const directory = join(home, ".claude", "impl");
  return { directory, memo: join(directory, `${repo.key}.md`), sources: join(directory, `${repo.key}.sources.json`) };
}

// Compare the default branch, so edits in a feature branch do not count as a change.
export function blobId(branch, file) {
  try {
    return git("rev-parse", "--verify", "--quiet", `origin/${branch}:${file}`);
  } catch {
    return null;
  }
}

export const changedSources = (recorded, currentId) =>
  Object.keys(recorded).filter((file) => recorded[file] !== currentId(file));

export function githubGate(settings, branch, rules) {
  const requiredChecks = [...new Set([
    ...(branch.protection?.required_status_checks?.contexts ?? []),
    ...rules.filter((rule) => rule.type === "required_status_checks")
      .flatMap((rule) => rule.parameters.required_status_checks.map((check) => check.context)),
  ])];
  const methods = ["merge", "squash", "rebase"].filter((method) =>
    settings[method === "merge" ? "allow_merge_commit" : `allow_${method}_merge`]);
  return { requiredChecks, autoMerge: Boolean(settings.allow_auto_merge) && requiredChecks.length > 0, methods };
}

export function azureGate(policies) {
  const requiredChecks = policies
    .filter((policy) => policy.isEnabled && policy.isBlocking && !policy.isDeleted && MACHINE_POLICIES.has(policy.type.id))
    // A path filter can leave the policy out of a PR, which would then merge unchecked.
    .filter((policy) => !policy.settings?.filenamePatterns?.length)
    .map((policy) => policy.settings?.displayName || policy.settings?.statusName || policy.type.displayName);
  return { requiredChecks, autoMerge: requiredChecks.length > 0 };
}

async function readGate(repo, branch) {
  if (repo.host === "github") {
    const base = `repos/${repo.owner}/${repo.name}`;
    const ref = encodeURIComponent(branch);
    return githubGate(gh("api", base), gh("api", `${base}/branches/${ref}`), gh("api", `${base}/rules/branches/${ref}`));
  }
  const { id } = await azure(repo, `git/repositories/${encodeURIComponent(repo.name)}?api-version=7.1`);
  const ref = encodeURIComponent(`refs/heads/${branch}`);
  const { value } = await azure(repo, `git/policy/configurations?repositoryId=${id}&refName=${ref}&api-version=7.1`);
  return azureGate(value);
}

async function main([command, ...files]) {
  if ((command && command !== "stamp") || (command === "stamp" && !files.length)) {
    console.error("Usage: node repo-memo.mjs [stamp <file>...]");
    return 2;
  }
  const repo = currentRepo();
  const paths = memoPaths(repo);
  const branch = defaultBranch();
  git("fetch", "--quiet", "origin", branch);

  if (command === "stamp") {
    // Paths are relative to the repository root. A missing file is recorded too, so
    // that adding it later is noticed.
    const recorded = Object.fromEntries(files.map((file) => [file.replaceAll("\\", "/"), null]));
    for (const file of Object.keys(recorded)) recorded[file] = blobId(branch, file);
    mkdirSync(paths.directory, { recursive: true });
    writeFileSync(paths.sources, `${JSON.stringify(recorded, null, 2)}\n`);
    console.log(JSON.stringify(recorded, null, 2));
    return 0;
  }

  mkdirSync(paths.directory, { recursive: true });
  const recorded = existsSync(paths.sources) ? JSON.parse(readFileSync(paths.sources, "utf8")) : {};
  let gate;
  try {
    gate = await readGate(repo, branch);
  } catch (error) {
    // Unknown is not "no gate": say so, and do not allow auto-merge.
    gate = { autoMerge: false, error: errorText(error) };
  }
  console.log(JSON.stringify({
    ...repo,
    defaultBranch: branch,
    currentBranch: git("branch", "--show-current"),
    root: git("rev-parse", "--show-toplevel"),
    mainCheckout: git("worktree", "list", "--porcelain").split(/\r?\n/)[0].replace("worktree ", ""),
    memo: paths.memo,
    memoExists: existsSync(paths.memo),
    changedSources: changedSources(recorded, (file) => blobId(branch, file)),
    gate,
  }, null, 2));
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
