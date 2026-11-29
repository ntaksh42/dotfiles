# Run with: pwsh -NoProfile -File tools/tests/Test-PluginVersionBump.ps1
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$checker = Join-Path $repo 'tools\Test-PluginVersionBump.ps1'
$scratch = Join-Path ([IO.Path]::GetTempPath()) ('dotfiles-version-test-' + [guid]::NewGuid().ToString('N'))
. (Join-Path $repo 'app-settings\pwsh\tests\TestHarness.ps1')

function Set-Manifest([string]$Version) {
    $dir = Join-Path $scratch 'claude\mods\p\.claude-plugin'
    New-Item -ItemType Directory -Path $dir -Force | Out-Null
    Set-Content -LiteralPath (Join-Path $dir 'plugin.json') -Value ('{ "name": "p", "version": "' + $Version + '" }')
}
function Invoke-Git { git -C $scratch @args 2>&1 | Out-Null; if ($LASTEXITCODE -ne 0) { throw "git $args" } }
function Invoke-Checker { & pwsh -NoProfile -File $checker -Base base -RepoRoot $scratch *>$null; $LASTEXITCODE }

try {
    New-Item -ItemType Directory -Path $scratch | Out-Null
    Invoke-Git init -q -b main
    Invoke-Git config user.email t@example.com
    Invoke-Git config user.name t
    Set-Manifest '1.0.0'
    Set-Content -LiteralPath (Join-Path $scratch 'claude\mods\p\a.ts') -Value 'a'
    Set-Content -LiteralPath (Join-Path $scratch 'README.md') -Value 'r'
    Invoke-Git add -A
    Invoke-Git commit -q -m base
    Invoke-Git branch base

    Test-Case 'Changes outside the plugin pass' {
        Set-Content -LiteralPath (Join-Path $scratch 'README.md') -Value 'r2'
        Invoke-Git commit -q -am readme
        (Invoke-Checker) -eq 0
    }

    Test-Case 'Plugin change without a version bump fails' {
        Set-Content -LiteralPath (Join-Path $scratch 'claude\mods\p\a.ts') -Value 'b'
        Invoke-Git commit -q -am change
        (Invoke-Checker) -eq 1
    }

    Test-Case 'Plugin change with a version bump passes' {
        Set-Manifest '1.0.1'
        Invoke-Git commit -q -am bump
        (Invoke-Checker) -eq 0
    }
}
finally {
    $resolvedScratch = [IO.Path]::GetFullPath($scratch)
    $tempRoot = [IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\', '/')
    if (-not $resolvedScratch.StartsWith($tempRoot + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase) -or
        (Split-Path -Leaf $resolvedScratch) -notlike 'dotfiles-version-test-*') { throw 'Unexpected test cleanup path.' }
    if (Test-Path -LiteralPath $resolvedScratch) { Remove-Item -LiteralPath $resolvedScratch -Recurse -Force }
}

Complete-Tests
