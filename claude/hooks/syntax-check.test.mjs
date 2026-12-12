// 実行: node --test claude/hooks/syntax-check.test.mjs
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { mkdtempSync, rmSync, utimesSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { changedByShell, check, decide } from './syntax-check.mjs'

const script = fileURLToPath(new URL('./syntax-check.mjs', import.meta.url))
const hasPwsh = spawnSync('pwsh', ['-NoProfile', '-Command', 'exit 0']).status === 0

function file(t, name, content) {
  const dir = mkdtempSync(join(tmpdir(), 'syntax check '))
  t.after(() => rmSync(dir, { recursive: true, force: true }))
  const path = join(dir, name)
  writeFileSync(path, content)
  return path
}

test('壊れた .mjs は行番号つきで知らせる', t => {
  const result = check(file(t, 'bad.mjs', 'const a = 1\nconst = 2\n'))
  assert.equal(result.ok, false)
  assert.match(result.message, /:2\b/)
  assert.equal(check(file(t, 'jsx.js', 'const a = <div/>\n')).ok, true)
})

test('正しい .mjs と対象外の拡張子は通す', t => {
  assert.equal(check(file(t, 'good.mjs', 'export const a = 1\n')).ok, true)
  assert.equal(check(file(t, 'note.md', '# (((')).ok, true)
})

test('存在しないファイルは通す', () => {
  assert.equal(check(join(tmpdir(), 'no-such-dir', 'x.mjs')).ok, true)
})

test('壊れた .ps1 は行番号つきで知らせる', { skip: !hasPwsh && 'pwsh が無い' }, t => {
  const result = check(file(t, '日本語 bad.ps1', '$a = 1\nif ($a -eq 1 {\n'))
  assert.equal(result.ok, false)
  assert.match(result.message, /^2:\d+:/m)
  assert.doesNotMatch(result.message, /�/)
  assert.equal(check(file(t, 'good.ps1', '$a = 1\nif ($a) { $a }\n')).ok, true)
})

test('hook として実行すると、壊れたファイルで decision: block を出す', t => {
  const path = file(t, 'bad.mjs', 'const = 2\n')
  const run = input => spawnSync(process.execPath, [script], { input: JSON.stringify(input), encoding: 'utf8' })
  const out = run({ hook_event_name: 'PostToolUse', tool_name: 'Edit', tool_input: { file_path: path } })
  assert.equal(out.status, 0)
  assert.equal(JSON.parse(out.stdout).decision, 'block')
  const ok = run({ hook_event_name: 'PostToolUse', tool_name: 'Edit', tool_input: { file_path: path.replace('bad', 'none') } })
  assert.equal(ok.stdout, '')
  const broken = spawnSync(process.execPath, [script], { input: '{not json', encoding: 'utf8' })
  assert.equal(broken.status, 0)
  assert.equal(broken.stdout, '')
})

test('シェルで書き換えたファイルは、cd・変数・Git Bash のパスをたどって見つける', t => {
  const path = file(t, 'bad.mjs', 'const = 2\n')
  const dir = dirname(path)
  const run = (command, extra) => changedByShell({ tool_name: 'Bash', cwd: tmpdir(), tool_input: { command }, ...extra })
  assert.deepEqual(run(`cd "${dir}" && sed -i s/a/b/ bad.mjs`), [path])
  assert.deepEqual(run(`D="${dir}"; python - <<'EOF'\nopen("$D/bad.mjs", "w")\nEOF`), [path])
  if (process.platform === 'win32') {
    const posix = dir.replace(/\\/g, '/').replace(/^([A-Za-z]):/, (_, d) => `/${d.toLowerCase()}`)
    assert.equal(run(`cat > "${posix}/bad.mjs" <<'EOF'\nx\nEOF`).length, 1)
  }
  assert.deepEqual(run('cat none.mjs'), [])
  assert.equal(decide({ tool_name: 'PowerShell', cwd: dir, tool_input: { command: 'Set-Content bad.mjs x' } }).decision, 'block')
})

test('コマンドの実行より前から壊れているファイルは、読んだだけなら知らせない', t => {
  const path = file(t, 'bad.mjs', 'const = 2\n')
  const old = new Date(Date.now() - 30_000)
  utimesSync(path, old, old)
  const input = { tool_name: 'Bash', cwd: dirname(path), tool_input: { command: 'cat bad.mjs' } }
  assert.equal(decide({ ...input, duration_ms: 100 }), undefined)
  assert.equal(decide({ ...input, duration_ms: 40_000 }).decision, 'block')
})
