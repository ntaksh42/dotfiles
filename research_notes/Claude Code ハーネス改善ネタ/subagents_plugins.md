# Claude Code Subagents, Agent Teams, Plugins/Marketplaces, and Slash Commands: Improvement Ideas (as of late Nov 2026)

Scope note: most findings come from the official docs at code.claude.com, fetched 2026-11-26, and the anthropics/claude-code CHANGELOG, whose top version was 2.1.332 when fetched. The version numbers below come from those pages. Community numbers (stars, plugin counts) come from snapshots that disagree with each other, as noted where it applies.

Existing dotfiles context, checked locally so the ideas don't repeat what is already there: `claude/mods/dotfiles` is plugin `dotfiles` v0.14.2. It has mods auto-session-title, ado-link-bar, and toast-notify, a `userConfig` with `linkBar*`/`toast*` keys, `types`, an `evals/report-to-user/*` suite with results, and tests. The marketplace `dotfiles-mods` (`.claude-plugin/marketplace.json`) is installed from a GitHub main ZIP extracted to a local directory. The plugin has no `agents/`, `workflows/`, or `skills/` directories (skills are kept outside the plugin).

## 1. Current subagent features and best practices (model routing for cost, read-only reviewers, context isolation)

### Takeaway
Subagent definitions are now a rich frontmatter spec. The fields cover model, effort, tools/disallowedTools, permissionMode, memory, skills preload, scoped hooks and MCP, worktree isolation, background, omitClaudeMd, autoCompactWindow, and cache TTL. Custom subagents run in the background by default, and model routing has a defined precedence chain plus a force switch. For a personal plugin, the main catch is that plugin-shipped agents ignore `permissionMode`, `hooks`, and `mcpServers`.

