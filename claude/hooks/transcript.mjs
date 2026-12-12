// hook 共通の処理。Claude Code の transcript (JSONL) と、シェルのコマンド文字列を読む。
// インストーラは、これを使う hook と同じフォルダへこのファイルも置く。

import { homedir, tmpdir } from 'node:os'

// 1 行 1 JSON の transcript を読む。壊れた行は読み飛ばす
export function parseTranscript(lines) {
  const entries = []
  for (const l of lines) {
    try {
      entries.push(JSON.parse(l))
    } catch {
      // 壊れた行は読み飛ばす
    }
  }
  return entries
}

// 人が入力したプロンプトか (メタ情報、サブエージェント、ツール結果の返送は除く)
export function isRealPrompt(e) {
  if (e?.type !== 'user' || e.isMeta || e.isSidechain) return false
  const c = e.message?.content
  if (typeof c === 'string') return c.trim() !== ''
  return Array.isArray(c) && c.some(b => b?.type === 'text' && String(b.text ?? '').trim() !== '') && !c.some(b => b?.type === 'tool_result')
}

// このターン (最後の本物のユーザー入力より後) の、アシスタントのツール呼び出し
export function toolUsesThisTurn(transcriptLines) {
  const entries = parseTranscript(transcriptLines)
  let start = 0
  entries.forEach((e, i) => {
    if (isRealPrompt(e)) start = i
  })
  return entries.slice(start)
    .filter(e => e.type === 'assistant' && Array.isArray(e.message?.content))
    .flatMap(e => e.message.content.filter(b => b?.type === 'tool_use'))
}

// コマンド文字列から、ヒアドキュメントの本文と PowerShell の here-string の中身を取り除く。
// 本文の中の「> a.md」などを、シェルの書き込みと取り違えないため
export function stripHeredocs(command) {
  return String(command ?? '')
    .replace(/<<-?\s*(['"]?)(\w+)\1([^\n]*)\n[\s\S]*?\n\s*\2[ \t]*(?=\r?\n|$)/g, '<<$2$3')
    .replace(/@(['"])\r?\n[\s\S]*?\r?\n\1@/g, 'Q')
}

// 同じコマンドの中で代入した変数（S="C:/x"、$S = 'C:/x'）を、後ろの $S と ${S} に当てはめる。
// 代入が見つからない変数はそのまま残す
export function expandVariables(command) {
  const text = String(command ?? '')
  const values = new Map()
  for (const m of text.matchAll(/(?:^|[\n;&|]|\bexport)[ \t]*\$?([A-Za-z_]\w*)[ \t]*=[ \t]*(?:"([^"\n]*)"|'([^'\n]*)'|([^\s;&|"']+))/g)) {
    values.set(m[1], m[2] ?? m[3] ?? m[4])
  }
  return text.replace(/\$(?:\{(\w+)\}|(\w+))/g, (all, braced, plain) => values.get(braced ?? plain) ?? all)
}

// コマンドに出てくる、指定した拡張子のパス
export function pathsIn(command, extensions) {
  const ext = `\\.(?:${extensions.join('|')})(?![\\w.-])`
  const pattern = new RegExp(`"([^"\\n]{0,400}?${ext})"|'([^'\\n]{0,400}?${ext})'|([^\\s"'\`|;&<>()=,]{1,400}?${ext})`, 'gi')
  return [...String(command ?? '').matchAll(pattern)].map(m => m[1] ?? m[2] ?? m[3])
}

// Git Bash の /c/x、/tmp/x、~/x を Windows のパスにする
export function nativePath(path) {
  if (/^~(?=[\\/]|$)/.test(path)) return homedir() + path.slice(1)
  if (process.platform !== 'win32') return path
  if (/^\/tmp(?=\/|$)/.test(path)) return tmpdir() + path.slice(4)
  return path.replace(/^\/([a-zA-Z])(?=\/|$)/, '$1:')
}
