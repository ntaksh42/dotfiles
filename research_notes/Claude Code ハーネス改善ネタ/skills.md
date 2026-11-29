# Claude Code / Agent Skills: harness improvement ideas (as of 2026-11)

Scope note: researched 2026-11-26. Local repo check: E:\dotfiles\claude\skills has 6 skills (harness, jp-deslop, plan-and-delegate, report-to-user, root-cause-debug, verify-before-done); only report-to-user has an `evals/` dir. Three of them overlap in purpose with obra/superpowers skills (verification-before-completion, systematic-debugging, writing-plans/subagent-driven-development).

## Q1. Official guidance: structure, frontmatter fields, description writing for reliable triggering

### Takeaway
Claude Code now supports a much richer frontmatter than the open spec (when_to_use, context: fork, agent, hooks, paths, model, effort, shell, disallowed-tools, arguments). Descriptions are what Claude matches on; they share a listing budget of ~1% of context and are capped at 1,536 chars (description + when_to_use), so key use case goes first. Rules that must hold every time belong in hooks, not skills.

### Cited Findings
- Claude Code frontmatter fields: `name`, `description`, `when_to_use` (appended to description, counts toward the 1,536-char cap), `argument-hint`, `arguments` (named positional args -> `$name`), `disable-model-invocation`, `user-invocable`, `allowed-tools` (no-prompt tools for the invoking turn; clears on next message), `disallowed-tools`, `model`, `effort` (low..max), `context: fork` (run in forked subagent), `agent` (subagent type with fork), `background` (fork only, default true), `hooks` (registered when the skill is invoked, kept for the session), `paths` (globs that activate the skill), `shell` (`bash`|`powershell` for `!` blocks), `metadata`, `license`, `compatibility` — [Claude Code skills docs](https://code.claude.com/docs/en/skills)
- Unknown fields are silently ignored; if YAML fails to parse, the skill still loads with no fields set (so `/name` works but auto-matching on description does not). `claude plugin validate ~/.claude/skills` finds unparseable frontmatter (v2.1.233+) — [Claude Code skills docs](https://code.claude.com/docs/en/skills)
- Outside Claude Code (claude.ai upload, Skills API) only `name`, `description`, `license`, `compatibility`, `metadata`, `allowed-tools` are allowed; other keys are a hard error — [Claude Code skills docs](https://code.claude.com/docs/en/skills)
- String substitutions: `$ARGUMENTS`, `$N`, `$name`, `${CLAUDE_SESSION_ID}`, `${CLAUDE_EFFORT}`, `${CLAUDE_SKILL_DIR}`, `${CLAUDE_PROJECT_DIR}`, `${CLAUDE_PLUGIN_ROOT}`/`${CLAUDE_PLUGIN_DATA}` — [Claude Code skills docs](https://code.claude.com/docs/en/skills)
- Dynamic context injection: `` !`cmd` `` (or a ```! fenced block) runs before Claude sees the skill; a failing command aborts the whole invocation (append `|| true`); `shell: powershell` selects PowerShell; admins can disable with `disableSkillShellExecution` — [Claude Code skills docs](https://code.claude.com/docs/en/skills)
- Precedence: Enterprise > personal (`~/.claude/skills`) > project; nested `<subdir>/.claude/skills` load for sessions under that subdir; plugin skills are namespaced `plugin:skill`. `/reload-skills` picks up new skills — [Claude Code skills docs](https://code.claude.com/docs/en/skills)
- Lifecycle: invoked skill content stays in context across turns and is not re-read; after compaction only the first 5,000 tokens of each invoked skill are re-attached, within a 25,000-token combined budget -> put the most important instructions at the top — [Claude Code skills docs](https://code.claude.com/docs/en/skills)
- "Claude stops following a skill": a rule that must hold every time -> move it into a hook; judgment guidance -> phrase it to apply to the whole task ("Run the tests after every edit"); after compaction -> re-invoke — [Claude Code skills docs](https://code.claude.com/docs/en/skills)
- Skill not triggering checklist: natural keywords in description; check "What skills are available?"; `paths` only matches files under the directory the patterns are relative to (not sibling worktrees); explicit `/name` must be at message start (mid-sentence only grants permission) — [Claude Code skills docs](https://code.claude.com/docs/en/skills)
- Triggers too often: make description more specific or set `disable-model-invocation: true` — [Claude Code skills docs](https://code.claude.com/docs/en/skills)
- `<` `>` in description show as `&lt;`/`&gt;`; use `[branch]` or `argument-hint` — [Claude Code skills docs](https://code.claude.com/docs/en/skills)
- Before v2.1.280 a `manifest.json` in `~/.claude/skills/` could move listed skill folders to `~/.claude/skills/.trash/`; claude.ai-synced skills go to `~/.claude/skills/synced/` — [Claude Code skills docs](https://code.claude.com/docs/en/skills)
- Platform best practices: write descriptions in third person ("Processes Excel files..."), include both what + when + key terms; Claude picks from "potentially 100+ available Skills"; name: lowercase/digits/hyphens, max 64, no "anthropic"/"claude"; gerund names recommended (`processing-pdfs`); avoid vague names (`helper`, `utils`) — [Skill authoring best practices](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices)
- Platform best practices also: "Concise is key / Claude is already very smart"; set degrees of freedom by task fragility (high/medium/low freedom); keep SKILL.md body < 500 lines; references one level deep (nested refs get partially read via `head -100`); TOC for reference files > 100 lines; checklists Claude copies and ticks; validator->fix->repeat loops; avoid time-sensitive info (use "Old patterns" `<details>`); consistent terminology; template and input/output example patterns; test with Haiku/Sonnet/Opus — [Skill authoring best practices](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices)
- Scripts: "Solve, don't defer" (handle errors in script), no "voodoo constants", state clearly whether to run or read a script, plan-validate-execute with an intermediate verifiable file (e.g. `changes.json`), verbose validator error messages, fully qualified MCP tool names (`Server:tool`), forward-slash paths even on Windows — [Skill authoring best practices](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices)
- Codex guidance (same standard): keep each skill one job; prefer instructions over scripts unless determinism is needed; description should state scope, boundaries, trigger words — [Codex/ChatGPT build skills](https://learn.chatgpt.com/docs/build-skills)

### Inferences
- For this repo: the `shell: powershell` field and `${CLAUDE_SKILL_DIR}` directly fit a Windows dotfiles setup (scripts referenced relative to skill dir — matches AGENTS.md rule). `!`-injection could pre-compute context (e.g. git status, deployed tree SHA) for the `harness` skill.
- `when_to_use` lets trigger phrases be separated from the "what" text; but Codex/spec ignore it, so for cross-tool skills the trigger phrases still have to live in `description` (≤1,024 chars per spec).
- Long Japanese descriptions (current repo style) are fine under 1,536 chars, but the spec limit for portability is 1,024 chars; worth checking each.
- jp-deslop/verify-before-done "must every time" behaviour is already enforced by hooks in this repo (jp-deslop-check, verify-check) — consistent with the official "move must-hold rules to hooks" guidance. Skill-scoped `hooks:` frontmatter is an alternative that only activates once the skill is invoked.

### Gaps
- Exact semantics of skill `hooks:` frontmatter (which events, scope after skill ends) were not read in detail.
- Whether `disable-model-invocation: true` removes the description from the listing (and so saves budget) is stated by the Microsoft blog but I did not confirm wording in the Claude Code docs.

## Q2. Testing / measuring skills: skill-creator evals, `claude plugin eval`, /skill-doctor, trigger-rate benchmarks

### Takeaway
There are now two official eval paths: skill-creator (in-session, `evals/evals.json`, with-vs-without-skill benchmark, blind A/B, description optimizer) and `claude plugin eval` (CLI, v2.1.269+, case dirs with graders, 3 runs × with/without-plugin arms, CI gate). `/skill-doctor` (v2.1.252+) reports per-skill context cost and usage to prune. Community trigger-rate numbers suggest passive triggering is unreliable (15–50% in some tests).

### Cited Findings
- skill-creator plugin (`/plugin install skill-creator@claude-plugins-official`): stores cases in `evals/evals.json`; one subagent per case (clean context, records tokens/duration); `grading.json`; `benchmark.json` (pass rate, time, tokens with vs without skill); blind A/B between two skill versions; description tuning generates should-trigger / should-not-trigger prompts and measures hit rate; HTML review viewer whose feedback is read by next iteration — [Claude Code skills docs](https://code.claude.com/docs/en/skills)
- skill-creator update announced 2026-03-03: evals, benchmark mode, blind comparator agents, description optimizer, parallel multi-agent runs; distinguishes "capability uplift" vs "encoded preference" skills; evals can show when a capability-uplift skill is no longer needed because the base model passes without it; description optimizer improved triggering on 5 of 6 public document skills — [Claude blog: Improving skill-creator](https://claude.com/blog/improving-skill-creator-test-measure-and-refine-agent-skills)
- Eval file format and iteration workflow documented on agentskills.io — [Evaluating skill output quality](https://agentskills.io/skill-creation/evaluating-skills) (linked from [Claude Code skills docs](https://code.claude.com/docs/en/skills); not fetched)
- `claude plugin eval` (Claude Code v2.1.269+): `claude plugin eval init` interviews you, proposes should/shouldn't-trigger prompts and graders, trial-runs them and writes `evals/<case>/prompt.md` + `graders/*.md`; `claude plugin eval .` runs all; `--case`, `--runs`, `--ablation none` (single arm), `--threshold` (default 1.0), `--judge-model`, `--eval-dir`, `--scaffold`; each case runs 3× with and 3× without plugin; output table WITH / W/OUT / Δ / COST plus `report.html` — [Plugin evals docs](https://code.claude.com/docs/en/plugin-evals)
- Six grader types: `regex`, `tool_used`, `tool_order`, `file_exists` (free) and `llm`, `baseline` (judge model calls); no custom-code graders. `tool_used: Skill` graders are excluded from Δ (with-only); use `arm: both` with min/max 0 for "must NOT invoke" checks. Advice: one grader on the result + one on the steps; regex for long outputs; if skill fires but Δ negative, suspect the judge — [Plugin evals docs](https://code.claude.com/docs/en/plugin-evals)
- Most common first finding: Δ≈0 with `tool_used: Skill` failing = Claude isn't choosing the skill on natural phrasing -> adjust description and rerun — [Plugin evals docs](https://code.claude.com/docs/en/plugin-evals)
- Plugin evals can mock MCP tools (`evals/mocks/<server>/<tool>.md`), continue from a saved `.jsonl` history, and need a sandbox backend for shell-granted runs (error "A shell tool (Bash or PowerShell) was granted but this machine cannot confine it") — [Plugin evals docs](https://code.claude.com/docs/en/plugin-evals)
- Target can be a "skills-directory plugin" as well as a plugin with `plugin.json` — [Plugin evals docs](https://code.claude.com/docs/en/plugin-evals)
- Every eval run and judge grader is a billed model call — [Plugin evals docs](https://code.claude.com/docs/en/plugin-evals)
- `/skill-doctor`: shows context cost and usage frequency per skill, flags never-used skills (highest cost first) with where to turn them off, and lists plugins not used recently; v2.1.252+; unavailable with `DISABLE_TELEMETRY` or over Remote Control — [ClaudeLog FAQ](https://claudelog.com/faqs/what-is-skill-doctor-in-claude-code/); the official docs link `/skill-doctor` from the "descriptions are cut short" section — [Claude Code skills docs](https://code.claude.com/docs/en/skills)
- `/doctor` estimates skill listing context cost and biggest contributors; `/context` Skills row shows post-budget size (accurate since v2.1.196) — [Claude Code skills docs](https://code.claude.com/docs/en/skills)
- Platform guidance: "Build evaluations first" — run without skill, find gaps, build 3 scenarios, baseline, write minimal instructions; Claude A writes / Claude B tests; watch which files Claude actually reads — [Skill authoring best practices](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices)
- Community tools named "skill-doctor" (unrelated to the built-in): `claude-skills-doctor` PyPI CLI (`skilldoctor`; finds SKILL.md over discovery budget, naming/routing issues), joaquincampo skill-doctor plugin (~25 contract rules), one that sends skills to the claude-code-guide agent — [search summary: PyPI](https://pypi.org/project/claude-skills-doctor/0.3.0/), [claudepluginhub](https://www.claudepluginhub.com/plugins/joaquincampo-skill-doctor), [amaljithkuttamath](https://amaljithkuttamath.github.io/work/skill-doctor) (not individually verified)
- Trigger-rate anecdotes (secondary, unverified): a SessionStart hook raised pooled skill firing from 15% to 62%, while "pushy" description rewrites added ~5 points; near-miss requests never fired — [Towards Data Science (via search snippet; page 403)](https://towardsdatascience.com/a-session-start-hook-raised-claude-code-skill-firing-from-15-to-62/). Vercel-attributed A/B: AGENTS.md 100% vs skills with rich descriptions 79% vs minimal 56% — [Substack](https://varunbhanot.substack.com/p/your-code-style-skill-is-making-claude) (not verified against Vercel)
- obra/superpowers tests skill behaviour with a "drill" eval harness in superpowers-evals; writing-skills includes testing methodology — [obra/superpowers](https://github.com/obra/superpowers)

### Inferences
- This repo's skills are not a plugin, but `claude plugin eval` accepts a "skills-directory plugin" target, so `claude/skills` could get an `evals/` suite and be gated in CI/Test-ClaudeMods. Caveat: skill-creator already uses `evals/evals.json` (report-to-user/evals exists) and the two formats don't interoperate — use `--eval-dir` / `experimental.evals` to avoid collision.
- Cheap high-value eval: per skill, 3–5 natural-phrasing should-trigger prompts + 2 near-miss should-not-trigger prompts with `tool_used: Skill` (and `arm: both` max 0) graders. Japanese prompts are worth including since descriptions are Japanese.
- Windows sandbox availability for shell-granted eval runs is uncertain; may need `--ablation none` and tool grants without Bash first.
- SessionStart-injection (superpowers style "using-skills" bootstrap) is the community's answer to low passive triggering; this repo already uses UserPromptSubmit/PostToolUse hooks (reply-check) in a similar spirit.

### Gaps
- Could not fetch the TDS article (403) for methodology; numbers are from a search snippet.
- Didn't verify agentskills.io eval page contents or skill-creator's exact `evals.json` schema.
- No official public trigger-rate benchmark across many skills was found.

## Q3. Useful public skill collections and standout skills

### Takeaway
anthropics/skills (official, ~200k stars, document skills + examples + spec/template) and obra/superpowers (~327k stars, full dev methodology, 16 harnesses) dominate; beyond that, awesome lists and directories (SkillsMP, skills.sh) are large but noisy. Several user skills already mirror superpowers concepts.

### Cited Findings
- anthropics/skills: ~200.8k stars; categories Creative & Design, Development & Technical, Enterprise & Communication, Document Skills (docx/pdf/pptx/xlsx, production-grade references); `./spec` and `./template`; install with `/plugin marketplace add anthropics/skills` then `/plugin install document-skills@anthropic-agent-skills` or `example-skills@anthropic-agent-skills` — [anthropics/skills](https://github.com/anthropics/skills)
- skill-creator is distributed via `claude-plugins-official` marketplace — [Claude Code skills docs](https://code.claude.com/docs/en/skills)
- obra/superpowers: ~327.1k stars, MIT; workflow brainstorming -> using-git-worktrees -> writing-plans (2–5 min tasks with exact paths, code, verification) -> subagent-driven-development / executing-plans -> test-driven-development -> requesting-code-review -> finishing-a-development-branch; also systematic-debugging, verification-before-completion, diagnosing-superpowers (transcript review with line-level evidence), dispatching-parallel-agents, receiving-code-review, writing-skills, using-superpowers (bootstrap skill, injected via SessionStart hooks in some harnesses); two-stage review (spec compliance then code quality) — [obra/superpowers](https://github.com/obra/superpowers)
- superpowers supports Claude Code, Antigravity, Codex App/CLI, Cursor, Devin CLI, Factory Droid, Gemini CLI, GitHub Copilot CLI, Grok Build CLI, Kimi Code, OpenCode, Pi, Qwen Code, Hermes Agent, Muse — [obra/superpowers](https://github.com/obra/superpowers)
- Community lists: ComposioHQ/awesome-claude-skills (described as most comprehensive), travisvn/awesome-claude-skills, BehiSecc/awesome-claude-skills, alirezarezvani/claude-skills; directories SkillsMP (13k+ skills) and skills.sh (85k+ indexed, single-source figure) — [search aggregation: travisvn README](https://raw.githubusercontent.com/travisvn/awesome-claude-skills/main/README.md), [BehiSecc](https://github.com/BehiSecc/awesome-claude-skills), [designrevision list](https://designrevision.com/blog/awesome-claude-code-skills) (secondary; counts unverified)
- Codex ships bundled `skill-creator` and `skill-installer` system skills — [Codex/ChatGPT build skills](https://learn.chatgpt.com/docs/build-skills)

### Inferences
- Adoption candidates for this repo: superpowers' `diagnosing-superpowers` idea (skill that audits transcripts for skill non-compliance) maps onto the `harness` skill; `writing-skills` (TDD for skills) and two-stage review map onto plan-and-delegate. Rather than installing superpowers wholesale (overlap + budget), borrow specific patterns.
- anthropics `skill-creator` is the main tool worth installing for authoring/eval; document skills only if Office files are needed (they are already present in this environment as `anthropic-skills:*`).

### Gaps
- Did not enumerate every skill in anthropics/skills (landing page doesn't list them).
- Star counts are snapshot values from GitHub pages fetched 2026-11-26.

## Q4. Agent Skills as an open standard: cross-tool support

### Takeaway
Agent Skills (agentskills.io) was published Dec 2025 and donated by Anthropic to the Linux Foundation's Agentic AI Foundation on 2026-10-22; 70+ platforms integrate it. Codex reads `.agents/skills` (repo) and `$HOME/.agents/skills` (user) — not `~/.claude/skills` — with its own `agents/openai.yaml` sidecar and `config.toml` enable/disable.

### Cited Findings
- Spec fields: `name` (1–64, lowercase a-z0-9 and hyphens, no leading/trailing/consecutive hyphens, must match parent dir), `description` (1–1024), optional `license`, `compatibility` (≤500), `metadata` (string->string map), `allowed-tools` (space-separated, experimental). Dirs: `scripts/`, `references/`, `assets/`. Progressive disclosure: metadata ~100 tokens, instructions < 5,000 tokens recommended, resources on demand; SKILL.md < 500 lines; references one level deep; validate with `skills-ref validate ./my-skill` — [Agent Skills specification](https://agentskills.io/specification)
- Donation (2026-10-22): name, logo, GitHub org and agentskills.io domain to AAIF (Linux Foundation); 70+ platforms incl. ChatGPT, Cursor, GitHub Copilot, VS Code; ~1M skills published, ~280M installs; lead maintainers David Soria Parra and Mahesh Murag; roadmap: versioned releases, formal proposal process, security guidance — [Anthropic news](https://www.anthropic.com/news/donating-agent-skills-to-the-agentic-ai-foundation)
- Codex: locations `.agents/skills` from cwd up to repo root, `$HOME/.agents/skills`, `/etc/codex/skills`, bundled system skills; symlinks followed; same-name skills are not merged (both may appear); listing budget defaults to 2% of context (8,000 chars if unknown), raise up to 10,000 tokens via `skills.max_context_tokens`; explicit invocation `$skill` or `/skills`; disable via `[[skills.config]]` with `path`/`name` + `enabled = false`; `agents/openai.yaml` has `policy.allow_implicit_invocation` (false = manual only) and `dependencies.tools` — [Codex/ChatGPT build skills](https://learn.chatgpt.com/docs/build-skills)
- Secondary tool-path roundup: Codex `.agents/skills/`, Copilot `.github/skills/`, Gemini CLI, Cursor ("compatible"), Windsurf, JetBrains Junie — [dev.to guide](https://dev.to/serenitiesai/ai-agent-skills-guide-2026-build-skills-for-16-ai-tools-1jea) (secondary, not fetched)
- Agent Plugins 1.0 (Aug 2026): vendor-neutral packaging of skills + MCP servers into portable plugins, adopted by Amazon, Microsoft, OpenAI, Vercel, Cursor; compatible clients listed include VS Code, Cursor, Copilot, ChatGPT/Codex, Kiro — [Visual Studio Magazine](https://visualstudiomagazine.com/articles/2026/08/06/vs-code-agent-plugins-go-cross-client-with-new-open-standard.aspx?p=1), [The Next Web](https://thenextweb.com/news/openai-agent-plugins-open-standard-skills-mcp) (search snippets only; The New Stack returned 403)
- Claude Code accepts but does not act on `license` / `compatibility` — [Claude Code skills docs](https://code.claude.com/docs/en/skills)

### Inferences
- For a repo sharing skills with Codex: stay within the spec subset in frontmatter (name/description ≤1,024), put Claude-only fields (`context`, `hooks`, `shell`, `when_to_use`) knowing Codex ignores them, and consider adding `agents/openai.yaml` for skills that should be manual-only in Codex (equivalent of `disable-model-invocation`).
- Verify the installer targets `$HOME/.agents/skills` for Codex (the docs no longer list `~/.codex/skills`); the `harness` skill could check this drift.
- Running `skills-ref validate` over `claude/skills` in CI is a cheap portability lint (e.g. `name` must match dir name).

### Gaps
- Agent Plugins 1.0 details (manifest layout, relation to `.claude-plugin/marketplace.json`) not confirmed from a primary source.
- Gemini CLI / Cursor / Copilot exact skill paths and frontmatter support not verified from their own docs.

## Q5. Anti-patterns: too many skills, context bloat, overlapping descriptions

### Takeaway
Every listed skill costs context each turn; above the ~1% listing budget Claude Code drops descriptions of least-used skills (keeping only names), which silently kills triggering. Prune with /skill-doctor, demote rarely used skills to manual/name-only, keep the key use case first, and avoid overlapping skills competing for the same requests.

### Cited Findings
- Listing budget scales at 1% of the model's context window; on overflow, descriptions are dropped starting with least-invoked skills (names always listed); per-entry cap 1,536 chars (configurable `skillListingMaxDescChars`); raise via `skillListingBudgetFraction` (e.g. 0.02) or `SLASH_COMMAND_TOOL_CHAR_BUDGET`; demote via `skillOverrides` `"name-only"`; overflow warning in `--debug` log — [Claude Code skills docs](https://code.claude.com/docs/en/skills)
- Microsoft (2026-06-10, "Stop skillmaxxing"): 50 skills × ~200 tokens ≈ 10,000 tokens before any request; auto-invocation degrades at scale, overlapping skills (e.g. API auth vs OAuth setup) compete; use `disable-model-invocation: true` for manual skills (Copilot and Claude Code support it); in VS Code convert instruction-only skills to `.prompt.md`; keep as skills only gaps the model can't handle from training; "The best skill setup is the smallest one that produces lift" — [Microsoft dev blog](https://developer.microsoft.com/blog/stop-skillmaxxing-save-your-tokens/)
- Practitioner reports of descriptions being removed entirely under budget pressure (Claude knows a skill exists but not what it does) — [dev.to rulestack](https://dev.to/rulestack/too-many-claude-code-skills-how-the-listing-budget-decides-which-descriptions-claude-sees-4a6m); Japanese write-up — [Classmethod](https://dev.classmethod.jp/ja/articles/claude-code-skill-context-budget/) (both secondary, not fetched)
- "Your code style skill is making Claude worse": always-loaded AGENTS.md beat skills on API-knowledge tasks in a Vercel-attributed A/B (100% vs 79%/56%) — [Substack](https://varunbhanot.substack.com/p/your-code-style-skill-is-making-claude) (unverified)
- Official: avoid offering too many options inside a skill; avoid deep reference chains; avoid vague descriptions; the body is "a recurring token cost" once invoked — [Skill authoring best practices](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices), [Claude Code skills docs](https://code.claude.com/docs/en/skills)
- Feature request (not shipped) for activation triggers in frontmatter so descriptions load only when context matches — [anthropics/claude-code#43816](https://github.com/anthropics/claude-code/issues/43816) (from search snippet)
- skill-creator evals can show a capability-uplift skill is obsolete when the base model passes without it — [Claude blog](https://claude.com/blog/improving-skill-creator-test-measure-and-refine-agent-skills)

### Inferences
- This environment lists many plugin/system skills (anthropic-skills:*, orca, artifact-*, etc.) alongside the 6 dotfiles skills; the long Japanese descriptions (several hundred chars each) could get dropped if the listing overflows. Worth running `/doctor` and `/skill-doctor` periodically and adding a check to the `harness` skill.
- Re-run evals after each model release and retire skills whose with/without Δ ≈ 0 (applies to e.g. verify-before-done/root-cause-debug if new models already behave that way; hooks keep the hard guarantees).
- Facts the agent needs every turn (conventions) belong in AGENTS.md/CLAUDE.md, not in skills; procedures invoked occasionally belong in skills.

### Gaps
- No rigorous public benchmark on overlapping-description confusion was found.
- Exact listing budget in characters for a 1M-context model vs 200k not computed from an official table.
