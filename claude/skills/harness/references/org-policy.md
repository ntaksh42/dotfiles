# 組織ポリシーとの関係

修正案を出す前に、0 で見た管理設定に次の鍵があるか確かめ、あれば対応する案を出さない（代わりに「組織ポリシー」として報告する）。

| 修正案 | 止める鍵（Claude Code） | 止める鍵（Codex） |
|---|---|---|
| plugin / マーケットプレイスで配る | `strictKnownMarketplaces`、`blockedMarketplaces` | `features.plugins = false`、`[marketplaces] restrict_to_allowed_sources` |
| `~/.claude/skills` などにスキルや subagent を置く | `strictPluginOnlyCustomization`（`.skills`、`.agents`） | — |
| hooks を追加・修正する | `allowManagedHooksOnly`、`strictPluginOnlyCustomization.hooks` | `allow_managed_hooks_only` |
| MCP を追加する | `allowManagedMcpServersOnly` と `allowedMcpServers`、`deniedMcpServers`、`strictPluginOnlyCustomization.mcp` | `requirements.toml` の `[mcp_servers]`（許可リスト） |
| 権限ルールを足す | `allowManagedPermissionRulesOnly` | `[rules]`、`allowed_sandbox_modes` など |
| feature flag を切り替える | — | `requirements.toml` の `[features]` で固定されたもの |

plugin での配布だけが止められているときは、スキルを手で `~/.claude/skills` や `~/.agents/skills` にコピーする案を出してよい（ユーザーのスキル自体は許可されているため）。`strictPluginOnlyCustomization.skills` も有効なら、この案も出さず、組織のマーケットプレイスへの登録を管理者に依頼するよう伝える。
