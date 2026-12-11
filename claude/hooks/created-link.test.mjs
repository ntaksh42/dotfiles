// 実行: node --test claude/hooks/created-link.test.mjs
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { decide, linkOf } from './created-link.mjs'

const script = fileURLToPath(new URL('./created-link.mjs', import.meta.url))

const pr = {
  pullRequestId: 42,
  title: 'Fix login',
  repository: {
    name: 'web',
    url: 'https://dev.azure.com/org/1111/_apis/git/repositories/2222',
    project: { id: '1111', name: 'My Project' },
  },
}

test('PR の API URL からブラウザで開ける URL を組み立てる', () => {
  assert.deepEqual(linkOf(pr), {
    title: 'PR 42 Fix login',
    url: 'https://dev.azure.com/org/My%20Project/_git/web/pullrequest/42',
  })
})

test('PR に webUrl があればそれを使う', () => {
  const o = { ...pr, repository: { ...pr.repository, webUrl: 'https://dev.azure.com/org/p/_git/web' } }
  assert.equal(linkOf(o).url, 'https://dev.azure.com/org/p/_git/web/pullrequest/42')
})

test('Work Item は _links.html を使い、無ければ API URL を置き換える', () => {
  const fields = { 'System.WorkItemType': 'Bug', 'System.Title': 'Crash' }
  assert.deepEqual(linkOf({ id: 7, fields, _links: { html: { href: 'https://dev.azure.com/org/p/_workitems/edit/7' } } }), {
    title: 'Bug 7 Crash',
    url: 'https://dev.azure.com/org/p/_workitems/edit/7',
  })
  assert.equal(
    linkOf({ id: 7, fields, url: 'https://dev.azure.com/org/_apis/wit/workItems/7' }).url,
    'https://dev.azure.com/org/_workitems/edit/7',
  )
})

test('作成コマンドの出力から systemMessage を作る。前後の警告は無視する', () => {
  const result = decide({
    tool_input: { command: 'az repos pr create --title "Fix login"' },
    tool_response: { stdout: `WARNING: preview\n${JSON.stringify(pr)}\n` },
  })
  assert.equal(result.systemMessage, '作成: PR 42 Fix login\nhttps://dev.azure.com/org/My%20Project/_git/web/pullrequest/42')
})

test('作成以外のコマンドや JSON でない出力では何も出さない', () => {
  assert.equal(decide({ tool_input: { command: 'az repos pr list' }, tool_response: { stdout: JSON.stringify(pr) } }), undefined)
  assert.equal(decide({ tool_input: { command: 'az repos pr create -o table' }, tool_response: { stdout: 'ID  Title' } }), undefined)
})

test('壊れた入力でも何も出さずに終わる', () => {
  const result = spawnSync(process.execPath, [script], { input: '{not json', encoding: 'utf8' })
  assert.equal(result.status, 0)
  assert.equal(result.stdout, '')
})
