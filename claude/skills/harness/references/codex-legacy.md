# Codex の旧設定と上書き

`codex --version` を控える。ユーザー設定は `CODEX_HOME` の `config.toml` を見る。未設定なら `~/.codex/config.toml` を見る。該当箇所のファイルと行、影響、修正先を報告する。

| 点検する項目 | 確かめること |
|---|---|
| `[profiles.*]` | 0.134.0 以降、`--profile` はこのテーブルを読まない。プロファイル名ごとの `<name>.config.toml` への移行を案内する。[公式設定ガイド](https://learn.chatgpt.com/docs/config-file/config-advanced#profiles) |
| `approval_policy = "untrusted"` | 0.149.0 以降は明示すると設定エラーになる。既存の承認要件を確かめてから移行を案内する。[0.149.0 リリース](https://github.com/openai/codex/releases/tag/rust-v0.149.0)・[設定リファレンス](https://learn.chatgpt.com/docs/config-file/config-reference) |
| `features.codex_hooks` | 非推奨の別名。現行のキーは `features.hooks`。[公式 hook ガイド](https://learn.chatgpt.com/docs/hooks#turn-hooks-off) |
| `features.multi_agent` | 明示設定は 0.168.0 から警告される。サブエージェントの有効・無効を設定する現行のキーは `agents.enabled`。[0.168.0 リリース](https://github.com/openai/codex/releases/tag/rust-v0.168.0#chores) |
| `features.omit_skill_descriptions` | 既定の `true` では、モデルに渡るのがスキル名とパスだけになり、共有スキルが自動で選ばれにくい。`codex features list` で `false` か確かめ、違えば `<dotfiles>/tools/Install-CodexSkillSettings.ps1` を実行する。[変更元の PR](https://github.com/openai/codex/pull/65812) |
| `AGENTS.override.md` | Codex のホームに空でないファイルがあると、同じ場所の `AGENTS.md` より優先される。残っていれば、意図した上書きかを確認する。[指示ファイルの優先順](https://learn.chatgpt.com/docs/agent-configuration/agents-md#how-codex-discovers-guidance) |
| `codex exec` で動かない hook | 管理対象外の hook は、現在の定義が承認されるまで実行されない。対象の作業ディレクトリで Codex を開き、`/hooks` で出どころと承認状態を確認してもらう。結果がなければ未確認とする。[hook の承認](https://learn.chatgpt.com/docs/hooks#review-and-trust-hooks)・[exec のオプション](https://learn.chatgpt.com/docs/cli/reference#codex-exec) |
