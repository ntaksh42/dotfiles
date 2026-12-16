---
description: visual-explain が解説動画を選ぶかのテスト (動きを含むが、図で報告する不具合)
tags: [visual-explain-video]
plugins: ["../../.."]
runs: 2
max_turns: 10
timeout_seconds: 420
allowed_tools: [Read, Glob, Grep, Skill]
---

記事の保存で起きた不具合を図で報告して。保存の応答が画面に届かず、画面が再試行したせいで同じ記事が 2 件できた。利用者に起きることと原因を、順に指せるようにしてほしい。
