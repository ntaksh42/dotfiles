---
description: visual-explain の出力テスト（修正の報告は、状態の語を付けたタイトルと前後が分かる図で出す）
tags: [visual-explain-output]
plugins: ["../../.."]
runs: 2
max_turns: 8
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill, Write, Bash]
---

次の修正を終えた。報告シートにまとめて。作業ディレクトリに保存して。シートの本文はファイルに書かず、heredoc で生成スクリプトの標準入力に渡して。

- 起きていたこと: 検索の入力 1 文字ごとに API を呼び、古い応答が新しい結果を上書きしていた
- 直したこと: 300ms の debounce を入れ、前のリクエストを中断するようにした
- 確認: 単体テスト 12 件は通過。実機のブラウザでは未確認
