# Install the dotfiles checks in Antigravity's user-level hooks.json.
# Install-DevTools の対象ではない。使う端末でだけ、手元のクローンから手で実行する。更新するときも同じ
# 既定では無効（enabled: false）で登録する。使う端末では hooks.json の dotfiles-checks を enabled: true にする。再実行しても値は残る。enabled が無い古い登録は false になる
param(
    [string]$ConfigDir = (Join-Path $env:USERPROFILE '.gemini/config')
)

$ErrorActionPreference = 'Stop'
if (-not (Get-Command node -ErrorAction SilentlyContinue)) { throw 'Node.js is required to run the Antigravity hooks.' }

$configRoot = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($ConfigDir)
$configPath = Join-Path $configRoot 'hooks.json'
$hooksDir = Join-Path $configRoot 'dotfiles-hooks'
$runner = (Join-Path $hooksDir 'agy-check.mjs').Replace('\', '/')
$utf8 = [Text.UTF8Encoding]::new($false)
$sources = [ordered]@{
    'agy-check.mjs' = 'claude/hooks/agy-check.mjs'
    'reply-check.mjs' = 'claude/hooks/reply-check.mjs'
    'verify-check.mjs' = 'claude/hooks/verify-check.mjs'
    'japanese-check.mjs' = 'claude/hooks/japanese-check.mjs'
    'transcript.mjs' = 'claude/hooks/transcript.mjs'
    'reply-limits.json' = 'claude/skills/visual-explain/limits.json'
}

$original = if (Test-Path -LiteralPath $configPath) { [IO.File]::ReadAllText($configPath) }
$config = if ($null -ne $original) { ConvertFrom-Json -AsHashtable -InputObject $original -NoEnumerate } else { [ordered]@{} }
if ($config -isnot [System.Collections.IDictionary]) { throw 'hooks.json must contain a JSON object.' }
$before = ConvertTo-Json -InputObject $config -Depth 100

$name = 'dotfiles-checks'
$handler = [ordered]@{ type = 'command'; command = ('node "' + $runner + '"'); timeout = 10 }
$group = [ordered]@{ enabled = $false }
if ($config[$name] -is [System.Collections.IDictionary] -and $config[$name].Contains('enabled')) {
    $group.enabled = $config[$name].enabled
}
$group.PreInvocation = @($handler)
$group.PreToolUse = @([ordered]@{
    matcher = '^(write_file|write_to_file|edit_file|sed_file|replace_file_content|multi_replace_file_content|run_command)$'
    hooks = @($handler)
})
$group.Stop = @($handler)
$config[$name] = $group

$contents = [ordered]@{}
foreach ($file in $sources.Keys) {
    $source = Join-Path $PSScriptRoot "../$($sources[$file])"
    $content = if (Test-Path -LiteralPath $source) {
        [IO.File]::ReadAllText($source)
    } else {
        (Invoke-WebRequest -Uri "https://raw.githubusercontent.com/ntaksh42/dotfiles/main/$($sources[$file])").Content
    }
    $contents[$file] = $content.Replace([string][char]13 + [char]10, [string][char]10)
}

New-Item -ItemType Directory -Path $hooksDir -Force | Out-Null
foreach ($file in $contents.Keys) {
    $target = Join-Path $hooksDir $file
    if (-not (Test-Path -LiteralPath $target) -or [IO.File]::ReadAllText($target) -cne $contents[$file]) {
        [IO.File]::WriteAllText($target, $contents[$file], $utf8)
    }
}

$json = ConvertTo-Json -InputObject $config -Depth 100
if ($json -ceq $before) {
    Write-Host "Unchanged $configPath"
    return
}
if ($null -ne $original) {
    $backup = "$configPath.backup.$(Get-Date -Format 'yyyyMMdd-HHmmss.fffffff')"
    Copy-Item -LiteralPath $configPath -Destination $backup
    # 控えは新しい 3 世代だけ残す
    Get-ChildItem -LiteralPath (Split-Path -Parent "$configPath") -Filter "$(Split-Path -Leaf "$configPath").backup.*" -File | Sort-Object LastWriteTime -Descending | Select-Object -Skip 3 | Remove-Item -Force
    Write-Host "Backup $backup"
}
[IO.File]::WriteAllText($configPath, $json, $utf8)
Write-Host "Updated $configPath"
