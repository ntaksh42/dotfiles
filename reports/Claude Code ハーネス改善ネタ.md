# 既存 hook の堅牢化から dotfiles を改善する

E:\dotfiles で最初に手を付けるべきなのは、新機能の追加より、いまある 4 つの hook と settings テンプレートを、ここ数か月で入った Claude Code の仕組みに合わせて固めることだ。具体的には、hook の登録を shell form（`node "path"`）から exec form（`command` + `args`）に変え、`onFailure` を明示する。PowerShell ツール向けの ask・deny ルールを足し、auto mode の classifier を素通りする広い `Bash(xxx:*)` allow を見直す。この 3 点は Windows で hook が黙って動かない問題と、破壊的コマンドが確認なしで通る問題に直接効き、作業量も小さい。次の段階は計測と配布の整備で、`/skill-doctor` と `claude plugin eval` で skill の発火と効果を測り、ZIP 展開による plugin 導入をやめて GitHub ソースのマーケットプレイスに切り替える。MCP は足しすぎないのが現時点の正解で、Azure DevOps のリモート MCP はまだ Claude Code に対応していない。Codex CLI は hook が GA になり 12 イベントを持つので、reply-check・verify-check・jp-deslop-check を共通の入力アダプタ経由で両方に登録する余地がある。以下では領域ごとに根拠を示し、最後に優先度付きの一覧と、このリポジトリで確かめた事実と未確認の点を分けて書く。

## 優先度付きの改善候補 21 件

優先度は「効果の大きさ」と「このリポジトリでの作業量」で付けた。P1 は数時間以内に終わり、事故や無効化を防ぐもの。P2 は効果がはっきりしているが設計判断を伴うもの。P3 は様子を見てよいもの。

| 優先度 | 領域 | 改善候補 | 対象ファイル |
|---|---|---|---|
| P1 | hooks | 4 つの hook を exec form（`"command": "node", "args": [...]`）で登録し直す | `tools/Install-*Hook*.ps1`, `Install-LiteHooks.ps1` |
| P1 | hooks | ゲート系（jp-deslop-check, verify-check）に `onFailure` を明示する | 同上 |
| P1 | permissions | `PowerShell(git reset --hard *)` など PowerShell ツール用の ask・deny を足す | `claude/settings.template.json` |
| P1 | permissions | 書き込み系の広い allow（`gh:*`, `git checkout:*`, `git reset:*` など）を削るか `autoMode.classifyAllShell` を有効にする | 同上 |
| P1 | hooks | Bash・PowerShell の破壊的コマンドと秘密ファイル読み取りを止める PreToolUse ガードを足す | `claude/hooks/` 新規 |
| P1 | settings | 冗長になった `ENABLE_TOOL_SEARCH=true` のユーザー環境変数設定を消す | `claude/install.ps1` |
| P2 | hooks | `SessionStart(compact)` で報告ルールや作業中の文脈を再注入する | `claude/hooks/` 新規 |
| P2 | permissions | `autoMode.environment` に GitHub の自分の組織と Azure DevOps 組織を書く（`/auto-mode-setup` で下書き） | user settings |
| P2 | settings | worker 起動時に `denyInsteadOfPrompting` と `--strict-mcp-config` を渡す | orchestration 側の起動引数 |
| P2 | plugins | ZIP 展開をやめ、GitHub ソース（`--sparse`）のマーケットプレイスに切り替える | `devtools-catalog.ps1` |
| P2 | plugins | `Test-ClaudeMods.ps1` に `validate --strict` を足し、リリースに `claude plugin tag` を使う | `tools/Test-ClaudeMods.ps1` |
| P2 | skills | `/skill-doctor` と `/doctor` で listing 予算と未使用 skill を棚卸しする | 運用 |
| P2 | skills | 6 skill に should-trigger / near-miss の eval を作る（WSL2 か shell なしで実行） | `claude/skills/*/evals` |
| P2 | cross | 共通 hook を `~/.codex/hooks.json` にも登録する入力アダプタを作る | `claude/hooks/`, installer |
| P2 | cross | harness skill に Codex の非推奨設定の検出を足す | `claude/skills/harness` |
| P3 | subagents | 読み取り専用レビュアー agent（`tools: Read, Grep, Glob`, `model: sonnet`）を plugin の `agents/` に置く | `claude/mods/dotfiles/agents` |
| P3 | subagents | `agent.spawn` mod hook で Explore やレビュアーのモデルを一括で下げる | mods |
| P3 | MCP | MCP の単一ソース（`claude/mcp/servers.json`）から Claude と Codex の両方へ書き出す | 新規 installer |
| P3 | MCP | Azure DevOps はローカル MCP か `az` CLI + skill で運用し、リモート MCP の Claude Code 対応を待つ | 運用 |
| P3 | settings | statusline に `prompt_cache` と `rate_limits` を出す。`outputStyle: "Concise"` を試す | template |
| P3 | workflows | plan-and-delegate の実装と査読のループを saved workflow にする | `~/.claude/workflows/` |

