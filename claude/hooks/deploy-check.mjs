// SessionStart hook: 手元に配置した skills・hooks・設定が GitHub の main より古いとき、起動時に知らせる。
// 比較は通信に時間がかかるので起動を待たせない。前回の結果を読んで出し、古くなっていれば裏で調べ直して次回に使う。
// 比較は pwsh プロファイルの Save-DotfilesDeploymentStatus が行い、結果を %LOCALAPPDATA%\dotfiles\deploy-status.json に書く。
// Install-DevTools と Update-Profile は、実行するとこの結果を消す（直した後に古い案内を出さないため）。
// tools/Install-QualityHooks.ps1 が ~/.claude/settings.json の SessionStart に登録する。
// 環境変数 DEPLOY_CHECK=off で無効にできる。失敗したときは何もしない（hook で作業を止めない）。
import { spawn } from 'node:child_process'
import { mkdirSync, readFileSync, statSync, writeFileSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const REFRESH_MS = 12 * 60 * 60 * 1000
// 比較に失敗し続けても、起動のたびに調べ直さない
const RETRY_MS = 60 * 60 * 1000

export function readStatus(path) {
  try {
    const status = JSON.parse(readFileSync(path, 'utf8').replace(/^\uFEFF/, ''))
    return Array.isArray(status?.stale) && Number.isFinite(Date.parse(status.checkedAt)) ? status : undefined
  } catch {
    return undefined
  }
}

export function notice(status) {
  if (!status?.stale.length) return undefined
  const names = status.stale.map(s => s.target).join('、')
  const fixes = [...new Set(status.stale.map(s => s.fix))].join('、')
  return {
    systemMessage: `dotfiles の配置が main より古い: ${names}。直すには ${fixes} を実行する。`,
    hookSpecificOutput: {
      hookEventName: 'SessionStart',
      additionalContext:
        `[deploy-check] この端末に配置した次の項目は、GitHub の main より古い: ${names}。` +
        'hook やスキルの動作を測るときや、不具合を調べるときは、先に更新が要るかをユーザーに確かめる。',
    },
  }
}

export function needsRefresh(status, attemptedAt, now = Date.now()) {
  if (status && now - Date.parse(status.checkedAt) < REFRESH_MS) return false
  return !(now - attemptedAt < RETRY_MS)
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  try {
    if (process.env.DEPLOY_CHECK !== 'off' && process.env.LOCALAPPDATA) {
      const dir = join(process.env.LOCALAPPDATA, 'dotfiles')
      const status = readStatus(join(dir, 'deploy-status.json'))
      const result = notice(status)
      if (result) process.stdout.write(JSON.stringify(result))
      const attempt = join(dir, 'deploy-status.attempt')
      if (needsRefresh(status, statSync(attempt, { throwIfNoEntry: false })?.mtimeMs)) {
        mkdirSync(dir, { recursive: true })
        writeFileSync(attempt, '')
        spawn('pwsh', ['-NonInteractive', '-Command', 'Save-DotfilesDeploymentStatus'], { stdio: 'ignore', windowsHide: true })
          .on('error', () => {})
          .unref()
      }
    }
  } catch {
    // 失敗しても何もしない
  }
}
