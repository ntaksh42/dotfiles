# claude/hooks/ の次の 5 本を ~/.claude/hooks/ へ置いて登録する。import する transcript.mjs も同じフォルダへ置く。
#   syntax-check: PostToolUse。編集したファイルの構文を確かめる
#   review-check: PreToolUse。3 ファイル以上のコミットの前に査読を促す
#   deploy-check: SessionStart。配置が GitHub の main より古いことを知らせる
#   context-hint: Stop。コンテキストの残りが少ないことを知らせる
#   correction-log: UserPromptSubmit。訂正らしい入力を 2 週間だけ手元に記録する
# 既存の hooks は残し、この 5 本の登録だけを exec form で置き換える。
# 使い方: pwsh -NoProfile -File tools/Install-QualityHooks.ps1 [-ClaudeDir <path>]
param(
    [string]$ClaudeDir = (Join-Path $env:USERPROFILE '.claude')
)

$ErrorActionPreference = 'Stop'

$remoteBase = 'https://raw.githubusercontent.com/ntaksh42/dotfiles/main/claude/hooks'
$hooksDir = Join-Path $ClaudeDir 'hooks'
$settingsFile = Join-Path $ClaudeDir 'settings.json'
$targets = @(
    @{ File = 'syntax-check.mjs'; Event = 'PostToolUse'; Matcher = 'Write|Edit|MultiEdit|Bash|PowerShell'; Timeout = 30 }
    @{ File = 'review-check.mjs'; Event = 'PreToolUse'; Matcher = 'Bash|PowerShell'; Timeout = 30 }
    @{ File = 'deploy-check.mjs'; Event = 'SessionStart'; Matcher = 'startup|resume|clear'; Timeout = 10 }
    @{ File = 'context-hint.mjs'; Event = 'Stop'; Matcher = $null; Timeout = 10 }
    @{ File = 'correction-log.mjs'; Event = 'UserPromptSubmit'; Matcher = $null; Timeout = 10 }
)

if (-not (Get-Command node -ErrorAction SilentlyContinue)) { throw 'node が見つからない（hook の実行に必要）' }

New-Item -ItemType Directory -Path $hooksDir -Force | Out-Null
foreach ($t in $targets + @{ File = 'transcript.mjs' }) {
    $source = Join-Path $PSScriptRoot "..\claude\hooks\$($t.File)"
    $target = Join-Path $hooksDir $t.File
    if (Test-Path -LiteralPath $source) {
        Copy-Item -LiteralPath $source -Destination $target -Force
    } else {
        # Install-DevTools は GitHub から本スクリプトだけを一時フォルダへ取得して実行するため、手元に hook が無い
        $content = (Invoke-WebRequest -Uri "$remoteBase/$($t.File)" -UseBasicParsing).Content
        [System.IO.File]::WriteAllText($target, $content, (New-Object System.Text.UTF8Encoding $false))
    }
    Write-Host "配置: $target"
}

$settings = if (Test-Path -LiteralPath $settingsFile) {
    Get-Content -LiteralPath $settingsFile -Raw -Encoding UTF8 | ConvertFrom-Json
} else {
    [pscustomobject]@{}
}
if (-not $settings.PSObject.Properties['hooks']) {
    $settings | Add-Member -NotePropertyName hooks -NotePropertyValue ([pscustomobject]@{})
}

foreach ($t in $targets) {
    $eventName = $t.Event
    if (-not $settings.hooks.PSObject.Properties[$eventName]) {
        $settings.hooks | Add-Member -NotePropertyName $eventName -NotePropertyValue @()
    }
    $pattern = '(?:^|[\\/])' + [regex]::Escape($t.File) + '$'
    $kept = @(foreach ($entry in $settings.hooks.$eventName) {
        $others = @($entry.hooks | Where-Object {
            -not ($_.type -eq 'command' -and $_.command -eq 'node' -and @($_.args)[0] -match $pattern)
        })
        if ($others.Count -eq 0 -and $entry.hooks.Count -gt 0) { continue }
        $entry.hooks = $others
        $entry
    })
    $hookPath = (Join-Path $hooksDir $t.File) -replace '\\', '/'
    $hook = [pscustomobject]@{ type = 'command'; command = 'node'; args = @($hookPath); timeout = $t.Timeout; onFailure = 'continue' }
    $entry = if ($t.Matcher) { [pscustomobject]@{ matcher = $t.Matcher; hooks = @($hook) } } else { [pscustomobject]@{ hooks = @($hook) } }
    $settings.hooks.$eventName = $kept + $entry
}

if (Test-Path -LiteralPath $settingsFile) {
    $backup = "$settingsFile.backup.$(Get-Date -Format 'yyyyMMdd-HHmmss.fffffff')"
    Copy-Item -LiteralPath $settingsFile -Destination $backup
    Write-Host "バックアップ: $backup"
    # 控えは新しい 3 世代だけ残す
    Get-ChildItem -LiteralPath $ClaudeDir -Filter 'settings.json.backup.*' -File | Sort-Object LastWriteTime -Descending | Select-Object -Skip 3 | Remove-Item -Force
}

$json = $settings | ConvertTo-Json -Depth 32
$null = $json | ConvertFrom-Json
[System.IO.File]::WriteAllText($settingsFile, $json, (New-Object System.Text.UTF8Encoding $false))
Write-Host "更新: $settingsFile"
Write-Host 'Claude Code を再起動すると反映される。'
