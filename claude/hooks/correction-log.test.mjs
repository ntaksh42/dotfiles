// 実行: node --test claude/hooks/correction-log.test.mjs
import assert from 'node:assert/strict'
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'
import { correctionWord, record } from './correction-log.mjs'

const DAY = 24 * 60 * 60 * 1000
const start = Date.parse('2026-12-30T00:00:00Z')
function folder(t) {
  const dir = mkdtempSync(join(tmpdir(), 'correction log '))
  t.after(() => rmSync(dir, { recursive: true, force: true }))
  return dir
}
const rows = dir => readFileSync(join(dir, 'corrections.jsonl'), 'utf8').trim().split('\n').map(l => JSON.parse(l))

test('訂正らしい入力だけを拾い、自動実行とコマンドは拾わない', () => {
  for (const p of ['見ればわかるからいらない', 'そうじゃなくて、Ctrl+K のほう', '図の使い方下手じゃない？']) assert.ok(correctionWord(p), p)
  for (const p of ['PR を作って', '[Orca sent this automation run.] 不要な worktree を消す', '/impl 不要なボタンを消す', '<task-notification>不要</task-notification>', undefined]) assert.equal(correctionWord(p), undefined, p)
})

test('入力と直前の返信の末尾を 1 行で残す', t => {
  const dir = folder(t)
  const transcript = join(dir, 't.jsonl')
  const say = text => JSON.stringify({ type: 'assistant', message: { content: [{ type: 'text', text }] } })
  writeFileSync(transcript, [say('古い返信'), say('ラベルを足しました')].join('\n'))
  assert.equal(record({ prompt: 'これいらない', transcript_path: transcript, cwd: 'E:/x', session_id: 's' }, dir, start), undefined)
  record({ prompt: '次へ進んで', transcript_path: transcript }, dir, start)
  const [head, row, ...rest] = rows(dir)
  assert.ok(head.started)
  assert.deepEqual([row.word, row.prompt, row.reply, row.cwd, row.session], ['いらない', 'これいらない', 'ラベルを足しました', 'E:/x', 's'])
  assert.equal(rest.length, 0)
})

test('長い入力では、拾った語の前後を残す', t => {
  const dir = folder(t)
  record({ prompt: `${'x'.repeat(1000)}これは違う` }, dir, start)
  assert.match(rows(dir)[1].prompt, /これは違う$/)
})

test('会話の記録が無くても入力は残し、サブエージェントでは何もしない', t => {
  const dir = folder(t)
  record({ prompt: 'いらない', agent_id: 'a' }, dir, start)
  assert.equal(existsSync(join(dir, 'corrections.jsonl')), false)
  record({ prompt: 'いらない' }, dir, start)
  assert.equal(rows(dir)[1].reply, '')
})

test('14 日たったら 1 度だけ件数を知らせ、以後は記録しない', t => {
  const dir = folder(t)
  record({ prompt: 'いらない' }, dir, start)
  record({ prompt: 'もっと短く' }, dir, start + 13 * DAY)
  assert.equal(record({ prompt: '[Orca sent this automation run.] 不要' }, dir, start + 14 * DAY), undefined)
  assert.match(record({ prompt: 'いらない' }, dir, start + 14 * DAY).systemMessage, /2 件/)
  assert.equal(record({ prompt: 'いらない' }, dir, start + 15 * DAY), undefined)
  assert.equal(rows(dir).length, 4)
})
