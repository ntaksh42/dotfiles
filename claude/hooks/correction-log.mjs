// UserPromptSubmit hook: ユーザーの訂正らしい入力を、直前の返信の末尾と一緒に 1 件 1 行で記録する。
// 同じ訂正が続くかを数えるための 2 週間の試行。Claude には何も渡さず、止めもしない。
// 記録先は %LOCALAPPDATA%\dotfiles\corrections.jsonl（この端末だけ）。1 行目に開始日時を書き、14 日たったら記録をやめて 1 度だけ知らせる。
// 語で拾うので、訂正でない入力も混ざる。集計するときに読んで外す。
// tools/Install-QualityHooks.ps1 が ~/.claude/settings.json の UserPromptSubmit に登録する。
// 環境変数 CORRECTION_LOG=off で無効にできる。失敗したときは何もしない（hook で作業を止めない）。
import { appendFileSync, closeSync, fstatSync, mkdirSync, openSync, readFileSync, readSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { parseTranscript } from './transcript.mjs'

const PERIOD_MS = 14 * 24 * 60 * 60 * 1000
const TAIL_BYTES = 256 * 1024
const CORRECTION = /いらない|要らない|不要|じゃな[いく]|ではなく|そうじゃ|違う|違って|やめて|なんで|勝手に|戻して|下手|長い|(?:見|読み|分かり|わかり|使い)(?:づら|にく)|読めない|前も|何度も|って言った|もっと/
// 自動実行、コマンド、ハーネスが入れた文は、人の訂正ではない
const NOT_HUMAN = /^\s*(?:[<\/]|\[(?:Orca sent|Request interrupted))/

export function correctionWord(prompt) {
  const text = String(prompt ?? '')
  return NOT_HUMAN.test(text) ? undefined : text.match(CORRECTION)?.[0]
}

// 最後のアシスタントの文章の末尾。何を訂正されたかを後で読むために残す
export function lastReply(transcriptText) {
  const texts = parseTranscript(String(transcriptText).split('\n'))
    .filter(e => e?.type === 'assistant' && !e.isSidechain && Array.isArray(e.message?.content))
    .map(e => e.message.content.filter(b => b?.type === 'text').map(b => b.text).join('\n').trim())
    .filter(Boolean)
  return (texts.at(-1) ?? '').slice(-200)
}

function tail(path) {
  const fd = openSync(path, 'r')
  try {
    const size = fstatSync(fd).size
    const buffer = Buffer.alloc(Math.min(size, TAIL_BYTES))
    readSync(fd, buffer, 0, buffer.length, size - buffer.length)
    return buffer.toString('utf8')
  } finally {
    closeSync(fd)
  }
}

function read(path) {
  try {
    return parseTranscript(readFileSync(path, 'utf8').split('\n').filter(Boolean))
  } catch (e) {
    if (e.code === 'ENOENT') return []
    throw e
  }
}

export function record(input, dir, now = Date.now()) {
  // 自動実行の入力では終わりの知らせも出さない（見る人がいない会話で使い切ってしまう）
  if (input.agent_id !== undefined || NOT_HUMAN.test(String(input.prompt ?? ''))) return undefined
  const path = join(dir, 'corrections.jsonl')
  const add = value => appendFileSync(path, `${JSON.stringify(value)}\n`)
  const lines = read(path)
  const at = new Date(now).toISOString()
  if (lines.some(l => l.ended)) return undefined
  const started = Date.parse(lines.find(l => l.started)?.started)
  if (now - started >= PERIOD_MS) {
    add({ ended: at })
    const count = lines.filter(l => l.prompt).length
    return { systemMessage: `訂正の記録を 2 週間で終えた（${count} 件）。「訂正の記録を集計して」と頼むと、続いている訂正を調べられる。記録: ${path}` }
  }
  if (Number.isNaN(started)) {
    mkdirSync(dir, { recursive: true })
    add({ started: at })
  }
  const word = correctionWord(input.prompt)
  if (!word) return undefined
  let reply = ''
  try {
    reply = lastReply(tail(input.transcript_path))
  } catch {
    // 会話の記録を読めなくても、入力は残す
  }
  // 長い貼り付けの後ろに書かれた訂正も読めるよう、拾った語の前後を残す
  const from = Math.max(0, input.prompt.indexOf(word) - 150)
  add({ at, word, prompt: input.prompt.slice(from, from + 300), reply, cwd: input.cwd, session: input.session_id })
  return undefined
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  try {
    if (process.env.CORRECTION_LOG !== 'off' && process.env.LOCALAPPDATA) {
      const result = record(JSON.parse(readFileSync(0, 'utf8')), join(process.env.LOCALAPPDATA, 'dotfiles'))
      if (result) process.stdout.write(JSON.stringify(result))
    }
  } catch {
    // 失敗しても何もしない
  }
}
