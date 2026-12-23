# pyxis-harness-acp-client

ACP 客户端应用：会话与运行由 Agent Client Protocol 智能体承载，配置集中定义后下发给各引擎。一个发行包，两个插件，一个 bundle。

| 模块 | 条目 | 插件 | 文档 |
|---|---|---|---|
| `pyxis_harness_acp_client` | `agents` | `pyxis-harness-acp-client` | [AGENTS.md](pyxis_harness_acp_client/AGENTS.md) |
| `pyxis_harness_acp_config` | `acp-config` | `pyxis-harness-acp-config` | [AGENTS.md](pyxis_harness_acp_config/AGENTS.md) |

| 项 | 契约 |
|---|---|
| bundle | `acp`（`pyxis_harness_acp_client`）：两个插件，加 HTTP、接口、页面与只依赖它们的插件 |
| 定位 | 多引擎的智能体网关：每个会话选一个引擎；模型服务、MCP、技能定义一次，按各引擎的方式下发 |
| 依赖方向 | `pyxis-harness-core`、`pyxis-harness-web`；不依赖 `pyxis-harness-deepagents` |
| 模块的文档 | 模块目录里的 `AGENTS.md`，随 wheel 安装 |
