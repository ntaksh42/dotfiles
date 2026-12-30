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

    Test-Case 'Created-link installer replaces the shell-form entry with one exec-form entry and keeps others' {
        $claudeDir = Join-Path $scratch 'created-link'
        New-Item -ItemType Directory -Path $claudeDir -Force | Out-Null
        $old = @{ hooks = @{ PostToolUse = @(
            @{ matcher = 'Bash|PowerShell'; hooks = @(@{ type = 'command'; command = 'node "C:/x/.claude/hooks/created-link.mjs"'; timeout = 10 }) },
            @{ hooks = @(@{ type = 'command'; command = 'node'; args = @('other.mjs') }) }
        ) } }
        $old | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath (Join-Path $claudeDir 'settings.json')
        $installer = Join-Path $repo 'tools\Install-CreatedLinkHook.ps1'
        & $installer -ClaudeDir $claudeDir 6>$null
        & $installer -ClaudeDir $claudeDir 6>$null
        $post = @((Get-Content -LiteralPath (Join-Path $claudeDir 'settings.json') -Raw | ConvertFrom-Json).hooks.PostToolUse)
        $mine = @($post | Where-Object { @($_.hooks.args) -match 'created-link\.mjs$' })
        $post.Count -eq 2 -and $mine.Count -eq 1 -and $mine[0].matcher -eq 'Bash|PowerShell' -and
        (Test-Path -LiteralPath (Join-Path $claudeDir 'hooks\created-link.mjs'))
    }

    Test-Case 'Japanese installer places transcript.mjs and the hook denies a shell write' {
        $claudeDir = Join-Path $scratch 'japanese'
        & (Join-Path $repo 'tools\Install-JapaneseHook.ps1') -ClaudeDir $claudeDir 6>$null
        $transcript = Join-Path $claudeDir 'empty.jsonl'
        Set-Content -LiteralPath $transcript -Value '{}'
        $payload = @{ tool_name = 'Bash'; tool_input = @{ command = "echo 'テストです' > README.md" }; transcript_path = $transcript } | ConvertTo-Json -EscapeHandling EscapeNonAscii
        $out = $payload | node (Join-Path $claudeDir 'hooks\japanese-check.mjs')
        (ConvertFrom-Json ($out -join '')).hookSpecificOutput.permissionDecision -eq 'deny'
    }

    Test-Case 'Quality installer registers its five hooks once each and keeps others' {
        $claudeDir = Join-Path $scratch 'quality'
        New-Item -ItemType Directory -Path $claudeDir -Force | Out-Null
        $old = @{ hooks = @{ Stop = @(@{ hooks = @(@{ type = 'command'; command = 'node'; args = @('other.mjs') }) }) } }
        $old | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath (Join-Path $claudeDir 'settings.json')
        $installer = Join-Path $repo 'tools\Install-QualityHooks.ps1'
        & $installer -ClaudeDir $claudeDir 6>$null
        & $installer -ClaudeDir $claudeDir 6>$null
        $hooks = (Get-Content -LiteralPath (Join-Path $claudeDir 'settings.json') -Raw | ConvertFrom-Json).hooks
        $post = @($hooks.PostToolUse | Where-Object { @($_.hooks.args) -match 'syntax-check\.mjs$' })
        $stop = @($hooks.Stop)
        $post.Count -eq 1 -and $post[0].matcher -eq 'Write|Edit|MultiEdit|Bash|PowerShell' -and $stop.Count -eq 2 -and
        @($hooks.PreToolUse | Where-Object { @($_.hooks.args) -match 'review-check\.mjs$' }).Count -eq 1 -and
        @($hooks.SessionStart | Where-Object { @($_.hooks.args) -match 'deploy-check\.mjs$' }).Count -eq 1 -and
        (Test-Path -LiteralPath (Join-Path $claudeDir 'hooks\review-check.mjs')) -and
        (Test-Path -LiteralPath (Join-Path $claudeDir 'hooks\deploy-check.mjs')) -and
        @($stop | Where-Object { @($_.hooks.args) -match 'context-hint\.mjs$' }).Count -eq 1 -and
        (Test-Path -LiteralPath (Join-Path $claudeDir 'hooks\context-hint.mjs')) -and
        @($hooks.UserPromptSubmit | Where-Object { @($_.hooks.args) -match 'correction-log\.mjs$' }).Count -eq 1 -and
        (Test-Path -LiteralPath (Join-Path $claudeDir 'hooks\correction-log.mjs'))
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
    # 名前が合わないと Test-DevToolRemoteFilesUpToDate が配置直後でも「古い」と判定し続ける
    Test-Case 'Every RemoteFiles entry of the hook tools is installed under the same file name' {
        $script:DotfilesRawBase = 'https://example.invalid/main'
        . (Join-Path $repo 'app-settings\pwsh\profile.d\devtools-catalog.ps1')
        $missing = @(foreach ($tool in $script:DevTools | Where-Object { $_.Name -match ' hooks?$' -and $_.RemoteFiles }) {
            $target = Join-Path $scratch ('catalog-' + ($tool.Name -replace '\W', '-'))
            $installer = Join-Path $repo ($tool.Id.Substring($script:DotfilesRawBase.Length + 1))
            $parameter = @((Get-Command $installer).Parameters.Keys | Where-Object { $_ -match '^(Claude|Codex|Config)Dir$' })[0]
            $arguments = @{ $parameter = $target }
            & $installer @arguments 6>$null | Out-Null
            $placed = @(Get-ChildItem -LiteralPath $target -Recurse -File).Name
            $tool.RemoteFiles | ForEach-Object { Split-Path -Leaf $_ } | Where-Object { $_ -notin $placed } | ForEach-Object { "$($tool.Name): $_" }
        })
        if ($missing) { Write-Host ($missing -join "`n") }
        $missing.Count -eq 0
    }

    Test-Case 'Antigravity installer preserves other hook groups and is idempotent' {
        $configDir = Join-Path $scratch 'agy config'
        $configPath = Join-Path $configDir 'hooks.json'
        New-Item -ItemType Directory -Path $configDir -Force | Out-Null
        $original = '{"other":{"Stop":[{"command":"other-script","type":"command"}]},"dotfiles-checks":{"enabled":false}}'
        [IO.File]::WriteAllText($configPath, $original)
        $installer = Join-Path $repo 'tools/Install-AgyHooks.ps1'
        & $installer -ConfigDir $configDir 6>$null
        $before = (Get-FileHash -LiteralPath $configPath).Hash
        & $installer -ConfigDir $configDir 6>$null
        $config = Get-Content -LiteralPath $configPath -Raw | ConvertFrom-Json -AsHashtable
        $group = $config['dotfiles-checks']
        $runner = Join-Path $configDir 'dotfiles-hooks/agy-check.mjs'
        $payload = '{"hookEventName":"PreInvocation","invocationNum":0,"transcriptPath":"C:/.gemini/antigravity-cli/brain/id/trace.jsonl"}'
        $out = $payload | node $runner | ConvertFrom-Json
        $backup = @(Get-ChildItem -LiteralPath $configDir -Filter 'hooks.json.backup.*')
        $before -ceq (Get-FileHash -LiteralPath $configPath).Hash -and
        $backup.Count -eq 1 -and [IO.File]::ReadAllText($backup[0].FullName) -ceq $original -and
        $config.other.Stop[0].command -ceq 'other-script' -and $group.enabled -eq $false -and
        'write_file' -cmatch $group.PreToolUse[0].matcher -and
        $group.Stop[0].command -ceq ('node "' + $runner.Replace('\', '/') + '"') -and
        $out.injectSteps[0].systemMessage.systemMessage -match '\[reply-check\]'
    }

    Test-Case 'Antigravity installer disables the checks unless the user enabled them' {
        $enabledAfter = {
            param($name, $json)
            $configDir = Join-Path $scratch $name
            New-Item -ItemType Directory -Path $configDir -Force | Out-Null
            $configPath = Join-Path $configDir 'hooks.json'
            if ($json) { [IO.File]::WriteAllText($configPath, $json) }
            & (Join-Path $repo 'tools/Install-AgyHooks.ps1') -ConfigDir $configDir 6>$null
            (Get-Content -LiteralPath $configPath -Raw | ConvertFrom-Json).'dotfiles-checks'.enabled
        }
        (& $enabledAfter 'agy new') -eq $false -and
        (& $enabledAfter 'agy old' '{"dotfiles-checks":{"Stop":[]}}') -eq $false -and
        (& $enabledAfter 'agy on' '{"dotfiles-checks":{"enabled":true}}') -eq $true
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
