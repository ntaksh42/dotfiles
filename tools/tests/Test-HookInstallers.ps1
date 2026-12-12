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

    Test-Case 'Quality installer registers syntax-check and context-hint once each and keeps others' {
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
        $post.Count -eq 1 -and $post[0].matcher -eq 'Write|Edit|MultiEdit' -and $stop.Count -eq 2 -and
        @($stop | Where-Object { @($_.hooks.args) -match 'context-hint\.mjs$' }).Count -eq 1 -and
        (Test-Path -LiteralPath (Join-Path $claudeDir 'hooks\context-hint.mjs'))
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

    Test-Case 'Codex installer approves every registered dotfiles hook and fails when one is missing' {
        $codexDir = Join-Path $scratch 'codex-trust'
        $binDir = Join-Path $scratch 'codex-bin'
        New-Item -ItemType Directory -Path $binDir -Force | Out-Null
        # codex app-server の代役。hooks.json の登録を返し、承認の書き込みを state.json に残す
        Set-Content -LiteralPath (Join-Path $binDir 'codex.ps1') -Value 'node (Join-Path $PSScriptRoot "server.cjs")'
        Set-Content -LiteralPath (Join-Path $binDir 'server.cjs') -Value @'
const fs = require('fs'), path = require('path')
const home = process.env.CODEX_HOME, sourcePath = path.join(home, 'hooks.json'), statePath = path.join(home, 'state.json')
const hash = 'sha256:' + 'a'.repeat(64)
const list = () => {
  const state = fs.existsSync(statePath) ? JSON.parse(fs.readFileSync(statePath, 'utf8')) : {}
  const hooks = []
  for (const [event, groups] of Object.entries(JSON.parse(fs.readFileSync(sourcePath, 'utf8')).hooks))
    groups.forEach((g, i) => g.hooks.forEach((h, j) => {
      const key = event + ':' + i + ':' + j
      hooks.push({ key, eventName: event[0].toLowerCase() + event.slice(1), matcher: g.matcher ?? null, command: h.command,
        timeoutSec: h.timeout, async: false, enabled: true, source: 'user', sourcePath, handlerType: 'command',
        currentHash: hash, trustStatus: state[key] ? 'trusted' : 'untrusted' })
    }))
  if (process.env.FAKE_CODEX_DROP) hooks.pop()
  return { data: [{ hooks, warnings: [] }] }
}
require('readline').createInterface({ input: process.stdin }).on('line', line => {
  const { id, method, params } = JSON.parse(line)
  if (!id) return
  let result
  if (method === 'initialize') result = { codexHome: home }
  if (method === 'config/read') result = { config: {}, layers: [{ name: { type: 'user', file: path.join(home, 'config.toml') }, version: 'v1' }] }
  if (method === 'hooks/list') result = list()
  if (method === 'config/batchWrite') {
    fs.writeFileSync(statePath, JSON.stringify(params.edits[0].value))
    result = { status: 'ok' }
  }
  console.log(JSON.stringify({ id, result }))
})
'@
        $installer = Join-Path $repo 'tools\Install-CodexHooks.ps1'
        $oldPath = $env:PATH
        try {
            $env:PATH = $binDir + [IO.Path]::PathSeparator + $oldPath
            & $installer -CodexDir $codexDir -TrustDotfilesHooks 6>$null
            $env:FAKE_CODEX_DROP = '1'
            $missingError = $null
            try { & $installer -CodexDir $codexDir -TrustDotfilesHooks 6>$null } catch { $missingError = $_.Exception.Message }
        }
        finally {
            $env:PATH = $oldPath
            Remove-Item Env:FAKE_CODEX_DROP -ErrorAction Ignore
        }
        $registered = @((Get-Content -LiteralPath (Join-Path $codexDir 'hooks.json') -Raw | ConvertFrom-Json -AsHashtable).hooks.Values | ForEach-Object { $_.hooks })
        $approved = Get-Content -LiteralPath (Join-Path $codexDir 'state.json') -Raw | ConvertFrom-Json -AsHashtable
        $approved.Count -eq $registered.Count -and $missingError -match "found $($registered.Count - 1) of $($registered.Count) expected"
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
}
finally {
    $resolvedScratch = [IO.Path]::GetFullPath($scratch)
    $tempRoot = [IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\', '/')
    if (-not $resolvedScratch.StartsWith($tempRoot + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase) -or
        (Split-Path -Leaf $resolvedScratch) -notlike 'dotfiles-hooks-test-*') { throw 'Unexpected test cleanup path.' }
    if (Test-Path -LiteralPath $resolvedScratch) { Remove-Item -LiteralPath $resolvedScratch -Recurse -Force }
}

Complete-Tests
