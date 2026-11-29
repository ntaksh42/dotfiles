# claude/mods/ の plugin の中身を変えたのに .claude-plugin/plugin.json の version が基準のコミットと同じなら失敗する。
# 使い方: pwsh -NoProfile -File tools/Test-PluginVersionBump.ps1 -Base origin/main [-Head HEAD] [-RepoRoot <path>]
# 基準との差分は merge-base から取るので、基準ブランチ側の変更は数えない。
param(
    [Parameter(Mandatory)][string]$Base,
    [string]$Head = 'HEAD',
    [string]$RepoRoot = (Split-Path -Parent $PSScriptRoot)
)

$ErrorActionPreference = 'Stop'

function Get-PluginVersion([string]$Ref, [string]$Path) {
    $text = git -C $RepoRoot show "${Ref}:$Path" 2>$null
    if ($LASTEXITCODE -ne 0) { return $null }
    return ($text -join "`n" | ConvertFrom-Json).version
}

$changed = @(git -C $RepoRoot diff --name-only "$Base...$Head" -- claude/mods)
if ($LASTEXITCODE -ne 0) { throw "git diff に失敗しました: $Base...$Head" }

$failed = @()
$plugins = @(git -C $RepoRoot ls-tree -d --name-only "${Head}:claude/mods" 2>$null)
foreach ($plugin in $plugins) {
    $dir = "claude/mods/$plugin/"
    $manifest = "${dir}.claude-plugin/plugin.json"
    if (-not @($changed | Where-Object { $_.StartsWith($dir) })) { continue }
    $before = Get-PluginVersion $Base $manifest
    $after = Get-PluginVersion $Head $manifest
    if ($null -eq $before) { continue }  # 新しく足した plugin
    if ($before -eq $after) {
        $failed += $plugin
        Write-Host "version が上がっていない: $manifest ($after)"
    } else {
        Write-Host "OK: $plugin $before -> $after"
    }
}

if ($failed.Count) { exit 1 }
