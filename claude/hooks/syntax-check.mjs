// PostToolUse hook: 書き換えた .mjs / .cjs / .ps1 / .psm1 の構文を確かめ、
// Write / Edit は渡されたファイルを、Bash / PowerShell はコマンドに名前が出てくるファイルのうち
// 実行中に更新されたものを見る。名前を出さずに書き換えたファイル（スクリプトの中で組み立てたパスなど）は見つけられない。
// 誤りがあれば decision: block と理由を Claude に返す（ツールは実行済みなので、直すのは Claude）。
// tools/Install-QualityHooks.ps1 が ~/.claude/settings.json の PostToolUse に登録する。
// 対象外の拡張子、存在しないファイル、pwsh が無い環境の .ps1、hook 自体の失敗では何もしない。
import { spawnSync } from 'node:child_process'
import { existsSync, statSync } from 'node:fs'
import { extname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { expandVariables, nativePath, pathsIn } from './transcript.mjs'

// .js は JSX や Flow を含むことがあり node --check で誤検知するので、対象にしない
const JS = new Set(['.mjs', '.cjs'])
const PS = new Set(['.ps1', '.psm1'])

// パスは環境変数で渡し、PowerShell のコマンド文字列に埋め込まない（空白や引用符を含むパスのため）。
// 日本語の Windows では標準出力が既定で Shift_JIS になり文字化けするので、UTF-8 に切り替える
const PS_PARSE = `[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false); $e = $null; $null = [System.Management.Automation.Language.Parser]::ParseFile($env:SYNTAX_CHECK_PATH, [ref]$null, [ref]$e); foreach ($x in $e) { "$($x.Extent.StartLineNumber):$($x.Extent.StartColumnNumber): $($x.Message)" }`

export function check(filePath) {
  const ext = extname(String(filePath ?? '')).toLowerCase()
  if (!(JS.has(ext) || PS.has(ext)) || !existsSync(filePath)) return { ok: true }
  if (JS.has(ext)) {
    const r = spawnSync(process.execPath, ['--check', filePath], { encoding: 'utf8', timeout: 8000 })
    if (r.status === 0 || r.error) return { ok: true }
    return { ok: false, message: r.stderr.trim().split(/\r?\n/).slice(0, 6).join('\n') }
  }
  const r = spawnSync('pwsh', ['-NoProfile', '-NonInteractive', '-Command', PS_PARSE], {
    encoding: 'utf8',
    timeout: 8000,
    env: { ...process.env, SYNTAX_CHECK_PATH: filePath },
  })
  if (r.error || r.status !== 0) return { ok: true }
  const errors = r.stdout.trim()
  return errors ? { ok: false, message: `${filePath}\n${errors.split(/\r?\n/).slice(0, 6).join('\n')}` } : { ok: true }
}

// コマンドの実行時間が入力に無いときに、さかのぼって見る時間
const DEFAULT_WINDOW_MS = 60_000
// ファイルの時刻の誤差と、hook が動き出すまでの遅れ
const MARGIN_MS = 3_000
const MAX_FILES = 8

// シェルのコマンドが書き換えたファイル。cd した先からの相対パスも探す
export function changedByShell(input, now = Date.now()) {
  const command = expandVariables(input.tool_input?.command)
  const names = pathsIn(command, [...JS, ...PS].map(e => e.slice(1)))
  if (names.length === 0) return []
  const bases = [input.cwd ?? process.cwd()]
  for (const m of command.matchAll(/(?:^|[\n;&|(])\s*(?:cd|pushd|Set-Location|Push-Location)\s+(?:-(?:Literal)?Path\s+)?(?:"([^"\n]+)"|'([^'\n]+)'|([^\s;&|)]+))/gi)) {
    bases.push(resolve(bases.at(-1), nativePath(m[1] ?? m[2] ?? m[3])))
  }
  const since = now - (Number.isFinite(input.duration_ms) ? input.duration_ms : DEFAULT_WINDOW_MS) - MARGIN_MS
  const found = new Set()
  for (const name of names) {
    for (const base of bases) {
      const path = resolve(base, nativePath(name))
      const stat = statSync(path, { throwIfNoEntry: false })
      if (stat?.isFile() && stat.mtimeMs >= since) found.add(path)
    }
  }
  return [...found].slice(0, MAX_FILES)
}

export function decide(input) {
  const files = /^(Bash|PowerShell)$/.test(String(input.tool_name))
    ? changedByShell(input)
    : [input.tool_input?.file_path]
  const errors = files.map(check).filter(r => !r.ok).map(r => r.message)
  if (errors.length === 0) return undefined
  return { decision: 'block', reason: `書き換えたファイルに構文エラーがある。直してから進める。\n${errors.join('\n')}` }
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  let raw = ''
  process.stdin.setEncoding('utf8')
  process.stdin.on('data', chunk => (raw += chunk))
  process.stdin.on('end', () => {
    try {
      const result = decide(JSON.parse(raw || '{}'))
      if (result) process.stdout.write(JSON.stringify(result))
    } catch {
      // 失敗しても何もしない
    }
  })
}
