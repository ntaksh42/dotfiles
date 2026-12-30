# cleanup: ハーネスの残骸を片付ける

点検（check）で見つかる不具合ではなく、使い終わって残ったものを見つけて片付ける手順。毎ターンのコンテキストと、次の点検で読む量を減らす。

## 1. 集める（読み取りのみ）

`~/.claude` は `CLAUDE_CONFIG_DIR` が設定されていればその値に読み替え、両方を見る（Orca のプロファイルなど）。`~/.claude/skills` と `~/.claude/hooks` はジャンクションのことがあるので、実体のパスを `(Get-Item <path>).Target` で確かめてから扱う。

| 対象 | 見つけ方 | 片付け方 |
|---|---|---|
| 廃止したツール | `<dotfiles>/app-settings/pwsh/profile.d/devtools.ps1` の `Remove-RetiredDevTools` が消す対象（コマンド、スキル、設定のキー）が残っていないか | `Remove-RetiredDevTools` を実行する。プロファイルを読み込んでいないシェルでは `Test-Cmd` が無く失敗するので、同じ処理を手で行う |
| スキルのごみ箱 | `~/.agents/skills/.trash` と `~/.claude/skills/.trash` の件数 | 中身ごと消す |
| 設定の古い控え | `settings.json.backup.*`、`CLAUDE.md.backup.*`、`.claude.json.backup.*`、`~/.codex` の `*.backup.*` | 新しい 3 世代を残して消す |
| 使っていないスキル | `claude -p "/skill-doctor"` で 7 日間 0 回のもの | `skill-prune.md` の手順で `skillOverrides` を決め、管理元の `settings.template.json` に入れる。claude.ai の同期 plugin は `claude plugin disable` |
| 認証切れの MCP | `claude mcp list`、`codex mcp list` の `Needs authentication` | 使うなら `/mcp` で認証、使わないなら `claude mcp remove` と `codex mcp remove`。管理元の `claude/mcp/servers.json` にあれば先にそこから外す。claude.ai のコネクタは CLI から外せないので、claude.ai のコネクタ設定を案内する |
| 管理元にない hook | `settings.json` の hooks が指すスクリプトのうち、`<dotfiles>/claude/hooks/` に無く、`harness-intentional.md` にも無いもの | 使うなら管理元に取り込み、テストとインストーラを付ける。使わないなら登録を外す |
| 管理元にない agent | `~/.claude/agents/`、`~/.codex/agents/` のうち、管理元に無いもの | 管理元に取り込むか消す |
| 使っていない設定 | `statusLine` などがユーザーの使っていない機能を指していないか | ユーザーに聞き、不要なら管理元と `Remove-RetiredDevTools` から外す |

## 2. 報告して確認を取る

片付ける対象を表にして見せ、項目ごとに「消す / 管理元に取り込む / 残す（意図的）」を聞く。意図的と答えたものは `<dotfiles>/claude/harness-intentional.md` に記録する。

## 3. 片付ける（承認後）

- 消すものは、先に一時フォルダ（スクラッチパッド）へ控えを取る。`.trash` と古い控えは控えを取らなくてよい
- 管理元を先に直し、テストを足してから実環境へ配る。他の端末には `Remove-RetiredDevTools`（`Install-DevTools` の最初に動く）で同じ片付けが届くようにする
- 片付けたあと `claude doctor`、`claude mcp list`、`claude -p "/skill-doctor"` を再実行し、対象が消えたことを確かめる
