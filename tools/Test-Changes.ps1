# 変更したファイルに関係するテストだけを選び、並列に実行する。CI は -All で全部を実行する。テストの一覧はここだけに書く。
# 使い方: pwsh -NoProfile -File tools/Test-Changes.ps1 [-All] [-List] [-Base origin/main]
# 変更は、-Base との merge-base からの差分に、まだコミットしていない変更と新しいファイルを足したもの。
# 1 つでも失敗したら、その出力を表示して終了コード 1 を返す。
param(
    [switch]$All,
    [switch]$List,
    [string]$Base = 'origin/main',
    [int]$ThrottleLimit = 4
)

$ErrorActionPreference = 'Stop'
# Git Bash から起動すると文字コードが CP932 になり、子プロセスの UTF-8 の出力を読み違えるテストがある
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$root = Split-Path -Parent $PSScriptRoot
$pwsh = (Get-Process -Id $PID).Path

# Paths は変更したファイルのパスに当てる正規表現。インストーラとカタログは配置元のファイルも読むので広めに取る
$profilePaths = '^app-settings/|^\.claude-plugin/|^tools/[^/]+\.ps1$|^claude/(install\.ps1|settings\.template\.json|CLAUDE\.global\.md|mcp/)'
$checks = @(
    # 最も長くかかるので最初に始める
    @{ Name = 'visual-explain'; Paths = '^claude/skills/visual-explain/'; File = 'python'; Args = '-m', 'pytest', '-q', 'claude/skills/visual-explain/tests' }
    foreach ($file in Get-ChildItem -LiteralPath "$root/app-settings/pwsh/tests" -Filter 'Test-*.ps1') {
        @{ Name = "pwsh/$($file.BaseName)"; Paths = $profilePaths; File = $pwsh; Args = '-NoLogo', '-NoProfile', '-NonInteractive', '-File', $file.FullName; Summary = $true }
    }
    foreach ($file in Get-ChildItem -LiteralPath "$root/tools/tests" -Filter 'Test-*.ps1') {
        @{ Name = "tools/$($file.BaseName)"; Paths = '^tools/|^claude/(hooks/|skills/|CLAUDE\.global\.md|install\.ps1|settings\.template\.json)|^app-settings/pwsh/'; File = $pwsh; Args = '-NoProfile', '-File', $file.FullName }
    }
    @{ Name = 'codex-statusline'; Paths = '^app-settings/codex-statusline/|^tools/Install-CodexStatusline'; File = $pwsh; Args = '-NoProfile', '-File', 'app-settings/codex-statusline/tests/Test-Statusline.ps1' }
    @{ Name = 'hooks'; Paths = '^claude/(hooks|mods)/|^claude/CLAUDE\.global\.md$|^claude/skills/visual-explain/limits\.json$'; File = 'node'; Args = '--test', 'claude/hooks/*.test.mjs' }
    @{ Name = 'mods'; Paths = '^claude/mods/|^\.claude-plugin/|^tools/Test-ClaudeMods'; File = $pwsh; Args = '-NoProfile', '-File', 'tools/Test-ClaudeMods.ps1' }
    @{ Name = 'impl'; Paths = '^claude/skills/impl/'; File = 'node'; Args = '--test', 'claude/skills/impl/tests/*.test.mjs' }
    @{ Name = 'japanese'; Paths = '^claude/skills/japanese/'; File = 'python'; Args = '-m', 'pytest', '-q', 'claude/skills/japanese/tests' }
)

if (-not $All) {
    $mergeBase = git -C $root merge-base $Base HEAD
    if ($LASTEXITCODE -ne 0) { throw "基準のコミットが見つかりません: $Base" }
    $changed = @(git -C $root -c core.quotePath=false diff --name-only --no-renames $mergeBase) + @(git -C $root -c core.quotePath=false ls-files --others --exclude-standard)
    # テストの選び方そのものを変えたときは、全部を実行する
    if (-not ($changed -match '^tools/Test-Changes\.ps1$|^\.github/workflows/')) {
        $checks = @($checks | Where-Object { $paths = $_.Paths; $changed -match $paths })
    }
}

if (-not $checks) { Write-Host '変更に関係するテストはありません。'; exit 0 }
if ($List) { $checks | ForEach-Object { $_.Name }; exit 0 }

$results = @($checks | ForEach-Object -ThrottleLimit $ThrottleLimit -Parallel {
    $check = $_
    Set-Location -LiteralPath $using:root
    $time = [Diagnostics.Stopwatch]::StartNew()
    $code = 1
    try {
        $commandArgs = $check.Args
        $output = & $check.File @commandArgs 2>&1 | Out-String -Stream
        $code = $LASTEXITCODE
    } catch {
        $output = @("$_")
    }
    # 途中で落ちたテストを、終了コードだけで通ったことにしない
    if ($check.Summary -and -not ($output -match '^\d+ passed, 0 failed')) { $code = [Math]::Max($code, 1) }
    $ok = $code -eq 0
    Write-Host ('{0}  {1}  {2:n0} 秒' -f $(if ($ok) { 'OK' } else { 'NG' }), $check.Name, $time.Elapsed.TotalSeconds) -ForegroundColor $(if ($ok) { 'Green' } else { 'Red' })
    [pscustomobject]@{ Name = $check.Name; Ok = $ok; Output = $output }
})

$failed = @($results | Where-Object { -not $_.Ok })
foreach ($result in $failed) {
    Write-Host "`n--- $($result.Name)" -ForegroundColor Red
    $result.Output | Write-Host
}
Write-Host "$($results.Count - $failed.Count) 件が通り、$($failed.Count) 件が失敗しました。"
if ($failed.Count) { exit 1 }
