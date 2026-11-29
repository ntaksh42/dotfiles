# Claude Code settings / permissions・sandbox / context・memory / statusline・output styles / CLAUDE.md の改善ネタ（2026-11 時点）

調査日: 2026-11-26。一次情報は code.claude.com/docs（v2.1.3xx 系の記述）。docs に「Requires v2.1.xxx」とあるものはバージョンを併記した。リリース日そのものは確認していないため、「直近 6 か月」かどうかはバージョン番号の大小から推定している（v2.1.2xx 後半〜3xx を新しめとみなした）。

比較用に、このリポジトリの現状 `claude/settings.template.json`（2026-11-26 時点）は次のとおり: `model: opus`、`permissions.defaultMode: auto`、`Bash(<cmd>:*)` 形式の allow が約 70 件（`npm:*`、`gh:*`、`git reset:*`、`git checkout:*` などの広いルールを含む）、ask は `git reset --hard` と `git clean` の 2 件、deny は `.env`・鍵ファイルへの Read/Edit、`statusLine` は `npx -y ccstatusline@2.2.32`、`language: Japanese`、`alwaysThinkingEnabled: true`。PowerShell ツール用のルール、`autoMode`、`attribution`、`cleanupPeriodDays`、`outputStyle` はまだ設定していない。`CLAUDE.global.md` は 16 行。

## Q1. 直近に追加された settings・環境変数のうち、パワーユーザーが知っておくべきもの

### Takeaway
新しい permission 系のキー（`denyInsteadOfPrompting`、`blockWritesOutsideWorkingDirectories`、`autoMode.classifyAllShell`）、モデルと effort 系のキー（`maxEffortLevel`、`modelSettings`、`fallbackModel`）、compaction 系のキー（`autoCompactWindow`、`/autocompact`）が追加された。互換性を壊す変更も 2 件ある。`sandbox.autoAllowBashIfSandboxed` の既定値は v2.1.324 で `false` に変わった。`defaultMode: auto` と `bypassPermissions` は、v2.1.257 から project・local の設定ファイルでは効かない。

