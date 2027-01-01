import assert from "node:assert/strict";
import { execFileSync, spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync, symlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { after, test } from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";
import { insertImage, checkBody } from "../scripts/azure-pr.mjs";
import { checkSvg, findBrowser } from "../scripts/check-svg.mjs";
import { parseWorktrees, reasonToKeep } from "../scripts/cleanup-worktrees.mjs";
import { parseRemote } from "../scripts/host.mjs";
import { azureGate, changedSources, githubGate, memoPaths } from "../scripts/repo-memo.mjs";
import { format, readAzure, readGithub, shorten } from "../scripts/review-comments.mjs";
import { judgeAzure, judgeGithub, withComments } from "../scripts/wait-pr.mjs";

const scripts = fileURLToPath(new URL("../scripts/", import.meta.url));
const temp = realpathSync.native(mkdtempSync(join(tmpdir(), "impl-test-")));
after(() => rmSync(temp, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 }));

const BUILD = "0609b952-1397-4640-95ec-e00a01b2c241";
const REVIEWERS = "fa4e907d-c16b-4a4c-9dfa-4906e5d171dd";

test("リモートの URL の形が違っても、同じリポジトリは同じメモになる", () => {
  const github = ["https://github.com/Owner/Repo", "https://token@github.com/owner/repo.git", "git@github.com:owner/repo.git",
    "ssh://git@github.com/owner/repo.git", "ssh://git@ssh.github.com:443/owner/repo.git"];
  assert.deepEqual([...new Set(github.map((url) => parseRemote(url).key))], ["github--owner--repo"]);

  const azure = ["https://dev.azure.com/org/My%20Project/_git/repo", "https://org@dev.azure.com/org/My%20Project/_git/repo",
    "https://org.visualstudio.com/My%20Project/_git/repo", "https://org.visualstudio.com/DefaultCollection/My%20Project/_git/repo",
    "git@ssh.dev.azure.com:v3/org/My%20Project/repo", "org@vs-ssh.visualstudio.com:v3/org/My%20Project/repo"];
  assert.deepEqual([...new Set(azure.map((url) => parseRemote(url).key))], ["azure--org--my%20project--repo"]);
  assert.equal(parseRemote(azure[0]).project, "My Project");
  assert.equal(parseRemote("https://dev.azure.com/org/_git/repo").project, "repo");
});

test("対応していないホストと壊れた URL は null になる", () => {
  for (const url of ["https://gitlab.com/a/b.git", "https://github.com.evil.example/a/b", "https://dev.azure.com/org/project",
    "https://dev.azure.com/o&rg/p/_git/r", "C:/repos/local", "https://github.com/a/%E0%A4%A"]) {
    assert.equal(parseRemote(url), null, url);
  }
});

test("メモは端末のホームに置く", () => {
  assert.equal(memoPaths({ key: "github--a--b" }, "/home/x").memo, join("/home/x", ".claude", "impl", "github--a--b.md"));
});

test("変わった、消えた、増えた元ファイルを見つける", () => {
  const now = { a: "1", b: "2", added: "9" };
  assert.deepEqual(changedSources({ a: "1", b: "old", gone: "3", added: null, never: null }, (file) => now[file] ?? null),
    ["b", "gone", "added"]);
});

test("GitHub は、必須チェックと自動マージの許可がそろったときだけ自動マージする", () => {
  const settings = { allow_auto_merge: true, allow_merge_commit: true, allow_squash_merge: false, allow_rebase_merge: true };
  const none = { protection: { required_status_checks: { contexts: [] } } };
  const classic = { protection: { required_status_checks: { contexts: ["CI"] } } };
  const rules = [{ type: "deletion" }, { type: "required_status_checks", parameters: { required_status_checks: [{ context: "CI" }] } }];
  assert.deepEqual(githubGate(settings, classic, []), { requiredChecks: ["CI"], autoMerge: true, methods: ["merge", "rebase"] });
  assert.deepEqual(githubGate(settings, none, rules).autoMerge, true);
  assert.equal(githubGate(settings, none, []).autoMerge, false);
  assert.equal(githubGate(settings, {}, []).autoMerge, false);
  assert.equal(githubGate({ ...settings, allow_auto_merge: false }, classic, []).autoMerge, false);
});

