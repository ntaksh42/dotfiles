// Shared by the impl scripts: which host the repository is on, and how to call it.
import { execFileSync } from "node:child_process";
import { realpathSync } from "node:fs";
import { pathToFileURL } from "node:url";

export const run = (command, args, options = {}) =>
  execFileSync(command, args, { encoding: "utf8", stdio: ["ignore", "pipe", "pipe"], ...options });
export const git = (...args) => run("git", args).trim();
export const gh = (...args) => JSON.parse(run("gh", args));
export const errorText = (error) => String(error.stderr || error.message).trim();

// The skill folder is often a junction, so compare real paths.
export const isMain = (url) =>
  Boolean(process.argv[1]) && url === pathToFileURL(realpathSync(process.argv[1])).href;

// Accepts the https and ssh forms of a remote URL. Returns null for other hosts.
export function parseRemote(url) {
  const match = /^(?:[a-z+]+:\/\/)?(?:[^@/]+@)?([^/:]+)(?::\d+(?=\/))?[/:](.+?)\/?$/i.exec(url.trim());
  if (!match) return null;
  const hostName = match[1].toLowerCase();
  let parts;
  try {
    parts = match[2].split("/").filter(Boolean).map(decodeURIComponent);
  } catch {
    return null;
  }

  if (hostName === "github.com" || hostName === "ssh.github.com") {
    if (parts.length !== 2) return null;
    const [owner, name] = [parts[0], parts[1].replace(/\.git$/i, "")];
    return { host: "github", owner, name, key: fileKey("github", owner, name) };
  }

  let org;
  if (hostName === "ssh.dev.azure.com" || hostName === "vs-ssh.visualstudio.com") {
    // v3/<org>/<project>/<repo>
    if (parts.length !== 4) return null;
    parts = [parts[2], "_git", parts[3]];
    org = decodeURIComponent(match[2].split("/").filter(Boolean)[1]);
  } else if (hostName === "dev.azure.com") {
    org = parts.shift();
  } else if (hostName.endsWith(".visualstudio.com")) {
    org = hostName.split(".")[0];
    if (parts[0]?.toLowerCase() === "defaultcollection") parts.shift();
  } else {
    return null;
  }
  const at = parts.indexOf("_git");
  const name = parts[at + 1];
  if (at < 0 || !name || !/^[\w-]+$/.test(org ?? "")) return null;
  // The project is left out of the URL when it has the repository's name.
  const project = at > 0 ? parts[at - 1] : name;
  return { host: "azure", org, project, name, key: fileKey("azure", org, project, name) };
}

const fileKey = (...parts) => parts.map((part) => encodeURIComponent(part.toLowerCase())).join("--");

export function currentRepo() {
  const url = git("remote", "get-url", "origin");
  const repo = parseRemote(url);
  // Do not print the URL as is: it can contain a token.
  if (!repo) throw new Error(`origin is neither GitHub nor Azure DevOps Services: ${url.replace(/\/\/[^@/]+@/, "//")}`);
  return repo;
}

export function defaultBranch() {
  const match = /^ref: refs\/heads\/(\S+)\s+HEAD$/m.exec(git("ls-remote", "--symref", "origin", "HEAD"));
  if (!match) throw new Error("origin does not report a default branch");
  return match[1];
}

// Azure DevOps is called over REST: `az repos` cannot upload images, and passing
// multi-line text through az.cmd breaks on Windows. `az` is only used to sign in.
const AZURE_DEVOPS_RESOURCE = "499b84ac-1321-427f-aa17-267ca6975798";
let azureAuth;
function azureHeader() {
  if (azureAuth) return azureAuth;
  const pat = process.env.AZURE_DEVOPS_EXT_PAT;
  if (pat) return (azureAuth = `Basic ${Buffer.from(`:${pat}`).toString("base64")}`);
  const command = `az account get-access-token --resource ${AZURE_DEVOPS_RESOURCE} --query accessToken -o tsv`;
  // az is a .cmd file on Windows, which only a shell can start. The command is constant.
  const token = process.platform === "win32"
    ? run("cmd.exe", ["/d", "/s", "/c", command])
    : run("az", command.split(" ").slice(1));
  return (azureAuth = `Bearer ${token.trim()}`);
}

// path is relative to the project, or to the organization when it starts with "/".
export async function azure(repo, path, { method = "GET", body, binary } = {}) {
  const base = `https://dev.azure.com/${repo.org}`;
  const url = path.startsWith("/") ? base + path : `${base}/${encodeURIComponent(repo.project)}/_apis/${path}`;
  const headers = { Authorization: azureHeader(), Accept: "application/json" };
  if (binary) headers["Content-Type"] = "application/octet-stream";
  else if (body) headers["Content-Type"] = "application/json";
  const send = () => fetch(url, {
    method, headers, body: binary ?? (body && JSON.stringify(body)), signal: AbortSignal.timeout(60_000),
    // An expired sign-in answers with a redirect to an HTML page.
    redirect: "manual",
  });
  const signInFailed = ({ status }) => [203, 302, 401].includes(status);
  let response = await send();
  if (signInFailed(response)) {
    // The token can expire during a long wait, so get a new one once.
    azureAuth = undefined;
    headers.Authorization = azureHeader();
    response = await send();
  }
  const text = await response.text();
  if (!response.ok || !(response.headers.get("content-type") ?? "").includes("json")) {
    let message = text.slice(0, 300);
    try { message = JSON.parse(text).message ?? message; } catch { /* not JSON */ }
    if (signInFailed(response)) message = "sign-in failed; run `az login` or set AZURE_DEVOPS_EXT_PAT";
    throw new Error(`Azure DevOps ${method} ${response.status}: ${message}`);
  }
  return JSON.parse(text);
}

export const repoPath = (repo) => `git/repositories/${encodeURIComponent(repo.name)}`;
export const pullRequestUrl = (repo, id) =>
  `https://dev.azure.com/${repo.org}/${encodeURIComponent(repo.project)}/_git/${encodeURIComponent(repo.name)}/pullrequest/${id}`;

// Policies that a build or a service decides. The others wait for a person.
export const MACHINE_POLICIES = new Set([
  "0609b952-1397-4640-95ec-e00a01b2c241", // Build
  "cbdc66da-9728-4af8-aada-9a5a32e4a226", // Status
]);
