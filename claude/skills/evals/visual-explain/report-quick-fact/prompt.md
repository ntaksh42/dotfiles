---
description: visual-explain の発動テスト（neg：コマンド 1 つが答えの短い質問）
tags: [visual-explain, trigger, neg]
plugins: ["../../.."]
runs: 2
max_turns: 6
timeout_seconds: 240
allowed_tools: [Read, Glob, Grep, Skill]
---

git で直前のコミットを取り消して、変更は作業ツリーに残したい。どのコマンドを使えばいい？