test("Azure は、有効で必須のビルドがあるときだけ自動マージする", () => {
  const policy = (id, more) => ({ isEnabled: true, isBlocking: true, type: { id, displayName: "Build" }, settings: { displayName: "CI" }, ...more });
  assert.deepEqual(azureGate([policy(BUILD), policy(REVIEWERS)]), { requiredChecks: ["CI"], autoMerge: true });
  for (const more of [{ isEnabled: false }, { isBlocking: false }, { isDeleted: true }]) {
    assert.equal(azureGate([policy(BUILD, more)]).autoMerge, false);
  }
  assert.equal(azureGate([policy(REVIEWERS)]).autoMerge, false);
  assert.equal(azureGate([policy(BUILD, { settings: { filenamePatterns: ["/src/*"] } })]).autoMerge, false);
});

const check = (name, conclusion, startedAt = "1") =>
  ({ workflowName: "CI", name, status: conclusion ? "COMPLETED" : "IN_PROGRESS", conclusion, startedAt, detailsUrl: "u" });
const githubPr = (more) => ({ state: "OPEN", mergeable: "MERGEABLE", mergeStateStatus: "CLEAN", reviewDecision: "",
  headRefOid: "new", autoMergeRequest: {}, statusCheckRollup: [check("a", "SUCCESS")], url: "URL", ...more });

test("GitHub の PR の状態を終了コードに直す", () => {
  const code = (more, head) => judgeGithub(githubPr(more), head).code;
  assert.equal(code({ state: "MERGED" }), 0);
  assert.equal(code({ state: "MERGED" }, "other"), 5);
  assert.equal(code({ state: "CLOSED" }), 5);
  assert.equal(code({ mergeable: "CONFLICTING", statusCheckRollup: [] }), 3);
  assert.equal(code({ mergeStateStatus: "BEHIND" }), 3);
  assert.equal(code({ statusCheckRollup: [check("a", "FAILURE")] }), 1);
  assert.equal(code({ statusCheckRollup: [{ context: "ext", state: "ERROR" }] }), 1);
  assert.equal(code({ statusCheckRollup: [] }), 7);
  assert.equal(code({ reviewDecision: "REVIEW_REQUIRED" }), 6);
  assert.equal(code({ autoMergeRequest: null, statusCheckRollup: [check("a", "SUCCESS"), check("b", "SKIPPED")] }), 0);
});

test("GitHub で結果がそろうまでは待つ", () => {
  const waits = (more, head) => Boolean(judgeGithub(githubPr(more), head).wait);
  assert.ok(waits({}));
  assert.ok(waits({ statusCheckRollup: [check("a", "FAILURE")] }, "pushed"));
  assert.ok(waits({ statusCheckRollup: [check("a", "FAILURE"), check("b", "")] }));
  assert.ok(waits({ statusCheckRollup: [{ context: "ext", state: "PENDING" }] }));
  // 再実行で成功したら、前の失敗は数えない。並び順には頼らない。
  assert.ok(waits({ statusCheckRollup: [check("a", "SUCCESS", "2"), check("a", "FAILURE", "1")] }));
  // 再実行がまだ始まらず、開始時刻が無いとき
  assert.ok(waits({ statusCheckRollup: [{ ...check("a", ""), status: "QUEUED", startedAt: "" }, check("a", "FAILURE")] }));
});

test("別の run にある同じ名前のチェックを、再実行と取り違えない", () => {
  const inRun = (run, ...rest) => ({ ...check("a", ...rest), detailsUrl: `https://github.com/o/r/actions/runs/${run}/job/1` });
  const judge = (...statusCheckRollup) => judgeGithub(githubPr({ statusCheckRollup }));
  assert.equal(judge(inRun(1, "FAILURE", "1"), inRun(2, "SUCCESS", "2")).code, 1);
  assert.ok(judge(inRun(1, "CANCELLED", "1"), inRun(2, "SUCCESS", "2")).wait);
  assert.equal(judge(inRun(1, "CANCELLED", "1")).code, 1);
});

