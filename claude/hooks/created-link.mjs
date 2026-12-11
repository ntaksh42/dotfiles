// PostToolUse hook: az で PR や Work Item を作った直後に、そのリンクをユーザーへ直接表示する（systemMessage）。
// モデルの返信は止めないし書き換えない。tools/Install-CreatedLinkHook.ps1 が ~/.claude/settings.json の PostToolUse に登録する。
// 対象は `az repos pr create` と `az boards work-item create`。出力が JSON でないとき（-o table、--query など）は何も出さない。
// 失敗したときは何もしない（hook で作業を止めない）。
import { resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const CREATE = /\baz(\.cmd)?\s+(repos\s+pr|boards\s+work-item)\s+create\b/

// 警告などが前後に混ざっていても、最初の { から最後の } までを JSON として読む
function parseJson(stdout) {
  const s = String(stdout ?? '')
  const from = s.indexOf('{')
  const to = s.lastIndexOf('}')
  if (from < 0 || to < from) return undefined
  try {
    return JSON.parse(s.slice(from, to + 1))
  } catch {
    return undefined
  }
}

// az の出力（API の URL しか持たない）からブラウザで開ける URL を組み立てる
export function linkOf(o) {
  if (o?.pullRequestId && o.repository) {
    const repo = o.repository
    const title = `PR ${o.pullRequestId} ${o.title ?? ''}`.trim()
    if (repo.webUrl) return { title, url: `${repo.webUrl}/pullrequest/${o.pullRequestId}` }
    const api = String(repo.url ?? '')
    const at = api.indexOf('/_apis/')
    if (at < 0 || !repo.project?.name || !repo.name) return undefined
    let base = api.slice(0, at)
    if (repo.project.id && base.endsWith(`/${repo.project.id}`)) base = base.slice(0, -repo.project.id.length - 1)
    const path = `${encodeURIComponent(repo.project.name)}/_git/${encodeURIComponent(repo.name)}`
    return { title, url: `${base}/${path}/pullrequest/${o.pullRequestId}` }
  }
  if (o?.id && o.fields) {
    const url = o._links?.html?.href ?? String(o.url ?? '').replace('/_apis/wit/workItems/', '/_workitems/edit/')
    if (!/^https?:\/\//.test(url) || url.includes('/_apis/')) return undefined
    const title = `${o.fields['System.WorkItemType'] ?? 'Work Item'} ${o.id} ${o.fields['System.Title'] ?? ''}`.trim()
    return { title, url }
  }
  return undefined
}

export function decide(input) {
  if (!CREATE.test(String(input.tool_input?.command ?? ''))) return undefined
  const response = input.tool_response
  const link = linkOf(parseJson(typeof response === 'string' ? response : response?.stdout))
  if (!link) return undefined
  return { systemMessage: `作成: ${link.title}\n${link.url}` }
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
