// 実行: node --test claude/hooks/deploy-check.test.mjs
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { needsRefresh, notice, readStatus } from './deploy-check.mjs'

const HOUR = 60 * 60 * 1000
const now = Date.parse('2026-12-12T12:00:00Z')
const status = (hoursAgo, stale = []) => ({ checkedAt: new Date(now - hoursAgo * HOUR).toISOString(), stale })

test('古い項目があるときだけ、項目と直し方を知らせる', () => {
  const stale = [{ target: 'dotfiles skills', fix: 'Install-DevTools' }, { target: 'quality hooks', fix: 'Install-DevTools' }]
  const out = notice(status(1, stale))
  assert.match(out.systemMessage, /dotfiles skills、quality hooks。直すには Install-DevTools を/)
  assert.match(out.hookSpecificOutput.additionalContext, /quality hooks/)
  assert.equal(notice(status(1)), undefined)
  assert.equal(notice(undefined), undefined)
})

test('12 時間で調べ直し、失敗が続く間は 1 時間空ける', () => {
  assert.equal(needsRefresh(status(1), undefined, now), false)
  assert.equal(needsRefresh(status(13), undefined, now), true)
  assert.equal(needsRefresh(undefined, undefined, now), true)
  assert.equal(needsRefresh(undefined, now - HOUR / 2, now), false)
  assert.equal(needsRefresh(undefined, now - 2 * HOUR, now), true)
})

test('hook として実行すると、保存した結果を出す。壊れた結果では何も出さない', t => {
  const local = mkdtempSync(join(tmpdir(), 'deploy check '))
  t.after(() => rmSync(local, { recursive: true, force: true }))
  mkdirSync(join(local, 'dotfiles'))
  const path = join(local, 'dotfiles', 'deploy-status.json')
  // 裏の調べ直しを始めさせない
  writeFileSync(join(local, 'dotfiles', 'deploy-status.attempt'), '')
  const run = () => spawnSync(process.execPath, [fileURLToPath(new URL('./deploy-check.mjs', import.meta.url))], {
    input: '{}', encoding: 'utf8', env: { ...process.env, LOCALAPPDATA: local, DEPLOY_CHECK: '' },
  })
  writeFileSync(path, JSON.stringify({ checkedAt: '2026-12-12T07:16:00.1234567Z', stale: [{ target: 'a', fix: 'b' }] }))
  assert.match(JSON.parse(run().stdout).systemMessage, /: a。/)
  writeFileSync(path, '{broken')
  assert.equal(readStatus(path), undefined)
  const broken = run()
  assert.equal(broken.status, 0)
  assert.equal(broken.stdout, '')
})