test("Azure の PR の状態を終了コードに直す", () => {
  const evaluation = (id, status, more) => ({ status, context: { buildId: 7 },
    configuration: { isEnabled: true, isBlocking: true, type: { id, displayName: "policy" }, settings: {}, ...more } });
  const judge = (more, evaluations = [], head) =>
    judgeAzure({ status: "active", mergeStatus: "succeeded", lastMergeSourceCommit: { commitId: "new" }, ...more }, evaluations, head, "URL");
  assert.equal(judge({ status: "completed" }).code, 0);
  assert.equal(judge({ status: "completed" }, [], "other").code, 5);
  assert.equal(judge({ status: "abandoned" }).code, 5);
  assert.equal(judge({ mergeStatus: "conflicts" }).code, 3);
  const failed = judge({}, [evaluation(BUILD, "rejected")]);
  assert.equal(failed.code, 1);
  assert.match(failed.text, /build 7/);
  assert.ok(judge({}, [evaluation(BUILD, "running"), evaluation(REVIEWERS, "rejected")]).wait);
  assert.equal(judge({ autoCompleteSetBy: {} }, [evaluation(BUILD, "approved"), evaluation(REVIEWERS, "running")]).code, 6);
  assert.equal(judge({}, [evaluation(BUILD, "approved"), evaluation(REVIEWERS, "running", { isBlocking: false })]).code, 0);
  assert.ok(judge({ autoCompleteSetBy: {} }, [evaluation(BUILD, "approved")]).wait);
  assert.equal(judge({}, [evaluation(BUILD, "approved"), evaluation(BUILD, "rejected", { isBlocking: false })]).code, 1);
  assert.match(judge({}, [evaluation(BUILD, "rejected", { settings: { statusName: "scan" } })]).text, /scan/);
  assert.equal(judge({}).code, 7);
});

const MARK = "<!-- impl -->";
const comment = (body, more) => ({ author: { __typename: "User", login: "owner" }, authorAssociation: "OWNER", body,
  isMinimized: false, viewerDidAuthor: false, state: "SUBMITTED", url: body, ...more });
const mine = { viewerDidAuthor: true };
const stranger = { authorAssociation: "NONE", author: { __typename: "User", login: "stranger" } };
const bot = { authorAssociation: "NONE", author: { __typename: "Bot", login: "copilot" } };
const thread = (id, comments, more) => ({ id, isResolved: false, isOutdated: false, path: "a.js", line: 3,
  first: { totalCount: comments.length, nodes: comments.slice(0, 1) }, last: { nodes: comments.slice(-30) }, ...more });
const nodes = (list) => ({ totalCount: list.length, nodes: list });
const feedback = ({ threads = [], comments = [], reviews = [], requested = [] }) => readGithub({
  reviewThreads: nodes(threads), comments: nodes(comments), reviews: nodes(reviews),
  reviewRequests: { nodes: requested.map((requestedReviewer) => ({ requestedReviewer })) } });

test("返事をしていない GitHub のスレッドだけを読む", () => {
  const { items, hidden } = feedback({ threads: [
    thread("open", [comment("x", bot)]),
    thread("self", [comment("x", mine)]),
    thread("resolved", [comment("x")], { isResolved: true }),
    thread("answered", [comment("x"), comment(`y ${MARK}`, mine)]),
    thread("answered, then a stranger", [comment("x"), comment(`y ${MARK}`, mine), comment("z", stranger)]),
    thread("again", [comment("x"), comment(`y ${MARK}`, mine), comment("z")]),
    thread("stranger", [comment("x", stranger)]),
    thread("fork author answered", [comment("x"), comment(`y ${MARK}`, { ...mine, authorAssociation: "NONE" })]),
    thread("draft", [comment("x", { ...mine, state: "PENDING" })]),
  ] });
  assert.deepEqual(items.map((item) => item.id), ["open", "self", "again"]);
  assert.equal(hidden, 1);
});

test("スレッドの外では、人が書いた未読のコメントだけを読む", () => {
  const eyes = { reactionGroups: [{ content: "EYES", viewerHasReacted: true }] };
  const { items, botNotes, waitingFor } = feedback({
    comments: [comment("a", { id: "new" }), comment("b", { id: "read", ...eyes }), comment("c", { id: "bot", ...bot }),
      comment(`d ${MARK}`, { id: "mine", ...mine })],
    reviews: [comment("", { id: "empty" }), comment("e", { id: "review" }),
      comment("f", { id: "bot review", ...bot, state: "CHANGES_REQUESTED" })],
    requested: [{ __typename: "Bot", login: "copilot" }, { __typename: "User" }, null],
  });
  assert.deepEqual(items.map((item) => item.id), ["review", "bot review", "new"]);
  assert.equal(botNotes, 1);
  assert.deepEqual(waitingFor, ["copilot"]);
});

test("Azure の返事をしていないスレッドだけを読む", () => {
  const make = (id, status, ...contents) => ({ id, status, comments: contents.map((content) => ({ content, author: { displayName: "A" } })),
    threadContext: { filePath: "/a.cs", rightFileStart: { line: 4 } } });
  const system = { id: 9, status: "active", comments: [{ content: "voted", commentType: "system" }] };
  const { items } = readAzure([make(1, "active", "x"), make(2, "fixed", "x"), make(3, "active", "x", `y ${MARK}`), system,
    make(4, "pending", "1", "2", "3", "4", "5", "6")]);
  assert.deepEqual(items.map((item) => [item.id, item.place, item.omitted]), [["1", "/a.cs:4", 0], ["4", "/a.cs:4", 2]]);
});

