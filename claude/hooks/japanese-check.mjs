// PreToolUse hook: 日本語の文章を書くツール呼び出しを、このセッションで japanese を読み込むまで止める。
// plugin や mod に依存しない単体スクリプト。~/.claude/settings.json の PreToolUse に登録して使う（tools/Install-JapaneseHook.ps1）。
// 対象は japanese の description と同じ範囲に絞る:
//   - Write / Edit / MultiEdit で、文書の拡張子（.md など）のファイルに仮名を含む文章を書く
//   - Bash / PowerShell で、仮名を含む PR・Issue・Work Item の本文や、複数行のコミットメッセージを書く
//   - Bash / PowerShell で、文書の拡張子のファイルに仮名を含む文章を書き込む（リダイレクト、sed -i、python などのインラインコード）。
//     一時フォルダのファイルは、シートの下書きなどに使うので対象にしない
// コードのファイル（コメント）、1 行のコミットメッセージ、HTML（visual-explain のシート）は対象にしない。
// 一度読み込めばセッションの終わりまで通す。サブエージェントの呼び出しは止めない。
// 環境変数 JAPANESE_CHECK=off で無効にできる。失敗したときは何もしない（hook で作業を止めない）。
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { expandVariables, pathsIn, stripHeredocs } from './transcript.mjs'

