---
description: visual-explain が解説動画を選ぶかのテスト (動きが要点、タイミング)
tags: [visual-explain-video]
plugins: ["../../.."]
runs: 2
max_turns: 10
timeout_seconds: 420
allowed_tools: [Read, Glob, Grep, Skill]
---

検索欄の debounce と throttle で、入力中にリクエストが飛ぶタイミングがどう違うのか説明して。