### Cited Findings
- Frontmatter fields: only `name`/`description` are required. Unknown fields are silently ignored, so misspellings can be caught with `claude --debug` and a search for "does not recognize or apply". — [Sub-agents docs](https://code.claude.com/docs/en/sub-agents)
- `tools` is an allowlist and supports `Agent(worker, researcher)` to restrict which subagents a main-thread agent may spawn. `disallowedTools` is applied before `tools`, and `mcp__github` removes a whole server. — [Sub-agents docs](https://code.claude.com/docs/en/sub-agents)
- `model` accepts `sonnet|opus|haiku|fable|<full id>|inherit`. `effort` accepts `low|medium|high|xhigh|max`. A per-invocation `effort` parameter was added in v2.1.292. — [Sub-agents docs](https://code.claude.com/docs/en/sub-agents)
- `permissionMode` accepts `default|acceptEdits|auto|dontAsk|bypassPermissions|plan|manual`. **`permissionMode`, `mcpServers`, and `hooks` are ignored for plugin subagents.** — [Sub-agents docs](https://code.claude.com/docs/en/sub-agents)
- Other fields: `maxTurns` (on hitting the limit the output is marked partial and can be resumed, v2.1.246), `autoCompactWindow` (min 100000, v2.1.296), `skills` (preloads full skill content, up to 32), `memory` (`user|project|local`), `background: true`, `omitClaudeMd: true` (v2.1.271), `isolation: worktree`, `color`, `initialPrompt` (for `--agent` main-session use), and `experimental.cacheTtl` `5m|1h` (v2.1.248). — [Sub-agents docs](https://code.claude.com/docs/en/sub-agents)
- Built-ins: Explore (read-only, with thoroughness levels; runs on Opus on subscription/Console and on Fable on Bedrock/Vertex/Foundry; can be overridden by defining an agent named `Explore`), Plan (read-only, inherits the parent model), general-purpose, `claude`, `statusline-setup` (Sonnet), `claude-code-guide` (Haiku), and `web-fetch` (Haiku). To disable them, use `permissions.deny: ["Agent(Explore)"]`, `CLAUDE_CODE_DISABLE_EXPLORE_PLAN_AGENTS=1` (v2.1.198), or `CLAUDE_AGENT_SDK_DISABLE_BUILTIN_AGENTS=1`. — [Sub-agents docs](https://code.claude.com/docs/en/sub-agents)
- Model routing precedence: (1) the per-invocation `model` param (aliases only), (2) frontmatter `model`, (3) `CLAUDE_CODE_SUBAGENT_MODEL`, (4) the parent model. `CLAUDE_CODE_SUBAGENT_MODEL` + `CLAUDE_CODE_SUBAGENT_MODEL_FORCE=1` force one model everywhere (v2.1.257+). Forks and `context: fork` skills still use the parent model. A family alias resolves to the parent's version within the same family, so use a full ID to pin a version. `/tasks` shows the running subagent's model. — [Sub-agents docs](https://code.claude.com/docs/en/sub-agents)
- A mod can override a spawned agent's model through an `agent.spawn` hook, which takes precedence over the spawn-prompt model. — [Agent teams docs](https://code.claude.com/docs/en/agent-teams)
- Background behavior: custom subagents spawned from the main conversation start in the background by default (`CLAUDE_CODE_FORK_SUBAGENT=0` to wait; Ctrl+B to background). Permission prompts surface in the main session, and Esc denies a single call. The default limit is 20 concurrent (`CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS`) and nesting depth defaults to 3 (`CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH`). Background subagents get a smaller tool set. Resume with `SendMessage` to the agent ID or name. — [Sub-agents docs](https://code.claude.com/docs/en/sub-agents)
- Best practices from the docs: write a specific, short `description` (combined descriptions over 15,000 tokens trigger a startup warning, so put detail in the body). Use a least-privilege `tools` allowlist, and remember that Bash can still write files, so add a `PreToolUse` hook for finer control. Use subagents for high-volume output, and avoid many subagents that each return long reports. Restate critical CLAUDE.md rules in the delegation prompt. Keep names unique (`/doctor` flags duplicates). — [Sub-agents docs](https://code.claude.com/docs/en/sub-agents)
- `Task` was renamed `Agent` in v2.1.63, and old references still work. `--agents` accepts a JSON file path in non-interactive mode (v2.1.281). — [Sub-agents docs](https://code.claude.com/docs/en/sub-agents)
- Recent fixes: SubagentStop hooks now wait for the final reply (2.1.331). Two user/project agent files with the same name were resolving by file-search order, now fixed (2.1.331). Model fallback carries over to agents with no model and to their forks (2.1.330). Code Mode no longer offers `write()`/`edit()` to read-only subagents (2.1.328). — [CHANGELOG](https://raw.githubusercontent.com/anthropics/claude-code/main/CHANGELOG.md)
- Forked subagents inherit the full conversation context. Start one with `/subtask`. `/fork` copies the whole session into a new background session, or acts as the forked-subagent command when agent view is off. — [Run agents in parallel](https://code.claude.com/docs/en/agents.md)

### Inferences
- Idea: ship read-only reviewer agents (`tools: Read, Grep, Glob`, `model: sonnet` or `haiku`, `effort: medium`, `omitClaudeMd: true` plus an explicit rules section) in the dotfiles plugin's `agents/` dir. Because plugin agents ignore `permissionMode`/`hooks`, enforce restrictions through `tools`/`disallowedTools` rather than permission modes. Agents that need scoped hooks should live in `~/.claude/agents/`, installed by a script like the existing `Install-*` tools.
- Idea: cost routing without relying on the model's judgment. Set `model:` per agent, or use the `agent.spawn` mod hook (a fit for the existing TypeScript mods) to downgrade agent types such as Explore and reviewers to Sonnet/Haiku centrally. This would enforce the AGENTS.md "mechanical work goes to Sonnet" rule in code instead of in prose.
- Idea: use `memory: project` on a long-lived reviewer so it accumulates repo-specific review heuristics.
- Idea: use `skills:` preload, for example to preload `jp-deslop` into any agent that writes Japanese docs. That avoids the PreToolUse jp-deslop-check hook blocking subagents that never loaded the skill. Whether that hook sees subagent skill loads is unverified.

### Gaps
- No primary source found on measured cost savings from routing subagents to Haiku/Sonnet.
- The full sub-agents page (the last ~15k chars, covering auto-compaction and the memory details) was not read.

## 2. Agent teams, parallel work, and recommended patterns

### Takeaway
Agent teams are still **experimental and off by default** (`CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1`). Anthropic now presents five parallel approaches: subagents, agent view (`claude agents`, a research preview), agent teams, dynamic workflows (scripted JS orchestration, the main new feature), and cloud Projects. Dynamic workflows are the recommended path for large fan-out work that should be repeatable.

### Cited Findings
- Agent teams: one lead plus teammates (separate Claude instances) with a shared task list (pending/in progress/completed, dependencies, file-lock claiming) and a mailbox at `~/.claude/teams/{team}/inboxes/{agent}.json`. One team per session, no nested teams, the lead is fixed, and `/resume` does not restore in-process teammates. — [Agent teams docs](https://code.claude.com/docs/en/agent-teams)
- **Gotcha:** while teams are enabled, any subagent that Claude *names* launches as a teammate, so teams can form unasked. Set the env var to `0` to stop this. — [Agent teams docs](https://code.claude.com/docs/en/agent-teams)
- Teammates can reuse subagent definitions ("Spawn a teammate using the security-reviewer agent type"). `tools`, `model`, and `disallowedTools`/`effort`/`autoCompactWindow` apply (the last three in-process only). **`skills` from the definition is not applied to teammates.** — [Agent teams docs](https://code.claude.com/docs/en/agent-teams)
- Quality-gate hooks: `TeammateIdle`, `TaskCreated`, and `TaskCompleted`. Exit code 2 blocks the action and sends feedback. — [Agent teams docs](https://code.claude.com/docs/en/agent-teams)
- Recommended patterns: start with 3–5 teammates and 5–6 tasks per teammate; start with research/review, not implementation; give each teammate its own files (teams don't use worktree isolation); use adversarial "competing hypotheses" debugging; split parallel review into security, performance, and tests lenses. — [Agent teams docs](https://code.claude.com/docs/en/agent-teams)
- Split panes need tmux or iTerm2 (`teammateMode: auto|tmux|iterm2`), and tmux works best on macOS. `teammateDefaultModel` was removed in v2.1.234. Teammate cache TTL is 5m by default, and `subagentPromptCacheTtl: "1h"` extends it. — [Agent teams docs](https://code.claude.com/docs/en/agent-teams)
- In auto mode, the classifier treats approval claims relayed between agents as untrusted and reviews `SendMessage` content. — [Agent teams docs](https://code.claude.com/docs/en/agent-teams)
- Dynamic workflows are JS scripts with `export const meta`, `agent()`, `pipeline()`, `parallel()`, `phase()`, `log()`, `args`, and JSON-schema structured output. Defaults: 16 concurrent agents (`CLAUDE_CODE_WORKFLOW_MAX_CONCURRENT_AGENTS`, 1–256), 1,000 agents per run, and 4,096 items per `parallel()`/`pipeline()` call. Runs are resumable, cached agent results replay on relaunch, and a run pauses on hitting the usage limit (v2.1.271+). `Date.now()`/`Math.random()` throw inside scripts to keep runs deterministic. — [Workflows docs](https://code.claude.com/docs/en/workflows.md)
- Trigger a workflow with the `ultracode` keyword or "use a workflow". `/effort ultracode` makes Claude plan workflows for every substantive task. The bundled `/deep-research` workflow is included. Save a run with `s` in `/workflows` to `.claude/workflows/` or `~/.claude/workflows/`; the personal location tolerates a symlinked `~/.claude`, which suits dotfiles tools. Plugins can ship workflows in `workflows/`, namespaced as `/plugin:name`. — [Workflows docs](https://code.claude.com/docs/en/workflows.md)
- Workflow size guideline `workflowSizeGuideline`: small <5, medium <10 (default), large <50 agents. A "Large workflow" warning appears above 25 agents or a projected 1.5M tokens. — [Workflows docs](https://code.claude.com/docs/en/workflows.md)
- `/batch` splits one large change into 5–30 worktree-isolated subagents. Cross-session messaging lets sessions on this machine, other machines, or the cloud message each other. — [Run agents in parallel](https://code.claude.com/docs/en/agents.md)
- Recent: in-process teammates start more reliably (fewer "Lock file is already being held" errors, 2.1.329); "Always deliver" was added for held cross-session messages (2.1.332); `/tasks` now includes scheduled tasks, `/loop` wakeups, and forks (2.1.329). — [CHANGELOG](https://raw.githubusercontent.com/anthropics/claude-code/main/CHANGELOG.md)

### Inferences
- On Windows, split-pane teams (tmux/iTerm2) are impractical, so in-process mode is the realistic option. The user's Orca orchestration already covers cross-agent, worktree-isolated work. Agent teams add the most for discussion-heavy research or review, less for implementation.
- Idea: convert repeatable orchestrations such as plan-and-delegate's implementer/reviewer loop and multi-lens PR review into saved **workflows** (`~/.claude/workflows/` or the plugin's `workflows/`). The orchestration then lives in deterministic code with schema outputs and resumability instead of skill prose.
- Idea: add `TaskCompleted`/`TeammateIdle` hooks that run tests, mirroring the existing `verify-check.mjs` Stop hook, so the "verify before done" rule also holds inside teams.
- Risk: if `CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1` is ever set globally, named subagents silently become teammates. A dotfiles settings template should leave it unset or set it explicitly.

### Gaps
- No primary data found comparing agent-teams vs workflows vs Orca-style external orchestration on cost or quality.
- Agent view (`claude agents`) details were not fetched.

## 3. Plugin system changes (last ~6 months), personal plugin distribution, and plugin testing/eval

### Takeaway
The plugin manifest has grown considerably: `engines`, `optionalDependencies`/`dependencies`, `network`, `defaultEnabled`, `displayName`, `workflows`, `experimental.{themes,monitors,evals}`, `userConfig.options`, and `channels`. The toolchain now covers validate (`--strict`), `plugin test` (mods), `plugin eval` (behavioral evals with a no-plugin baseline and CI exit codes), and `plugin tag` (release tags). Third-party submissions to Anthropic's directory moved to claude.ai.

### Cited Findings
- New or notable `plugin.json` fields:
  - `engines: {"claude-code": ">=2.1.400"}` (v2.1.323+; versions 2.0.15–2.1.75 reject the key).
  - `network.hosts` (informational, v2.1.328+).
  - `defaultEnabled`, `displayName`, and `dependencies` (`name`, `name@marketplace`, or an object with a version).
  - `workflows`.
  - `experimental.themes|monitors|evals`; top-level `themes`/`monitors` still load but produce a validate warning.
  - Directory listing fields (`icon`, `documentationUrl`, and so on).
  - `types` (a mod `.d.ts`).
  - `commands` as an object map with inline `content`.
  - `mcpServers` accepting `.mcpb`/`.dxt` bundles or URLs.
  - A `bin/` dir added to the Bash PATH. claude.ai and Cowork refuse plugins that have it.
  - A `CLAUDE.md` at the plugin root is *not* loaded, and validate warns about it.

  — [Plugin manifest reference](https://code.claude.com/docs/en/plugins-reference)
- `userConfig` fields: `type` (string/number/boolean/directory/file), `title`, `description`, `required`, `default`, `options` (a picker, v2.1.271+; older versions can't load the plugin), `multiple`, `sensitive` (stored in the secure store), and `min`/`max`. Options appear as `/config` rows (v2.1.269+). Reference a value as `${user_config.KEY}` (not allowed in shell-form hooks or monitors) or read the env var `CLAUDE_PLUGIN_OPTION_<KEY>`. — [Plugin manifest reference](https://code.claude.com/docs/en/plugins-reference)
- Env vars: `${CLAUDE_PLUGIN_ROOT}` (changes on update), `${CLAUDE_PLUGIN_DATA}` (`~/.claude/plugins/data/<id>/`, persists across updates and is deleted on uninstall unless `--keep-data`), and `${CLAUDE_PROJECT_DIR}`. On Windows, substituted paths use forward slashes except in exec-form and PowerShell hooks. — [Plugin manifest reference](https://code.claude.com/docs/en/plugins-reference)
- `version` pins users until it changes, **but it does not pin plugins loaded in place from a marketplace added from a local path**, from `command` sources, or from claude.ai-hosted marketplaces. — [Plugin manifest reference](https://code.claude.com/docs/en/plugins-reference)
- Reserved names: plugin names starting with `claude-`/`anthropic-`/`cc-plugin-` are errors. — [Plugin manifest reference](https://code.claude.com/docs/en/plugins-reference)
- CLI:
  - `claude plugin validate [--strict]`: exit 0, 1, or 2. Since v2.1.281 it also checks MCP entries, flagging literal-credential headers and non-loopback http URLs. It gives README install-line advice (v2.1.295). For mods it prints `hooks:`/`calls:` lines listing what the mod does.
  - `claude plugin test [dir]`: runs `*.test.ts(x)` for mods with no session or network.
  - `claude plugin tag [path] [--push] [--dry-run]`: creates the annotated tag `<name>--v<version>` after checking that the plugin.json and marketplace versions agree.
  - `claude plugin prune`: removes orphaned auto-installed dependencies.
  - `uninstall --keep-data/--prune`, `install --json`, `marketplace add --sparse`/`--claudeai`/`--json`.

  — [Plugin CLI reference](https://code.claude.com/docs/en/plugins/cli-reference.md); [Mods overview](https://code.claude.com/docs/en/plugins/mods/overview.md)
- Marketplace sources: `owner/repo[#ref|@ref]`, SSH git, `.git` URLs including Azure DevOps `/_git/`, a hosted `marketplace.json` URL, or a local dir/file. `marketplace update` follows the pinned ref. — [Plugin CLI reference](https://code.claude.com/docs/en/plugins/cli-reference.md)
- `claude plugin eval`:
  - Case layout: `evals/<case>/prompt.md` (frontmatter `max_turns`, `timeout_seconds`, `model`, `tags`, `allowed_tools`) plus `graders/*.md` or `case.yaml`.
  - Grader types: `regex`, `tool_used`, `tool_order`, `file_exists` (free), and `llm` and `baseline` (judge-model). There are no custom-code graders.
  - Each case runs 3 times by default, plus a no-plugin baseline arm (`Δ`). `tool_used: Skill` graders are excluded from scoring in two-arm runs.
  - Supports MCP mocks, `eval init` (interactive authoring), `--bare`, `--ablation none`, and `--judge-model`.
  - CI: `--trust-plugin --json --threshold --max-cost-usd --no-publish`. Exit codes are 0, 1, 2 (partial or cost ceiling), 130, and 143.
  - **Bash/PowerShell grants require an OS sandbox, which native Windows lacks, so those suites must run under WSL2.**

  — [Plugin evals docs](https://code.claude.com/docs/en/plugin-evals.md)
- Separately, the skill-creator plugin has its own `evals/evals.json` format, and neither tool reads the other's files. — [Plugin evals docs](https://code.claude.com/docs/en/plugin-evals.md)
- Changelog (2.1.327–2.1.332):
  - `optionalDependencies` added (2.1.331).
  - **Managed `extraKnownMarketplaces` auto-update by default on or after Nov 30, 2026** (opt out with `"autoUpdate": false`) (2.1.331).
  - A failed update no longer leaves a partial folder (2.1.331).
  - Temp-folder pile-up in the plugin cache fixed (2.1.332).
  - `install --json` gained `commandPrinted`/`commandFailed` (2.1.330).
  - `/mcp` groups "Plugin MCPs" (2.1.330).
  - `allowManagedModsOnly` support for the policy plugin (2.1.328).

  — [CHANGELOG](https://raw.githubusercontent.com/anthropics/claude-code/main/CHANGELOG.md)
- Mods (GA in terminal from v2.1.287): built-ins include `cc-plugin-agents-md`, `cc-plugin-diff`, `cc-plugin-sec-default` (a guard that stops user mods approving calls that org deny rules would block), `cc-plugin-easel` (charts; macOS/Linux only), and `cc-plugin-you-should-know`. `disableAllHooks` and `allowManagedModsOnly` stop mod code but leave the plugin's skills, agents, and MCP loaded. Sample mods: token-weather, blast-radius, replay-theater (anthropics/claude-code-playground). — [Mods overview](https://code.claude.com/docs/en/plugins/mods/overview.md)
- Skills from MCP servers (beta, `server:skill`) and a `PreSkillShellCommand` hook that can refuse a skill's inline shell commands (2.1.332). — [CHANGELOG](https://raw.githubusercontent.com/anthropics/claude-code/main/CHANGELOG.md)
- Third-party plugins are now submitted at claude.ai/directory/manage. PRs to anthropics/claude-plugins-official are not monitored, and `/external_plugins` holds pre-move third-party plugins plus channel plugins (Discord, fakechat, iMessage, Telegram). — [claude-plugins-official](https://github.com/anthropics/claude-plugins-official)

### Inferences
- **The ZIP-to-local-dir install loses version pinning and auto-update.** Because the marketplace is added from a local path, `version` doesn't pin anything and Claude Code's update machinery isn't used. Switching `Install-DevTools` to `claude plugin marketplace add ntaksh42/dotfiles --sparse .claude-plugin claude/mods` (a GitHub source, sparse checkout) would give real `marketplace update`/auto-update and make `version` bumps meaningful. That is worth evaluating against the reason ZIP was chosen (no git clone), which is unverified.
- Idea: add `claude plugin validate --strict` plus `claude plugin test` to `tools/Test-ClaudeMods.ps1`; `--strict` may not be there yet, which is unverified. Also adopt `claude plugin tag --push` at release so plugin.json and the marketplace version stay in sync. That replaces the manual "bump version" rule in AGENTS.md with a tool check.
- Idea: declare `engines: {"claude-code": ">=2.1.287"}` (the mods GA version) so stale CLIs fail clearly. Weigh this against the docs' note that very old CLIs reject the key.
- Idea: the existing `evals/report-to-user` suite could be migrated to (or verified against) the official `claude plugin eval` case format. Its `tool_used: Skill` grader plus the no-plugin `Δ` measure skill triggering directly. Pin `--model`/`--judge-model` and set `--max-cost-usd`. Avoid Bash grants on native Windows, or run under WSL2.
- Idea: use `userConfig.options` pickers (e.g., a toast level) and `sensitive: true` for any ADO PAT if link-bar ever calls the ADO API.
- Idea: store mod state and caches in `${CLAUDE_PLUGIN_DATA}` rather than next to `${CLAUDE_PLUGIN_ROOT}`, which changes on every update.
- Idea: the plugin could carry `agents/` (read-only reviewers) and `workflows/` (multi-lens review, deep-research variants) so they distribute through the same marketplace as the mods. Skills could also move in through the `skills` manifest key, but the user deliberately keeps skills unprefixed outside the plugin, so this is a trade-off: inside the plugin they'd be namespaced as `dotfiles:<skill>`.
- Under `allowManagedModsOnly`, the plugin's agents and workflows still load, which complements the existing lite-hook fallback design.

### Gaps
- The full CHANGELOG for roughly the last 6 months (versions below 2.1.327) was not read because the file is 1.4M chars. The dates when `engines`, `userConfig.options`, `plugin eval`, and `plugin tag` first shipped come from the docs' version notes, not from changelog dates.
- The plugin dependencies doc (version constraints) and the marketplace reference (`strict`, `autoUpdate` per marketplace) were not fetched.

## 4. Standout community plugins, agents, and marketplaces

### Takeaway
The ecosystem is centered on a few large collections: obra/superpowers (a methodology plus skills, now installable from the official marketplace), wshobson/agents (about 93 granular plugins and about 199 agents, multi-harness), the official `claude-plugins-official` marketplace, a screened `anthropics/claude-plugins-community` marketplace, and aggregator directories. Star and plugin counts vary widely between snapshots.

### Cited Findings
- obra/superpowers: an MIT skills framework and methodology. Workflow: brainstorm, then a design, then a plan, then execution. Skills include test-driven-development, systematic-debugging, verification-before-completion, brainstorming, writing-plans, executing-plans, dispatching-parallel-agents, requesting/receiving-code-review, using-git-worktrees, finishing-a-development-branch, subagent-driven-development (a fresh subagent per task with two-stage review: spec compliance, then code quality), and writing-skills. Install: `/plugin install superpowers@claude-plugins-official`. About 327.1k stars on the fetched GitHub page. — [obra/superpowers](https://github.com/obra/superpowers); an aggregator snapshot instead lists about 137K stars — [claudemarketplaces.com](https://claudemarketplaces.com/plugins/obra-superpowers-marketplace) (the conflict is likely a timing difference)
- wshobson/agents: 93 plugins, 199 agents, 185 skills, and 103 commands, written once in Markdown, with adapters generating Codex, OpenCode, Copilot, Cursor, and other formats. Agents use model aliases (opus/sonnet/haiku/fable/inherit). Install with `/plugin marketplace add wshobson/agents`, then `/plugin install python-development@claude-code-workflows`. There is also a Codex `codex plugin marketplace add` route and single-skill install through `gh skill install` or `npx skills add`. About 42.9k stars. — [wshobson/agents](https://github.com/wshobson/agents); other snapshots say "192 agents and 84 plugins" or "94 plugins / ~41.8K stars" — [search summary of claudemarketplaces.com](https://claudemarketplaces.com/plugins/wshobson-agents)
- Official marketplace `claude-plugins-official` is installed by default. `anthropics/claude-plugins-community` must be added manually and contains only plugins that passed automated safety screening. jeremylongshore/claude-code-plugins claims 470 plugins, 3,677 skills, and 347 agents. — search summary via [ssojet blog](https://ssojet.com/blog/best-claude-code-plugins.md) and [claudemarketplaces.com](https://claudemarketplaces.com/plugins/obra-superpowers-marketplace) (aggregators, not Anthropic-verified)
- Anthropic sample mods are in anthropics/claude-code-playground (token-weather, blast-radius, replay-theater), and built-in mod sources are in the anthropics/claude-code `mods/` dir (diff, agents-md, sec-default, telemetry). These are useful reference implementations for TypeScript mods. — [Mods overview](https://code.claude.com/docs/en/plugins/mods/overview.md)
- Other aggregators and directories: awesome-claude-plugins (chat2anyllm.github.io), claudepluginhub.com, claudemarketplaces.com, and the claude.com/plugins directory. — [search results](https://chat2anyllm.github.io/awesome-claude-plugins/)

### Inferences
- The user's own skills (plan-and-delegate, verify-before-done, root-cause-debug) overlap heavily with superpowers (writing-plans/subagent-driven-development, verification-before-completion, systematic-debugging). Superpowers' two-stage reviewer (spec compliance, then code quality) and its "fresh subagent per task" are concrete patterns worth borrowing into plan-and-delegate, rather than installing superpowers wholesale, which would duplicate the triggers.
- wshobson's "write once, adapt to many harnesses" pattern matches the user's Claude + Codex dual setup (CLAUDE.global.md is already deployed to both). The same approach could generate Codex-compatible agent files from `claude/agents/*.md`.
- `sec-default` and `blast-radius` are good references if the user wants a mod that holds a risky Bash command with a confirm UI, an alternative to the settings-hook approach.

### Gaps
- No primary-source star counts with dates. The aggregators conflict, and they are third-party sites not verified by Anthropic.
- No Anthropic engineering blog post from 2026 on subagent or plugin best practices was found within the tool budget.
- The contents of `anthropics/claude-plugins-official/plugins` (e.g., whether skill-creator, code-review, and LSP plugins are there) were not enumerated because the repo page didn't list them.
