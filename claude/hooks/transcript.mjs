// Claude Code の transcript (JSONL) を読む hook 共通の処理。reply-check.mjs と verify-check.mjs が使う。
// インストーラは、これを使う hook と同じフォルダへこのファイルも置く。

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
