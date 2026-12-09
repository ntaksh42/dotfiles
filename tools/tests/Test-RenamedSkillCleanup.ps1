# Run with: pwsh -NoProfile -File tools/tests/Test-RenamedSkillCleanup.ps1
# 改名したスキル（jp-deslop → japanese など）の旧名が、スキルの配置と hook の登録で片付くことを確かめる。
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$skillsInstaller = Join-Path $repo 'tools\Install-DotfilesSkills.ps1'
$hookInstaller = Join-Path $repo 'tools\Install-JapaneseHook.ps1'
$scratch = Join-Path ([IO.Path]::GetTempPath()) ('dotfiles-rename-test-' + [guid]::NewGuid().ToString('N'))
. (Join-Path $repo 'app-settings\pwsh\tests\TestHarness.ps1')

try {
    $skillsDir = Join-Path $scratch 'skills'
    $claudeDir = Join-Path $scratch 'claude'

    Test-Case 'Skill install removes legacy jp-deslop, report-to-user and request-user-check and keeps unrelated skills' {
        foreach ($name in @('jp-deslop', 'report-to-user', 'request-user-check', 'my-own-skill')) {
            New-Item -ItemType Directory -Path (Join-Path $skillsDir $name) -Force | Out-Null
            Set-Content -LiteralPath (Join-Path $skillsDir "$name\SKILL.md") -Value "name: $name"
        }
        $srcCopy = Join-Path $scratch 'source-skills'
        Copy-Item -LiteralPath (Join-Path $repo 'claude\skills') -Destination $srcCopy -Recurse
        New-Item -ItemType Directory -Path (Join-Path $srcCopy 'visual-explain\.pytest_cache') -Force | Out-Null
        Set-Content -LiteralPath (Join-Path $srcCopy 'visual-explain\.pytest_cache\dummy') -Value 'x'
        New-Item -ItemType Directory -Path (Join-Path $srcCopy 'visual-explain\scripts\__pycache__') -Force | Out-Null
        Set-Content -LiteralPath (Join-Path $srcCopy 'visual-explain\scripts\__pycache__\x.cpython-312.pyc') -Value 'x'
        & $skillsInstaller -SkillsDir $skillsDir -SourceDir $srcCopy 6>$null
        -not (Test-Path -LiteralPath (Join-Path $skillsDir 'jp-deslop')) -and
        -not (Test-Path -LiteralPath (Join-Path $skillsDir 'request-user-check')) -and
        (Test-Path -LiteralPath (Join-Path $skillsDir 'my-own-skill\SKILL.md')) -and
        (Test-Path -LiteralPath (Join-Path $skillsDir 'japanese\SKILL.md')) -and
        -not (Test-Path -LiteralPath (Join-Path $skillsDir 'report-to-user')) -and
        (Test-Path -LiteralPath (Join-Path $skillsDir 'visual-explain\SKILL.md')) -and
        -not (Test-Path -LiteralPath (Join-Path $skillsDir 'visual-explain\tests')) -and
        -not (Test-Path -LiteralPath (Join-Path $skillsDir 'visual-explain\.pytest_cache')) -and
        @((Get-ChildItem -LiteralPath (Join-Path $skillsDir 'visual-explain') -Recurse -Force -Include '__pycache__', '*.pyc' -ErrorAction SilentlyContinue)).Count -eq 0
    }

    Test-Case 'Japanese hook install replaces the legacy jp-deslop hook and keeps other hooks' {
        $hooksDir = Join-Path $claudeDir 'hooks'
        New-Item -ItemType Directory -Path $hooksDir -Force | Out-Null
        $legacy = Join-Path $hooksDir 'jp-deslop-check.mjs'
        Set-Content -LiteralPath $legacy -Value '// old'
        $legacyPath = $legacy -replace '\\', '/'
        $settings = [ordered]@{
            hooks = [ordered]@{
                PreToolUse = @(
                    [ordered]@{ matcher = 'Write|Edit|MultiEdit|Bash|PowerShell'; hooks = @([ordered]@{ type = 'command'; command = 'node'; args = @($legacyPath) }) },
                    [ordered]@{ matcher = 'Bash'; hooks = @([ordered]@{ type = 'command'; command = 'node other.mjs' }) }
                )
            }
        }
        $settings | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath (Join-Path $claudeDir 'settings.json')
        & $hookInstaller -ClaudeDir $claudeDir 6>$null
        $after = Get-Content -LiteralPath (Join-Path $claudeDir 'settings.json') -Raw | ConvertFrom-Json
        $commands = @($after.hooks.PreToolUse | ForEach-Object { $_.hooks } | ForEach-Object { "$($_.command) $(@($_.args) -join ' ')".Trim() })
        -not (Test-Path -LiteralPath $legacy) -and
        (Test-Path -LiteralPath (Join-Path $hooksDir 'japanese-check.mjs')) -and
        @($commands | Where-Object { $_ -match 'jp-deslop' }).Count -eq 0 -and
        @($commands | Where-Object { $_ -match 'japanese-check\.mjs$' }).Count -eq 1 -and
        $commands -contains 'node other.mjs'
    }
}
finally {
    $resolvedScratch = [IO.Path]::GetFullPath($scratch)
    $tempRoot = [IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\', '/')
    if (-not $resolvedScratch.StartsWith($tempRoot + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase) -or
        (Split-Path -Leaf $resolvedScratch) -notlike 'dotfiles-rename-test-*') { throw 'Unexpected test cleanup path.' }
    if (Test-Path -LiteralPath $resolvedScratch) { Remove-Item -LiteralPath $resolvedScratch -Recurse -Force }
}

Complete-Tests
