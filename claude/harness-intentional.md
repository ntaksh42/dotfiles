# harness の意図的な差分

`harness` スキルの check は、この表にある差分を報告しない。

| 対象 | 理由 | 記録日 |
|---|---|---|
| `~/.claude/hooks/herdr-agent-state.ps1` と SessionStart への登録 | herdr が自分で登録する。dotfiles では管理せず、herdr 側で更新する | 2026-12-12 |
| Orca の hook（`orca-agent-hook.exe`）の登録 | Orca が起動準備時に登録する。dotfiles では管理しない | 2026-12-12 |
