# Cross-harness improvement ideas: Codex CLI, config sync, and ideas from other harnesses (as of 2026-11-26)

Scope note: the existing dotfiles `harness` skill (E:\dotfiles\claude\skills\harness\SKILL.md) already covers: `claude doctor` / `codex doctor --json`, plugin/MCP/feature-flag listing, instruction-file comparison (CLAUDE.global.md -> ~/.claude/CLAUDE.md + ~/.codex/AGENTS.md), skills under `~/.agents/skills` + `~/.codex/skills`, subagents (`~/.codex/agents/*.toml`), hooks (`~/.codex/hooks.json`, `[hooks]`, `[hooks.state]` trust hashes), managed policy (`requirements.toml`, `allow_managed_hooks_only`), and `migrate-to-codex` skill. Findings below flag what is NEW relative to that.

## What does Codex CLI support today for skills, hooks, MCP, subagents, and what changed in the last ~6 months?

### Takeaway
Codex CLI (now at 0.172.0, 2026-11-24) has near-parity with Claude Code on the core extension points: AGENTS.md hierarchy, folder-based SKILL.md skills, 12-event hooks with hash-based trust, MCP (stdio/HTTP, OAuth, lazy start), TOML subagents, plugins/marketplaces, permission profiles, and feature flags. The big changes since ~May 2026 are hooks GA (May 14), the Claude Code migration system (0.128-0.130, plus local-only skill migration in 0.169), profile files split out of config.toml (0.134), the `untrusted` approval policy retired (0.149), the `Interrupt` hook event (0.150), stricter project trust for `codex exec` (0.169), and MCP-backed statuslines (0.171).

