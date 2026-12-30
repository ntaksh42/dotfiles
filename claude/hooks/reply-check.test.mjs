// 実行: node --test claude/hooks/reply-check.test.mjs
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { calledSkillThisTurn, decide, isWrapUp, loadLimits, measure, remind, remindAtWrapUp } from './reply-check.mjs'

const user = text => JSON.stringify({ type: 'user', message: { role: 'user', content: [{ type: 'text', text }] } })
const skillCall = name => JSON.stringify({ type: 'assistant', message: { role: 'assistant', content: [{ type: 'tool_use', name: 'Skill', input: { skill: name } }] } })
const meta = text => JSON.stringify({ type: 'user', isMeta: true, message: { role: 'user', content: [{ type: 'text', text }] } })
const toolResult = () => JSON.stringify({ type: 'user', message: { role: 'user', content: [{ type: 'tool_result', content: 'ok' }] } })

const long = Array.from({ length: 9 }, (_, i) => `行${i + 1}`).join('\n')

test('短い返信は通す', () => {
  assert.equal(decide({ last_assistant_message: '結論です。\n続きです。' }, ''), undefined)
})

test('結論 + 8 行は止める、結論 + 7 行は通す', () => {
  assert.equal(decide({ last_assistant_message: long }, '').decision, 'block')
  assert.equal(decide({ last_assistant_message: '結論\na\nb\nc\nd\ne\nf\ng\nh' }, '').decision, 'block')
  assert.equal(decide({ last_assistant_message: '結論\na\nb\nc\nd\ne\nf\ng' }, ''), undefined)
})

test('空白を除いて 400 字を超えたら止める、400 字は通す', () => {
  assert.equal(decide({ last_assistant_message: 'あ'.repeat(401) }, '').decision, 'block')
  assert.equal(decide({ last_assistant_message: `- ${'あ'.repeat(200)}\n- ${'い'.repeat(198)}` }, ''), undefined)
  assert.equal(measure('a b\n\n```\n' + 'x'.repeat(500) + '\n```').chars, 2)
})

test('表は短くても止める', () => {
  assert.equal(decide({ last_assistant_message: '| a | b |\n|---|---|\n| 1 | 2 |' }, '').decision, 'block')
})

test('箇条書き 6 つで止める、5 つは通す', () => {
  assert.equal(decide({ last_assistant_message: '- a\n- b\n- c\n- d\n- e\n- f' }, '').decision, 'block')
  assert.equal(decide({ last_assistant_message: '- a\n- b\n- c\n- d\n- e' }, ''), undefined)
})

test('コードブロックの中は数えない', () => {
  const code = '```\n' + long + '\n```\n結論です。'
  assert.equal(measure(code).lines, 1)
  assert.equal(decide({ last_assistant_message: code }, ''), undefined)
})

test('stop_hook_active とサブエージェントでは止めない', () => {
  assert.equal(decide({ last_assistant_message: long, stop_hook_active: true }, ''), undefined)
  assert.equal(decide({ last_assistant_message: long, agent_id: 'a1' }, ''), undefined)
})

test('シートを出した返信 (::orca-visual) は通すが、表や 6 個以上の箇条書きの重複は止める', () => {
  assert.equal(decide({ last_assistant_message: `${long}\n::orca-visual{file="a.html" title="t"}` }, ''), undefined)
  assert.equal(
    decide({ last_assistant_message: `結論\n| a | b |\n|---|---|\n| 1 | 2 |\n::orca-visual{file="a.html" title="t"}` }, '').decision,
    'block',
  )
  assert.equal(
    decide({ last_assistant_message: `- 1\n- 2\n- 3\n- 4\n- 5\n- 6\n::orca-visual{file="a.html" title="t"}` }, '').decision,
    'block',
  )
})

