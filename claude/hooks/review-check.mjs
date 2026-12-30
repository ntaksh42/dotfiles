// PreToolUse hook: 3 ファイル以上の変更をコミットする前に、査読を 1 度だけ促す。
// verify-before-done の「別の目で読ませる」に当たる手順が呼ばれないまま、コミットへ進むのを防ぐ。
// tools/Install-QualityHooks.ps1 が ~/.claude/settings.json の PreToolUse に登録する。
// 止めるのは次のすべてを満たすときだけ:
//   - Bash / PowerShell で git commit を実行する（--amend と --no-edit は除く）
//   - コミットに入る変更が 3 ファイル以上ある
//   - 前回のコミットの成功より後に、査読の呼び出しも、この hook の差し戻しも無い
// 差し戻した後に同じコマンドをもう一度実行すれば通す。サブエージェントは止めない。
// 環境変数 REVIEW_CHECK=off で無効にできる。失敗したときは何もしない（hook で作業を止めない）。
import { execFileSync } from 'node:child_process'
import { mkdirSync, readdirSync, readFileSync, rmSync, statSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { expandVariables, nativePath, parseTranscript, stripHeredocs } from './transcript.mjs'

const MIN_FILES = 3
const DIFF_MS = 5000
const KEEP_MS = 24 * 60 * 60 * 1000
const MARKER = '[review-check]'
const COMMIT = /\bgit\s+(?:-[Cc]\s+\S+\s+|-\S+\s+)*commit(?![-\w])/
const REVIEW_AGENT = /review|査読|レビュー/i
const REVIEW_SKILL = /(?:^|:)(?:code-review|security-review|second-opinion)$/

// 引用符の中身を Q にして、コミットメッセージの中の語を判定に入れない
const withoutQuotes = command =>
  stripHeredocs(command).replace(/"(?:[^"\\]|\\.)*"|'[^']*'/g, 'Q')

export function isCommit(command) {
  const text = withoutQuotes(command)
  const at = text.search(COMMIT)
  return at >= 0 && !/\s--(?:amend|no-edit)\b/.test(text.slice(at))
}

// 前回のコミットの成功より後に、査読か、この hook の差し戻しがあったか
export function alreadyReviewed(transcriptText) {
  const uses = new Map()
  let reviewed = false
  for (const e of parseTranscript(String(transcriptText).split('\n'))) {
    const content = e?.message?.content
    if (e?.isSidechain || !Array.isArray(content)) continue
    for (const b of content) {
      if (b?.type === 'tool_use') {
        uses.set(b.id, b)
        if (/^(Agent|Task)$/.test(b.name) && REVIEW_AGENT.test(`${b.input?.subagent_type ?? ''} ${b.input?.description ?? ''}`)) reviewed = true
        if (b.name === 'Skill' && REVIEW_SKILL.test(String(b.input?.skill ?? ''))) reviewed = true
      } else if (b?.type === 'tool_result') {
        const use = uses.get(b.tool_use_id)
        if (!/^(Bash|PowerShell)$/.test(String(use?.name)) || !isCommit(use.input?.command)) continue
        if (!b.is_error) reviewed = false
        else if (JSON.stringify(b.content ?? '').includes(MARKER)) reviewed = true
      }
    }
  }
  return reviewed
}

// git commit を実行するフォルダ。直前までの cd と git -C を反映する
function commitDir(command, cwd) {
  const text = stripHeredocs(command)
  const before = text.slice(0, text.search(/\bgit\b[^\n;&|]*\bcommit\b/))
  let dir = cwd
  for (const m of before.matchAll(/(?:^|[\n;&|(])\s*(?:cd|pushd|Set-Location|Push-Location)\s+(?:"([^"\n]+)"|'([^'\n]+)'|([^\s;&|)]+))/gi)) {
    dir = resolve(dir, nativePath(m[1] ?? m[2] ?? m[3]))
  }
  const option = text.match(/\bgit\s+-C\s+(?:"([^"\n]+)"|'([^'\n]+)'|(\S+))[^\n;&|]*\bcommit\b/)
  return option ? resolve(dir, nativePath(option[1] ?? option[2] ?? option[3])) : dir
}

// コミットに入るファイル。同じコマンドで git add や commit -a をするなら、まだ add していない変更も数える
// staged は今の index から、worktree は同じコマンドの git add で作業ツリーから入る。all は作業ツリーの全体を入れるとき
function commitFiles(command, cwd) {
  const text = expandVariables(command)
  const git = args => execFileSync('git', ['--no-optional-locks', ...args], {
    cwd: commitDir(text, cwd), encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'], timeout: 3000, windowsHide: true,
  }).split('\0').filter(Boolean)
  const shell = withoutQuotes(text)
  const staged = git(['diff', '--cached', '--name-only', '-z'])
  const files = new Set()
  // パスを付けた git add -A src や git add . は、その範囲だけを下のパスの処理で数える
  const addsAll = /\bgit\s[^\n;&|]*\badd(?:\s+-\S+)*\s+(?:-A|--all)(?:\s+-[^\s;&|)]+)*\s*(?=[\n;&|)]|$)/.test(shell)
  const tracked = /\bcommit\s(?:[^\n;&|]*\s)?(?:-[a-zA-Z]*a[a-zA-Z]*|--all)(?=[\s;&|)]|$)/.test(shell) ||
    /\badd\s+(?:-u|--update)\s*(?=[\n;&|)]|$)/.test(shell)
  if (addsAll || tracked) git(['diff', '--name-only', '-z']).forEach(f => files.add(f))
  if (addsAll) git(['ls-files', '--others', '--exclude-standard', '-z', '--full-name']).forEach(f => files.add(f))
  if (!addsAll) {
    for (const m of stripHeredocs(text).matchAll(/\bgit\s[^\n;&|]*?\badd\s+([^\n;&|]+)/g)) {
      const paths = [...m[1].matchAll(/"([^"]+)"|'([^']+)'|(\S+)/g)].map(p => p[1] ?? p[2] ?? p[3]).filter(p => !p.startsWith('-'))
      if (paths.length === 0) continue
      git(['diff', '--name-only', '-z', '--', ...paths.map(nativePath)]).forEach(f => files.add(f))
      git(['ls-files', '--others', '--exclude-standard', '-z', '--full-name', '--', ...paths.map(nativePath)]).forEach(f => files.add(f))
    }
  }
  return { staged, worktree: [...files], all: addsAll || tracked }
}