## Windows の hook は登録方式と失敗時の扱いで信頼性が決まる

このセッションで installer を確かめたところ、`Install-ReplyCheckHook.ps1`、`Install-VerifyCheckHook.ps1`、`Install-JpDeslopHook.ps1`、`Install-LiteHooks.ps1` はどれも `'node "{0}"'` という shell form の文字列で hook を登録しており、`onFailure` は指定していない。Claude Code の command hook は、Git Bash があれば Git Bash、なければ PowerShell で文字列を解釈する。`args` を付けると **exec form になり、シェルを介さず実行ファイルを直接起動するのでクォートの問題が消える**（[Hooks reference](https://code.claude.com/docs/en/hooks)）。Node はもともと `.exe` なので、exec form の制約（`.cmd` シムは動かない）にもかからない。Windows ではプロファイルの `echo` が JSON より先に stdout に出ると hook の出力がエラーなしで無視される、`${CLAUDE_PLUGIN_ROOT}` がバックスラッシュのパスになって plugin hook が失敗する、といった報告があり（[Hooks guide](https://code.claude.com/docs/en/hooks-guide)、[anthropics/claude-code#21878](https://github.com/anthropics/claude-code/issues/21878)）、exec form にすればこれらの経路を通らなくなる。

失敗時の扱いも決めておく必要がある。**Git Bash がない環境の PreToolUse では、終了コード 0 か 2 以外は判定ではなく失敗として扱われ、`onFailure`（`continue` か `block`、v2.1.295 以上）で結果が変わる**（[Hooks reference](https://code.claude.com/docs/en/hooks)）。jp-deslop-check が Node の例外で落ちたとき、書き込みを止めたいなら `block`、作業を止めたくないなら `continue` を明示する。v2.1.326 から hook の失敗は赤字で理由付きで表示されるようになったので（[CHANGELOG](https://raw.githubusercontent.com/anthropics/claude-code/main/CHANGELOG.md)）、`continue` を選んでも失敗には気づける。なお reply-check.mjs と verify-check.mjs は、すでに公式が勧める `last_assistant_message` と `stop_hook_active` を参照していることを grep で確かめたので、Stop hook のループ対策は追加不要だ。Stop hook は 8 回連続で block すると強制的に終了する安全弁もある（[Hooks guide](https://code.claude.com/docs/en/hooks-guide)）。

新しく足す hook で効果が大きいのは安全ガードだ。PreToolUse で `rm -rf`、`Remove-Item -Recurse`、main への `git push --force`、`git reset --hard` を止め、`.env`・`*.pem`・`credentials*` の読み取りも止める。**hook の `deny` は `bypassPermissions` でも有効**なので（[Hooks guide](https://code.claude.com/docs/en/hooks-guide)）、permission ルールより確実に効く。`if: "PowerShell(Remove-Item *)"` のように絞れば Node の起動回数も減る。karanb192/claude-code-hooks の `guard-pack` は 7 種類のガードを 1 つの Node プロセスで動かしており、Windows で毎回 Node を起動するコストを抑える設計として参考になる（[karanb192 README](https://raw.githubusercontent.com/karanb192/claude-code-hooks/HEAD/README.md)）。同じ理由で、reply-check の UserPromptSubmit と PostToolUse の注入も毎ターン Node を起動しているので、matcher で絞るか統合する余地がある。ただし Windows での Node 起動時間の公式な計測値は見つからなかった。

次に効くのは compaction 対策で、公式ガイドは `SessionStart` の `matcher: "compact"` で規約や直近の作業を再注入する例を載せている（[Hooks guide](https://code.claude.com/docs/en/hooks-guide)）。compaction 後に戻る skill 本文は 1 skill あたり先頭 5,000 トークン、合計 25,000 トークンまでなので（[Context window](https://code.claude.com/docs/en/context-window)）、report-to-user のような長い SKILL.md は重要な指示を冒頭に置く。ほかに、v2.1.332 で入った `PreSkillShellCommand` は第三者 skill の `` !`cmd` `` を検査でき、`PreModelSwitch` は `estimated_cache_write_usd` を見てキャッシュを作り直すモデル切り替えに警告を出せる（[Hooks reference](https://code.claude.com/docs/en/hooks)）。どちらも第三者 skill を入れる頻度やモデル切り替えの頻度しだいなので P3 以下でよい。

## auto mode の下では広い allow が確認を素通りさせる

settings テンプレートは `defaultMode: auto` で、`Bash(<cmd>:*)` 形式の allow が約 70 件ある。**auto mode では `Bash(*)` のような全許可は無効になるが、`Bash(npm test)` のような狭いルールは classifier より先に判定されるため、想定外の破壊的な引数もそのまま通る**（[Auto mode config](https://code.claude.com/docs/en/auto-mode-config)）。調査メモは、`gh:*` が `gh repo delete` を、`git checkout:*` が `git checkout -- .` を通しうると推定している。対策は 2 つあり、読み取り系の allow だけを残して書き込み系を classifier に任せるか、`autoMode.classifyAllShell: true` で allow ルール自体を止めるかだ。後者は全コマンドが classifier にかかるぶん遅くなる。設計の単純さを取るなら前者、ルール保守をやめたいなら後者が向く。

もう 1 つの穴は PowerShell だ。このユーザーの主なシェルは PowerShell なのに、テンプレートの ask と deny は Bash の形式しかない。`Bash(git reset --hard:*)` の ask は **PowerShell ツール経由の `git reset --hard` には効かない**ので、`PowerShell(git reset --hard *)` などを併記する。PowerShell ルールはエイリアスをコマンドレット名にそろえ、AST を `|` や `;` で分けて個別に判定する（[Permissions](https://code.claude.com/docs/en/permissions)）。`:*` 形式が非推奨かどうかは確認できなかったが、現行 docs の例は ` *` 形式で書かれている。

誤ブロックを減らす側では、`autoMode.environment` に信頼する組織やドメインを書く。既定で classifier が信頼するのは作業ディレクトリとその remote だけで、`/auto-mode-setup`（Windows ネイティブは v2.1.233 以上）が設定とセッション履歴から下書きを作る（[Auto mode config](https://code.claude.com/docs/en/auto-mode-config)）。`autoMode` は user 設定か managed 設定にしか書けないので、テンプレート側に置く。逆に、auto mode は作業中リポジトリへの push を既定ブランチでも確認なしで通すので、人の確認を残したいなら `Bash(git push *)` を ask に入れ、`git -C <dir> push` まで止めたいなら hook を使う（同上）。Windows ネイティブでは sandbox が使えないので（[Sandboxing](https://code.claude.com/docs/en/sandboxing)）、この環境で確認を減らす手段は auto mode の調整に限られる。

Orca の worker や `claude -p` のような無人実行には、`--settings '{"permissions":{"denyInsteadOfPrompting":true}}'`（v2.1.319 以上）を渡すと確認待ちで止まらず拒否で進む（[Settings reference](https://code.claude.com/docs/en/settings-reference)）。`claude -p` は**プロジェクトの `.mcp.json` を確認なしで読み込む**ので（[MCP docs](https://code.claude.com/docs/en/mcp)）、他人のリポジトリで worker を動かすなら `--strict-mcp-config` も付ける。

小さな整理も 2 つある。`claude/install.ps1` はユーザー環境変数 `ENABLE_TOOL_SEARCH=true` を設定しているが、**tool search は現在の既定で有効**なので不要になり、Windows のユーザー環境変数に置くと Codex など他のプロセスにも漏れる（[MCP docs](https://code.claude.com/docs/en/mcp)）。また `includeCoAuthoredBy` は非推奨になり `attribution.commit` / `attribution.pr` に置き換わった（[Settings reference](https://code.claude.com/docs/en/settings-reference)）。statusline の stdin には `prompt_cache.hit_ratio`、`rate_limits.five_hour.used_percentage` が入るようになったので費用監視に使えるが（[Statusline](https://code.claude.com/docs/en/statusline)）、ccstatusline 2.2.32 がこれらに対応しているかは確認していない。組み込みの `Concise` output style（v2.1.237 以上）は reply-check が止める回数を減らせる可能性があるが、効果は検証されていない（[Output styles](https://code.claude.com/docs/en/output-styles)）。

## skill と plugin は数を増やす前に発火率と配布経路を測る

skill の説明は、コンテキストの約 1% の listing 予算を全 skill で分け合う。**予算を超えると、使用頻度の低い skill から説明が落ちて名前だけになり、自動で発火しなくなる**（[Claude Code skills docs](https://code.claude.com/docs/en/skills)）。この環境には anthropic-skills、Orca、artifact 系など多数の skill が並んでおり、dotfiles の 6 skill は日本語の長い説明を持つので、溢れたときに不利になりうる。`/doctor` で listing の消費量を、`/skill-doctor`（v2.1.252 以上）で skill ごとのコストと使用頻度を見て（[ClaudeLog FAQ](https://claudelog.com/faqs/what-is-skill-doctor-in-claude-code/)）、必要なら `skillListingBudgetFraction` を上げるか、手動でしか使わない skill を `skillOverrides` で name-only にする。Microsoft も 50 skill で約 10,000 トークンを消費し、説明が重なる skill は互いに競合すると書いている（[Microsoft dev blog](https://developer.microsoft.com/blog/stop-skillmaxxing-save-your-tokens/)）。Codex と共有する skill は、Agent Skills 仕様の上限である description 1,024 文字に収めておく（[Agent Skills specification](https://agentskills.io/specification)）。

発火を測る道具は 2 つある。skill-creator は `evals/evals.json` を使い、skill あり・なしの比較や description の最適化まで行う（[Claude blog](https://claude.com/blog/improving-skill-creator-test-measure-and-refine-agent-skills)）。`claude plugin eval`（v2.1.269 以上）は CLI で動き、各ケースを plugin あり・なしで 3 回ずつ実行して差分 Δ を出し、CI の終了コードも返す。**skills ディレクトリそのものを対象にできる**ので、plugin 化していない `claude/skills` にも使える（[Plugin evals docs](https://code.claude.com/docs/en/plugin-evals)）。ただし 2 つの形式は互いのファイルを読まない。また **Bash や PowerShell を許可するケースは OS の sandbox を要求し、Windows ネイティブでは WSL2 が必要**になる（[Plugin evals docs](https://code.claude.com/docs/en/plugin-evals.md)）。最初は shell を許可しないケースだけで、skill ごとに自然な言い回しの should-trigger 3〜5 件と near-miss 2 件を日本語で用意するのが安上がりだ。Δ がほぼ 0 の skill は、新しいモデルでは不要になっている可能性があり、hook で強制している部分を残して整理できる（[Claude blog](https://claude.com/blog/improving-skill-creator-test-measure-and-refine-agent-skills)）。

plugin の配布経路には見落としがある。`version` は**ローカルパスから追加したマーケットプレイスの plugin を固定しない**（[Plugin manifest reference](https://code.claude.com/docs/en/plugins-reference)）。現在の Install-DevTools は GitHub の main の ZIP をローカルに展開して登録しているので、AGENTS.md の「plugin を変えたら version を上げる」という規約は、Claude Code の更新の仕組みの上では意味を持っていない可能性が高い。マーケットプレイスは `owner/repo` や `--sparse` 付きの GitHub ソースを受け付けるので（[Plugin CLI reference](https://code.claude.com/docs/en/plugins/cli-reference.md)）、切り替えれば `marketplace update` と自動更新が使える。ZIP を選んだ理由（git clone を避けたい等）は確認できていないので、切り替え前にそこを確かめる。あわせて、`claude plugin validate --strict` を `Test-ClaudeMods.ps1` に足し、`claude plugin tag --push` で plugin.json とマーケットプレイスの version の一致を道具で検査できる（同上）。mod の状態やキャッシュは、更新のたびに変わる `${CLAUDE_PLUGIN_ROOT}` ではなく、更新をまたいで残る `${CLAUDE_PLUGIN_DATA}` に置く（[Plugin manifest reference](https://code.claude.com/docs/en/plugins-reference)）。

subagent まわりでは、plugin の `agents/` に読み取り専用レビュアーを置く案がある。**plugin が配る agent では `permissionMode`・`hooks`・`mcpServers` が無視される**ので、制限は `tools` と `disallowedTools` で書く（[Sub-agents docs](https://code.claude.com/docs/en/sub-agents)）。AGENTS.md の「機械的な変更は Sonnet に」という規則は、いまは文章で頼んでいるだけだが、agent ごとの `model:` 指定か mod の `agent.spawn` hook を使えばコードで強制できる（[Agent teams docs](https://code.claude.com/docs/en/agent-teams)）。plan-and-delegate の実装と査読のループは、決定的で再開可能な saved workflow（`~/.claude/workflows/`）に移せる（[Workflows docs](https://code.claude.com/docs/en/workflows.md)）。agent teams は実験的機能で、有効にすると名前を付けた subagent が勝手に teammate として起動するので、テンプレートでは有効にしないほうがよい（[Agent teams docs](https://code.claude.com/docs/en/agent-teams)）。obra/superpowers は verification-before-completion や systematic-debugging など、このリポジトリの skill と目的が重なる skill を多く持つ（[obra/superpowers](https://github.com/obra/superpowers)）。丸ごと入れると発火が競合するので、2 段階レビュー（仕様適合の確認、次にコード品質）のような個別の手法だけを取り込むほうが合う。

## MCP は足すより絞り、Azure DevOps はまだ CLI で回す

tool search が既定で有効になり、起動時に読み込まれるのはツール名とサーバーの instructions だけになった。出力は 25,000 トークンが上限で、超えた分や 50,000 文字を超えるテキストはファイルに保存される（[MCP docs](https://code.claude.com/docs/en/mcp)）。そのためサーバーを足すコストは下がったが、推奨は相変わらず少数精鋭だ。このリポジトリは現在 MCP 設定を管理していない。足す価値が最も高いのは Context7 や Microsoft Learn のようなドキュメント検索 MCP 1 つで、tool search が遅延読み込みするのでコンテキストの消費はほぼない（[Bito](https://bito.ai/ai-tools/claude-code-mcp-servers/)）。

Azure DevOps は判断が分かれる。**Azure DevOps リモート MCP サーバーは 2026-08-05 に GA になったが、Claude Code と Claude Desktop には対応していない**。Entra 側が DCR か CIMD に対応するのを待っている状態だ（[Azure DevOps blog](https://devblogs.microsoft.com/devops/azure-devops-remote-mcp-server-ga/)）。当面はローカルの Azure DevOps MCP か、すでに使っている `az repos` / `az devops` を skill でまとめる運用が現実的だ。GitHub も `gh` CLI で足りる。ブラウザ操作は Playwright の公式 docs 自身がコーディングエージェントには MCP より CLI と skill を勧めている（[Playwright agent CLI](https://playwright.dev/agent-cli/introduction)）。トークン削減の効果は「40 倍」とする報告と「ほぼ同じ」とする報告があり（[TO THE NEW](https://www.tothenew.com/insights/article/hidden-cost-agentic-qa-how-playwright-cli-reduced-ai-token-usage-40x)、[Checkly](https://www.checklyhq.com/blog/mcp-vs-cli-token-efficiency/)）、決め手は節約量より、Claude in Chrome とログイン済みのセッションをすでに持っている点にある。

MCP を足すなら、Claude と Codex の両方に同じ設定を配る仕組みが要る。Claude は JSON（`~/.claude.json`、`.mcp.json`）、Codex は TOML（`[mcp_servers.<name>]`）で、共通形式はない（[MCP docs](https://code.claude.com/docs/en/mcp)、[Codex MCP docs](https://learn.chatgpt.com/docs/extend/mcp?surface=cli)）。CLAUDE.global.md を 2 か所に配るのと同じ発想で、`claude/mcp/servers.json` を正とし、installer が `claude mcp add-json --scope user` と Codex の `config.toml` 書き込みを行う形がこのリポジトリの流儀に合う。Codex には tool search に当たる遅延読み込みがないので、`enabled_tools` で使うツールを絞る。Windows では `npx` 経由の stdio サーバーは起動が遅いので、グローバルに入れて実行ファイルを直接指す。秘密情報は環境変数参照か OAuth にし、`claude mcp remove` はトークンを失効させないので先に `claude mcp logout` を実行する（[MCP docs](https://code.claude.com/docs/en/mcp)）。

## Codex は 12 イベントの hook を持ち、共通ガードを両方に登録できる

Codex CLI（0.172.0, 2026-11-24）は hook が 2026-05-14 に GA になり、SessionStart、UserPromptSubmit、PreToolUse、PermissionRequest、PostToolUse、PreCompact、PostCompact、SubagentStart、SubagentStop、Stop、SessionEnd、Interrupt の 12 イベントを持つ（[Blake Crosley](https://blakecrosley.com/blog/codex-hooks-make-the-harness-real)）。Stop は理由をプロンプトとして返して続行させられ、PreToolUse は `apply_patch|Edit|Write` に一致させられる。したがって reply-check と verify-check は Codex の Stop に、jp-deslop-check は Codex の PreToolUse にそのまま対応先がある。入力 JSON のフィールドは両者で違うので、各 hook の先頭に小さな入力アダプタを置き、`~/.claude/settings.json` と `~/.codex/hooks.json` の両方に登録する。注意点は 2 つある。**Codex の hook は定義のハッシュで信頼を管理し、編集するたびに `/hooks` で再承認が要る**。また `codex exec` は未承認の hook を警告なしに飛ばす（同上）。無人の `codex exec` で効いていると思っていた hook が動いていない、という事態を防ぐ点検が要る。

このリポジトリの harness skill はすでに doctor、指示ファイル、skills、subagents、hooks、managed policy を比べている。足すべきなのは、最近の Codex の変更で無効になった設定の検出だ。0.134 以降は `config.toml` の `[profiles.*]` テーブルが読まれず、0.149 以降は `approval_policy = "untrusted"` がエラーになる。`features.codex_hooks` は `features.hooks` に、`features.multi_agent` は `agents.enabled` に置き換わった（[Codex Advanced Configuration](https://developers.openai.com/codex/config-advanced)、[Codex changelog](https://learn.chatgpt.com/docs/changelog)）。`~/.codex` に `AGENTS.override.md` が残っていると、配置した AGENTS.md より優先される（[Codex AGENTS.md guide](https://developers.openai.com/codex/guides/agents-md)）。Codex の skill は `~/.agents/skills` から読まれ、`~/.claude/skills` は見ない（[Codex build skills](https://learn.chatgpt.com/docs/build-skills)）。http・prompt・agent 型や async の Claude hook は Codex に移せないので、それも一覧に出すとよい。

同期の道具として rulesync は rules・MCP・skills・hooks・permissions を多数のハーネスへ生成でき（[rulesync README](https://raw.githubusercontent.com/dyoshikawa/rulesync/main/README.md)）、Codex 組み込みの `migrate-to-codex` は一方向の取り込みだけだ（[Daniel Vaughan](https://codex.danielvaughan.com/2026/05/13/codex-cli-agent-migration-system-import-claude-code-sessions-skills-config/)）。このリポジトリはすでに独自 installer と GitHub main との照合（`Test-DotfilesDeployment`）を持っているので、乗り換えるより、Ruler の「生成してから差分を CI で確かめる」手法（[Ruler docs](https://docsearch.algolia.com/mcp/docs/repo/intellectronica/ruler)）だけ取り入れるほうが移行コストは小さい。他のハーネスから借りられる考え方としては、Amp の oracle（強いモデルに 2 つ目の意見を聞く道具。Claude から `codex exec` を読み取り専用で呼ぶ形で再現できる）と、compaction の代わりに要約を書いて新しいスレッドを始める `/handoff` がある（[Amp manual](https://ampcode.com/manual)）。

Claude Code 側の指示ファイルにも 1 つ注意がある。Claude Code は v2.1.277 から AGENTS.md を直接読むが、既定では作業ディレクトリかその上位に CLAUDE.md があると AGENTS.md は読まれない（[Memory](https://code.claude.com/docs/en/memory)）。E:\dotfiles は現在 AGENTS.md だけを置いているので問題ないが、将来プロジェクト直下に CLAUDE.md を足すなら、`@AGENTS.md` と書いて取り込む。Windows では symlink より `@import` が勧められている（同上）。

## このセッションで確かめた事実と未確認の点

リポジトリで直接確かめたのは次の点だ。4 つの hook installer は `node "<path>"` の shell form で登録し、`onFailure` を付けていない。`claude/install.ps1` の 36〜43 行目は `ENABLE_TOOL_SEARCH` を設定している。`settings.template.json` は `defaultMode: auto` である。reply-check.mjs と verify-check.mjs は `last_assistant_message` と `stop_hook_active` を参照している。`claude/skills` には 6 skill があり、`claude/mods/dotfiles` には `agents/` も `workflows/` もない。`CLAUDE.global.md` は 16 行で、公式の目安 200 行を大きく下回る。

確かめていない点も多い。手元の Claude Code のバージョンは確認しておらず、v2.1.3xx の機能（`onFailure`、`PreSkillShellCommand`、`denyInsteadOfPrompting` など）が使えるかは実行環境次第だ。Windows で PreToolUse が発火しないという過去の報告（[claudeissues #88896](https://claudeissues.com/issue/88896-pretooluse-hooks-never-fire-on-windows-v2-1-240)）が現行版で直っているかは分からない。ZIP 導入を選んだ理由、ccstatusline の新フィールド対応、Concise output style の効果、skill 発火率の改善幅も検証していない。skill 発火率を SessionStart hook で 15% から 62% に上げたという数値は検索結果の抜粋でしか見られず、本文で根拠に使わなかった。この環境は orca の claude-profiles という別ホームで動いているように見えるため、installer が書き込む `~/.claude/settings.json` と実際に読まれる設定ファイルが一致しているかも、最初に `/status` の Setting sources で確かめる価値がある。

## Conclusion

ここ半年の Claude Code の変化は、機能が増えたことより、設定の書き方しだいで「効いていると思っていたものが効いていない」状態が生まれやすくなったことの方が、このリポジトリには影響が大きい。shell form の hook、PowerShell ツールに届かない Bash 形式のルール、auto mode の classifier を通らない狭い allow、ローカルパスのマーケットプレイスで意味を持たない `version`、listing 予算からあふれた skill 説明、`codex exec` で警告なしに飛ばされる未承認 hook は、どれもエラーを出さずに機能だけを失う。このリポジトリは「守らせたいルールは hook で強制する」という方針をすでに持っているので、次の一手はルールを足すことより、そのルールが実際に発火しているかを計測で確かめる仕組みを作ることだ。

具体的には、P1 の 6 件を 1 つの PR で片付けたうえで、`/skill-doctor`、`claude plugin eval`、hook の発火ログ（`InstructionsLoaded` や `PermissionDenied` の記録）を harness skill の点検項目に組み込むとよい。そうすれば、Claude Code と Codex の版が上がるたびに、どの強制が生きていてどれがエラーなしに止まったかを同じ手順で確かめられる。