test('このターンで skill を呼んでいれば通すが、会話への表の直書きは止める', () => {
  const transcript = [user('調べて'), skillCall('visual-explain'), meta('Base directory for this skill'), toolResult()].join('\n')
  assert.equal(calledSkillThisTurn(transcript.split('\n')), true)
  assert.equal(decide({ last_assistant_message: long }, transcript), undefined)
  const blocked = decide({ last_assistant_message: '| a | b |\n|---|---|\n| 1 | 2 |' }, transcript)
  assert.equal(blocked.decision, 'block')
  assert.match(blocked.reason, /会話に Markdown の表は書けません/)
})

test('CLI で new-sheet.py を実行したターンも 6 個以上の箇条書きの重複は止める', () => {
  const run = JSON.stringify({ type: 'assistant', message: { role: 'assistant', content: [{ type: 'tool_use', name: 'Bash', input: { command: 'python "x/scripts/new-sheet.py" - --name a' } }] } })
  const transcript = [user('調べて'), run].join('\n')
  const blocked = decide({ last_assistant_message: '- 1\n- 2\n- 3\n- 4\n- 5\n- 6' }, transcript)
  assert.equal(blocked.decision, 'block')
  assert.match(blocked.reason, /報告シートを出した返信に/)
})

test('HTML のシートを書いたターンは、skill を呼び直さなくても通す', () => {
  const write = JSON.stringify({ type: 'assistant', message: { role: 'assistant', content: [{ type: 'tool_use', name: 'Write', input: { file_path: 'C:/tmp/report.html' } }] } })
  const transcript = [user('調べて'), write].join('\n')
  assert.equal(decide({ last_assistant_message: long }, transcript), undefined)
})

test('生成器 (new-sheet.py / new-video.py) で作ったターンは通す', () => {
  for (const script of ['new-sheet.py', 'new-video.py']) {
    const run = JSON.stringify({ type: 'assistant', message: { role: 'assistant', content: [{ type: 'tool_use', name: 'Bash', input: { command: `python "x/scripts/${script}" - --name a` } }] } })
    const transcript = [user('調べて'), run].join('\n')
    assert.equal(decide({ last_assistant_message: long }, transcript), undefined)
    const blocked = decide({ last_assistant_message: '- 1\n- 2\n- 3\n- 4\n- 5\n- 6' }, transcript)
    assert.equal(blocked.decision, 'block')
  }
})

test('前のターンで呼んだだけなら止める', () => {
  const transcript = [user('前の依頼'), skillCall('visual-explain'), user('次の依頼')].join('\n')
  assert.equal(calledSkillThisTurn(transcript.split('\n')), false)
  assert.equal(decide({ last_assistant_message: long }, transcript).decision, 'block')
})

test('REPLY_CHECK=off で無効', () => {
  process.env.REPLY_CHECK = 'off'
  try {
    assert.equal(decide({ last_assistant_message: long }, ''), undefined)
  } finally {
    delete process.env.REPLY_CHECK
  }
})

test('UserPromptSubmit では基準を差し込む', () => {
  const out = remind({ hook_event_name: 'UserPromptSubmit' })
  assert.equal(out.hookSpecificOutput.hookEventName, 'UserPromptSubmit')
  assert.match(out.hookSpecificOutput.additionalContext, /3 行・200 字までを目安/)
  assert.match(out.hookSpecificOutput.additionalContext, /400 字/)
  assert.match(out.hookSpecificOutput.additionalContext, /visual-explain/)
  assert.match(out.hookSpecificOutput.additionalContext, /短く書けても visual-explain で図を付けた/)
})

test('差し込み文は文の数で目安を伝え、hook を通る実例を添える', () => {
  const ctx = remind({ hook_event_name: 'UserPromptSubmit' }).hookSpecificOutput.additionalContext
  assert.match(ctx, /結論 1 文と補足 2 文まで/)
  assert.match(ctx, /ファイルパス・行番号は会話に書かない/)
  const [, example] = ctx.match(/例:「(.+?)」/)
  assert.equal(decide({ last_assistant_message: example }, ''), undefined)
  assert.ok(measure(example).chars <= 200)
})

