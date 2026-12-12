// 実行: node --test claude/hooks/review-check.test.mjs
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'
import { alreadyReviewed, changedFiles, decide, isCommit } from './review-check.mjs'

function repo(t, files) {
  const dir = mkdtempSync(join(tmpdir(), 'review check '))
  t.after(() => rmSync(dir, { recursive: true, force: true }))
  execFileSync('git', ['init', '-q'], { cwd: dir })
  for (const f of files) writeFileSync(join(dir, f), 'x\n')
  return dir
}
const git = (dir, ...args) => execFileSync('git', args, { cwd: dir, stdio: 'ignore' })
const line = (type, ...content) => JSON.stringify({ type, message: { role: type, content } })
const use = (id, name, input) => line('assistant', { type: 'tool_use', id, name, input })
const result = (id, content, is_error = false) => line('user', { type: 'tool_result', tool_use_id: id, content, is_error })
const commit = 'git add -A && git commit -m "x"'
const input = (cwd, command = commit) => ({ tool_name: 'Bash', cwd, tool_input: { command } })

test('3 ファイル以上のコミットは止め、2 ファイルなら通す', t => {
  const out = decide(input(repo(t, ['a', 'b', '日本 c'])), '')
  assert.equal(out.hookSpecificOutput.permissionDecision, 'deny')
  assert.match(out.hookSpecificOutput.permissionDecisionReason, /3 ファイル/)
  assert.equal(decide(input(repo(t, ['a', 'b'])), ''), undefined)
})

test('コミットに入らない変更は数えない', t => {
  const dir = repo(t, ['a', 'b', 'c', 'd'])
  assert.deepEqual(changedFiles('git commit -m x', dir), [])
  assert.deepEqual(changedFiles('git add a "b" && git commit -m x', dir).sort(), ['a', 'b'])
  git(dir, 'add', 'a')
  assert.deepEqual(changedFiles('git commit -m x', dir), ['a'])
  assert.equal(changedFiles('git add . && git commit -m x', dir).length, 4)
})

test('commit -am は追跡中の変更だけを数える', t => {
  const dir = repo(t, ['a', 'b'])
  git(dir, 'add', '-A')
  git(dir, '-c', 'user.name=t', '-c', 'user.email=t@example.com', 'commit', '-qm', 'x')
  writeFileSync(join(dir, 'a'), 'changed\n')
  writeFileSync(join(dir, 'new'), 'x\n')
  assert.deepEqual(changedFiles('git commit -am x', dir), ['a'])
})

test('cd と git -C の先のリポジトリを見る', t => {
  const dir = repo(t, ['a', 'b', 'c'])
  mkdirSync(join(dir, 'sub'))
  assert.equal(changedFiles(`cd "${dir}" && git add -A && git commit -m x`, tmpdir()).length, 3)
  assert.equal(changedFiles(`git -C "${dir}" add -A; git -C "${dir}" commit -m x`, tmpdir()).length, 3)
})

test('コミットの判定は、メッセージの中の語や別のコマンドに反応しない', () => {
  assert.equal(isCommit('git -C /x commit -m "a"'), true)
  assert.equal(isCommit('git commit -m "--amend を説明"'), true)
  assert.equal(isCommit('git -c user.name=x commit -m a'), true)
  assert.equal(isCommit('git commit --amend -m x'), false)
  assert.equal(isCommit('git commit --no-edit'), false)
  assert.equal(isCommit('git commit-tree x'), false)
  assert.equal(isCommit('echo "git commit"'), false)
  assert.equal(isCommit('git log --oneline'), false)
})

test('査読の後と、1 度差し戻した後は通す。コミットが成功したら次はまた促す', () => {
  const reviewer = use('r', 'Agent', { subagent_type: 'dotfiles:reviewer', description: 'x' })
  const denied = [use('c1', 'Bash', { command: commit }), result('c1', '[review-check] 3 ファイル', true)]
  const done = [use('c2', 'Bash', { command: commit }), result('c2', 'ok')]
  assert.equal(alreadyReviewed(''), false)
  assert.equal(alreadyReviewed(reviewer), true)
  assert.equal(alreadyReviewed(use('r', 'Agent', { description: 'ブランチ全体の査読' })), true)
  assert.equal(alreadyReviewed(denied.join('\n')), true)
  assert.equal(alreadyReviewed([reviewer, ...done].join('\n')), false)
  assert.equal(alreadyReviewed(use('x', 'Agent', { description: 'changelog を読む' })), false)
  // この hook のソースを読んだだけでは、差し戻したとみなさない
  assert.equal(alreadyReviewed([use('g', 'Bash', { command: 'cat review-check.mjs' }), result('g', '[review-check]')].join('\n')), false)
})

test('サブエージェント・無効化・transcript なしは通す', t => {
  const dir = repo(t, ['a', 'b', 'c'])
  assert.equal(decide({ ...input(dir), agent_id: 'a1' }, ''), undefined)
  assert.equal(decide(input(dir), undefined), undefined)
  process.env.REVIEW_CHECK = 'off'
  try {
    assert.equal(decide(input(dir), ''), undefined)
  } finally {
    delete process.env.REVIEW_CHECK
  }
})
