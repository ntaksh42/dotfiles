// Stop hook: コンテキストの使用量が自動 compact の基準の 85% を超えたら、/compact を勧める一文をユーザーに出す。
// Claude は止めない（systemMessage だけ）。tools/Install-QualityHooks.ps1 が ~/.claude/settings.json の Stop に登録する。
// 窓の大きさは入力の context_window.context_window_size（2.1.345 以降）、使用量は transcript の最後の usage から求める。
// 1M の窓は約 400K で自動 compact が始まるので、そこを基準にする。
import { closeSync, fstatSync, openSync, readSync } from 'node:fs'
import { resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const RATIO = 0.85
const LARGE_WINDOW = 1_000_000
const LARGE_WINDOW_LIMIT = 400_000

function lastUsedTokens(lines) {
  for (let i = lines.length - 1; i >= 0; i--) {
    let e
    try {
      e = JSON.parse(lines[i])
    } catch {
      continue
    }
    const u = e?.type === 'assistant' ? e.message?.usage : undefined
    if (u) return (u.input_tokens ?? 0) + (u.cache_creation_input_tokens ?? 0) + (u.cache_read_input_tokens ?? 0)
  }
  return undefined
}

// transcript は数十 MB になるので、末尾だけを読む（最後の usage はそこにある）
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
  if (!Number.isFinite(size) || size <= 0) return undefined
  const used = lastUsedTokens(transcriptLines)
  if (!used) return undefined
  const limit = size >= LARGE_WINDOW ? LARGE_WINDOW_LIMIT : size
  if (used < limit * RATIO) return undefined
  return { systemMessage: `コンテキストが ${k(used)} / ${k(limit)} に達した。区切りのよいところで /compact を実行すると、自動 compact で文脈が切れるのを避けられる。` }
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
