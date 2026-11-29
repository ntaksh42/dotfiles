# Run with: pwsh -NoProfile -File tools/tests/Test-HookInstallers.ps1
# hook のインストーラが、hook が import する共通処理も置き、Codex に全イベントを登録することを確かめる。
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$scratch = Join-Path ([IO.Path]::GetTempPath()) ('dotfiles-hooks-test-' + [guid]::NewGuid().ToString('N'))
. (Join-Path $repo 'app-settings\pwsh\tests\TestHarness.ps1')

try {
    Test-Case 'Reply and verify installers place transcript.mjs next to the hook and the hook runs' {
        $claudeDir = Join-Path $scratch 'claude'
        & (Join-Path $repo 'tools\Install-ReplyCheckHook.ps1') -ClaudeDir $claudeDir 6>$null
        & (Join-Path $repo 'tools\Install-VerifyCheckHook.ps1') -ClaudeDir $claudeDir 6>$null
        $hooksDir = Join-Path $claudeDir 'hooks'
        $out = '{"hook_event_name":"UserPromptSubmit"}' | node (Join-Path $hooksDir 'reply-check.mjs')
        $verify = '{"hook_event_name":"Stop","last_assistant_message":"x"}' | node (Join-Path $hooksDir 'verify-check.mjs')
        (Test-Path -LiteralPath (Join-Path $hooksDir 'transcript.mjs')) -and
        $LASTEXITCODE -eq 0 -and $null -eq $verify -and
        (ConvertFrom-Json $out).hookSpecificOutput.hookEventName -eq 'UserPromptSubmit'
    }

    Test-Case 'Codex installer registers Stop, PreToolUse, UserPromptSubmit and SessionStart(compact)' {
        $codexDir = Join-Path $scratch 'codex'
        & (Join-Path $repo 'tools\Install-CodexHooks.ps1') -CodexDir $codexDir 6>$null
        $config = Get-Content -LiteralPath (Join-Path $codexDir 'hooks.json') -Raw | ConvertFrom-Json
        $commands = { param($event) @($config.hooks.$event | ForEach-Object { $_.hooks.command }) -join "`n" }
        $runner = Join-Path $codexDir 'hooks\codex-check.mjs'
        $out = '{"hook_event_name":"UserPromptSubmit","prompt":"x"}' | node $runner reply-check
        (& $commands 'UserPromptSubmit') -match 'codex-check\.mjs" reply-check ' -and
        (& $commands 'SessionStart') -match 'codex-check\.mjs" compact-reinject ' -and
        @($config.hooks.SessionStart)[0].matcher -eq '^compact$' -and
        (& $commands 'Stop') -match 'verify-check' -and
        (& $commands 'PreToolUse') -match 'japanese-check' -and
        (Test-Path -LiteralPath (Join-Path $codexDir 'hooks\transcript.mjs')) -and
        (Test-Path -LiteralPath (Join-Path $codexDir 'hooks\compact-reinject.mjs')) -and
        (ConvertFrom-Json $out).hookSpecificOutput.hookEventName -eq 'UserPromptSubmit'
    }
}
finally {
    $resolvedScratch = [IO.Path]::GetFullPath($scratch)
    $tempRoot = [IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\', '/')
    if (-not $resolvedScratch.StartsWith($tempRoot + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase) -or
        (Split-Path -Leaf $resolvedScratch) -notlike 'dotfiles-hooks-test-*') { throw 'Unexpected test cleanup path.' }
    if (Test-Path -LiteralPath $resolvedScratch) { Remove-Item -LiteralPath $resolvedScratch -Recurse -Force }
}

Complete-Tests
