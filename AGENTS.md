# AGENTS.md

このファイルはコーディングエージェント（Claude Code、Codex CLI 等）がこのリポジトリで作業する際のガイダンスを提供する。

## リポジトリ概要

Windows環境のClaude Code dotfiles・開発環境構成リポジトリ。Claude Codeのhooks、skills、agents、settings、PowerShellプロファイル、ユーティリティツールを一元管理する。

## アーキテクチャ

```
claude/              Claude Code 設定の管理元
  install.ps1        インストーラ（共通ルールを Claude Code / Codex へ、settings.json を Claude へ配置）
  settings.template.json  settings.json テンプレート（{{MARKETPLACE_DIR}} プレースホルダ）
  CLAUDE.global.md   共通ルールの管理元（~/.claude/CLAUDE.md と ~/.codex/AGENTS.md へ配置、既存はバックアップ）
  mods/              Claude Code プラグイン。リポジトリ直下の .claude-plugin/marketplace.json で
                     dotfiles-mods マーケットプレイスとして公開し、settings で有効化する
    dotfiles/        自作の Mod と subagent（agents/reviewer.md）をまとめた plugin
  skills/            自作スキルの管理元（~/.claude/skills へ置く）
  hooks/             自作 hook の管理元（~/.claude/hooks へ置き、settings.json に登録する）
app-settings/        アプリ設定ファイルのバックアップ・管理
tools/               汎用PowerShellユーティリティ
```

### skills・hooks の仕組み

- 配布する plugin は `claude/mods/dotfiles`。導入は `Install-DevTools` が行う。GitHub の main の ZIP を展開したフォルダをマーケットプレイスとして登録し、`claude plugin install` する。手元のクローンは使わないので、変更は push してから導入する
- スキルは `claude/skills/<name>/SKILL.md`。plugin ではないのでスキル名に接頭辞は付かない。`tools/Install-DotfilesSkills.ps1` が `~/.claude/skills/` へ写す（Install-DevTools の 'dotfiles skills'。配置した `claude/skills` の Git ツリー SHA を `~/.claude/skills/.dotfiles-skills-tree` に記録し、GitHub の main と比べて更新を判定する）
- hook は `claude/hooks/` に置き、スクリプトを `~/.claude/hooks/` へ写して `~/.claude/settings.json` に登録する（`tools/Install-ReplyCheckHook.ps1`、`tools/Install-LiteHooks.ps1`）。Orca の Claude プロファイルには、Orca が起動準備時に既定の設定から変更されたキーを同期する
- Mod（TypeScript の hooks module）は `hooks/<mod>/register.ts(x)` に置き、`hooks/register.ts` から呼ぶ。エンジンは同じイベントの matcher 無しフックを plugin につき 1 つしか許さないので、イベントが重なる Mod は `hooks/register.ts` でネストして束ねる
- 組織の管理設定（`allowManagedModsOnly` 等）で mod が拒否される環境向けに、mod を使わない代替を同じ plugin に置く: toast-notify と auto-session-title は `claude/hooks/lite-hook.mjs`（settings hook）。mod が動くセッションでは mod が環境変数 `DOTFILES_MOD_TOAST` / `DOTFILES_MOD_TITLE` を設定し、`lite-hook.mjs` はそれを見て何もしない（二重通知を避ける）。通知の送信は plugin の `scripts/toast-send.ps1` を mod と共有する（`Install-LiteHooks.ps1` が `~/.claude/hooks/` へ写す）
- Mod の設定（userConfig）は `plugin.json` に Mod 名の接頭辞（`toast*`、`linkBar*`）を付けて置く
- スキルからスクリプト等を参照するときは `~/.claude/skills/...` と決め打ちせず、SKILL.md のあるディレクトリからの相対で書く

### settings.template.json

- プレースホルダ: `{{MARKETPLACE_DIR}}` → `%LOCALAPPDATA%\dotfiles\marketplaces\dotfiles-mods`（dotfiles-mods マーケットプレイスの登録先。`Install-DevTools` が GitHub の main の ZIP をここへ展開する）
- `claude/install.ps1` はプレースホルダを実際のパスに置換して `~/.claude/settings.json` へマージする（テンプレートにあるキーは上書きし、無いキーは残す）
- `Install-DevTools` の `claude settings` は `outputStyle`、`skillListingBudgetFraction`、`skillOverrides`、`autoMode.environment` を既存の設定にマージする。単体で差分を見るには `pwsh -NoProfile -File tools/Install-ClaudeSettings.ps1 -Check` を使う

