# skill の評価

自作スキル（`claude/skills/`）の eval ケースはすべてこのフォルダに置く。`claude/skills/.claude-plugin/plugin.json` は eval のためのマニフェストで、配布には使わない。ケースは `<skill>/<case>/` に `case.yaml`、または `prompt.md` と `graders/*.md` で書く。

どのコマンドもリポジトリのルートから実行する。モデルを呼ぶので料金がかかり、CI では回していない。結果は `evals/results/` に出て、Git の管理対象外になる。

## 指示を変えたときの最小セット

SKILL.md の description、`claude/CLAUDE.global.md`、hook の差し込み文を変えたら、各スキルの発動と非発動を 1 回ずつ確かめる。

```powershell
claude plugin eval claude/skills --ablation none --runs 1 --no-publish --tag should-trigger --tag near-miss
```

発動テストは `tool_used: Skill` で Skill の呼び出しを採点する。既定の `with-without` ではこの grader が採点から外れるので、`--ablation none` を必ず付ける。

## スキルごとの実行

`--tag <skill>` でスキルを選び、`--case <名前>` で 1 件に絞る。

```powershell
claude plugin eval claude/skills --ablation none --no-publish --tag visual-explain
claude plugin eval claude/skills --case japanese-trigger-shorter-prose --ablation none --runs 1 --no-publish
```

visual-explain には、未知の言い回しを使う holdout ケース（`--tag holdout`）、解説動画を選ぶかのケース（`--tag visual-explain-video`。`references/video.md` を読んだかで採点する）と、出力の形を見るケース（`--tag visual-explain-output`）もある。出力のケースは `new-sheet.py` による HTML 生成や Write の有無を `tool_used` で、最終応答の形を `llm` の grader で採点する。HTML の中身、ブラウザでの表示、承認後の動作は検査しない。実行には Write と Bash の許可が要る。

```powershell
claude plugin eval claude/skills --ablation none --no-publish --tag visual-explain-output --allow-tools Write,Bash
```