export function changedFiles(command, cwd) {
  const { staged, worktree } = commitFiles(command, cwd)
  return [...new Set([...staged, ...worktree])]
}

// 査読役は git を使えないので、コミットに入る差分をファイルに書き出してパスを渡す。
// まだ追跡していないファイルは git diff に出ないので、パスだけを先頭に並べる。
// 差し戻しを出す前に hook の制限時間を使い切らないよう、全体で DIFF_MS までにする。書き出せなければ undefined
export function writeDiff(command, cwd, name) {
  try {
    const { worktree, all } = commitFiles(command, cwd)
    const deadline = Date.now() + DIFF_MS
    const git = (at, ...args) => execFileSync('git', ['--no-optional-locks', '-c', 'core.quotePath=false', ...args], {
      cwd: at, encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'], timeout: Math.max(1, deadline - Date.now()), maxBuffer: 64 * 1024 * 1024, windowsHide: true,
    })
    const root = git(commitDir(expandVariables(command), cwd), 'rev-parse', '--show-toplevel').trim()
    const untracked = new Set(git(root, 'ls-files', '--others', '--exclude-standard', '-z').split('\0'))
    const added = worktree.filter(f => untracked.has(f))
    const edited = worktree.filter(f => !untracked.has(f))
    // 改名した後に編集したファイルは、元のパスと一緒に渡さないと、削除と新規に分かれて出る
    const status = git(root, 'diff', '--cached', '-M', '--diff-filter=R', '--name-status', '-z', 'HEAD').split('\0')
    for (let i = 0; i + 2 < status.length; i += 3) if (edited.includes(status[i + 2])) edited.push(status[i + 1])
    const diff = (...args) => git(root, 'diff', '-M', '--no-ext-diff', '--no-color', ...args)
    const text = all
      ? diff('HEAD')
      : diff('--cached', 'HEAD', '--', ':/', ...edited.map(f => `:(exclude,top,literal)${f}`)) +
        (edited.length ? diff('HEAD', '--', ...edited.map(f => `:(top,literal)${f}`)) : '')
    const folder = join(tmpdir(), 'dotfiles-review')
    mkdirSync(folder, { recursive: true })
    // 前に書き出した差分を溜めない
    for (const f of readdirSync(folder)) {
      const old = join(folder, f)
      try {
        if (f.endsWith('.diff') && Date.now() - statSync(old).mtimeMs > KEEP_MS) rmSync(old, { force: true })
      } catch {
        // 別のセッションが先に消していても続ける
      }
    }
    const path = join(folder, `${String(name).replace(/[^\w-]/g, '')}.diff`)
    writeFileSync(path, `${added.map(f => `# 新しいファイル（全文を読む）: ${join(root, f)}\n`).join('')}${text}`)
    return path
  } catch {
    return undefined
  }
}

export function decide(input, transcriptText) {
  if (process.env.REVIEW_CHECK === 'off' || input.agent_id !== undefined) return undefined
  const command = input.tool_input?.command
  if (!/^(Bash|PowerShell)$/.test(String(input.tool_name)) || !isCommit(command)) return undefined
  if (transcriptText === undefined || alreadyReviewed(transcriptText)) return undefined
  const files = changedFiles(command, input.cwd ?? process.cwd())
  if (files.length < MIN_FILES) return undefined
  const diff = writeDiff(command, input.cwd ?? process.cwd(), input.tool_use_id ?? input.session_id ?? 'diff')
  return {
    hookSpecificOutput: {
      hookEventName: 'PreToolUse',
      permissionDecision: 'deny',
      permissionDecisionReason:
        `${MARKER} ${files.length} ファイルの変更を、査読なしでコミットしようとしています。` +
        `Agent ツールで dotfiles:reviewer を呼び、${diff ? `このコミットの差分を書き出したファイル ${diff} のパス` : '差分を書き出したファイルのパス'}と、依頼の要件を渡してください。` +
        '指摘は根拠を確かめてから直し、同じコマンドをもう一度実行します。' +
        '一括リネームなど判断の要らない変更、最後にまとめて査読する作業の途中のコミット、ユーザーが査読を不要としたときは、そのまま同じコマンドを実行すれば通ります。',
    },
  }
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  try {
    const input = JSON.parse(readFileSync(0, 'utf8'))
    // 大半の呼び出しはコミットではないので、transcript を読む前に抜ける
    if (isCommit(input.tool_input?.command) && input.transcript_path) {
      const result = decide(input, readFileSync(input.transcript_path, 'utf8'))
      if (result) process.stdout.write(JSON.stringify(result))
    }
  } catch {
    // 失敗しても何もしない
  }
}