test("指摘の出力は長くならない", () => {
  assert.equal(shorten("a<!-- x --><details>1<details>2</details></details>b<details>3</details>c"), "a[details omitted]b[details omitted]c");
  const long = { id: "1", place: "a", omitted: 0, comments: [{ by: "A", text: "x".repeat(50_000) }] };
  const text = format({ items: Array(100).fill(long), hidden: 2, waitingFor: [] });
  assert.ok(text.length < 30_000, String(text.length));
  assert.match(text, /^100 comments[\s\S]*80 more[\s\S]*2 not shown/);
});

test("指摘があるときだけ、待つのをやめて知らせる", () => {
  const some = { items: [{}], waitingFor: [] };
  const none = { items: [], waitingFor: [] };
  const passed = { code: 0, text: "passed" };
  const judge = (result, comments, autoMerge = false, minutes = 1) => withComments(result, comments, { autoMerge, minutes });
  assert.equal(judge(passed, none), passed);
  assert.equal(judge(passed, some).code, 8);
  assert.equal(judge({ code: 6, text: "" }, some).code, 8);
  assert.equal(judge({ wait: "running" }, some, true).code, 8);
  // 実行中のチェックの数が変わっても、同じ指摘なら同じ結果とみなす
  assert.equal(judge({ wait: "5 running" }, some, true).key, judge({ wait: "4 running" }, some, true).key);
  assert.ok(judge({ wait: "running" }, some).wait);
  // 失敗とマージ済みは元の終了コードのまま、件数だけを足す
  assert.deepEqual(judge({ code: 1, text: "failed" }, some), { code: 1, text: "failed\n1 review comments to answer" });
  assert.equal(judge({ code: 0, final: true, text: "merged" }, some).code, 0);
  // bot のレビューは 10 分まで待つ
  const requested = { items: [], waitingFor: ["copilot"] };
  assert.ok(judge(passed, requested).wait);
  assert.equal(judge(passed, requested, false, 11).code, 0);
  assert.equal(judge(passed, { error: "x" }).code, 0);
  assert.match(judge({ wait: "running" }, { error: "x" }, true).wait, /could not be read/);
  assert.match(judge(passed, { ...none, botNotes: 2 }).text, /2 bot comments/);
});

test("本文の画像の参照だけを URL に置き換え、長すぎる本文は送らない", () => {
  assert.equal(insertImage("![x](./a.png) ./a.png", "dir/a.png", "https://h/$&"), "![x](https://h/$&) ./a.png");
  assert.throws(() => checkBody("no image", "a.png"), /does not refer/);
  assert.throws(() => checkBody("x".repeat(4001)), /4001/);
  assert.throws(() => insertImage(`![x](./a.png)${"x".repeat(3980)}`, "a.png", "https://example.com/long"), /4000/);
});

const git = (cwd, ...args) => execFileSync("git", args, { cwd, encoding: "utf8", stdio: ["ignore", "pipe", "pipe"] }).trim();
function repository(name, origin) {
  const path = join(temp, name);
  mkdirSync(path);
  git(path, "init", "-q", "-b", "feat/x");
  git(path, "config", "user.name", "test");
  git(path, "config", "user.email", "test@example.com");
  git(path, "commit", "-q", "--allow-empty", "-m", "first");
  git(path, "remote", "add", "origin", origin);
  return path;
}

test("マージ済みで変更の無い worktree だけを消す対象にする", async () => {
  const main = repository("main", "https://github.com/a/b");
  const linked = join(temp, "linked");
  git(main, "worktree", "add", "-q", "-b", "feat/y", linked);
  const worktree = parseWorktrees(git(main, "worktree", "list", "--porcelain"))[1];
  assert.equal(worktree.branch, "feat/y");
  const reason = (more, heads = [worktree.head]) => reasonToKeep({ ...worktree, ...more }, "main", async () => heads);

  assert.equal(await reason({}), null);
  assert.equal(await reason({}, []), "no merged PR");
  assert.equal(await reason({}, ["0".repeat(40)]), "has commits outside the merged PR");
  assert.equal(await reason({ locked: true }), "locked");
  assert.equal(await reason({ branch: undefined }), "detached HEAD");
  assert.equal(await reason({ branch: "main" }), "default branch");
  assert.equal(await reason({ path: process.cwd() }), "current directory");
  writeFileSync(join(linked, "new.txt"), "x");
  assert.equal(await reason({}), "uncommitted changes");
});

