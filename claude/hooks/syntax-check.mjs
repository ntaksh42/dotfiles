// PostToolUse hook: Write / Edit で書き換えた .mjs / .cjs / .ps1 / .psm1 の構文を確かめ、
// 誤りがあれば decision: block と理由を Claude に返す（ツールは実行済みなので、直すのは Claude）。
// tools/Install-QualityHooks.ps1 が ~/.claude/settings.json の PostToolUse に登録する。
// 対象外の拡張子、存在しないファイル、pwsh が無い環境の .ps1、hook 自体の失敗では何もしない。
import { spawnSync } from 'node:child_process'
import { existsSync } from 'node:fs'
import { extname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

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

export function decide(input) {
  const result = check(input.tool_input?.file_path)
  if (result.ok) return undefined
  return { decision: 'block', reason: `書き換えたファイルに構文エラーがある。直してから進める。\n${result.message}` }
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