### Cited Findings
**設定ファイルの基本動作**
- 設定ファイルの優先順位は Managed > コマンドライン（`--settings`）> project local > shared project > user。`permissions.allow` のような配列は上書きされずにマージされる。例外は `fallbackModel`、`modelPicker`、`availableModels`、`modelSettings` — [Settings](https://code.claude.com/docs/en/settings)
- 設定ファイルは監視されており、`permissions` や `hooks` などの変更は再起動なしで反映される。`model`、`effortLevel`、`modelSettings` はセッション開始時に一度だけ読む — [Settings](https://code.claude.com/docs/en/settings)
- `/status` の `Setting sources` 行で、どの設定ファイルを読み込んだかを確認できる。却下された設定エントリの詳細は `claude doctor` で見る。`$schema`（json.schemastore.org）は最新の CLI より遅れることがあるので、新しいキーで警告が出ても誤りとは限らない — [Settings](https://code.claude.com/docs/en/settings)
- `claude --settings '<json>'` を使うと、ファイルを書き換えずにそのセッションだけで設定を試せる — [Settings](https://code.claude.com/docs/en/settings)
- `.claude/settings.local.json` は、v2.1.211 以降は git リポジトリのルートに置かれる。ただし Windows では従来どおり `.claude/settings.json` の隣に置かれる — [Settings](https://code.claude.com/docs/en/settings)

**permission 系のキー**
- `permissions.defaultMode` の値 `auto` と `bypassPermissions` は、project・local の設定ファイルでは効かない。user 設定、managed 設定、`--permission-mode` のいずれかで指定する（v2.1.257 から）— [Settings](https://code.claude.com/docs/en/settings), [Settings reference](https://code.claude.com/docs/en/settings-reference)
- `permissions.denyInsteadOfPrompting`（v2.1.319 以上、スコープは user・managed・`--settings`）: プロンプトを出す代わりに拒否するので、無人のセッションが止まらずに進む — [Settings reference](https://code.claude.com/docs/en/settings-reference)
- `permissions.blockReadsOutsideWorkingDirectories`（v2.1.257 以上）と `permissions.blockWritesOutsideWorkingDirectories`（v2.1.314 以上）: どのモードでも、作業ディレクトリの外への読み書きを拒否する。どのスコープでも `true` が優先される — [Settings reference](https://code.claude.com/docs/en/settings-reference)
- `permissions.defaultMode` に `manual` が追加された（`default` の別名）。ほかに `acceptEdits`、`plan`、`auto`、`dontAsk`、`bypassPermissions` がある — [Settings reference](https://code.claude.com/docs/en/settings-reference)
- `autoMode.classifyAllShell`（v2.1.193 以上）、`useAutoModeDuringPlan`（既定値 `true`）、`disableAutoMode`、`skipAutoPermissionPrompt` — [Settings reference](https://code.claude.com/docs/en/settings-reference)

**その他の新しいキー**
- `attribution.commit`、`attribution.pr`、`attribution.sessionUrl` が追加され、`includeCoAuthoredBy` は deprecated になった — [Settings reference](https://code.claude.com/docs/en/settings-reference)
- モデル・effort・キャッシュ系のキー: `maxEffortLevel`（v2.1.267 以上）、`modelSettings`（v2.1.251 以上）、`modelPicker`・`modelPricing`・`promptCacheTtl`・`subagentPromptCacheTtl`（いずれも v2.1.242 以上）、`fallbackModel`、`effortLevel` — [Settings reference](https://code.claude.com/docs/en/settings-reference)
- 表示・入力・保存系のキー: `autoCompactEnabled`、`autoCompactWindow`、`fileCheckpointingEnabled`、`respectGitignore`、`prefersReducedMotion`、`tui`（fullscreen と classic を切り替える）、`footerLinksRegexes`（会話中の ID をクリックできるリンクにする。user・managed）、`spinnerTipsEnabled`、`skillOverrides`、`disableAllHooks` — [Settings reference](https://code.claude.com/docs/en/settings-reference)

**環境変数**
- `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE`（1〜100。しきい値を下げる方向にしか効かない）、`BASH_DEFAULT_TIMEOUT_MS`（既定 120000）、`BASH_MAX_TIMEOUT_MS`（既定 600000）、`BASH_MAX_OUTPUT_LENGTH`（既定 30000、上限 150000。`bashOutputMaxChars` 設定があればそちらが優先）、`CLAUDE_CODE_MAX_OUTPUT_TOKENS`、`CLAUDE_CODE_DISABLE_AUTO_MEMORY`、`CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC`（値が空でなければ、`0` でも有効になる）、`CLAUDE_CODE_DISABLE_ALTERNATE_SCREEN`（classic レンダラにしてネイティブのスクロールバックを使う）、`CLAUDE_CODE_DISABLE_MOUSE` — [Env vars](https://code.claude.com/docs/en/env-vars)
- `CLAUDE_CODE_NEW_INIT=1` を設定すると、`/init` が対話式になり、CLAUDE.md・skills・hooks の提案を出す — [Memory](https://code.claude.com/docs/en/memory)
- 設定ファイルの `env` ブロックでは、`~` と `$HOME` は展開されない。`env` に書いても無視される変数がある（`CLAUDE_CODE_DISABLE_POWERSHELL_CMD_RM_DENY` など）ので、それらは起動するシェルで設定する — [Env vars](https://code.claude.com/docs/en/env-vars)

### Inferences
- template の `"$schema"` はすでに入っている。`attribution` はこのリポジトリのコミット規約（Co-Authored-By）と関わるので、明示しておくと Claude Code と Codex の挙動の差が減る。
- 長時間の無人実行や orchestration の worker には、`--settings '{"permissions":{"denyInsteadOfPrompting":true}}'` を渡すと、プロンプト待ちで止まらなくなる。
- `cleanupPeriodDays` は transcript と `/rewind` のスナップショット保存期間（既定で約 30 日）を決める（Q4 参照）。セッションログを分析に使うなら延ばすとよい。

### Gaps
- 各バージョンのリリース日は CHANGELOG を取得していないため確かめていない。「直近 6 か月」の判定は推定。
- settings reference は 46 万字あり、後半（`cleanupPeriodDays` の既定値の明記、`idleCompaction`、`promptCacheTtl` の詳細、worktree 系のキー）は読み切れていない。
- `Bash(git status:*)` のような `:*` 形式が deprecated かどうかは確認できなかった。現行 docs の例は `Bash(npm run test *)` のようにスペース区切りの `*` で書かれている。

## Q2. CLAUDE.md と memory のベストプラクティス（長さ、構造、.claude/rules、path-scoped rules、指示の肥大化を防ぐ方法）

### Takeaway
公式の目安は 1 ファイル 200 行未満で、指示は具体的かつ簡潔に書く。一部のファイルにだけ関係する指示は `paths:` 付きの rules に、手順は skill に移す。`@import` は整理には使えるが、コンテキストの消費量は減らない。auto memory は `MEMORY.md` の先頭 200 行または 25KB までしか読み込まれない。指示ファイルの矛盾や古い記述は `/doctor prompt-audit` で棚卸しできる。

### Cited Findings
**CLAUDE.md の長さと内容**
- 1 ファイル 200 行未満を目標にする。長いほどコンテキストを消費し、守られにくくなる。`@import` はファイルを整理するだけで、コンテキストの消費量は減らない。import 先も同時に読み込まれるため — [Memory](https://code.claude.com/docs/en/memory)
- 指示は具体的で簡潔なほど一貫して守られる。CLAUDE.md は強制力のある設定ではない。確実に止めたい操作は PreToolUse hook で止める — [Memory](https://code.claude.com/docs/en/memory)
- CLAUDE.md には、毎セッション必要な事実（ビルドコマンド、規約、構成）だけを置く。複数ステップの手順や一部にしか関係しない指示は、skill か path-scoped rule に移す — [Memory](https://code.claude.com/docs/en/memory)
- 矛盾する指示があると、Claude はどちらかを恣意的に選ぶことがある。`/doctor prompt-audit`（v2.1.283 以上）は、CLAUDE.md・AGENTS.md・rules・skills・output styles を監査する。バンドルされた `/claude-api` skill を使うので、`disableBundledSkills` を設定していると動かない — [Memory](https://code.claude.com/docs/en/memory)
- `@path` の import は、相対パスなら import 元のファイルから解決する。再帰の深さは最大 4 段 — [Memory](https://code.claude.com/docs/en/memory)

**.claude/rules**
- `.claude/rules/*.md` はサブディレクトリまで再帰的に探される。`paths:` frontmatter のない rule は起動時に読み込まれる。`paths:`（YAML のリストかカンマ区切り）を付けると、該当するファイルを扱うときだけ読み込まれる — [Memory](https://code.claude.com/docs/en/memory)
- `~/.claude/rules/` に置いた rule は全プロジェクトに適用され、承認ダイアログなしで読み込まれる。`.claude/rules` 内の symlink の先が作業ディレクトリの外にある場合は、外部 import として扱われて承認が必要になる。UNC のネットワークパスへの symlink は読み込まれない（`\\wsl$` は対象外）— [Memory](https://code.claude.com/docs/en/memory)
- `claudeMdExcludes` で、関係ない CLAUDE.md や rules を glob で除外できる。配列はスコープ間でマージされる — [Memory](https://code.claude.com/docs/en/memory)

**AGENTS.md の扱い**
- Claude Code は v2.1.277 以降、AGENTS.md を直接読む。既定値 `claude-md-or-agents-md` では、作業ディレクトリかその上位に CLAUDE.md か CLAUDE.local.md があると、AGENTS.md は読まれない。両方を読ませるには、`~/.claude/settings.json` の `pluginConfigs["cc-plugin-agents-md@builtin"].options.instructionFiles` に `"claude-md-and-agents-md"` を設定する（v2.1.285 より前の ID は `agents-md@builtin`）。`~/.claude/CLAUDE.md` は、AGENTS.md を読むかどうかの判定に数えられない — [Memory](https://code.claude.com/docs/en/memory)
- Windows では、CLAUDE.md を symlink にせず `@AGENTS.md` で import するよう docs が勧めている。symlink の作成には管理者権限か開発者モードが必要で、`core.symlinks` が無効だと 1 行のテキストファイルとしてチェックアウトされる — [Memory](https://code.claude.com/docs/en/memory)

**auto memory**
- 種類は user、feedback、project、reference の 4 つ（frontmatter の `type`）。保存先は `~/.claude/projects/<project>/memory/` で、`<project>` は git リポジトリ単位なので worktree 間で共有される。`autoMemoryDirectory` で保存先を変えられる。`autoMemoryEnabled: false` か `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1` で無効にできる — [Memory](https://code.claude.com/docs/en/memory)
- 起動時に読み込まれるのは `MEMORY.md` の先頭 200 行または 25KB まで。上限に近づくと、Claude Code が Claude に「1 行 1 エントリ、詳細はトピックファイルへ、古いエントリは統合・削除」と促す。トピックファイルは必要になったときに読まれる。memory ファイルは `cleanupPeriodDays` による削除の対象外 — [Memory](https://code.claude.com/docs/en/memory)

**compaction と /context**
- compaction 後に読み直されるもの: プロジェクトルートの CLAUDE.md、`paths:` のない rules、auto memory、skill の説明（v2.1.304 以上）、plan mode の計画。`paths:` 付きの rule と入れ子の CLAUDE.md は要約されて消え、該当ファイルに触れたときに読み直される。呼び出した skill の本文は skill ごとに 5,000 トークン、合計 25,000 トークンまで戻され、先頭から切り詰められる — [Context window](https://code.claude.com/docs/en/context-window)
- `/context` でコンテキストの内訳（Memory files を含む）を確認できる。`/compact <focus>`、`/rewind` の「Summarize from here / up to here」、`/autocompact 500k` で早めに compaction できる。`/clear` はタスクの切り替え時に使う — [Context window](https://code.claude.com/docs/en/context-window)

### Inferences
- 共通ルールは `~/.claude/CLAUDE.md` と `~/.codex/AGENTS.md` の 2 か所に配置している。`~/.claude/CLAUDE.md` は AGENTS.md を読むかどうかの判定に影響しないので、現行の 2 か所配置は Claude Code の AGENTS.md 対応と衝突しない。ただし、プロジェクトの `AGENTS.md`（このリポジトリの E:\dotfiles\AGENTS.md）は、プロジェクトに CLAUDE.md を置いた時点で読まれなくなる。将来 CLAUDE.md を追加するなら `@AGENTS.md` を書くか、`claude-md-and-agents-md` に切り替える必要がある。
- 報告形式などのルールが hook（reply-check）とテキストの両方にある構成は、docs の「確実に強制したいことは hook で」と合っている。
- 返信形式のルールが重要なら、compaction 後も残るよう、`paths:` を付けずにグローバル CLAUDE.md に置く（現状どおり）。
- skill 本文は compaction 後に先頭から切り詰められるので、`report-to-user` などの長い SKILL.md は重要な指示を冒頭に置くとよい。

### Gaps
- Anthropic のブログに CLAUDE.md の最適な行数に関する定量データがあるかは調べていない。200 行は docs の目安で、根拠となる計測値は示されていない。

## Q3. permission と sandbox で、安全にプロンプトを減らす方法

### Takeaway
Windows ネイティブでは sandbox が使えない（WSL2 のみ）。そのため、この環境でプロンプトを減らす主な手段は auto mode の調整になる。具体的には `autoMode.environment` に信頼する組織・リポジトリ・ドメインを書き、`/auto-mode-setup` で下書きを作り、`claude auto-mode critique` で点検する。広すぎる allow は auto mode の classifier を素通りさせるので、絞り込むか `classifyAllShell` を有効にする。

### Cited Findings
**auto mode の設定**
- auto mode では、`Bash(*)` のような広い allow は無効になる。一方、`Bash(npm test)` のような狭い allow は classifier より先に判定されるので、想定外の破壊的な引数もそのまま通しうる。`autoMode.classifyAllShell: true` を設定すると、Bash と PowerShell の allow ルールが停止され、すべてのコマンドが classifier にかかる（その分遅くなる）— [Auto mode config](https://code.claude.com/docs/en/auto-mode-config)
- `autoMode` は user 設定、managed 設定、`--settings` からしか読まれない。リポジトリにある設定ファイルの `autoMode` は無視される。この設定は自然文で書き、`"$defaults"` を含めないと既定のルールが消える。classifier 内の判定順は `hard_deny` > `soft_deny` > `allow`（soft_deny の例外）> ユーザーの明示的な意図 — [Auto mode config](https://code.claude.com/docs/en/auto-mode-config)
- 既定で classifier が信頼するのは、作業ディレクトリと、そのリポジトリに設定済みの remote だけ。社内の組織へのプッシュやバケットへの書き込みは、`autoMode.environment` に書くまでブロックされる — [Auto mode config](https://code.claude.com/docs/en/auto-mode-config)
- auto mode 用の補助コマンド: `/auto-mode-setup`（Pro・Max・Team は v2.1.228 以上、Windows ネイティブは v2.1.233 以上）は、設定とセッション履歴から environment の下書きを作り、auto mode で無視される `Bash(*)` などの allow の削除も提案する。`claude auto-mode defaults|config|critique|reset`、`/permissions` の Auto mode タブ（v2.1.246 以上）と Recently blocked タブ（`r` で再試行）がある — [Auto mode config](https://code.claude.com/docs/en/auto-mode-config)
- auto mode では、作業中のリポジトリへのプッシュ（既定ブランチを含む）が無確認で通る。人の確認を挟みたいなら `permissions.ask` に `Bash(git push *)` と `Bash(gh pr create *)` を足す。ただし `git -C <dir> push` のような書き方には一致しないので、確実に止めるには PreToolUse hook を使う — [Auto mode config](https://code.claude.com/docs/en/auto-mode-config)
- 拒否されたツール呼び出しは `PermissionDenied` hook で記録できる。記録した入力は environment や allow の追記に使える — [Auto mode config](https://code.claude.com/docs/en/auto-mode-config)

**ルールの書き方**
- 複合コマンド（`&&`、`||`、`;`、`|` など）は、すべてのサブコマンドが allow されていないと通らない。deny と ask は、サブシェルやコマンド置換の中に一致するものがあれば効く。引数で範囲を絞る Bash ルールは壊れやすい（変数や別の書き方で回避できる）— [Permissions](https://code.claude.com/docs/en/permissions)
- PowerShell ツールにも同じ形のルールを書ける（`PowerShell(Get-ChildItem *)`）。エイリアス（gci、ls、dir）はコマンドレット名にそろえてから照合され、大文字小文字は区別しない。AST を解析し、`|`、`;`、`&&`、`||` で分けて個別に判定する — [Permissions](https://code.claude.com/docs/en/permissions)
- Windows のパスは POSIX 形式に正規化される（`C:\Users\alice` は `/c/Users/alice`）。全ドライブに効かせるには `//**/.env` と書く。UNC パスを含むコマンドは、読み取り専用でもプロンプトが出る — [Permissions](https://code.claude.com/docs/en/permissions)
- `Write(path)`、`Glob(path)`、`Grep(path)` にパスを付けたルールは照合に使われない。`Edit(...)` と `Read(...)` で書く — [Permissions](https://code.claude.com/docs/en/permissions)

**sandbox**
- sandbox は macOS、Linux、WSL2 に対応しており、Windows ネイティブには対応していない。`failIfUnavailable` を設定すると、Windows ネイティブでは起動時に終了する — [Sandboxing](https://code.claude.com/docs/en/sandboxing)
- `sandbox.autoAllowBashIfSandboxed` の既定値は、v2.1.324 で `true` から `false` に変わった — [Settings reference](https://code.claude.com/docs/en/settings-reference)
- `sandbox.network.strictAllowlist`（v2.1.219 以上）、`sandbox.credentials` の mask・deny（v2.1.221 以上）が追加された。sandbox が隔離するのはシェルコマンドだけで、Read/Edit、WebFetch、MCP、hooks、statusline、mods は隔離の外で動く — [Sandboxing](https://code.claude.com/docs/en/sandboxing)

**組み込みの skill**
- 組み込みの `fewer-permission-prompts` skill は、transcript から読み取り専用の Bash 呼び出しや MCP 呼び出しを集め、優先度順の allow リストをプロジェクトの `.claude/settings.json` に追加する（このセッションの skill 一覧の説明より。docs のページは確認していない）

### Inferences
- template の `Bash(npm:*)`、`Bash(gh:*)`、`Bash(git checkout:*)`、`Bash(git reset:*)`、`Bash(git restore:*)`、`Bash(cargo:*)` などは狭いルールとして扱われ、auto mode の classifier を通らずに実行される可能性が高い。たとえば `gh repo delete` や `git checkout -- .` も通りうる。対策は 2 つある。(a) `autoMode.classifyAllShell: true` を設定して classifier に任せる。(b) 読み取り系のルールだけを残し、書き込み系は classifier に回す。
- PowerShell が主なシェルなのに、template には PowerShell 用の ask と deny がない。`Bash(git reset --hard:*)` の ask は PowerShell ツール経由の `git reset --hard` には効かないので、`PowerShell(git reset --hard *)` なども併記したほうがよい。
- `autoMode.environment` に、GitHub の `ntaksh42` 配下や Azure DevOps の組織（`az devops` を使っているため）を書くと、誤ブロックが減る見込み。`/auto-mode-setup` で下書きを作るのが手早い。
- この環境では sandbox が使えないので、sandbox 関連は WSL2 を使う場合の参考情報にとどまる。

### Gaps
- PowerShell ツールの有効化方法（`CLAUDE_CODE_USE_POWERSHELL_TOOL` など）と、現行の既定値は env-vars ページの後半にあり、読めていない。
- `:*` 形式と ` *` 形式で照合が同じかどうかは確認できなかった。

## Q4. observability（OpenTelemetry、ccusage、statusline のレシピ）と output styles・checkpoint・managed settings

### Takeaway
statusline の stdin JSON には、`rate_limits.five_hour` と `seven_day`、`prompt_cache`（ヒット率、TTL、ミスの原因）、`effort.level`、`pr.*`、`context_window.used_percentage` が入っている。OTel は `CLAUDE_CODE_ENABLE_TELEMETRY=1` を設定し、metrics と logs と（beta の）traces を出力する。output style の `Concise`（v2.1.237 以上）は、このリポジトリの「短く返す」というルールと重なる。

### Cited Findings
**statusline**
- 設定キーは `type`、`command`、`padding`、`refreshInterval`（秒、最小 1。時計など時間で変わる表示向け）。stdin JSON の主なフィールド: `model.*`、`workspace.{current_dir,project_dir,added_dirs,git_worktree,repo.*}`、`cost.total_cost_usd`（定価での推定）、`context_window.{used_percentage,context_window_size,current_usage}`、`exceeds_200k_tokens`、`effort.level`、`thinking.enabled`、`fast_mode`、`rate_limits.five_hour/seven_day.{used_percentage,resets_at}`、`rate_limits.spend_limit.*`（gateway 利用時。v2.1.251 以上）、`prompt_cache.{warm,ttl,expires_at,hit_ratio,miss_causes,last_miss_cause}`、`session_name`、`prompt_id`（OTel の `prompt.id` と一致）、`output_style.name`、`vim.mode`、`pr.{number,url,review_state,kind}`、`worktree.*` — [Statusline](https://code.claude.com/docs/en/statusline)
- Windows では statusline のコマンドは Git Bash 経由で実行され、Git Bash がなければ PowerShell 経由になる。Git Bash はクォートしていないバックスラッシュをエスケープとして扱うので、パスは `/` で書く。PowerShell のスクリプトは `powershell -NoProfile -File C:/...` で呼ぶ — [Statusline](https://code.claude.com/docs/en/statusline)
- OSC 8 のリンク（Windows では Ctrl+クリック）を出力できる。ID をリンクにするだけなら `footerLinksRegexes` で足りる — [Statusline](https://code.claude.com/docs/en/statusline)

**OpenTelemetry**
- 有効化は `CLAUDE_CODE_ENABLE_TELEMETRY=1` と `OTEL_METRICS_EXPORTER`・`OTEL_LOGS_EXPORTER`（otlp、prometheus、console、none）。metrics には `claude_code.session.count`、`cost.usage`（属性に model、effort、`skill.name`、`plugin.name`、`mcp_server.name`）、`token.usage`、`lines_of_code.count`、`commit.count`、`pull_request.count`、`code_edit_tool.decision`、`active_time.total` がある — [Monitoring](https://code.claude.com/docs/en/monitoring-usage)
- events には `user_prompt`、`assistant_response`、`tool_result`、`api_request`、`api_error`、`api_refusal`、`tool_decision` があり、`prompt.id` で相互に結び付けられる。本文の記録はオプトイン（`OTEL_LOG_USER_PROMPTS`、`OTEL_LOG_TOOL_DETAILS`、`OTEL_LOG_ASSISTANT_RESPONSES`、`OTEL_LOG_RAW_API_BODIES`）— [Monitoring](https://code.claude.com/docs/en/monitoring-usage)
- traces（beta）は `CLAUDE_CODE_ENHANCED_TELEMETRY_BETA=1` と `OTEL_TRACES_EXPORTER=otlp` で有効になる。span は interaction、llm_request、tool、tool.blocked_on_user、subagent。プロジェクトの `.claude/settings.json` からは exporter を設定できない（`none` にすることだけはできる）— [Monitoring](https://code.claude.com/docs/en/monitoring-usage)
- まずは `OTEL_METRICS_EXPORTER=console` で動作を確かめる。届かないときは `claude --debug-file <path>` で `[3P telemetry]` のエラーを見る — [Monitoring](https://code.claude.com/docs/en/monitoring-usage)

**ccusage**
- ryoppippi の ccusage は、ローカルの JSONL から使用量を集計するツールで、beta の `statusline` サブコマンドがある（burn rate、cost source、context のしきい値などを指定できる）。PyPI に同名の別パッケージ（Anthropic API から rate limit を取るもの）があるので注意する — [ccusage statusline docs (mintlify)](https://www.mintlify.com/ryoppippi/ccusage/features/statusline), [PyPI ccusage](https://pypi.org/project/ccusage/)

**output styles**
- 組み込みの style は Default、Proactive、Concise（v2.1.237 以上）、Explanatory、Learning。`outputStyle` の値は大文字小文字を区別する（`"Concise"`）。`/output-style <name>` は v2.1.269 以上で、`.claude/settings.local.json` に保存される。全プロジェクトの既定にするなら `~/.claude/settings.json` に書く — [Output styles](https://code.claude.com/docs/en/output-styles)
- カスタム style は `~/.claude/output-styles/*.md` に置く。frontmatter は `name`、`description`、`keep-coding-instructions`（既定 false。false だとコーディング用の指示が外れる）、`force-for-plugin`。plugin からも配布できる。output style は fork した subagent には効くが、それ以外の subagent には効かない — [Output styles](https://code.claude.com/docs/en/output-styles)

**checkpoint と rewind**
- `/rewind`（別名 `/undo`）か、入力が空のときに `Esc` を 2 回押して開く。会話とコードを、両方・片方ずつ戻すか、Summarize from here / up to here を選べる。保持するのはセッションあたり直近 100 チェックポイント。スナップショットは約 30 日後の削除で消えるので、長く残すなら `cleanupPeriodDays` を延ばす — [Checkpointing](https://code.claude.com/docs/en/checkpointing)
- Bash だけで変更したファイル、背景の subagent の編集、symlink やハードリンクのファイルは復元されない — [Checkpointing](https://code.claude.com/docs/en/checkpointing)

**managed settings と mods**
- Windows で managed 設定を置ける場所: `C:\Program Files\ClaudeCode\managed-settings.json`（と `managed-settings.d/`、`managed-mcp.json`）、`HKLM\SOFTWARE\Policies\ClaudeCode` の `Settings`、ユーザーが書き込める `HKCU\SOFTWARE\Policies\ClaudeCode`（管理者側のソースがないときだけ使われる）— [Managed settings](https://code.claude.com/docs/en/managed-settings)
- managed 専用のキーには `allowManagedHooksOnly`、`allowManagedMcpServersOnly`、`allowManagedPermissionRulesOnly`、`strictKnownMarketplaces`、`blockedMarketplaces`、`strictPluginOnlyCustomization`（user と project の skills・agents・hooks・MCP を止める）、`disableSideloadFlags`、`policyHelper` がある — [Managed settings](https://code.claude.com/docs/en/managed-settings)
- `allowManagedModsOnly` と `disableAllHooks` は、mod のコードだけを止める。plugin 自体はインストールされたままで、その skills、commands、agents、MCP は読み込まれる。mods の利用には v2.1.287 以上が必要 — [Mods overview](https://code.claude.com/docs/en/plugins/mods/overview.md)

### Inferences
- `allowManagedModsOnly` の環境でも、`dotfiles` plugin の skills などは読み込まれる。settings hook（lite-hook.mjs）と statusline による代替という現行の設計は、docs の記述と合っている。ただし組織が `strictPluginOnlyCustomization` や `allowManagedHooksOnly` まで有効にすると、settings hook の代替も止まる。この点は README などに注意として書いておく価値がある。
- statusline は `prompt_cache.hit_ratio` と `last_miss_cause`、`rate_limits.five_hour.used_percentage` と `resets_at`、`effort.level` を表示すると、費用と上限の監視に役立つ。ccstatusline がこれらのフィールドに対応しているかは確認していない。
- `"outputStyle": "Concise"` を user 設定に入れれば、reply-check hook が止める回数を減らせる可能性がある。効果は検証していない。

### Gaps
- `/cost`、`/usage`、`/stats` などのコマンドの現行仕様は調べていない。
- keybindings（`~/.claude/keybindings.json`）の新機能は今回取得していない。組み込みの keybindings-help skill があることだけ確認した。
- ccstatusline の最新版が、新しい stdin フィールド（`prompt_cache`、`rate_limits`）に対応しているかは確認していない。

## Q5. Windows 固有の注意点と既知の問題

### Takeaway
sandbox が使えないこと、symlink より `@import` を使うこと、`settings.local.json` の置き場所が違うこと、UNC パスでプロンプトが出ること、PowerShell 関連の環境変数がいくつかあることが主な注意点。

### Cited Findings
- `CLAUDE_CODE_GIT_BASH_PATH` で Git Bash のパスを指定できる。指定が無効なら自動で探す（v2.1.219 より前は起動時に終了していた）— [Env vars](https://code.claude.com/docs/en/env-vars)
- PowerShell 関連の環境変数: `CLAUDE_CODE_DISABLE_WINDOWS_SHELL_LAUNCHER`（v2.1.269 以上。cmd.exe を介さずに PowerShell を起動する）、`CLAUDE_CODE_DISABLE_POWERSHELL_CMD_RM_DENY`（v2.1.283 以上。システムパスへの rd・del の拒否を解除する。`env` ブロックでは無視される）— [Env vars](https://code.claude.com/docs/en/env-vars)
- 入力・表示関連の環境変数: `CLAUDE_CODE_BS_AS_CTRL_BACKSPACE`（Backspace で単語ごと消えるなら `0`）、`CLAUDE_CODE_ALT_SCREEN_FULL_REPAINT`（Windows の背景セッションでは自動で有効になる）— [Env vars](https://code.claude.com/docs/en/env-vars)
- Windows では `~/.claude` は `%USERPROFILE%\.claude` を指す。設定などの置き場所は `CLAUDE_CONFIG_DIR` で変えられる — [Settings](https://code.claude.com/docs/en/settings)
- sandbox は Windows ネイティブに対応していない。permission ルールのパスは POSIX 形式に正規化される。UNC パスを含むコマンドはプロンプトが出る。`.claude/settings.local.json` は Windows ではリポジトリのルートに移されない — [Sandboxing](https://code.claude.com/docs/en/sandboxing), [Permissions](https://code.claude.com/docs/en/permissions), [Settings](https://code.claude.com/docs/en/settings)
- `/auto-mode-setup` は、Windows ネイティブでは v2.1.233 以上で使える — [Auto mode config](https://code.claude.com/docs/en/auto-mode-config)
- 組み込みの charts mod（`cc-plugin-easel`）は macOS と Linux（WSL 外）でしか動かない — [Mods overview](https://code.claude.com/docs/en/plugins/mods/overview.md)

### Inferences
- このプロファイルでは `CLAUDE_CONFIG_DIR` 相当の別ホーム（orca の claude-profiles）を使っているように見える。その場合、auto memory の保存先や `~/.claude/settings.json` の実体が `%USERPROFILE%\.claude` と食い違う可能性がある。インストーラがどちらに書き込んでいるかは確認する価値がある。

### Gaps
- GitHub issues にある Windows 固有の既知バグ（文字コード、パス、hook の起動など）は、今回は調べていない。
