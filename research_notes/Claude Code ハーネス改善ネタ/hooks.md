# Claude Code Hooks: improvement ideas catalog (as of 2026-11)

Primary sources: the official hooks reference (https://code.claude.com/docs/en/hooks), the hooks guide (https://code.claude.com/docs/en/hooks-guide), and the CHANGELOG (https://raw.githubusercontent.com/anthropics/claude-code/main/CHANGELOG.md, latest visible 2.1.332). The CHANGELOG has no release dates, so the timeline below uses the third-party table at shanraisshan/claude-code-hooks for dates through June 2026. Versions 2.1.3xx are recent releases, presumably late 2026, but their dates are unconfirmed.

Existing hooks in the user's repo (E:\dotfiles\claude\hooks), listed to avoid suggesting duplicates: reply-check (Stop + UserPromptSubmit/PostToolUse context injection), jp-deslop-check (PreToolUse gate), verify-check (Stop gate on "done" without verification), lite-hook (toast notification, auto session title).

## 1. Hook events and handler types available now, and what changed recently

### Takeaway
The lifecycle table now lists 34 events and 5 handler types (`command`, `http`, `mcp_tool`, `prompt`, `agent`). The handler fields cover exec form (`args`), conditional filtering (`if`), fail-closed (`onFailure`), and background wake-up (`asyncRewake`). From Jan to Jun 2026 the event set roughly tripled. The recent 2.1.3xx releases mostly hardened behavior (onFailure for every type, PreSkillShellCommand, model-switch hooks).

### Cited Findings

**Event list (34 events in the official lifecycle table)** — [Hooks reference](https://code.claude.com/docs/en/hooks)
- Per session: `SessionStart` (matcher `startup|resume|clear|compact|fork`; can return `additionalContext`, `initialUserMessage`, `sessionTitle`, `watchPaths`, `reloadSkills`), `SessionEnd` (matcher `clear|resume|logout|prompt_input_exit|other`; all SessionEnd hooks share a 1.5 s budget, which grows up to 60 s if a hook sets a longer `timeout`), `Setup` (`init|maintenance`; fires only with `--init-only` or with `--init`/`--maintenance` under `-p`).
- Per turn: `UserPromptSubmit` (can block; `sessionTitle`, `suppressOriginalPrompt`; default timeout 30 s), `UserPromptExpansion` (fires when a slash command expands; can block), `Stop`, `StopFailure` (fires on API errors; output is ignored except `terminalSequence`), `MessageDisplay` (display only: `displayContent` replaces the on-screen text while the transcript keeps the original; timeout 10 s).
- Per tool: `PreToolUse` (allow/deny/ask/defer), `PermissionRequest` (`decision.behavior`, `updatedInput`, `updatedPermissions`, `message`, `interrupt`), `PermissionDenied` (fires on auto-mode classifier denials; `retry: true`), `PostToolUse` (`updatedToolOutput` rewrites what Claude sees; `classifierContext` v2.1.236+), `PostToolUseFailure` (`error`, `is_interrupt`, `duration_ms`; additionalContext only), `PostToolBatch` (fires once after a parallel batch, before the next model call; can block).
- Skills and commands: `PreSkillShellCommand` (v2.1.332+). It covers the `` !`cmd` `` inline shell commands that a skill or command runs at load time, which PreToolUse cannot see. It can only block.
- Subagents and teams: `SubagentStart` (additionalContext), `SubagentStop` (can block; `agent_transcript_path`, `last_assistant_message`), `TaskCreated`, `TaskCompleted`, `TeammateIdle`.
- Environment and config: `InstructionsLoaded` (when CLAUDE.md or `.claude/rules/*.md` loads; `load_reason`; audit only), `ConfigChange` (`user_settings|project_settings|local_settings|policy_settings|skills`; can block except policy), `CwdChanged`, `FileChanged` (matcher is literal filenames separated by `|`), `DirectoryAdded`, `WorktreeCreate`/`WorktreeRemove`.
- Compaction: `PreCompact` (`manual|auto`; can block; stdout on exit 0 becomes compaction instructions), `PostCompact`.
- Models: `PreModelSwitch` (v2.1.251+; input includes `context_tokens`, `prompt_cache_warm`, `cache_ttl`, `estimated_cache_write_usd`, `pricing`; can allow/deny/ask) and `PostModelSwitch` (additionalContext).
- MCP: `Elicitation`, `ElicitationResult`.
- `Notification` matchers: `permission_prompt` (about 6 s after the approval prompt), `idle_prompt` (about 60 s idle after Claude finishes), `auth_success`, `auth_storage_failure` (v2.1.288+), `elicitation_dialog`, `elicitation_url_dialog`, `elicitation_complete`, `elicitation_response`, `agent_needs_input`, `agent_completed`, `quota_auto_resume_*` (v2.1.234+), `plugin_notification`. Notification hooks cannot block, but `terminalSequence` works.

**Handler types and fields** — [Hooks reference](https://code.claude.com/docs/en/hooks)
- `command`: `command`, `args` (adding `args` switches to exec form, which spawns the executable directly without a shell, so no quoting problems), `async`, `asyncRewake` (runs in the background; exit 2 wakes Claude even while idle and passes stderr as a system reminder), `shell` (`bash` or `powershell`), `onFailure` (`continue` or `block`, v2.1.295+).
- `http`: POSTs the input JSON. `headers` can expand `$VAR`, but only for variables listed in `allowedEnvVars`. Non-2xx responses are non-blocking errors unless `onFailure: "block"`.
- `mcp_tool`: calls an MCP tool directly (`server`, `tool`, `input` with `${tool_input.file_path}` substitution). `onFailure` needs v2.1.328+. It is skipped at SessionStart/Setup during launch because no MCP client exists yet.
- `prompt`: a single-turn model judgment that returns `{ok, reason, impossible}`. `impossible: true` on Stop lets the turn end instead of looping. `continueOnBlock` decides whether a block on PreToolUse/PostToolUse goes back to Claude as feedback. The `model` field accepts aliases such as `haiku`/`sonnet` (v2.1.330).
- `agent` (experimental): a subagent with Read/Grep/Glob for up to 50 turns that returns `{ok, reason}`. Default timeout 60 s. Not supported on PermissionRequest.
- Common fields: `if` (one permission-rule expression such as `"Bash(git *)"` or `"Edit(*.ts)"`, evaluated only on tool events; no `&&`), `timeout` (command/http/mcp default 600 s, prompt 30 s, agent 60 s), `statusMessage`, and `once` (honored only in skill frontmatter).
- Matching handlers run in parallel. Identical handlers defined in several settings files run once. Beyond 12 prompt/agent hooks, the extras queue.

**Output and limits** — [Hooks reference](https://code.claude.com/docs/en/hooks)
- `additionalContext` arrives as a system reminder. The docs advise writing it as factual statements, not imperative instructions, or the prompt-injection defenses may surface it. Text over 10,000 characters is saved to a file, and Claude gets the path and a 2,000-character preview.
- `terminalSequence` emits only OSC 0/1/2/9/99/777 and BEL, which can set the tab title or trigger a terminal notification. It is ignored under `-p`/SDK and by async hooks.
- `suppressOutput` has no effect.
- PreToolUse precedence across hooks is `deny > defer > ask > allow`. When several hooks return `updatedInput`, the rewrites are not merged and the winner is not guaranteed — [Hooks guide](https://code.claude.com/docs/en/hooks-guide)
- A hook's `deny` holds even in `bypassPermissions`/`--dangerously-skip-permissions`. A hook's `allow` cannot override settings deny rules — [Hooks guide](https://code.claude.com/docs/en/hooks-guide)
- Environment variables: `CLAUDE_PROJECT_DIR`, `CLAUDE_PLUGIN_ROOT`, `CLAUDE_PLUGIN_DATA`, `CLAUDE_PLUGIN_OPTION_<KEY>`, `CLAUDE_EFFORT`, `CLAUDE_ENV_FILE` (SessionStart/Setup/CwdChanged/FileChanged), `CLAUDE_CODE_SUBPROCESS_ENV_SCRUB`. Common input fields include `scratchpad_dir`, `permission_mode`, `effort`, `agent_id`, `agent_type` — [Hooks reference](https://code.claude.com/docs/en/hooks)
- The Stop input includes `last_assistant_message`. The docs recommend it over reading `transcript_path`, which may not yet contain the final message. `background_tasks` and `session_crons` distinguish waiting on background work from being done — [Hooks reference](https://code.claude.com/docs/en/hooks)

**Event timeline Jan–Jun 2026 (third-party table, dated)** — [shanraisshan/claude-code-hooks](https://github.com/shanraisshan/claude-code-hooks)
- v2.1.0 (Jan 7): hooks for subagents (PreToolUse/PostToolUse/Stop). v2.1.10 (Jan 17): Setup. v2.1.33 (Feb 6): TeammateIdle, TaskCompleted. v2.1.49 (Feb 20): ConfigChange. v2.1.50 (Feb 21): WorktreeCreate/Remove. v2.1.69 (Mar 5): InstructionsLoaded. v2.1.76 (Mar 14): PostCompact, Elicitation, ElicitationResult. v2.1.78 (Mar 18): StopFailure. v2.1.83 (Mar 25): CwdChanged, FileChanged. v2.1.84 (Mar 26): TaskCreated. v2.1.88 (Mar 31): PermissionDenied. Jun 4: UserPromptExpansion, PostToolBatch, MessageDisplay (v2.1.152).

**Hook entries in recent releases (2.1.323–2.1.332, undated)** — [CHANGELOG](https://raw.githubusercontent.com/anthropics/claude-code/main/CHANGELOG.md)
- 2.1.332: added `PreSkillShellCommand`. Fixed freezes and context overflow from very large hook output, and freezes from a hook that prints output without end. Fixed a freeze when a permission rule or hook `if` with several wildcards was checked against a long command.
- 2.1.331: fixed Stop hooks that read the transcript missing the last reply in Claude Desktop. Changed what `PermissionDenied`'s `retry: true` tells Claude.
- 2.1.330: prompt hooks accept model aliases. Fixed environment variables written by a SessionStart hook being lost with `claude -p --continue`.
- 2.1.329: the trust dialog says where a folder's hooks are declared. In Code Mode, a PreToolUse hook that errors no longer refuses a tool call; `onFailure: "block"` makes it refuse. Stop/SubagentStop list a Monitor's script as `monitor` in `background_tasks`.
- 2.1.328: `mcp_tool` gained `onFailure: "block"`. Fixed `/goal` removing a skill's Stop hook.
- 2.1.326: hook failures, blocks and timeouts are shown in red with the reason. The error for a PreToolUse hook that exits 127 now says its check may not have run. A crashed Node/Python hook now shows the full stack trace.
- 2.1.325: scheduled tasks and `/loop` ask before running a skill that declares hooks. The sandbox refuses writes to `.claude` hooks in added directories.
- 2.1.323: `claude plugin validate` type-checks a plugin's TypeScript hooks module (mods). `-p`/SDK sessions get a heartbeat every 30 s while hooks run long.
- The newest release (above 2.1.326, version label not visible in the fetched part) fixed `/hooks` leaving out hooks given by `--settings`.

### Inferences
- For a Windows user, three recent features matter most: `args` exec form (removes shell quoting and Git Bash dependence), `shell: "powershell"`, and `onFailure: "block"` (makes guard hooks fail closed).
- The Stop-hook gates in reply-check and verify-check can avoid parsing the transcript by using `last_assistant_message`. Using the `additionalContext` form on Stop instead of `decision: "block"` shows "Stop hook feedback" with no error display, a softer way to push back.
- `PostToolBatch` can collect verification once per batch, instead of running PostToolUse on every tool call. It suits a lighter version of verify-check-style gates.

### Gaps
- The CHANGELOG has no dates, so I could not pin the release month of each 2.1.3xx version. I did not read the CHANGELOG beyond the 2.1.323–2.1.332 range (covering July to October 2026).
- The fetched part of the docs did not show the details of `allowManagedHooksOnly`, `disableAllHooks`, or the limits on skill frontmatter hooks; the guide only mentions their existence.

## 2. Popular hook recipes (what each does and why it helps)

### Takeaway
The proven recipes fall into seven groups: safety guards (rm, git push, secrets, config tampering), auto-format/lint after edits, verification gates (TDD/tests/error log), context control (re-injection after compaction, context fill warnings, environment loading), auditing and logging, cost and model control, and notifications. The official guide also has ready-made examples for ExitPlanMode auto-approval and direnv integration.

### Cited Findings

**Official guide examples** — [Hooks guide](https://code.claude.com/docs/en/hooks-guide)
- Re-inject after compaction: a `SessionStart` hook with `matcher: "compact"` echoes the conventions and current work (or `git log --oneline -5`). It counters details lost in compaction.
- Config audit: `ConfigChange` appends each change to a JSONL log, and exit 2 blocks unauthorized changes.
- Environment loading: `SessionStart` + `CwdChanged` + `FileChanged(.envrc|.env)` run `direnv export bash > "$CLAUDE_ENV_FILE"`, which carries direnv/devbox environment into the Bash tool.
- Auto-approve ExitPlanMode: a `PermissionRequest` hook with matcher `ExitPlanMode` returns `behavior: allow` with `updatedInput: .tool_input`. Adding `updatedPermissions: [{type:"setMode", mode:"acceptEdits", destination:"session"}]` also switches the mode. Keep the matcher narrow.
- Also: auto-format after edits, protecting files from edits, notifications when Claude needs input.

**PostToolUse output rewriting** — [Hooks reference](https://code.claude.com/docs/en/hooks)
- `updatedToolOutput` replaces the tool result Claude sees. Uses: masking secrets in output, or trimming huge logs to protect context. The original stays in telemetry.

**karanb192/claude-code-hooks (22 plugins, installable as a marketplace)** — [README](https://raw.githubusercontent.com/karanb192/claude-code-hooks/HEAD/README.md)
- Guards (PreToolUse): `block-dangerous-commands` (rm -rf ~, fork bombs, curl|sh, force push to main), `protect-secrets` (reading, editing or exfiltrating secret files via Read/Edit/Write/Bash/Grep), `git-safety`, `protect-tests` (blocks deleting, renaming away, or skipping tests), `case-insensitive-guard` (stops rm -rf from destroying differently cased files on NTFS/APFS), `config-guard` (stops the agent from changing its own guardrail config), `subagent-spawn-cap` (asks at spawn 20 and every 10 after, denies at 60), `guard-pack` (runs the seven guards in one Node process for speed).
- Observation: `context-hogs` (ranks files by the context tokens their tool results cost; async PostToolUse), `cache-tax` (warns when a message would rewrite an expired 1-hour prompt cache), `nerf-receipts` (tracks failure rate, edit churn, and tokens per task by model version), `dead-rules-audit` (scores how often Claude follows each CLAUDE.md rule and flags rules to turn into hooks).
- Workflow: `dead-end-registry` (warns before retrying approaches already reverted; UserPromptSubmit/PreToolUse/Stop/PreCompact), `standup-autopilot` (daily standup from transcripts), `pr-provenance-stamp` (adds a provenance receipt to the PR body on `gh pr create`), `auto-stage`, `format-code` (ruff/prettier), `session-logger` (Markdown log with secret redaction), `instructions-audit` (InstructionsLoaded locks the session when instruction files contain hidden or hostile directives), `config-watch` (ConfigChange), `notify-permission` (Slack).

**Hooks from 108 hours of autonomous operation (yurukusa, DEV, posted Mar 12)** — [DEV Community](https://dev.to/yurukusa/10-claude-code-hooks-i-collected-from-108-hours-of-autonomous-operation-now-open-source-5633)
- `context-monitor` (PostToolUse): graduated warnings as context fills, suggesting /compact. Prevents silent memory loss.
- `syntax-check` (after Edit|Write): syntax check of Python/Shell/JSON/YAML/JS. Catches breakage before Claude edits other files.
- `branch-guard`: blocks pushes to main/master.
- `error-gate`: blocks external actions (git push, npm publish, curl POST) while the error log has unresolved entries.
- `no-ask-human`: detects questions in output and tells Claude to decide and continue, which keeps unattended sessions from stalling.
- `decision-warn`: non-blocking alert when config paths are edited.
- `activity-logger` (JSONL edit log), `proof-log-session` (Markdown summary of the session at Stop).

**TDD and test gates** — [Saurav Yirifi blueprint](https://saurav-yirifi.github.io/blueprint-ai-first-company/examples/configs/claude-code-setup/hooks-examples); [ao92265 playbook](https://ao92265.github.io/claude-code-playbook/hooks/README/)
- A TDD guard blocks implementation edits that have no corresponding failing test. It points to the separate TDD Guard project for full enforcement. Another implementation warns by default and blocks only when an environment variable is set.
- Advice to start with reminder hooks before blocking ones — [claudecn hooks recipes](https://claudecn.com/en/docs/claude-code/advanced/hooks-recipes/)

**disler/claude-code-hooks-mastery (about 4.0k stars)** — [GitHub](https://github.com/disler/claude-code-hooks-mastery)
- Implements and logs all 13 classic events. TTS notifications (ElevenLabs → OpenAI → pyttsx3, with a queue against overlap). JSON logs for every event. Ruff/Ty validation after Python edits. Nine status line variants (cost, context, cache). A builder/validator agent pair. Each hook is a single-file `uv` script with inline dependencies, so no venv management.

### Inferences (new ideas not in the user's repo, roughly by priority)
1. A PreToolUse safety guard for `Bash|PowerShell` (rm -rf, `Remove-Item -Recurse`, `git push --force` to main, `git reset --hard`) with `onFailure: "block"`. Narrow it with `if: "PowerShell(Remove-Item *)"` to cut process launches.
2. A secret guard: PreToolUse blocks reading `.env`/`*.pem`/`credentials*`, and PostToolUse `updatedToolOutput` masks tokens in Bash output.
3. A `SessionStart(compact)` re-injection of key rules (for example the reporting and jp-deslop rules) and current work, to counter rules weakening after compaction.
4. A `PreSkillShellCommand` guard (v2.1.332+), to check the `!`cmd`` lines in third-party skills.
5. An `InstructionsLoaded` audit of CLAUDE.md/rules loads (which rules loaded and when), to check whether rules for reply-check and jp-deslop are actually loaded.
6. A `PreModelSwitch` warning when `estimated_cache_write_usd` is high, a cost guard against model switches that rebuild the cache.
7. `PostToolBatch` or async PostToolUse to run a single lint/typecheck pass after a batch of edits (`asyncRewake` wakes Claude only on failure).
8. `StopFailure` and `Notification(agent_completed|idle_prompt)` for more toasts (lite-hook already covers basic toasts, so only add the events it lacks).
9. A dead-rules-audit approach to measure how often CLAUDE.md rules are followed and to promote rules that are often ignored into hooks. It fits the user's existing design of making rules enforceable with hooks.
10. `subagent-spawn-cap`-style limits on Agent/Task spawning, against runaway costs from parallel subagents.

### Gaps
- I found no adoption data or effectiveness metrics for each recipe beyond star counts.
- I did not open CodyLunders/claude-code-hooks-library, hasna/open-hooks, or ithiria894/awesome-claude-code-hooks, which turned up in search ([search results: awesome-claude-code-hooks](https://github.com/ithiria894/awesome-claude-code-hooks), [open-hooks](https://github.com/hasna/open-hooks), [claude-code-hooks-library](https://github.com/CodyLunders/claude-code-hooks-library)).

## 3. Well-regarded open-source hook collections

### Takeaway
disler/claude-code-hooks-mastery is the best known as a learning resource (about 4.0k stars). karanb192/claude-code-hooks is the most practical, as an installable marketplace of 22 plugins. shanraisshan/claude-code-hooks is useful for its timeline of events by version.

### Cited Findings
- disler/claude-code-hooks-mastery: about 4.0k stars, 644 forks; covers 13 events; uv single-file scripts; the last update date is not shown — [GitHub](https://github.com/disler/claude-code-hooks-mastery)
- karanb192/claude-code-hooks: 22 plugins; the search snippet says 298 stars and a CI badge with 1949 passing tests (the star count is from the snippet, not confirmed on the page) — [README](https://raw.githubusercontent.com/karanb192/claude-code-hooks/HEAD/README.md); [ecosyste.ms](https://awesome.ecosyste.ms/projects/github.com%2Fkaranb192%2Fclaude-code-hooks)
- shanraisshan/claude-code-hooks: tracks hook additions against Claude Code versions, with dates through Jun 2026. It mentions a separate Windows install guide (`install/README-windows.md`) — [GitHub](https://github.com/shanraisshan/claude-code-hooks)
- Others: ithiria894/awesome-claude-code-hooks (curated list, including a PHP SDK and a Ruby DSL), hasna/open-hooks (30 hooks via npx), CodyLunders/claude-code-hooks-library (advertises 50+), yurukusa's set (from autonomous operation), and the cc-safe-setup catalog of every hook in a Leanpub book — [search results](https://github.com/ithiria894/awesome-claude-code-hooks), [Leanpub](https://leanpub.com/read/claude-code-safety-field-manual/a-catalogue-of-every-hook-in-cc-safe-setup-which-event-each-runs-on-and-whether-it-can-refuse-chapter-10)

### Inferences
- Many collections are written in bash, jq, or Python, so copying them as-is risks the Windows problems in section 4. Adopting the ideas but writing them as Node (`.mjs`) exec-form hooks matches the user's existing repo.

### Gaps
- I could not confirm the update frequency of each repo. Repos written for the 2025 event set may not support events added in 2026.

## 4. Pitfalls: performance, Stop-hook loops, Windows-specific problems

### Takeaway
Stop hooks have a safety valve: the turn is forced to end after 8 consecutive blocks. Still, check `stop_hook_active` and design for convergence. On Windows, the main traps are shell detection (Git Bash or PowerShell), silent failure, Windows-style `${CLAUDE_PLUGIN_ROOT}` paths, the Microsoft Store python stub, and `.cmd` shims not working in exec form. Use exec form plus `onFailure` and test with `--debug`.

### Cited Findings

**Stop loops**
- A Stop hook is overridden after 8 consecutive blocks; the count resets when Claude calls a tool. Raise the cap with `CLAUDE_CODE_STOP_HOOK_BLOCK_CAP`. Check `stop_hook_active` and exit early when it is true — [Hooks guide](https://code.claude.com/docs/en/hooks-guide); [Hooks reference](https://code.claude.com/docs/en/hooks)
- Stop fires whenever Claude finishes responding, not only at task completion. It does not fire on user interrupts; API errors fire StopFailure — [Hooks guide](https://code.claude.com/docs/en/hooks-guide)
- Prompt hooks can return `impossible: true` to end the turn instead of continuing — [Hooks reference](https://code.claude.com/docs/en/hooks)
- FileChanged/PostToolUse hooks that rewrite files can loop because the rewrite re-triggers them. The official example uses `grep` to check before `perl -i`, because `perl -i` rewrites the file even when nothing changes — [Hooks reference](https://code.claude.com/docs/en/hooks)

**Performance**
- Matching handlers run in parallel. The default timeout is 600 s for command hooks but 30 s for UserPromptSubmit, 10 s for MessageDisplay, and a shared 1.5 s budget for SessionEnd — [Hooks guide](https://code.claude.com/docs/en/hooks-guide)
- `if` cuts process launches. `async` keeps non-blocking work out of the way. The `guard-pack` approach of bundling several guards into one Node process — [Hooks reference](https://code.claude.com/docs/en/hooks); [karanb192 README](https://raw.githubusercontent.com/karanb192/claude-code-hooks/HEAD/README.md)
- Large hook output caused freezes and context overflow, fixed in 2.1.332; an `if` with several wildcards checked against a long command also froze. Keep output small — [CHANGELOG](https://raw.githubusercontent.com/anthropics/claude-code/main/CHANGELOG.md)
- `additionalContext`/stdout are capped at 10,000 characters, and anything beyond is moved to a file — [Hooks reference](https://code.claude.com/docs/en/hooks)

**Silent failures (all platforms)**
- If a shell profile `echo` writes to stdout before the JSON, the JSON is read as plain text and ignored without error (Git Bash sources the profile). Search the `--debug` log for `Hook output does not start with {` — [Hooks guide](https://code.claude.com/docs/en/hooks-guide)
- `permissionDecision` or `additionalContext` at the top level is ignored silently. The debug log shows `Hook JSON output had unrecognized keys` — [Hooks guide](https://code.claude.com/docs/en/hooks-guide)
- A Stop hook that reads the transcript can miss the last reply; use `last_assistant_message` instead (fixed for Desktop in 2.1.331) — [Hooks reference](https://code.claude.com/docs/en/hooks); [CHANGELOG](https://raw.githubusercontent.com/anthropics/claude-code/main/CHANGELOG.md)
- When several PreToolUse hooks return `updatedInput`, which one wins is not guaranteed — [Hooks guide](https://code.claude.com/docs/en/hooks-guide)

**Windows-specific** — [Hooks reference](https://code.claude.com/docs/en/hooks)
- Command hooks use Git Bash when installed, PowerShell otherwise. `shell: "powershell"` chooses it explicitly (pwsh.exe first, powershell.exe as fallback).
- Exec form needs a real `.exe`: `.cmd`/`.bat` shims such as npx/eslint fail. Use `"command": "node", "args": [".../eslint.js"]`.
- Without Git Bash, on PreToolUse/PermissionRequest/PreSkillShellCommand only exit 0 or 2 counts as a verdict, and any other code is a failure. Set `onFailure` explicitly.
- In PowerShell, use `${CLAUDE_PROJECT_DIR}` or `$env:CLAUDE_PROJECT_DIR`. The bare `$CLAUDE_PROJECT_DIR` resolves to `$null`.
- A `command` that is only a quoted path gives the error "PowerShell started no program"; prefix it with `&`.
- `CLAUDE_ENV_FILE` reaches PowerShell only if every line is a plain assignment. A single `export PATH="$PATH:..."` line makes PowerShell receive none of the variables.
- There is no `/dev/tty`, so send notifications and title changes with `terminalSequence` (OSC 9/777).

**Windows bug reports (third party, varying versions)**
- With Git Bash, `${CLAUDE_PLUGIN_ROOT}` resolves to a Windows backslash path and plugin hooks fail — [anthropics/claude-code#21878](https://github.com/anthropics/claude-code/issues/21878)
- Several reports of PreToolUse/PostToolUse hooks that load but never fire on Windows (v2.1.240 and others) — [claudeissues #88896](https://claudeissues.com/issue/88896-pretooluse-hooks-never-fire-on-windows-v2-1-240); [#25981](https://claudeissues.com/issue/25981-pretooluse-and-posttooluse-hooks-loaded-but-never-fire-on-windows); [#50243](https://claudeissues.com/issue/50243-bug-bash-hooks-pretooluse-posttooluse-silently-not-invoked-on-windows-with-setti)
- Some PowerShell hooks stopped working in v2.1.47 — [claudeissues #28964](https://claudeissues.com/issue/28964-bug-some-hooks-stopped-working-in-version-2-1-47-on-windows)
- The Microsoft Store `python3` stub makes Python hooks silently do nothing — [hashnode](https://hashnode.com/posts/how-to-detect-the-microsoft-store-python3-stub-before-your-claude-code-hooks-fail-silently/6a01bc285412d5c7b2a7c082)
- On cross-platform hook design (Go, bash, PowerShell, WSL) — [DEV Community](https://dev.to/shrsv/building-truly-cross-platform-claude-code-hooks-with-go-bash-powershell-wsl-and-git-bash-1ceo)

**Security**
- Command hooks run with full user permissions. In interactive sessions, hooks wait until the trust dialog is accepted, but `-p`/SDK treats the folder as trusted. Before running `-p` on someone else's repo, use `--bare` or `--settings '{"disableAllHooks": true}'` — [Hooks reference](https://code.claude.com/docs/en/hooks)
- When the organization sets `allowManagedHooksOnly`, user, project and local hooks do not run, and `/hooks` shows "Only hooks from managed settings run here" — [Hooks guide](https://code.claude.com/docs/en/hooks-guide)

### Inferences
- The user's `.mjs` hooks will be most robust in exec form (`"command": "node", "args": ["${...}/x.mjs"]`), which removes Git Bash and PowerShell differences and quoting problems. It is worth checking whether the current registrations in Install-*Hook*.ps1 use shell form.
- Gate hooks such as verify-check and jp-deslop-check need a policy for crashes. Choose `onFailure` explicitly: `block` if the gate must hold, `continue` if usability matters more.
- Hooks that run every turn, such as the reply-check UserPromptSubmit and PostToolUse injections, add Node startup cost on every turn and every tool call. Narrowing with `if` or `matcher`, or merging them into one process, may help.

### Gaps
- I could not confirm whether the Windows bug reports (#88896 and others) are fixed in the current version (2.1.33x).
- I found no official benchmark of hook latency (for example, Node startup time on Windows).