const SKILL_NAME = 'japanese'
const KANA = /[ぁ-ゖァ-ヺ]/
const DOC_EXTENSIONS = ['md', 'mdx', 'markdown', 'txt', 'rst', 'adoc']
const DOC_EXT = new RegExp(`\\.(${DOC_EXTENSIONS.join('|')})$`, 'i')
const TEMP_PATH = /(^|[\\/])(te?mp|scratchpad|chat-scratch)[\\/]|^(\$env:te?mp|%te?mp%|\$\{?(te?mp|TMPDIR)\}?)(?=[\\/])/i
// 出力をファイルへ向けるもの。-> や => は文章の矢印なので除く
const REDIRECT = /(?:(?<![-=])>>?|\btee\b(?:\s+-a)?)\s*(?:"([^"\n]*)"|'([^'\n]*)'|([^\s|;&<>()]+))/gi
// 文章をコマンドの中に書いて出力するもの。検索結果の保存（rg 'テスト' > a.txt）と区別する
const TEXT_SOURCE = /\b(?:echo|printf|Write-Output)\b|<<|(?:^|[\n;(])\s*(?:["']|Q\s*[|>])/i
const WRITE_CMDLET = /\b(?:Set-Content|Add-Content|Out-File)\b((?:"[^"]*"|'[^']*'|[^\n;|"'])*)/gi
// コマンドの中に書いたコードでファイルを書き換えるもの
const INLINE_CODE = /\b(?:python[\d.]*|node|ruby|perl)\s+(?:-\S+\s+)*(?:-\s|-$|-[ce]\b|<<)|\bpython[\d.]*\s+-(?=\s)/m
const CODE_WRITE = /\bwrite_text\b|\.write\(|\b(?:write|append)File(?:Sync)?\b/
const IN_PLACE = /\b(?:sed|perl)\s+(?:-\S+\s+)*-\w*i|\[(?:System\.)?IO\.File\]::(?:Write|Append)All/i
// 本文を書く CLI。gh の pr/issue の create・edit・comment・review、az の repos pr と boards work-item
const BODY_CLI = /\bgh\s+(pr|issue)\s+(create|edit|comment|review)\b|\baz\s+(repos\s+pr|boards\s+work-item)\b/

export function hasKana(text) {
  return KANA.test(String(text ?? ''))
}

// git commit のメッセージが複数行か（-m を 2 つ以上、またはメッセージに改行を含む）
export function isMultilineCommit(command) {
  const c = String(command ?? '')
  if (!/\bgit\s+commit\b/.test(c)) return false
  const m = c.match(/(^|\s)(-m|--message)(\s|=)/g)
  if (m && m.length >= 2) return true
  return /\n/.test(c.slice(c.search(/\bgit\s+commit\b/)))
}

// シェルから文書のファイルへ書き込むか
export function writesDocument(command) {
  const text = expandVariables(command)
  // 一時フォルダへ cd した後の相対パスも、一時フォルダのファイルとみなす
  const inTemp = /(?:^|[\n;&|])\s*(?:cd|Set-Location)\s+["']?[^\n;&|"']*[\\/](?:te?mp|scratchpad|chat-scratch)(?=[\\/"'\s;&|]|$)/i.test(text)
  const isDocument = p => !TEMP_PATH.test(p) && !(inTemp && !/^(?:[a-zA-Z]:|[\\/~])/.test(p))
  const shell = stripHeredocs(text)
  const targets = []
  if (TEXT_SOURCE.test(shell)) for (const m of shell.matchAll(REDIRECT)) targets.push(m[1] ?? m[2] ?? m[3])
  for (const m of shell.matchAll(WRITE_CMDLET)) targets.push(...pathsIn(m[1], DOC_EXTENSIONS))
  if (targets.some(p => DOC_EXT.test(p) && isDocument(p))) return true
  const inline = (INLINE_CODE.test(shell) && CODE_WRITE.test(text)) || IN_PLACE.test(shell)
  return inline && pathsIn(text, DOC_EXTENSIONS).some(isDocument)
}

// このツール呼び出しが japanese の対象か
export function needsSkill(toolName, toolInput) {
  const input = toolInput ?? {}
  const path = String(input.file_path ?? '')
  switch (toolName) {
    case 'Write':
      return DOC_EXT.test(path) && hasKana(input.content)
    case 'Edit':
      return DOC_EXT.test(path) && hasKana(input.new_string)
    case 'MultiEdit':
      return DOC_EXT.test(path) && Array.isArray(input.edits) && input.edits.some(e => hasKana(e?.new_string))
    case 'Bash':
    case 'PowerShell': {
      const command = String(input.command ?? '')
      if (!hasKana(command)) return false
      return BODY_CLI.test(command) || isMultilineCommit(command) || writesDocument(command)
    }
    default:
      return false
  }
}

// このセッションで japanese を読み込んだか（Skill ツールの呼び出しか、/japanese の入力）
export function loadedSkill(transcriptLines) {
  for (const l of transcriptLines) {
    if (!l.includes(SKILL_NAME)) continue
    if (l.includes(`<command-name>/${SKILL_NAME}</command-name>`)) return true
    let e
    try {
      e = JSON.parse(l)
    } catch {
      continue
    }
    const content = e?.message?.content
    if (e?.type === 'assistant' && Array.isArray(content) &&
      content.some(b => b?.type === 'tool_use' && b.name === 'Skill' && String(b.input?.skill ?? '').endsWith(SKILL_NAME))) {
      return true
    }
  }
  return false
}

export function decide(input, transcriptText) {
  if (process.env.JAPANESE_CHECK === 'off') return undefined
  if (input.agent_id !== undefined) return undefined
  if (!needsSkill(input.tool_name, input.tool_input)) return undefined
  if (transcriptText === undefined) return undefined
  if (loadedSkill(transcriptText.split('\n'))) return undefined
  return {
    hookSpecificOutput: {
      hookEventName: 'PreToolUse',
      permissionDecision: 'deny',
      permissionDecisionReason:
        `日本語の文章を書く前に、Skill ツールで ${SKILL_NAME} を読み込んでください。` +
        '読み込んだら、その「書くとき」に沿って文章を見直し、同じ操作をもう一度実行します。このセッションでは以後止めません。',
    },
  }
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  let raw = ''
  process.stdin.setEncoding('utf8')
  process.stdin.on('data', chunk => (raw += chunk))
  process.stdin.on('end', () => {
    try {
      const input = JSON.parse(raw || '{}')
      let transcript
      try {
        transcript = input.transcript_path ? readFileSync(input.transcript_path, 'utf8') : undefined
      } catch {
        transcript = undefined
      }
      const result = decide(input, transcript)
      if (result) process.stdout.write(JSON.stringify(result))
    } catch {
      // 失敗しても何もしない
    }
  })
}
