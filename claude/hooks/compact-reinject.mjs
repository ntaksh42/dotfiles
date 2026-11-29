import { execFileSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

function git(cwd, args) {
  try {
    return execFileSync('git', ['--no-optional-locks', ...args], {
      cwd,
      encoding: 'utf8',
      stdio: ['ignore', 'pipe', 'ignore'],
      timeout: 2000,
      windowsHide: true,
    }).trimEnd()
  } catch {
    return undefined
  }
}

function gitContext(cwd) {
  if (typeof cwd !== 'string' || !cwd || git(cwd, ['rev-parse', '--is-inside-work-tree']) !== 'true') return []

  const context = []
  const branch = git(cwd, ['symbolic-ref', '--quiet', '--short', 'HEAD'])
  const status = git(cwd, ['status', '--short'])
  const log = git(cwd, ['log', '--oneline', '-5'])
  if (branch) context.push('現在の Git ブランチは ' + branch + ' です。')
  if (status === '') context.push('Git の作業ツリーに変更はありません。')
  if (status) context.push('git status --short の先頭 20 行です。\n' + status.split(/\r?\n/).slice(0, 20).join('\n'))
  if (log) context.push('直近の Git コミットです（最大 5 件）。\n' + log)
  return context
}

function skillNames(transcript) {
  if (typeof transcript !== 'string') return []
  const skills = new Set()
  for (const line of transcript.split('\n')) {
    let entry
    try {
      entry = JSON.parse(line)
    } catch {
      continue
    }
    if (entry?.type !== 'assistant' || entry.isSidechain || !Array.isArray(entry.message?.content)) continue
    for (const block of entry.message.content) {
      const name = block?.input?.skill
      if (block?.type === 'tool_use' && block.name === 'Skill' && typeof name === 'string' && /^\S+$/.test(name)) {
        skills.add(name)
      }
    }
  }
  return [...skills]
}

// SessionStart (source: compact) の出力を作る。Codex からも codex-check.mjs 経由で呼ぶ
export function reinject(input, transcriptText) {
  if (input?.hook_event_name !== 'SessionStart' || input.source !== 'compact') return undefined
  const context = gitContext(input.cwd)
  const skills = skillNames(transcriptText)
  if (skills.length) {
    context.push(
      'compaction 後に残る skill 本文は先頭部分です。手順を確認するときは、Skill ツールで再度読み込めます。\n' +
      'このセッションで Skill ツールが呼び出した skill は次のとおりです。\n' + skills.join('\n'),
    )
  }
  if (!context.length) return undefined
  return {
    hookSpecificOutput: {
      hookEventName: 'SessionStart',
      additionalContext: context.join('\n\n').slice(0, 9999),
    },
  }
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  try {
    const input = JSON.parse(readFileSync(0, 'utf8'))
    let transcript
    try {
      if (typeof input?.transcript_path === 'string' && input.transcript_path) transcript = readFileSync(input.transcript_path, 'utf8')
    } catch {
      transcript = undefined
    }
    const result = reinject(input, transcript)
    if (result) process.stdout.write(JSON.stringify(result))
  } catch {
    // 入力を読めない場合は出力しない。
  }
}