### Cited Findings
Hooks
- Codex hooks are GA since 2026-05-14; 12 events: SessionStart, UserPromptSubmit, PreToolUse (deny or rewrite via `updatedInput`), PermissionRequest (allow/deny; silence falls through), PostToolUse (replace model-visible result), PreCompact, PostCompact, SubagentStart (cannot stop), SubagentStop (can send subagent back), Stop (continue with reason as prompt), SessionEnd (advisory), Interrupt (added 0.150.0, informational, never for subagents) — [Blake Crosley, "Codex Hooks Make the Harness Real" (Aug 2026)](https://blakecrosley.com/blog/codex-hooks-make-the-harness-real)
- The live hooks doc listed only 11 events at the time; the 12th (Interrupt) is in the 0.150.0 changelog/engine — [same](https://blakecrosley.com/blog/codex-hooks-make-the-harness-real)
- Hook config sources: `~/.codex/hooks.json`, `<repo>/.codex/hooks.json`, or inline `[hooks]` in config.toml; all matching load. Handler types: `command` or `mcp_tool`. `async = true` runs in background and cannot block. Default timeout 600 s; SessionEnd/Interrupt 1 s (cap 3 s). Matchers use tool names like `Bash`, `apply_patch`, `Edit`, `Write`, `mcp__server__tool`; hosted tools like WebSearch bypass hooks — [same](https://blakecrosley.com/blog/codex-hooks-make-the-harness-real)
- Trust: non-managed hooks are skipped until reviewed via `/hooks`; trust is bound to the hook definition hash (edit => re-review). Plugin install does NOT trust bundled hooks. Project hooks load only if the project `.codex/` layer is trusted. `codex exec` silently skips untrusted hooks; `--dangerously-bypass-hook-trust` overrides for one run. `features.hooks` is the kill switch (`features.codex_hooks` deprecated alias) — [same](https://blakecrosley.com/blog/codex-hooks-make-the-harness-real)
- Older dates (third-party, less reliable): PreToolUse/PostToolUse in Feb 2026 (v0.117.0), hooks "stable" in v0.124.0 (Apr 2026) — [CodeAlive codex-hooks reference / search summary](https://github.com/codealive-ai/ai-driven-development/blob/main/skills/hooks-management/references/codex-hooks.md)
- 0.169.0 (2026-11-13): inference hook denials are treated as terminal errors (#60511). 0.171.0: policy-checked dispatch for bundled App hooks; bundled Memory session hook trusted without saved hashes — [Codex changelog](https://learn.chatgpt.com/docs/changelog)
- Official changelog (Oct 2026): PreToolUse hook input reports the local command working directory — [search summary of Codex changelog](https://developers.openai.com/codex/changelog)

Approval / sandbox / trust
- 0.149.0 (2026-08-20) retired the `untrusted` approval policy (#39630); configs naming it now error. 0.150.0 (2026-08-26) stopped untrusted projects from supplying project-level AGENTS.md (#39837) — [Blake Crosley](https://blakecrosley.com/blog/codex-hooks-make-the-harness-real)
- 0.169.0: non-interactive runs require explicit project trust; `codex exec` keeps project config and MCP servers disabled in untrusted dirs unless `--trust` (#60041). Permission profiles now govern default thread permissions and legacy translation — [Codex changelog](https://learn.chatgpt.com/docs/changelog)
- 0.170.0 (2026-11-18): sandbox docs explain permission profiles and filesystem rules; legacy sandbox policy setter removed — [Codex changelog](https://learn.chatgpt.com/docs/changelog)
- 0.172.0 (2026-11-24): per-tool approval reviewer for connected app tools in config.toml; `codex exec resume` restores saved sandbox permissions/cwd/workspace roots — [Codex changelog](https://learn.chatgpt.com/docs/changelog)

Config / profiles / AGENTS.md
- Profiles are experimental and now separate files `$CODEX_HOME/<name>.config.toml` selected with `--profile`; since 0.134.0 `--profile` no longer reads `[profiles.<name>]` tables in config.toml (migration needed). Profiles not supported in the IDE extension — [Codex Advanced Configuration](https://developers.openai.com/codex/config-advanced)
- AGENTS.md discovery: per directory, `AGENTS.override.md` first, then `AGENTS.md`, then `project_doc_fallback_filenames` (default empty); at most one file per directory; in Codex home only the first non-empty file is used — [Codex AGENTS.md guide](https://developers.openai.com/codex/guides/agents-md)
- Project `.codex/config.toml` loads only for trusted projects and cannot override `profile`, `profiles`, `model_provider` — [Codex Configuration Reference](https://developers.openai.com/codex/config-reference)
- `[[skills.config]]` entries (path + enabled) override individual skills — [Codex Configuration Reference](https://developers.openai.com/codex/config-reference)

Skills / migration
- Migration system (0.128.0-0.130.0, ~May 2026) imports: CLAUDE.md -> AGENTS.md (terminology rewritten), settings.json -> config.toml, skills & slash commands -> `.agents/skills/`, last-30-days sessions -> threads, MCP -> `[mcp_servers.*]`, command hooks -> `.codex/hooks/`, subagents -> `.codex/agents/*.toml` (sandbox carried, model names not) — [Daniel Vaughan, May 2026](https://codex.danielvaughan.com/2026/05/13/codex-cli-agent-migration-system-import-claude-code-sessions-skills-config/)
- Skipped by migration: conditional hook groups, async and HTTP hooks, commands using `$ARGUMENTS` / `@file`, Claude model names. Import is one-way. CLI flags: `codex --skill migrate-to-codex -- --scan-only | --plan | --doctor | --dry-run` — [same](https://codex.danielvaughan.com/2026/05/13/codex-cli-agent-migration-system-import-claude-code-sessions-skills-config/)
- 0.169.0: local-only Claude Code skill migration (#60492); skill display names resolve in read/install tools — [Codex changelog](https://learn.chatgpt.com/docs/changelog)
- 0.171.0: bundled skill for authoring MCP statuslines; 0.172.0: bundled `openai-docs` skill covers GPT-6.2 migration — [Codex changelog](https://learn.chatgpt.com/docs/changelog)

Subagents
- Subagents GA ~March 2026; sources conflict: v0.115.0 Mar 16 with 6 concurrent vs. Mar 14 with 8 parallel — [Agensi guide](https://www.agensi.io/learn/codex-subagents-skills-setup-guide-2026); [Daniel Vaughan, Mar 2026](https://codex.danielvaughan.com/2026/03/27/codex-cli-in-2026-whats-new/) (conflicting, unverified against official notes)
- 0.168.0 (2026-11-13): warns when `features.multi_agent` is set and points to `agents.enabled` to disable subagent tools — [Codex changelog](https://learn.chatgpt.com/docs/changelog)
- 0.171.0: subagents in TUI sidebar with transcripts; `spawn_agent` model listing cap 16; base/developer instructions preserved on spawn; opt-in item-boundary interrupts; agent-tree suspension/recovery. 0.172.0: interrupting parent keeps queued child replies — [Codex changelog](https://learn.chatgpt.com/docs/changelog)

MCP / plugins / statusline / other
- 0.169.0: opt-in lazy startup for cached stdio MCP servers; 0.172.0 makes lazy start the default for optional stdio servers with cached tool lists. 0.170.0: identically named MCP servers across environments (experimental) — [Codex changelog](https://learn.chatgpt.com/docs/changelog)
- 0.169.0: plugin discovery no longer prefetches at startup; marketplace upgrades reuse git objects — [Codex changelog](https://learn.chatgpt.com/docs/changelog)
- 0.171.0 (2026-11-20): `/statusline` provider picker + custom authoring; MCP-backed statusline providers behind `tui_extensions_statusline` feature; TUI workspace on by default; `codex exec --remote <ADDR>`; `/rc` `/remote`; Guardian reviews (elastic budgeting opt-in) — [Codex changelog](https://learn.chatgpt.com/docs/changelog)
- Feature-flag churn: `daemon_auto_start` retired (0.168), `code_mode_host_grpc` deprecated (0.172), `features.codex_hooks` -> `features.hooks` — [Codex changelog](https://learn.chatgpt.com/docs/changelog); [Blake Crosley](https://blakecrosley.com/blog/codex-hooks-make-the-harness-real)
- 0.169.0: "Goal objectives are treated as untrusted context" (Codex has a goals feature) — [Codex changelog](https://learn.chatgpt.com/docs/changelog)

### Inferences
- Claude Code features with Codex equivalents: instruction file (CLAUDE.md <-> AGENTS.md), skills (both read SKILL.md; Codex from `~/.agents/skills`), subagents (md vs toml), command hooks + MCP-tool hooks, MCP, plugins/marketplaces, statusline (Codex now MCP-backed), managed policy (managed-settings vs requirements.toml), doctor commands.
- Claude Code features WITHOUT clean Codex equivalents (per migration skip list and hook comparison): HTTP / prompt / agent hook handler types, async hook semantics differ, conditional hook groups, `$ARGUMENTS`/`@file` slash commands, Mods (in-process JS/TS hooks), ~33 hook events vs 12 (e.g., Notification, PermissionDenied-type events have no Codex counterpart). Codex-only: hash-based hook trust, `Interrupt` event, Guardian reviews, permission profiles as files, `AGENTS.override.md`.
- New drift checks the `harness` skill could add: (1) legacy `[profiles.*]` tables in config.toml (dead since 0.134); (2) `approval_policy = "untrusted"` (errors since 0.149); (3) deprecated flags `features.codex_hooks`, `features.multi_agent`, `daemon_auto_start`, `code_mode_host_grpc`; (4) a stray `AGENTS.override.md` in `~/.codex` shadowing the deployed AGENTS.md; (5) Claude hooks that use HTTP/prompt/agent/async types, which cannot be mirrored to Codex; (6) hooks expected to run in `codex exec` but untrusted (silently skipped); (7) dotfiles' reply-check / verify-check Stop hooks could be ported to Codex's Stop event (supports continuation prompt), and jp-deslop-check to Codex PreToolUse matching `apply_patch|Edit|Write`.

### Gaps
- Could not read the official changelog for May-October 2026 (page truncated; only Nov 2026 releases were extracted). Dates for 0.128-0.150 rely on third-party blogs.
- No official Codex statement on subagent concurrency limit; sources conflict (6 vs 8).
- Did not verify the exact current official hooks doc event list (11 vs 12).

## Best tools/practices for multi-agent-harness config sync?

### Takeaway
AGENTS.md plus the Agent Skills (SKILL.md) open standard are the convergence points; for anything beyond instructions and skills (MCP, hooks, subagents, permissions) generator tools like rulesync (broadest: rules/ignore/MCP/commands/subagents/skills/hooks/permissions across Claude Code, Codex, Cursor, OpenCode, Amp, Copilot, Kiro, etc.) or Ruler are the common practice, while Codex's built-in `migrate-to-codex` is one-way only.

### Cited Findings
- Agent Skills spec was donated by Anthropic to the Agentic AI Foundation (AAIF), including the agentskills.io domain and GitHub org; spec licensed Apache 2.0 / CC BY 4.0 — [Anthropic news](https://www.anthropic.com/news/donating-agent-skills-to-the-agentic-ai-foundation)
- AAIF says 70+ agent platforms support Agent Skills and 1M+ skills published — [AAIF blog](https://aaif.io/blog/agent-skills-sharing-team-expertise-across-ai-agents); a third-party analysis counted ~40 adopters on the agentskills.io showcase as of June 2026 (Copilot, VS Code, Cursor, Codex, Gemini CLI) — [kingqiu LLMWiki](https://kingqiu.github.io/LLMWiki/enterprise-agent-china/sources/agentskills-io-analysis) (figures conflict; AAIF number is the governing body's own claim)
- rulesync: unified `.rulesync/` source; features: rules, ignore (deprecated -> permissions in 14.x), mcp, commands, subagents, skills, hooks, permissions, checks; targets include Claude Code, Codex CLI, Cursor, OpenCode, Amp, Copilot, Cline, Kilo, Goose, Qwen Code, Kiro, Junie, Antigravity, plus AGENTS.md and AgentsSkills standards. Commands: `rulesync init`, `import --targets <tool>`, `generate --targets "*" --features "*"`, `convert --from cursor --to ...`, `fetch` for skills; `--global` mode for some targets; Codex CLI commands are global-only — [rulesync README](https://raw.githubusercontent.com/dyoshikawa/rulesync/main/README.md)
- Ruler: single `.ruler/` source distributed to many agents; CI example runs `ruler apply` then checks drift in AGENTS.md, CLAUDE.md, `.claude/skills`, `.codex/skills` — [Ruler docs (Algolia mirror)](https://docsearch.algolia.com/mcp/docs/repo/intellectronica/ruler); a Claude-centric fork "skiller" adds native skills — [udecode/ruler](https://github.com/udecode/ruler)
- Other syncers: agent-rules-sync (rules, skills, settings across Claude Code, Cursor, Gemini, OpenCode, Codex) — [PyPI](https://pypi.org/project/agent-rules-sync/1.5.2/); agentsync (Rust; AGENTS.md as source, regenerates targets) — [lib.rs](https://lib.rs/crates/agentsync)
- Practice guidance: for plain rules, an AGENTS.md referenced from a one-line CLAUDE.md is enough; use Ruler/rulesync when also syncing MCP, skills, or more agents — [developertoolkit.ai](https://developertoolkit.ai/en/ecosystem/frameworks/rules-sync/)
- Codex migration is one-way; changes in Codex do not sync back — [Daniel Vaughan](https://codex.danielvaughan.com/2026/05/13/codex-cli-agent-migration-system-import-claude-code-sessions-skills-config/)

### Inferences
- The dotfiles' current approach (one CLAUDE.global.md copied to both files; `~/.agents/skills` with `~/.claude/skills` junction) matches the recommended "standards first" practice. A gap is hooks and MCP: these are maintained separately per harness. Options: (a) adopt `rulesync generate --global --features mcp,hooks,subagents` as the generator, or (b) keep the custom installers but add a single-source hook manifest that emits both `settings.json` hooks and `~/.codex/hooks.json` (Codex's hooks.json schema is event -> matcher group -> handlers, close to Claude's), remembering that each Codex hook edit requires re-trust in `/hooks`.
- Ruler's "apply then git diff in CI" pattern is a cheap drift gate that could be added to dotfiles CI (e.g., run Install-AgentInstructions into a temp HOME and diff).

### Gaps
- Did not verify rulesync's current version, nor exactly which hook events it maps for Codex.
- Ruler's current skill support in mainline is unclear from sources.

## Which features from other harnesses inspire improvements?

### Takeaway
Hooks are now ubiquitous (Claude Code 33 events, Cursor 21, Copilot 14, Codex 12, Gemini 11, Amp 6 via plugins), so ideas mostly come from extension packaging (Gemini extensions with install-time settings), in-process plugins (Amp/OpenCode, like Claude Mods), Cursor-style conditional rules, and Amp's oracle/handoff patterns. Most can be emulated in Claude Code with skills, hooks, or subagents.

### Cited Findings
- Hook comparison (2026-10-03): Claude Code 33 settings events + Mods (command/HTTP/MCP tool/prompt/agent handlers; Mods since v2.1.287, 2026-10-01); Codex 12 (command, MCP tool); Cursor 21 (command, prompt; beta v1.7 Sep 2025; output rewrite only for MCP tools); Gemini CLI 11 (command); GitHub Copilot 14 (VS Code 1.110, 2026-03-06); Windsurf 12; Kiro 13 triggers; Factory Droid 9; Augment 6 (read-only output); Amp 6 event types as TS/JS plugins on Bun (Plugin API 2026-05-06; can return a result without running the tool); OpenCode JS/TS plugins (block by throwing in `tool.execute.before`); Cline 7 — [digitalapplied.com](https://www.digitalapplied.com/blog/ai-coding-agent-hooks-compared-tool-interception)
- Gemini CLI hooks announced 2026-01-28, enabled by default from v0.26.0; extensions bundle hooks in `hooks/hooks.json`; `/hooks` lists status — [Google Developers Blog](https://developers.googleblog.com/en/tailor-gemini-cli-to-your-workflow-with-hooks/)
- Gemini CLI extensions can define settings prompted at install time (2026-02-11) — [Google Developers Blog](https://developers.googleblog.com/making-gemini-cli-extensions-easier-to-use/); extensions package MCP servers, prompts (context files), and custom commands (Oct 2025, older) — [Google blog](https://blog.google/technology/developers/gemini-cli-extensions/)
- Cursor: hooks in `.cursor/hooks.json` (camelCase events) alongside `.cursor/permissions.json` and AGENTS.md — [search summary / digitalapplied](https://www.digitalapplied.com/blog/ai-coding-agent-hooks-compared-tool-interception); community plugin opencode-rules brings Cursor-style dynamically injected rules (glob-matched md rules) to OpenCode — [frap129/opencode-rules](https://github.com/frap129/opencode-rules)
- Amp oracle: a stronger, slower "second opinion" model exposed as a tool the main agent may call (not forced, due to cost); originally o3, manual now says GPT-5.4 — [Amp news: oracle](https://ampcode.com/news/oracle); [Amp manual](https://ampcode.com/manual)
- Amp `/handoff`: drafts a new thread carrying relevant context instead of compacting — [Amp manual](https://ampcode.com/manual); community OpenCode handoff plugins create "Handoff: {title}" sessions — [awesome-opencode](https://github.com/awesome-opencode/awesome-opencode)
- Amp skills lazily load tool instructions; legacy "toolboxes" (scripts answering `TOOLBOX_ACTION=describe|execute`) are superseded by skills — [Amp Agent Skills manual](https://ampcode.com/manual/agent-skills.md); [rhizome-lab analysis](https://rhizome-lab.github.io/moss/research/ampcode.html)
- Cross-harness hook-parity projects exist (e.g., wiring Cursor and OpenCode to a shared guard, pinning host event contracts) — [ShaftHQ/chaosengine-harness #104](https://github.com/ShaftHQ/chaosengine-harness/issues/104); [claude2agentplugins PR #6](https://github.com/drmaas/claude2agentplugins/pull/6)

### Inferences (ideas to emulate in Claude Code / dotfiles)
- Oracle pattern: a Claude subagent or skill that calls Codex (`codex exec` read-only sandbox) as a second-opinion reviewer for hard design/debug questions; the reverse (Codex calling Claude) for symmetry. Cost-gated, opt-in by the main agent.
- Handoff: a `/handoff` skill that writes a context summary to a file and starts a fresh session (Claude or Codex) instead of auto-compacting; pairs with a PreCompact hook that suggests handoff.
- Cursor-style glob rules: a PreToolUse/PostToolUse hook that injects a rule file when the edited path matches a glob (Claude has path-scoped `.claude/rules`; Codex lacks it, so a shared hook script in both harnesses would give parity).
- Gemini-style install-time settings: the dotfiles plugin already uses userConfig; mirroring this for Codex plugins is a possible parity check.
- Shared guard hook: one script (like reply-check / jp-deslop-check / verify-check) registered in both `~/.claude/settings.json` and `~/.codex/hooks.json` using only events both support (UserPromptSubmit, PreToolUse, PostToolUse, Stop, SessionStart, SubagentStop); input JSON field differences need a small adapter.
- Harness skill could compare hook coverage across both harnesses (event-by-event) and flag Claude hooks that cannot be ported (HTTP/prompt/agent/async, Notification-type events).

### Gaps
- Did not fetch primary docs for Cursor hooks events list, OpenCode plugin API, or Amp Plugin API; details rely on one comparison article and search summaries.
- Did not research Copilot CLI, Kiro, or Factory Droid in depth.
- The Amp oracle model is inconsistently reported (o3 vs GPT-5.4).
