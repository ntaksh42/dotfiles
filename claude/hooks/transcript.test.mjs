// 実行: node --test claude/hooks/transcript.test.mjs
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { isRealPrompt, parseTranscript, toolUsesThisTurn } from './transcript.mjs'

const user = text => JSON.stringify({ type: 'user', message: { content: [{ type: 'text', text }] } })
const tool = name => JSON.stringify({ type: 'assistant', message: { content: [{ type: 'tool_use', name, input: {} }] } })
const result = () => JSON.stringify({ type: 'user', message: { content: [{ type: 'tool_result', content: 'ok' }] } })

test('壊れた行は読み飛ばす', () => {
  assert.deepEqual(parseTranscript(['{"a":1}', '{broken', '']), [{ a: 1 }])
})

test('ツール結果・メタ情報・サブエージェントは人の入力に数えない', () => {
  assert.equal(isRealPrompt(JSON.parse(user('直して'))), true)
  assert.equal(isRealPrompt(JSON.parse(result())), false)
  assert.equal(isRealPrompt({ type: 'user', isMeta: true, message: { content: 'x' } }), false)
  assert.equal(isRealPrompt({ type: 'user', isSidechain: true, message: { content: 'x' } }), false)
})

test('最後の人の入力より後のツール呼び出しだけを返す', () => {
  const uses = toolUsesThisTurn([user('前'), tool('Read'), user('今'), tool('Edit'), result(), tool('Bash')])
  assert.deepEqual(uses.map(b => b.name), ['Edit', 'Bash'])
})
