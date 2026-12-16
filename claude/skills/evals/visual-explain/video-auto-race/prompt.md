---
description: visual-explain が解説動画を選ぶかのテスト (動きが要点、競合)
tags: [visual-explain-video]
plugins: ["../../.."]
runs: 2
max_turns: 10
timeout_seconds: 420
allowed_tools: [Read, Glob, Grep, Skill]
---

2 つのタブで同じ残高 1000 円を同時に読んで、それぞれ 300 円引いて書き戻すと残高が合わなくなる理由を説明して。