## コマンド

```powershell
# 端末へ反映する入口（pwsh プロファイル経由）。GitHub の main から取得するので、変更は push してから効く
# 配置対象は app-settings/pwsh/profile.d/devtools-catalog.ps1 のカタログで定義する。古いプロファイルの端末は先に Update-Profile を実行する
Install-DevTools
Test-DotfilesDeployment   # 配置済みのプロファイル・共通ルール・plugin・skills・hooks・設定が main と一致するか確かめる

# 手元のクローンから個別に配置する。tools/Install-*.ps1 の先頭に、それぞれの用途と引数を書いてある
pwsh -NoProfile -File tools/Install-AgentInstructions.ps1

# テスト。変更したファイルに関係するものだけを選んで並列に実行する。CI は -All で全部を実行する
pwsh -NoProfile -File tools/Test-Changes.ps1

# スキルの発火の eval。手順と最小セットは claude/skills/evals/README.md
claude plugin eval claude/skills --ablation none --runs 1 --no-publish --tag should-trigger --tag near-miss
```

- hook のインストーラ（`tools/Install-*Hook*.ps1`）は既存の hooks を残し、自分の登録だけを置き換える。hook が import する `claude/hooks/transcript.mjs` も同じフォルダへ置く
- Codex の hook（`tools/Install-CodexHooks.ps1`）は、`Install-DevTools` が `-TrustDotfilesHooks` で自動承認する。スイッチなしで単体実行したときだけ、Codex の `/hooks` で承認し直す
- Antigravity の hook（`tools/Install-AgyHooks.ps1`）は `Install-DevTools` の対象にしない。使う端末でだけ手で実行し、`~/.gemini/config/hooks.json` の `dotfiles-checks` を `enabled: true` にする。`Test-DotfilesDeployment` も見ないので、`agy-check.mjs` やそこから呼ぶ hook を変えたら、その端末で実行し直す
- `tools/Install-McpServers.ps1` は uv が要る。`-Check` で差分だけ見られる
- `Set-WindowsSettings` の HKLM 項目は管理者権限が要る。`-Check` で差分だけ見られる

## 開発規約

- テストを追加したら `tools/Test-Changes.ps1` の一覧に載っているか `-All -List` で確かめる
- hook を追加したら `claude/hooks/` に置き、`tools/Install-*Hook*.ps1` で settings.json に登録する
- スキルはサブディレクトリ形式（`SKILL.md` + `references/`）を使用する
- plugin の中身を変えたら `plugin.json` の `version` を上げる（PR の CI で `tools/Test-PluginVersionBump.ps1` が確かめる）
- devtools カタログの winget / msstore / npm 項目は `Upgradable = $true` を付けたものだけ `Install-DevTools` が更新する（既定は未導入時のインストールのみ）。更新で落とされると困るアプリには `ProcessName`（同名の別プロセスがあるなら `ProcessPath` も）を付け、起動中は更新を見送らせる
- devtools カタログの `RemoteFiles` は配置したファイルと比較し、`RemoteInputs` はテンプレートなどマージに使うファイルを指定する。どちらもインストーラの変更を検出し、実行に成功したときにハッシュを記録する
- PowerShellスクリプトは `$ErrorActionPreference = "Stop"` を使用
- settings.template.json のパスは JSON 文字列としての `\\` エスケープを使用（`\\\\` は過剰）

## モデルの使い分け

- 多数のファイルにわたり、手順が確定した定型作業（一括リネーム、import 整理など）は、model=sonnet のサブエージェントに渡すと費用とメインの文脈を節約できる。渡すかどうかは、説明と差分の確認にかかる手間と比べて決める。
- 設計判断、あいまいな要件の解釈、レビューが必要な変更はメインで行う。
- 渡すときは、対象ファイル・期待結果・完了条件を書き、結果は差分で確認する。
