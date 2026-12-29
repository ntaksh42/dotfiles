# Run with: pwsh -NoProfile -File tools/tests/Test-CodexSkillSettings.ps1
# 偽の codex を PATH に置き、スキルの説明を渡す設定が 1 回だけ入ることと、Claude 側の上書きとの一致を確かめる。
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$installer = Join-Path $repo 'tools/Install-CodexSkillSettings.ps1'
$scratch = Join-Path ([IO.Path]::GetTempPath()) ('dotfiles-codex-skills-' + [guid]::NewGuid().ToString('N'))
. (Join-Path $repo 'app-settings/pwsh/tests/TestHarness.ps1')
$savedPath = $env:PATH

try {
    $bin = Join-Path $scratch 'bin'
    $codexDir = Join-Path $scratch 'codex'
    $config = Join-Path $codexDir 'config.toml'
    New-Item -ItemType Directory -Path $bin, $codexDir | Out-Null
    Set-Content -LiteralPath (Join-Path $bin 'codex.ps1') -Value @'
$config = Join-Path $env:CODEX_HOME 'config.toml'
$global:LASTEXITCODE = 0
if ($args[1] -eq 'list') {
    'hooks                    stable  true'
    if ($env:FAKE_CODEX_OLD) { return }
    $off = (Test-Path -LiteralPath $config) -and (Get-Content -LiteralPath $config -Raw) -match 'omit_skill_descriptions = false'
    "omit_skill_descriptions  stable  $(if ($off) { 'false' } else { 'true' })"
}
elseif ($args[1] -eq 'disable') { Add-Content -LiteralPath $config -Value "[features]`n$($args[2]) = false" }
'@
    $env:PATH = $bin + [IO.Path]::PathSeparator + $env:PATH
    Set-Content -LiteralPath $config -Value 'model = "keep"'

    Test-Case 'Check reports the change without writing it' {
        & $installer -CodexDir $codexDir -Check 6>$null
        (Get-Content -LiteralPath $config -Raw).Trim() -eq 'model = "keep"'
    }
    Test-Case 'Install turns descriptions on, keeps other settings and is idempotent' {
        & $installer -CodexDir $codexDir 6>$null
        & $installer -CodexDir $codexDir 6>$null
        $text = Get-Content -LiteralPath $config -Raw
        $text -match 'model = "keep"' -and
        [regex]::Matches($text, 'omit_skill_descriptions = false').Count -eq 1 -and
        @(Get-ChildItem -LiteralPath $codexDir -Filter 'config.toml.backup.*').Count -eq 1
    }
    Test-Case 'Install fails on a Codex without the feature instead of recording success' {
        $env:FAKE_CODEX_OLD = '1'
        try { & $installer -CodexDir $codexDir 6>$null; $false } catch { $_.Exception.Message -match 'omit_skill_descriptions' }
        finally { $env:FAKE_CODEX_OLD = $null }
    }
    Test-Case 'Dotfiles skills disabled for Claude are also explicit-only in Codex' {
        $overrides = (Get-Content -LiteralPath (Join-Path $repo 'claude/settings.template.json') -Raw | ConvertFrom-Json -AsHashtable).skillOverrides
        $bad = @(foreach ($skill in Get-ChildItem -LiteralPath (Join-Path $repo 'claude/skills') -Directory) {
            if (-not (Test-Path -LiteralPath (Join-Path $skill.FullName 'SKILL.md'))) { continue }
            $yaml = Join-Path $skill.FullName 'agents/openai.yaml'
            $explicit = (Test-Path -LiteralPath $yaml) -and (Get-Content -LiteralPath $yaml -Raw) -match '(?m)^\s+allow_implicit_invocation:\s*false\s*$'
            if ($explicit -ne ($overrides[$skill.Name] -in 'user-invocable-only', 'off')) { $skill.Name }
        })
        if ($bad) { Write-Host "不一致: $($bad -join ', ')" }
        $bad.Count -eq 0
    }
}
finally {
    $env:PATH = $savedPath
    if (Test-Path -LiteralPath $scratch) { Remove-Item -LiteralPath $scratch -Recurse -Force }
}

Complete-Tests