test('上限は visual-explain の limits.json から読み、差し込み文に出す', () => {
  const limits = JSON.parse(readFileSync(new URL('../skills/visual-explain/limits.json', import.meta.url), 'utf8'))
  assert.deepEqual(loadLimits(), limits)
  const ctx = remind({ hook_event_name: 'UserPromptSubmit' }).hookSpecificOutput.additionalContext
  assert.match(ctx, new RegExp(`結論 1 文と ${limits.chat.lines} 行・${limits.chat.chars} 字までを目安`))
  assert.match(ctx, new RegExp(`結論 [+] ${limits.hook.lines} 行・${limits.hook.chars} 字、箇条書き ${limits.hook.bullets} 個`))
})

test('limits.json が見つからなければ何も読まない', () => {
  assert.equal(loadLimits(fileURLToPath(new URL('./no-such-dir/', import.meta.url))), undefined)
})

test('共通ルールには報告の数値を書かない (数値は hook の差し込み文だけに置く)', () => {
  const rules = readFileSync(new URL('../CLAUDE.global.md', import.meta.url), 'utf8')
  const report = rules.slice(rules.indexOf('# 説明'), rules.indexOf('\n# ', rules.indexOf('# 説明')))
  assert.match(report, /visual-explain/)
  assert.doesNotMatch(report, /\d+\s*(行|字|件|個)/)
})

test('サブエージェントと REPLY_CHECK=off では差し込まない', () => {
  assert.equal(remind({ agent_id: 'a' }), undefined)
  process.env.REPLY_CHECK = 'off'
  try {
    assert.equal(remind({}), undefined)
  } finally {
    delete process.env.REPLY_CHECK
  }
})

test('URL・リンク先・Markdown の記号は字数に入れない', () => {
  assert.equal(measure('PR: https://github.com/o/r/pull/1').chars, 3)
  assert.equal(measure('[PR #1](https://github.com/o/r/pull/1) を出した').chars, 8)
  assert.equal(measure('**原因**は `a.mjs` です').chars, 10)
  assert.equal(measure('- あ\n1. い\n## う\n> え').chars, 4)
  // 字数で止まるのは本文が長いときだけ (URL が長くても止めない)
  const withUrl = `${'あ'.repeat(250)} https://example.com/${'x'.repeat(200)}`
  assert.equal(decide({ last_assistant_message: withUrl }, ''), undefined)
})

test('コミット・push・PR 作成の直後に基準を差し込む', () => {
  assert.equal(isWrapUp('Bash', { command: 'git commit -m "x"' }), true)
  assert.equal(isWrapUp('Bash', { command: 'git -C repo push -u origin b' }), true)
  assert.equal(isWrapUp('PowerShell', { command: 'gh pr create --fill' }), true)
  assert.equal(isWrapUp('mcp__github__create_pull_request', {}), true)
  assert.equal(isWrapUp('Bash', { command: 'git status' }), false)
  assert.equal(isWrapUp('Bash', { command: 'node --test' }), false)
  assert.equal(isWrapUp('Edit', { command: 'git commit' }), false)
  const out = remindAtWrapUp({ hook_event_name: 'PostToolUse', tool_name: 'Bash', tool_input: { command: 'git push' } })
  assert.equal(out.hookSpecificOutput.hookEventName, 'PostToolUse')
  assert.match(out.hookSpecificOutput.additionalContext, /3 行・200 字までを目安/)
  assert.match(out.hookSpecificOutput.additionalContext, /変更したファイルの一覧/)
  assert.equal(remindAtWrapUp({ tool_name: 'Bash', tool_input: { command: 'ls' } }), undefined)
  assert.equal(remindAtWrapUp({ agent_id: 'a', tool_name: 'Bash', tool_input: { command: 'git push' } }), undefined)
})
