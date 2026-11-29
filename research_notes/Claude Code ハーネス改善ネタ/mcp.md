# MCP (Model Context Protocol) harness improvements for a Claude Code power user (as of 2026-11)

Context: Windows, Claude Code + Codex CLI dotfiles, Azure DevOps PRs + GitHub, Orca, Chrome automation.
Local observation (not a web source): `E:\dotfiles\claude\install.ps1` lines 36-43 set the user env var `ENABLE_TOOL_SEARCH=true`. Tool search is now on by default, so this is redundant (see Q2). No `.mcp.json` / `[mcp_servers]` is managed in the repo today; `claude/skills/harness/SKILL.md` already maps the managed-MCP keys for Claude/Codex.

## Q1. Which MCP servers are most recommended now, and which are better replaced by CLI tools or skills?

### Takeaway
Keep MCP for authenticated SaaS without a good CLI (Azure DevOps, docs lookup, issue trackers) and use CLI + skills where the agent has a shell (git/gh, Playwright CLI, az). For this setup: Azure DevOps MCP (local server for now, since the remote one does not yet accept Claude Code), Context7 or similar docs MCP, GitHub via `gh` CLI rather than MCP, Playwright CLI rather than Playwright MCP, and the official LSP plugins rather than Serena for code intelligence.

