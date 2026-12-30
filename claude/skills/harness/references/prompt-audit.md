# audit: 古い指示と矛盾する指示を監査する

指示ファイル、スキル、subagent の文章から、新しいモデルに要らなくなった指示、実装と食い違う記述、互いに矛盾する指示を探す。判定は公式の `/doctor prompt-audit` に任せ、この手順では実行、裏付け、報告だけを行う。

モデルを替えたとき、スキルや指示ファイルを大きく変えたとき、外部のスキルをまとめて入れたときに行う。1 回に数分と数ドルかかる（2026-12-14 の実測: このリポジトリの 4 か所を opus で監査して約 5 分、API 料金換算で 3.3 ドル）。`check` の中では実行せず、勧めるだけにする。

## 1. 対象とモデルを決める

- 既定は dotfiles リポジトリの `AGENTS.md`、`claude/CLAUDE.global.md`、`claude/skills`、`claude/mods/dotfiles/agents`。リポジトリのルートで実行する
- ユーザーが対象を挙げたら、そのパスに置き換える。実環境のスキル全体を見るときは、パスを付けずに実行する。外部から入れたスキルも対象に入り、時間と料金が増える
- `--model` には普段使うモデルを渡す。古いかどうかは監査を実行したモデルを基準に判定され、省くと別のモデルが基準になることがある

## 2. 実行する（読み取りのみ）

出力先はスクラッチパッドに置く。数分かかるので、待ち時間の上限を 10 分にするか、バックグラウンドで実行する。

```bash
REPLY_CHECK=off MSYS_NO_PATHCONV=1 claude -p "/doctor prompt-audit AGENTS.md claude/CLAUDE.global.md claude/skills claude/mods/dotfiles/agents" \
  --model opus --permission-mode plan --disallowedTools Write Edit NotebookEdit ExitPlanMode \
  --output-format json > "<出力先>/prompt-audit.json"
```

```powershell
$env:REPLY_CHECK = 'off'
try {
    claude -p "/doctor prompt-audit AGENTS.md claude/CLAUDE.global.md claude/skills claude/mods/dotfiles/agents" `
        --model opus --permission-mode plan --disallowedTools Write Edit NotebookEdit ExitPlanMode `
        --output-format json > "<出力先>/prompt-audit.json"
} finally { Remove-Item Env:REPLY_CHECK }
```

- `REPLY_CHECK=off` と `--disallowedTools` を省くと、報告が計画ファイルへ書かれたり短く書き直されたりして、`result` に指摘と差分が残らないことがある
- JSON の `is_error` が `false` で、`result` に指摘の表と差分（指摘が無ければその旨）があることを確かめる。`modelUsage` で基準のモデルも確かめる
- コマンドが使えない、または失敗したときは、理由を伝え、ユーザーに対話セッションで `/doctor prompt-audit` を実行してもらう。自前の判定で代用しない

## 3. 指摘を裏付ける

監査の指摘は候補として扱う。

- 指摘ごとに、引用された文と、根拠に挙がったファイルを自分で読む。食い違いを確かめられない指摘は外し、外した理由を報告に残す
- `harness-intentional.md` にあるものは報告しない
- 監査が `flag` とした指摘は、直す案に入れず、ユーザーの判断に回す
- 外部から入れたスキルは、再導入すると直した内容が消える。使い続けるか外すかを案として示す

## 4. 報告して直す

指摘を番号付きの表で見せる（場所、今の記述、理由、直し方）。監査は費用や精度への効果を測っていないので、そう書く。

直すのは、ユーザーが番号で承認したものだけにする。管理元を直し、変えた文を参照しているテスト、hook、ほかのスキルも合わせて直す。description や全体の指示を変えたら、`<dotfiles>/claude/skills/evals/README.md` の最小セットを案内する（料金がかかる）。意図的に残すと決まったものは `harness-intentional.md` に記録する。
