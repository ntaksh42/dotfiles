# Codex が共有スキル（~/.agents/skills）を自動で選べるように、スキルの説明をモデルに渡す設定にする。
# Codex は omit_skill_descriptions が既定で有効になり、スキル名とパスしか渡さなくなった（https://github.com/openai/codex/pull/65812）。
# 使い方: pwsh -NoProfile -File tools/Install-CodexSkillSettings.ps1 [-Check] [-CodexDir <path>]
param(
    [switch]$Check,
    [string]$CodexDir = $(if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $env:USERPROFILE '.codex' })
)

$ErrorActionPreference = 'Stop'
$feature = 'omit_skill_descriptions'
$codexRoot = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($CodexDir)
$configPath = Join-Path $codexRoot 'config.toml'

# プロファイルの codex 関数を避け、CLI の本体を使う。CLI が無ければ Store 版に入っているものを使う
$codexPath = (Get-Command codex -CommandType Application, ExternalScript -ErrorAction Ignore | Select-Object -First 1).Source
if (-not $codexPath -and (Get-Command Get-AppxPackage -ErrorAction Ignore)) {
    $package = Get-AppxPackage -Name OpenAI.Codex | Select-Object -First 1
    if ($package) {
        $embedded = Join-Path $package.InstallLocation 'app/resources/codex.exe'
        if (Test-Path -LiteralPath $embedded -PathType Leaf) { $codexPath = $embedded }
    }
}
if (-not $codexPath) { throw 'Codex が見つかりません。' }

function Get-FeatureState {
    $lines = & $codexPath features list 2>$null
    if ($LASTEXITCODE -ne 0) { throw 'codex features list に失敗しました。config.toml を確かめてください。' }
    $line = @($lines) -match "^$feature\s" | Select-Object -First 1
    if (-not $line) { throw "この Codex には $feature がありません。codex --version を確かめ、古ければ更新してください。" }
    return ($line -split '\s+' | Where-Object { $_ })[-1]
}

$previousHome = $env:CODEX_HOME
try {
    $env:CODEX_HOME = $codexRoot
    if ((Test-Path -LiteralPath $codexRoot -PathType Container) -and (Get-FeatureState) -eq 'false') {
        Write-Host "変更なし $configPath"
        return
    }
    if ($Check) {
        Write-Host "+ features.$feature = false ($configPath)"
        return
    }

    New-Item -ItemType Directory -Path $codexRoot -Force | Out-Null
    if (Test-Path -LiteralPath $configPath -PathType Leaf) {
        $backup = "$configPath.backup.$(Get-Date -Format 'yyyyMMdd-HHmmss.fffffff')"
        Copy-Item -LiteralPath $configPath -Destination $backup
        # 控えは新しい 3 世代だけ残す
        Get-ChildItem -LiteralPath $codexRoot -Filter 'config.toml.backup.*' -File | Sort-Object LastWriteTime -Descending | Select-Object -Skip 3 | Remove-Item -Force
        Write-Host "バックアップ $backup"
    }
    & $codexPath features disable $feature 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "codex features disable $feature に失敗しました。" }
    if ((Get-FeatureState) -ne 'false') { throw "$feature が有効のままです。上位の設定（プロファイルや管理設定）を確かめてください。" }
    Write-Host "更新 $configPath"
    Write-Host 'Codex の新しいセッションから反映される。'
}
finally {
    $env:CODEX_HOME = $previousHome
}