### Cited Findings
- Context7 and GitHub MCP are the most consistently recommended servers for Claude Code in 2026 lists; Playwright MCP usually next; Serena appears less often and is described as a community project best for heavy refactoring rather than a default install — [dev.to honest picks](https://dev.to/rikuq/best-mcp-servers-for-claude-code-in-2026-honest-picks-4kk0); [Mintlify list](https://www.mintlify.com/library/mcp-servers-for-claude-code); [Bito](https://bito.ai/ai-tools/claude-code-mcp-servers/). Caveat: many such lists are vendor/affiliate content.
- Context7 pulls current library docs at query time to reduce hallucinated APIs; free, with optional API key for higher rate limits — [Bito](https://bito.ai/ai-tools/claude-code-mcp-servers/)
- GitHub's remote HTTP endpoint (`https://api.githubcopilot.com/mcp/`) exposes a smaller toolset than the self-hosted Docker server (46+ tools) — [dev.to 7 worth installing](https://dev.to/jovan_chan_9500711396d4e6/best-mcp-servers-for-ai-coding-in-2026-the-7-worth-installing-in-cursor-claude-code-and-windsurf-4j3l); URL also shown in [Claude Code managed MCP docs](https://code.claude.com/docs/en/managed-mcp)
- Advice: start with few servers (GitHub + 1–2 project-specific, add Context7 for unfamiliar stacks); >~10 tends to slow the agent — [dev.to ranked](https://dev.to/stravukarl/best-claude-code-mcp-servers-in-2026-ranked-466b) (opinion)
- Many servers in older lists were archived in 2025 and lack security maintenance; check activity before installing — [Scrimba](https://scrimba.com/articles/best-mcp-servers-for-developers-2026/)
- **Azure DevOps Remote MCP Server went GA on 2026-08-05**: URL `https://mcp.dev.azure.com/{organization}`, `"type": "http"`, Entra auth, org must be Entra-backed (MSA-only orgs unsupported). **Claude Code and Claude Desktop are NOT supported yet** (they need Entra support for DCR or CIMD; Microsoft working with Entra team). The local Azure DevOps MCP server stays supported and its toolset was consolidated to match the remote one with parity promised — [Azure DevOps blog GA post](https://devblogs.microsoft.com/devops/azure-devops-remote-mcp-server-ga/); [InfoQ](https://infoq.com/news/2026/08/azure-devops-remote-mcp-ga) headlines "GA without support for Claude, ChatGPT, or Cursor". Microsoft Learn page may still say "public preview" (stale) — [Learn](https://learn.microsoft.com/en-us/azure/devops/mcp-server/remote-mcp-server)
- Playwright: official docs position `playwright-cli` as best for coding agents (Claude Code, Copilot) that favor token-efficient, skill-based workflows, since it avoids loading large tool schemas and accessibility trees into context; Playwright MCP README says coding agents "might benefit from using the CLI+SKILLS instead" — [Playwright agent CLI](https://playwright.dev/agent-cli/introduction); summarized in [Better Stack](https://betterstack.com/community/guides/ai/playwright-cli-vs-mcp-browser/)
- GitHub Agentic Workflows made its built-in Playwright tool CLI-only (2026-09-01) — [gh-aw blog](https://github.github.com/gh-aw/blog/2026-09-01-why-playwright-cli-replaces-playwright-mcp/)
- Token savings claims vary widely: "40x" (single team) — [TO THE NEW](https://www.tothenew.com/insights/article/hidden-cost-agentic-qa-how-playwright-cli-reduced-ai-token-usage-40x); contradicted by Checkly's test finding MCP and skill-based CLI "more or less the same token consumption" — [Checkly](https://www.checklyhq.com/blog/mcp-vs-cli-token-efficiency/)
- Code intelligence: Anthropic ships official LSP plugins (e.g. `/plugin install typescript-lsp@claude-plugins-official`); the language-server binary must be installed separately; works only in terminal sessions, not cloud sessions — [Claude Code code-intelligence docs](https://code.claude.com/docs/en/plugins/code-intelligence); [typescript-lsp plugin](https://claude.com/marketplace/plugins/typescript-lsp)
- Claude in Chrome is a built-in Claude Code MCP server (relevant to user's Chrome automation); it is blocked when a `managed-mcp.json` is deployed unless `allowClaudeInChromeWithManagedMcp: true` — [managed MCP docs](https://code.claude.com/docs/en/managed-mcp)
- Anthropic "Code execution with MCP" (2025-11-04, older): presenting MCP tools as code APIs the agent calls from a sandbox; example task reported 150,000 → 2,000 tokens (98.7%), per secondary reports; requires secure sandboxing — [Anthropic engineering](https://www.anthropic.com/engineering/code-execution-with-mcp) (figure confirmed only via secondary sources, e.g. [Daniel Miessler](https://danielmiessler.com/blog/thoughts-on-anthropics-code-execution-article))

### Inferences
- For ADO PRs: the remote ADO MCP is the long-term target, but today the practical path is the local ADO MCP server (stdio, npx) or `az repos`/`az devops` CLI wrapped in a skill. Watch for Entra CIMD support for Claude Code (Claude Code already supports CIMD client-side, see Q3), then switch to `https://mcp.dev.azure.com/{org}`.
- GitHub: `gh` CLI is already used in this setup; GitHub MCP adds little except for structured review threads. Prefer `gh` + skill; if MCP is added, use the remote endpoint with read-only/limited toolsets.
- Browser: Claude in Chrome (built-in, real signed-in session) + Playwright CLI for scripted tests; skip Playwright MCP.
- Docs: one docs MCP (Context7 or Microsoft Learn MCP for Azure/.NET) is the highest-value add; since tool search defers it, the context cost is minimal.

### Gaps
- Did not verify Microsoft Learn MCP server details or Serena's current maintenance state from primary sources.
- Did not find primary-source info on recommended memory or web-search MCP servers in 2026 (lists only; low reliability). Claude Code's own auto-memory and WebSearch reduce the need.
- Did not confirm whether the local ADO MCP server supports domain/toolset filtering flags in its current version.

## Q2. How does Claude Code handle MCP context cost now (tool search, MCP_TOOL_TIMEOUT, MAX_MCP_OUTPUT_TOKENS), and best practices?

### Takeaway
Tool search is on by default: only tool names + server instructions load at start, so many servers cost little context. Output is capped at 25k tokens (warning at 10k), and text results over 50,000 chars are saved to a file instead of entering context. Tune with `ENABLE_TOOL_SEARCH`, per-server `alwaysLoad`, `MAX_MCP_OUTPUT_TOKENS`, and timeouts.

### Cited Findings (all from [Claude Code MCP docs](https://code.claude.com/docs/en/mcp) unless noted)
- "Tool search is enabled by default: MCP tools are deferred and discovered on demand." Only tool names and server instructions load at session start; no fixed per-server tool cap.
- `ENABLE_TOOL_SEARCH` values: unset/`true` = all deferred; `auto` = load upfront while definitions total <10% of context, switch to search at ≥10%; `auto:N` custom percentage; `false` = all upfront. `permissions.deny: ["ToolSearch"]` also forces upfront loading.
- Tool search works on Opus 4 / Sonnet 4 / Haiku 4.5 and later; not on Microsoft Foundry deployments hosted on Azure (auto-fallback to upfront). `CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS` keeps it off. Behind an LLM gateway it is on by default since v2.1.304; v2.1.305+ retries without tool search on 400/422.
- Per-server `"alwaysLoad": true` exempts a server (loads tools upfront; startup waits up to 5s). `"alwaysLoad": false` (v2.1.287+) forces deferral even for tools the author marked `_meta["anthropic/alwaysLoad"]`.
- Description limits: server instructions and upfront tool descriptions cut at 4,096 chars; deferred tool descriptions at 16,384; override with `CLAUDE_CODE_MAX_MCP_DESCRIPTION_LENGTH` (v2.1.280+). Before v2.1.296 the shorter limit was 2,048.
- Output: warning at 10,000 tokens; default max 25,000 tokens (`MAX_MCP_OUTPUT_TOKENS`); over-limit results are saved to the session `tool-results` dir and replaced with a file path. Text results >50,000 chars are also persisted to file regardless of token count. Servers can raise per-tool via `_meta["anthropic/maxResultSizeChars"]` up to 500,000. Error text >~11,000 chars is truncated to first/last 5,000. HTTP/SSE responses >16 MiB fail.
- Timeouts: `MCP_TIMEOUT` = startup timeout (ms); `MCP_TOOL_TIMEOUT` default about 28 hours when unset, per-server `timeout` field overrides; HTTP per-request timer = max(60s, tool timeout, MCP_TIMEOUT) to first byte; idle timeout 5 min remote / 30 min stdio (`CLAUDE_CODE_MCP_TOOL_IDLE_TIMEOUT`); calls >2 min auto-background to `/tasks` (`CLAUDE_CODE_MCP_AUTO_BACKGROUND_MS`, 0 disables).
- Servers connect in the background by default; `MCP_CONNECTION_NONBLOCKING=0` makes startup wait.
- Tool annotations matter: `readOnlyHint` tools run in parallel with other read-only calls and can be retried on reconnect; `idempotentHint` allows one retry on a new connection.
- Codex CLI equivalents: `tools.<tool>.output_token_limit` per tool, `enabled_tools`/`disabled_tools`, `tool_timeout_sec` (default 60), `startup_timeout_sec` (default 10), `features.mcp_lazy_stdio_startup`, `startup_readiness = "catalog"` (cached tool list) — [Codex MCP docs](https://learn.chatgpt.com/docs/extend/mcp?surface=cli). No tool-search/deferral feature was documented on that page.
- Spec side: 2026-07-28 says servers SHOULD return `tools/list` in deterministic order to improve LLM prompt-cache hit rates, and adds `ttlMs`/`cacheScope` on list results — [MCP 2026-07-28 changelog](https://modelcontextprotocol.io/specification/2026-07-28/changelog)

### Inferences
- Remove the `ENABLE_TOOL_SEARCH=true` setter from `claude/install.ps1` (now default), or switch to `auto:N` only if upfront loading of small servers is preferred. Setting it as a Windows user env var also leaks into Codex/other processes needlessly; `settings.json` `env` is the documented alternative.
- Mark 1–2 servers used every turn (e.g. ADO) with `alwaysLoad: true`; leave docs/browser deferred.
- Raising `MAX_MCP_OUTPUT_TOKENS` is rarely needed now that over-limit results go to a file Claude can read selectively.
- For Codex, use `enabled_tools` allowlists and `output_token_limit` since it lacks deferral; this is the main asymmetry between the two harnesses.

### Gaps
- Exact current Claude Code version and whether all listed version-gated features (v2.1.2xx–3xx) are in the user's install were not checked.

## Q3. What changed in the MCP spec and Claude Code MCP support over the last ~6 months?

### Takeaway
The 2026-07-28 spec revision made MCP stateless (no `initialize` handshake, no sessions), replaced server-initiated requests with Multi Round-Trip Requests, moved Tasks to an extension, and deprecated Roots/Sampling/Logging, SSE transport, and DCR (in favor of CIMD). MCP Apps became the first official extension (2026-01). Claude Code added a v2 runtime (TS SDK 2.0), MCP tasks, Skills over MCP (beta), WebSocket transport, managed `managedMcpServers`, and many OAuth improvements.

### Cited Findings
Spec 2026-07-28 — [changelog](https://modelcontextprotocol.io/specification/2026-07-28/changelog):
- Removed protocol-level sessions and `Mcp-Session-Id`; stateful servers pass server-minted handles as tool args (SEP-2567).
- Removed `initialize` handshake; each request carries protocol version + client capabilities in `_meta`; new mandatory `server/discover` RPC (SEP-2575).
- `subscriptions/listen` replaces HTTP GET endpoint and `resources/subscribe`.
- Removed `ping`, `logging/setLevel`, `notifications/roots/list_changed`.
- Tasks moved out of core into extension `io.modelcontextprotocol/tasks` (polling via `tasks/get`, new `tasks/update`) (SEP-2663).
- Multi Round-Trip Requests: servers return `InputRequiredResult` instead of server-initiated `elicitation/create`, `sampling/createMessage`, `roots/list`; all results carry `resultType` (SEP-2322).
- SSE resumability (`Last-Event-ID`) removed.
- Minor: `extensions` capability field; OpenTelemetry trace propagation in `_meta`; required `Mcp-Method`/`Mcp-Name` headers; `inputSchema`/`outputSchema` accept any JSON Schema 2020-12 and `structuredContent` any JSON value (SEP-2106); `iss` validation (RFC 9207); credentials keyed by issuer.
- Deprecated: Roots, Sampling, Logging (SEP-2577); HTTP+SSE transport; DCR deprecated in favor of Client ID Metadata Documents (CIMD). 12-month minimum deprecation window policy.
Spec 2025-11-25 (older, ~12 months ago) — [changelog](https://modelcontextprotocol.io/specification/2025-11-25/changelog): experimental Tasks, URL-mode elicitation (SEP-1036), CIMD, sampling with tools, icons, SDK tiering, extensions framework. Some of these (elicitation `elicitationId`, `notifications/elicitation/complete`) were removed again in 2026-07-28.
MCP Apps:
- Became the first official MCP extension on 2026-01-26; Claude (web/desktop) and VS Code, ChatGPT, Cursor, Goose, Copilot, Postman support it; originated as SEP-1865 (Anthropic + OpenAI + MCP-UI) — [MCP blog](https://blog.modelcontextprotocol.io/posts/2026-01-26-mcp-apps/); [The Register](https://www.theregister.com/2026/01/26/claude_mcp_apps_arrives)
- In Claude Code, MCP Apps UI resources (`ui://` URIs or `text/html;profile=mcp-app`) are hidden from `@` suggestions and resource lists (terminal does not render them) — [Claude Code MCP docs](https://code.claude.com/docs/en/mcp)
Claude Code (from [MCP docs](https://code.claude.com/docs/en/mcp) version notes):
- v2.1.274: v2 runtime (MCP TypeScript SDK 2.0) by default in some sessions; channel servers negotiating 2026-07-28 aren't registered as channels — `MCP_PROTOCOL_NEGOTIATION=legacy` keeps old handshake.
- v2.1.304 MCP tasks (long-running calls), v2.1.324 Esc to answer elicitation later via `/tasks`, v2.1.331 tasks in VS Code/desktop.
- v2.1.284 `/mcp reconnect all`; v2.1.265 HTTP→SSE fallback; WebSocket (`ws`) transport; `streamable-http` alias for `http`.
- Skills over MCP (public beta, v2.1.331+): servers implementing the Skills extension provide skills named `<server>:<skill>`; permission rules `Skill(mcp__docs__*)`; not supported in `claude -p`, cloud sessions, Agent SDK, or with custom `ANTHROPIC_BASE_URL`/`apiKeyHelper`.
- Elicitation: form and URL modes; Claude Code declares `elicitation: {form:{}, url:{}}` on 2026-07-28 connections and on user-configured servers (v2.1.287+); `Elicitation` hook can auto-respond.
- OAuth: CIMD supported and auto-discovered; `claude mcp login/logout`, `--no-browser`; `oauth.scopes` to pin scopes; `authServerMetadataUrl`; `--callback-port`; `headersHelper` for dynamic headers (re-run on 401/403); gateway header support (v2.1.299+). v2.1.229 regression sent `127.0.0.1` redirect URI, fixed in v2.1.231.
- `claude mcp add-json <name> -` from stdin (v2.1.327+).
- New server-author `_meta` annotations: `anthropic/alwaysLoad`, `anthropic/maxResultSizeChars`, `anthropic/requiresUserInteraction` (forces prompt on every call, even in bypass mode).
- Resources via `@server:protocol://path`; prompts as `/mcp__server__prompt` or `/server:prompt (MCP)`.

### Inferences
- MRTR + stateless transport means remote servers behind load balancers get simpler; for the user, the main visible effect is better elicitation/OAuth flows and long-running tool tasks.
- DCR deprecation + CIMD is exactly the blocker for ADO remote MCP with Claude Code; resolution likely depends on Entra adding CIMD.
- Skills over MCP could let a single remote server deliver both tools and skills to Claude Code, but it doesn't work in `-p`/SDK and is unsupported in Codex (not documented), so dotfiles-managed skills remain the portable path.

### Gaps
- Did not find a dated Claude Code CHANGELOG entry list for the last 6 months; version numbers come from inline doc notes.
- Codex CLI's support level for 2026-07-28 / MCP Apps / Skills extension not found.

## Q4. Security best practices for MCP

### Takeaway
Treat every MCP server as code with your privileges and every tool result as untrusted input. Use trusted providers, scope OAuth, pin servers via allowlists by URL/command (not by name), keep project `.mcp.json` approval on, and remember `claude -p` auto-loads project servers without asking.

### Cited Findings
- Anthropic reviews Directory connectors against listing criteria but "does not security-audit or manage any MCP server"; use your own or trusted providers — [Claude Code security](https://code.claude.com/docs/en/security)
- Reviewing `.mcp.json` doesn't show every server (user/local scope, connectors, plugins also add servers) — [security](https://code.claude.com/docs/en/security)
- Project servers need interactive approval, but `claude -p`, Agent SDK, and cloud sessions load them **without asking**; block with `disabledMcpjsonServers`, `--setting-sources`, or `--strict-mcp-config`. A cloned repo can't self-approve (`enableAllProjectMcpServers` ignored in untrusted folders) — [MCP docs](https://code.claude.com/docs/en/mcp)
- Credential-like env vars (names containing TOKEN/SECRET/KEY/AUTH/PASSWORD, plus `ANTHROPIC_API_KEY` etc.) read as empty in remote `url`/`headers`, and are stripped from `headersHelper` env for repo/plugin-supplied servers; project `headersHelper` runs only after folder trust — [MCP docs](https://code.claude.com/docs/en/mcp)
- `oauth.scopes` pins requested scopes; `claude mcp remove` deletes local tokens but does not revoke — run `claude mcp logout` first — [MCP docs](https://code.claude.com/docs/en/mcp)
- Managed controls: `managed-mcp.json` (Windows path `C:\Program Files\ClaudeCode\managed-mcp.json`) for exclusive control; `managedMcpServers` (v2.1.259+) to provide HTTPS servers; `allowedMcpServers`/`deniedMcpServers` matched by `serverUrl` (wildcards), `serverCommand` (exact array), or `serverName`. **`serverName` is not a security control** (user-chosen label). `allowManagedMcpServersOnly: true` makes the allowlist authoritative; denylist always merges and wins. Don't put secrets in `managed-mcp.json` env (world-readable) — [managed MCP docs](https://code.claude.com/docs/en/managed-mcp)
- `OTEL_LOG_TOOL_DETAILS=1` records MCP server/tool names in telemetry for auditing — [managed MCP docs](https://code.claude.com/docs/en/managed-mcp)
- MCP skills can direct Claude to run code and servers can change them any time; only Directory/custom connectors under enterprise policy are scanned; servers added via `claude mcp add` are not — [MCP docs](https://code.claude.com/docs/en/mcp)
- Permission rules: deny `mcp__<server>` blocks a server's tools and skills; deny `ReadMcpResourceTool` blocks resource reads — [MCP docs](https://code.claude.com/docs/en/mcp)
- Prompt-injection guidance: avoid piping untrusted content, review commands, use VMs/sandbox for tool calls touching external services; auto mode uses a classifier; WebFetch summarizes pages via a separate model — [security](https://code.claude.com/docs/en/security)
- Spec-level auth hardening in 2026-07-28: `iss` validation, credentials bound to issuer, `application_type` in DCR — [changelog](https://modelcontextprotocol.io/specification/2026-07-28/changelog)
- Codex: `default_tools_approval_mode` (`auto|prompt|writes|approve`), per-tool `approval_mode`, `enabled_tools`/`disabled_tools`; `client_secret` stored in `config.toml` so keep it private; project `.codex/config.toml` only loads for trusted projects; admin allowlist via `requirements.toml` `[mcp_servers]` — [Codex MCP docs](https://learn.chatgpt.com/docs/extend/mcp?surface=cli); requirements.toml mapping from local `claude/skills/harness/SKILL.md`

### Inferences
- Personal-machine practice: user-scope servers only for trusted vendors; deny write tools of ADO/GitHub MCP by default (`permissions.deny` on `mcp__ado__*create*`-style patterns) or use read-only toolsets; set Codex `default_tools_approval_mode = "writes"`.
- Since the user runs headless agents (Orca workers, `claude -p`), project `.mcp.json` in untrusted repos is a real risk — consider `--strict-mcp-config` for worker launches.
- A PreToolUse hook (the repo already has a hook framework) could log/gate `mcp__*` calls that send data externally.

### Gaps
- No primary-source data found on 2026 MCP-specific incidents (tool poisoning, rug-pull) or on scanners like mcp-scan; not researched within budget.

## Q5. Sharing MCP config between Claude Code and Codex CLI

### Takeaway
There's no shared file format: Claude uses JSON (`~/.claude.json` user/local, `.mcp.json` project), Codex uses TOML (`~/.codex/config.toml`, project `.codex/config.toml`). The practical approach is a single source-of-truth (e.g. a JSON/PS1 manifest in dotfiles) rendered into both by an installer, as the repo already does for CLAUDE.md → AGENTS.md.

### Cited Findings
- Claude scopes: local (default, `~/.claude.json`, per project), project (`.mcp.json`, shared via git), user (`~/.claude.json`, all projects). Precedence local > project > user > plugin > claude.ai connectors; managed above all. Entries are not merged across scopes — [MCP docs](https://code.claude.com/docs/en/mcp)
- `.mcp.json` supports `${VAR}` and `${VAR:-default}` in `command`, `args`, `env`, `url`, `headers`; `CLAUDE_PROJECT_DIR` should be written `${CLAUDE_PROJECT_DIR:-.}` outside plugins — [MCP docs](https://code.claude.com/docs/en/mcp)
- Plugins can ship MCP servers (`.mcp.json` at plugin root or inline in `plugin.json`) using `${CLAUDE_PLUGIN_ROOT}`; tool names become `mcp__plugin_<plugin>_<server>__<tool>` — [MCP docs](https://code.claude.com/docs/en/mcp)
- `claude mcp add-json` and `claude mcp add-from-claude-desktop` exist for import — [MCP docs](https://code.claude.com/docs/en/mcp)
- Codex: `[mcp_servers.<name>]` tables; stdio fields `command`, `args`, `env`, `env_vars`, `cwd`; HTTP fields `url`, `auth`, `bearer_token_env_var`, `http_headers`, `env_http_headers`, `http_headers_helper`; common `startup_timeout_sec`, `tool_timeout_sec`, `enabled`, `required`, `enabled_tools`, `disabled_tools`; CLI `codex mcp add <name> -- <cmd>`, `codex mcp add <name> --url <url>`, `codex mcp login <name> [--oauth-client-registration cimd|dcr]`. Desktop app, CLI, IDE extension share the config. Plugins can bundle servers too — [Codex MCP docs](https://learn.chatgpt.com/docs/extend/mcp?surface=cli)
- Field mapping: Claude `headersHelper` ≈ Codex `http_headers_helper`; Claude `${VAR}` in headers ≈ Codex `bearer_token_env_var`/`env_http_headers`; Claude per-server `timeout` (ms) ≈ Codex `tool_timeout_sec`; Claude has no `enabled_tools` equivalent (use permission deny rules instead) — derived from the two docs above.
- Claude Code itself can be an MCP server (`claude mcp serve`) — [MCP docs](https://code.claude.com/docs/en/mcp)

### Inferences
- Add `claude/mcp/servers.json` (canonical: name, transport, command/url, env refs, allowed tools) and a `tools/Install-McpServers.ps1` that runs `claude mcp add-json --scope user` and writes `[mcp_servers]` into `~/.codex/config.toml`, registered in the devtools catalog. Fits the existing installer pattern.
- On Windows, stdio servers launched via `npx` are slow to start (Claude docs note a >3s stdio start can break Skills-over-MCP discovery and recommend calling the installed program instead of `npx`) — install globally and point `command` at the binary for both harnesses.
- Keep secrets out of both files: use env var refs (Claude `${VAR}`, Codex `env_vars`/`bearer_token_env_var`) or OAuth.

### Gaps
- Did not find an official or widely adopted converter between `.mcp.json` and Codex TOML.
- Windows-specific `cmd /c npx` wrapper guidance was not present in the fetched current docs (it was required in older Claude Code versions; status unverified).
