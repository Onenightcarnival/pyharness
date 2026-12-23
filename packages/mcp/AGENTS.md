# pyxis-harness-mcp

MCP 服务器的工具：启动时注册进 `ctx.tools`。`pyxis_harness_mcp_servers.McpRegistry` 之上，加连接与工具注册。

| 项 | 值 |
|---|---|
| 条目 | `mcp`（`base` bundle） |
| 服务 | `MCPService`，`ctx.mcp`；基类 `McpRegistry`（`pyxis-harness-web` 的 `pyxis_harness_mcp_servers`） |
| 注入 | `tools`；`http`（可选） |
| 配置、凭据模板、设置路由、连接的构造 | 见 `pyxis_harness_mcp_servers` 的文档；本包照原名再导出它的名称 |

## 文件

| 文件 | 内容 |
|---|---|
| `__init__.py` | 导出：本包的，加 `pyxis_harness_mcp_servers` 的 |
| `service.py` | `MCPService`、`slug` |

## 启动

| 服务器 | 结果 |
|---|---|
| `enabled: false` | 状态 `disabled`，不连接 |
| 凭据模板有未解析的引用 | 状态 `waiting-credentials`，列出缺的引用 |
| 在 `connect_timeout` 内连上 | 工具注册进 `ctx.tools`（`prefix` 为真时名为 `<server>_<tool>`），标签 `mcp`、服务器名；状态 `connected` |
| 连接失败 | 状态 `error`，错误文本里的密值已抹去；不影响启动 |
| 工具名与别的插件冲突 | 该工具不注册，记一条警告 |

## 改动

| 项 | 契约 |
|---|---|
| 服务器列表或被引用的凭据变了 | 工具在启动时连接：改动在下一代生效 |
| `applied()` | 受监督：请求重启，返回 `restart-scheduled`；否则 `saved-restart-required` |

不变量：`tests/test_mcp.py`。
