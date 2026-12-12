// Stop hook: コンテキストの使用量が自動 compact の開始点の 85% を超えたら、/compact を勧める一文をユーザーに出す。
// Claude は止めない（systemMessage だけ）。tools/Install-QualityHooks.ps1 が ~/.claude/settings.json の Stop に登録する。
// 窓の大きさは入力の context_window.context_window_size（2.1.345 以降）、使用量は transcript の usage から求める。
// /context の実測（2.1.346）では、1M の窓も予算は 400K で、自動 compact の余白は 33K だった。
// 同じ文を毎ターン出さないよう、前のターンの終わりに基準を下回っていて、このターンで超えたときだけ出す。
import { closeSync, fstatSync, openSync, readSync } from 'node:fs'
import { resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { isRealPrompt } from './transcript.mjs'

const RATIO = 0.85
const BUDGET_CAP = 400_000
const AUTOCOMPACT_BUFFER = 33_000

const usedOf = e => {
  const u = e?.type === 'assistant' ? e.message?.usage : undefined
  return u ? (u.input_tokens ?? 0) + (u.cache_creation_input_tokens ?? 0) + (u.cache_read_input_tokens ?? 0) : 0
}

// このターンの最後の使用量と、前のターンの最後の使用量（無ければ 0）
function usage(lines) {
  const entries = []
  for (const line of lines) {
    try {
      entries.push(JSON.parse(line))
    } catch {
      // 末尾読みで切れた行や空行は捨てる
    }
  }
  let current = 0
  let previous = 0
  let inCurrentTurn = true
  for (let i = entries.length - 1; i >= 0; i--) {
    const used = usedOf(entries[i])
    if (inCurrentTurn) {
      if (used && !current) current = used
      if (isRealPrompt(entries[i])) inCurrentTurn = false
    } else if (used) {
      previous = used
      break
    }
  }
  return { current, previous }
}

// transcript は数十 MB になるので、末尾だけを読む（直近 2 ターンの usage はそこにある）
const TAIL_BYTES = 512 * 1024
function tail(path) {
  const fd = openSync(path, 'r')
  try {
    const size = fstatSync(fd).size
    const length = Math.min(size, TAIL_BYTES)
    const buf = Buffer.alloc(length)
    readSync(fd, buf, 0, length, size - length)
    return buf.toString('utf8')
  } finally {
    closeSync(fd)
  }
}

const k = n => `${Math.round(n / 1000)}K`

export function decide(input, transcriptLines) {
  if (input.stop_hook_active) return undefined
  const size = input.context_window?.context_window_size
  if (!Number.isFinite(size) || size <= AUTOCOMPACT_BUFFER) return undefined
  const { current, previous } = usage(transcriptLines)
  const limit = Math.min(size, BUDGET_CAP) - AUTOCOMPACT_BUFFER
  const threshold = limit * RATIO
  if (current < threshold || previous >= threshold) return undefined
  return { systemMessage: `コンテキストが ${k(current)} / ${k(limit)}（自動 compact の開始点）に達した。区切りのよいところで /compact を実行すると、自動 compact で文脈が切れるのを避けられる。` }
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  let raw = ''
  process.stdin.setEncoding('utf8')
  process.stdin.on('data', chunk => (raw += chunk))
  process.stdin.on('end', () => {
    try {
      const input = JSON.parse(raw || '{}')
      const lines = input.transcript_path ? tail(input.transcript_path).split('\n') : []
      const result = decide(input, lines)
      if (result) process.stdout.write(JSON.stringify(result))
    } catch {
      // 失敗しても何もしない
    }
  })
}