test("Azure の PR を作り、画像を添付してから本文を書き換える", () => {
  const cwd = repository("azure", "https://dev.azure.com/org/My%20Project/_git/repo");
  writeFileSync(join(cwd, "body.md"), "1 行目\n\n![図の説明](./overview.png)\n");
  writeFileSync(join(cwd, "overview.png"), "PNG");
  // fetch を差し替え、送った内容を記録する
  writeFileSync(join(cwd, "fake.mjs"), `
    import { appendFileSync } from "node:fs";
    globalThis.fetch = async (url, { method, headers, body }) => {
      const binary = body && typeof body !== "string";
      appendFileSync("log.jsonl", JSON.stringify({ url, method, auth: headers.Authorization, type: headers["Content-Type"],
        body: binary ? String(body) : body && JSON.parse(body) }) + "\\n");
      if (binary && process.env.FAIL_UPLOAD) return new Response("{\\"message\\":\\"too large\\"}", { status: 400, headers: { "content-type": "application/json" } });
      return Response.json(binary ? { url: "https://dev.azure.com/org/image" } : { pullRequestId: 5 });
    };`);
  const create = (env) => spawnSync(process.execPath, ["--import", pathToFileURL(join(cwd, "fake.mjs")).href, join(scripts, "azure-pr.mjs"),
    "create", "--title", "題", "--body-file", "body.md", "--image", "overview.png", "--target", "main", "--work-items", "12,13"],
  { cwd, encoding: "utf8", env: { ...process.env, AZURE_DEVOPS_EXT_PAT: "secret", ...env } });

  const result = create({});
  assert.equal(result.status, 0, result.stderr);
  assert.equal(result.stdout.trim(), "https://dev.azure.com/org/My%20Project/_git/repo/pullrequest/5");
  const [created, uploaded, patched, ...rest] = readFileSync(join(cwd, "log.jsonl"), "utf8").trim().split("\n").map((line) => JSON.parse(line));
  assert.equal(rest.length, 0);
  assert.equal(created.auth, `Basic ${Buffer.from(":secret").toString("base64")}`);
  assert.deepEqual(created.body, { title: "題", description: "1 行目\n\n図の説明\n", sourceRefName: "refs/heads/feat/x",
    targetRefName: "refs/heads/main", isDraft: false, workItemRefs: [{ id: "12" }, { id: "13" }] });
  assert.match(uploaded.url, /\/pullRequests\/5\/attachments\/overview-\d+\.png\?/);
  assert.deepEqual([uploaded.method, uploaded.type, uploaded.body], ["POST", "application/octet-stream", "PNG"]);
  assert.deepEqual([patched.method, patched.body.description], ["PATCH", "1 行目\n\n![図の説明](https://dev.azure.com/org/image)\n"]);

  const failed = create({ FAIL_UPLOAD: "1" });
  assert.equal(failed.status, 1);
  assert.match(failed.stdout, /pullrequest\/5/);
  assert.match(failed.stderr, /too large/);
});

test("スキルのフォルダがリンクでもスクリプトが動く", () => {
  const link = join(temp, "skill-link");
  symlinkSync(scripts, link, "junction");
  const result = spawnSync(process.execPath, [join(link, "wait-pr.mjs"), "abc"], { encoding: "utf8" });
  assert.equal(result.status, 2);
  assert.match(result.stderr, /^Usage/);
});

test("図の見本は検査に通り、はみ出した文字は見つかる", { skip: !findBrowser() && "Edge も Chrome も無い" }, () => {
  const good = join(temp, "bug.svg");
  writeFileSync(good, readFileSync(new URL("../examples/bug.svg", import.meta.url)));
  const result = checkSvg(good, findBrowser());
  assert.deepEqual(result.problems, []);
  assert.equal(readFileSync(result.images[0]).readUInt32BE(16), 820 * 2);

  const bad = join(temp, "bad.svg");
  writeFileSync(bad, `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 820 100"><rect x="10" y="10" width="60" height="40"/>
    <text x="20" y="35" font-size="14">long text over the edge</text><text x="400" y="80" font-size="9">small</text></svg>`);
  const { problems } = checkSvg(bad, findBrowser());
  assert.equal(problems.length, 2, problems.join("\n"));
  assert.match(problems.join("\n"), /crosses a box edge[\s\S]*9px/);
});
