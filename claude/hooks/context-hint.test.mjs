// 実行: node --test claude/hooks/context-hint.test.mjs
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { decide } from './context-hint.mjs'

const usage = used => JSON.stringify({
  type: 'assistant',
  message: { usage: { input_tokens: 10, cache_creation_input_tokens: 0, cache_read_input_tokens: used - 10, output_tokens: 5 } },
})
const input = (size, extra = {}) => ({ hook_event_name: 'Stop', context_window: { context_window_size: size }, ...extra })

test('1M の窓は 400K を基準にし、85% を超えたら /compact を勧める', () => {
  const result = decide(input(1_000_000), [usage(100_000), usage(350_000)])
  assert.match(result.systemMessage, /\/compact/)
  assert.match(result.systemMessage, /350K/)
})

test('200K の窓は窓の大きさを基準にする', () => {
  assert.ok(decide(input(200_000), [usage(180_000)]))
  assert.equal(decide(input(200_000), [usage(100_000)]), undefined)
})

test('使用量が少なければ何も出さない', () => {
  assert.equal(decide(input(1_000_000), [usage(100_000)]), undefined)
})

test('hook として実行すると transcript の末尾から使用量を読む', t => {
  const dir = mkdtempSync(join(tmpdir(), 'context-hint-'))
  t.after(() => rmSync(dir, { recursive: true, force: true }))
  const transcript = join(dir, 't.jsonl')
  writeFileSync(transcript, `${'{"type":"user","pad":"' + 'x'.repeat(600 * 1024) + '"}\n'}${usage(360_000)}\n`)
  const script = fileURLToPath(new URL('./context-hint.mjs', import.meta.url))
  const out = spawnSync(process.execPath, [script], { input: JSON.stringify(input(1_000_000, { transcript_path: transcript })), encoding: 'utf8' })
  assert.equal(out.status, 0)
  assert.match(JSON.parse(out.stdout).systemMessage, /360K/)
})

test('context_window や usage が無い、stop_hook_active のときは何も出さない', () => {
  assert.equal(decide({ hook_event_name: 'Stop' }, [usage(390_000)]), undefined)
  assert.equal(decide(input(1_000_000), ['{"type":"user"}', 'not json']), undefined)
  assert.equal(decide(input(1_000_000, { stop_hook_active: true }), [usage(390_000)]), undefined)
})
