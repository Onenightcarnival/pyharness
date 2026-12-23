# pyxis-harness-web

HTTP 服务、接口、页面，以及页面所依赖的会话与运行、模型注册表、MCP 服务器注册表、工作区：一个发行包，六个插件，一个库模块。

| 模块 | 条目 | 插件 | 文档 |
|---|---|---|---|
| `pyxis_harness_http` | `http` | `pyxis-harness-http` | [AGENTS.md](pyxis_harness_http/AGENTS.md) |
| `pyxis_harness_api` | `api` | `pyxis-harness-api` | [AGENTS.md](pyxis_harness_api/AGENTS.md) |
| `pyxis_harness_web_ui` | `web-ui` | `pyxis-harness-web-ui` | [AGENTS.md](pyxis_harness_web_ui/AGENTS.md) |
| `pyxis_harness_models` | `llm`（`acp` bundle） | `pyxis-harness-models`：与引擎无关的模型注册表；自有引擎用它的子类 `pyxis-harness-llm` | [AGENTS.md](pyxis_harness_models/AGENTS.md) |
| `pyxis_harness_mcp_servers` | `mcp`（`acp` bundle） | `pyxis-harness-mcp-servers`：与引擎无关的 MCP 服务器注册表；自有引擎用它的子类 `pyxis-harness-mcp` | [AGENTS.md](pyxis_harness_mcp_servers/AGENTS.md) |
| `pyxis_harness_workspaces` | `workspace`（`acp` bundle） | `pyxis-harness-workspaces`：与引擎无关的工作区注册表与文件路由；自有引擎用它的子类 `pyxis-harness-workspace` | [AGENTS.md](pyxis_harness_workspaces/AGENTS.md) |
| `pyxis_harness_sessions` | 无 | 无：`SessionService`，引擎的子类提供 `ctx.agents` | [AGENTS.md](pyxis_harness_sessions/AGENTS.md) |

| 项 | 契约 |
|---|---|
| 合并的范围 | 发行包；模块名、插件名、条目各自不变 |
| 模块的文档 | 模块目录里的 `AGENTS.md`，随 wheel 安装 |
| 类型声明 | entry point 组 `pyxis_harness.types`：`page`（`pyxis_harness_web_ui`） |
| 依赖方向 | 只依赖内核；引擎的包（`pyxis-harness-deepagents`、`pyxis-harness-acp-client`）依赖本包 |
