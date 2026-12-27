#!/usr/bin/env node
// Removes linked worktrees whose work is already merged into the default branch.
//
// Usage: node cleanup-worktrees.mjs <path>... [--dry-run]
//        node cleanup-worktrees.mjs --all [--dry-run]
// A worktree is removed only when its branch has a PR merged into the default
// branch that contains the worktree's HEAD, and it has no uncommitted or
// untracked files. Ignored files (node_modules, .env, review/) are deleted with it.
// A worktree that a process is using is kept: git forgets a worktree even when
// deleting its directory fails halfway, so a rerun could not finish the job.
// Only Windows can tell; elsewhere check for running processes yourself.
// Run it from the main checkout; the worktree holding the cwd is always kept.
// Exit codes: 0 done, 1 a check or removal failed, 2 usage or git error.
import { existsSync, renameSync } from "node:fs";
import { resolve, sep } from "node:path";
import { azure, currentRepo, defaultBranch, errorText, gh, git, isMain, repoPath, run } from "./host.mjs";

export function parseWorktrees(porcelain) {
  return porcelain.trim().split(/\r?\n\r?\n/).map((block) => {
    const fields = new Map(block.split(/\r?\n/).map((line) => {
      const [key, ...rest] = line.split(" ");
      return [key, rest.join(" ")];
    }));
    return {
      path: resolve(fields.get("worktree")),
      head: fields.get("HEAD"),
      branch: fields.get("branch")?.replace("refs/heads/", ""),
      locked: fields.has("locked"),
    };
  });
}

function contains(commit, head) {
  try {
    git("merge-base", "--is-ancestor", head, commit);
    return true;
  } catch {
    return false;
  }
}

// Windows refuses to rename a directory while a process has a file open in it
// or uses it as its working directory. Other systems allow it, so this finds nothing there.
function inUse(path) {
  const probe = `${path}.cleanup-probe`;
  try {
    renameSync(path, probe);
  } catch {
    return true;
  }
  renameSync(probe, path);
  return false;
}

// The head commits of the branch's PRs that were merged into the default branch.
async function mergedHeads(repo, branch, base) {
  if (repo.host === "github") {
    return gh("pr", "list", "--repo", `${repo.owner}/${repo.name}`, "--head", branch, "--base", base,
      "--state", "merged", "--json", "headRefOid").map((pr) => pr.headRefOid);
  }
  const ref = (name) => encodeURIComponent(`refs/heads/${name}`);
  const { value } = await azure(repo, `${repoPath(repo)}/pullrequests?searchCriteria.sourceRefName=${ref(branch)}` +
    `&searchCriteria.targetRefName=${ref(base)}&searchCriteria.status=completed&api-version=7.1`);
  return value.map((pr) => pr.lastMergeSourceCommit?.commitId).filter(Boolean);
}

// Returns why the worktree must stay, or null when it is safe to remove.
export async function reasonToKeep({ path, head, branch, locked }, base, lookup) {
  const cwd = process.cwd().toLowerCase() + sep;
  if (cwd.startsWith(path.toLowerCase() + sep)) return "current directory";
  if (locked) return "locked";
  if (!existsSync(path)) return "directory is missing";
  if (!branch) return "detached HEAD";
  if (branch === base) return "default branch";
  if (git("-C", path, "status", "--porcelain", "--untracked-files=normal")) return "uncommitted changes";
  const heads = await lookup(branch);
  if (!heads.length) return "no merged PR";
  if (!heads.some((merged) => merged === head || contains(merged, head))) return "has commits outside the merged PR";
  // Last, because it touches the directory.
  if (inUse(path)) return "in use by a process";
  return null;
}

async function main(args) {
  const dryRun = args.includes("--dry-run");
  const all = args.includes("--all");
  const wanted = args.filter((arg) => !arg.startsWith("--")).map((path) => resolve(path).toLowerCase());
  if (args.some((arg) => arg.startsWith("--") && !["--all", "--dry-run"].includes(arg)) || all === wanted.length > 0) {
    console.error("Usage: node cleanup-worktrees.mjs (<path>... | --all) [--dry-run]");
    return 2;
  }
  const repo = currentRepo();
  const base = defaultBranch();
  git("fetch", "--quiet", "origin");
  // The first entry is the main checkout.
  const linked = parseWorktrees(git("worktree", "list", "--porcelain")).slice(1);
  const missing = wanted.filter((path) => !linked.some((worktree) => worktree.path.toLowerCase() === path));
  if (missing.length) {
    console.error(`not a linked worktree: ${missing.join(", ")}`);
    return 2;
  }

  let failed = false;
  for (const worktree of linked) {
    if (!all && !wanted.includes(worktree.path.toLowerCase())) continue;
    const label = `${worktree.path} [${worktree.branch ?? "detached"}]`;
    try {
      const reason = await reasonToKeep(worktree, base, (branch) => mergedHeads(repo, branch, base));
      if (reason) {
        console.log(`kept    ${label}: ${reason}`);
      } else if (dryRun) {
        console.log(`would remove ${label}`);
      } else {
        // Without --force, git refuses if the worktree became dirty meanwhile.
        run("git", ["-c", "core.longpaths=true", "worktree", "remove", worktree.path]);
        console.log(`removed ${label}`);
      }
    } catch (error) {
      failed = true;
      console.log(`failed  ${label}: ${errorText(error)}`);
    }
  }
  return failed ? 1 : 0;
}

if (isMain(import.meta.url)) {
  try {
    process.exitCode = await main(process.argv.slice(2));
  } catch (error) {
    console.error(errorText(error));
    process.exitCode = 2;
  }
}
