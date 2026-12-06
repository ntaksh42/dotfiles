# app-settings/vscode/extensions.csharp.txt に並べた VSCode 拡張機能のうち、未導入のものを入れる。
# 入れ終えたら %APPDATA%\Code\User\.dotfiles-extensions に導入した ID を書く（Install-DevTools の導入判定に使う）。
# 一覧にない拡張機能は消さない。
# 使い方: pwsh -NoProfile -File tools/Install-VSCodeExtensions.ps1 [-ListPath <path>] [-Check]
param(
    [string]$ListPath = (Join-Path $PSScriptRoot '..\app-settings\vscode\extensions.csharp.txt'),
    [switch]$Check
)

$ErrorActionPreference = 'Stop'

$remote = 'https://raw.githubusercontent.com/ntaksh42/dotfiles/main/app-settings/vscode/extensions.csharp.txt'
$marker = Join-Path $env:APPDATA 'Code\User\.dotfiles-extensions'

if (-not (Get-Command code -ErrorAction SilentlyContinue)) { throw 'code が見つからない（VSCode を先に入れる）' }

# Install-DevTools は GitHub から本スクリプトだけを一時フォルダへ取得して実行するため、手元に一覧が無い
$text = if (Test-Path -LiteralPath $ListPath) {
    Get-Content -LiteralPath $ListPath -Raw -Encoding UTF8
} else {
    (Invoke-WebRequest -Uri $remote -UseBasicParsing).Content
}
$wanted = @($text -split "`r?`n" | ForEach-Object { $_.Trim() } | Where-Object { $_ -and -not $_.StartsWith('#') })

$installed = @(code --list-extensions)
if ($LASTEXITCODE -ne 0) { throw "code --list-extensions が失敗した (exit code $LASTEXITCODE)" }
$missing = @($wanted | Where-Object { $installed -notcontains $_ })

if ($Check) {
    if ($missing.Count -eq 0) { Write-Host '未導入なし' } else { $missing | ForEach-Object { Write-Host "未導入: $_" } }
    return
}

foreach ($id in $missing) {
    code --install-extension $id
    if ($LASTEXITCODE -ne 0) { throw "code --install-extension $id が失敗した (exit code $LASTEXITCODE)" }
}

New-Item -ItemType Directory -Path (Split-Path $marker) -Force | Out-Null
[System.IO.File]::WriteAllText($marker, ($wanted -join "`n") + "`n", (New-Object System.Text.UTF8Encoding $false))
Write-Host "導入: $($missing.Count) 件 / 一覧: $($wanted.Count) 件"
