# pyxis_harness_mcp_servers

MCP 服务器作为数据：各自怎么连、凭据的引用、连接测试。与引擎无关。

| 项 | 值 |
|---|---|
| 发行包 | `pyxis-harness-web` |
| 插件 | `pyxis-harness-mcp-servers`：`McpRegistry`，`ctx.mcp`；`acp` bundle 的 `mcp` 条目 |
| 子类 | `pyxis_harness_mcp.MCPService`：自有引擎的注册表，启动时连上各服务器，把工具注册进 `ctx.tools`（`base` bundle 的 `mcp` 条目） |
| 注入 | 无；`http`、`profile`（可选） |
| 路由 | `/api/settings/mcp` |
| 页面 | 配置中心（`pyxis-harness-config-center`）的 MCP 页 |

## 文件

| 文件 | 内容 |
|---|---|
| `__init__.py` | 导出 |
| `registry.py` | `McpRegistry`、`connection_of`、`http_client`、`tool_names`、`MASK` |
| `config.py` | `mcp` 条目的配置模型 |
| `routes.py` | 设置路由：服务器列表的读取与替换 |
| `templates.py` | MCP 服务器传输字符串中的凭据模板 |

## 与引擎的分工

| `McpRegistry` | 引擎的子类 |
|---|---|
| 服务器列表（配置）、凭据的引用与说明 | 启动时连接各服务器，把工具注册进引擎 |
| `servers()`：页面的视图，密值以掩码显示 | `status()`：每个服务器的连接状态与工具名 |
| `restore()`：保存时把掩码换回已存的值 | |
| `probe(cfg)`：以 MCP 客户端连上去，握手，列出工具 | `probe(cfg)`：用它加载工具的那条路径连接 |
| `applied(servers, reason)`：保存即生效，返回 `saved` | `applied(...)`：工具在启动时连接，改动在下一代生效；返回 `restart-scheduled` 或 `saved-restart-required` |

这里没有连接状态：`servers()` 里每个启用的服务器 `state` 为 `engine`（由各引擎在启动时连接）；子类里未连接的为 `unknown`。

## 配置

| 配置 | 含义 |
|---|---|
| `servers.<name>` | stdio：`command`、`args`、`env`、`cwd`；HTTP / SSE 传输：`url`、`headers` |
| `${credential:REF}` | 写在上述任一字符串内：一个凭据，连接时解析 |
| `servers.<name>.enabled` | `false`：保留配置，不连接 |
| `servers.<name>.approval` | 该服务器全部工具的审批门：`true` 或 LangChain `InterruptOnConfig` |
| `servers.<name>.prefix` | 工具名为 `<server>_<tool>`（默认） |
| `connect_timeout` | 列出一个服务器的工具的秒数上限；超出 → 状态 `error` |

## 设置

| 方法 | 路径 | 请求 | 应答 |
|---|---|---|---|
| GET | `/settings/mcp` | | `{"servers"}`：`McpRegistry.servers()` |
| PUT | `/settings/mcp` | `{"servers": {name: server}}` | 整体替换服务器列表；写入 profile 补丁；何时生效见 `application` |

| 项 | 契约 |
|---|---|
| 服务器名 | 字母、数字、`-`、`_`，至多 64 个字符 |
| 传输 | `command` 与 `url` 恰有其一 |
| `env`、`headers` 的显示 | 含凭据模板的值原样；其余为掩码 `MASK` |
| 掩码值的写回 | `McpRegistry.restore(name, server)`：换回该服务器已存的值；没有已存值 → 422 |
| `application` | `McpRegistry.applied` 的返回：这里 `saved`，列表即刻是在用的那份；连着工具的子类：受托管 `restart-scheduled`（已请求重启），否则 `saved-restart-required` |
| 无 profile | 409 |

## 连接

| 情形 | 契约 |
|---|---|
| `connection_of(cfg, home)` | 一个服务器的连接：传输及其参数 |
| `tool_names(connection)` | 以 MCP 客户端连上去，握手，列出工具名：`probe` 用它 |
| stdio 服务器，命令为裸 `bun` / `bunx` | 经 harness home 下固定版本的 bun 运行（`pyxis_harness_bun.command`）；`bunx` 即 `bun x`；bun 未安装时命令照原样 |

## HTTP 客户端

| 项 | 契约 |
|---|---|
| 适用 | `streamable_http`、`sse` 连接：连接的 `httpx_client_factory` 为 `http_client` |
| `http_client(headers, timeout, auth)` | `httpx.AsyncClient`，`trust_env=False`：环境变量与系统的代理设置不生效 |
| 默认超时 | MCP 的默认值：30 秒；读取流 300 秒 |

## 凭据

`env` 与 `headers` 中的机密不写入配置文件。

| 写法 | 值 |
|---|---|
| `${credential:REF}` | 环境变量 `REF`，否则 profile 凭据库（`credentials.yaml`） |
| `${env:VAR}` | 环境变量 `VAR`；启动时插值 |

| 情形 | 契约 |
|---|---|
| 无 profile | 凭据只从环境变量解析 |
| 凭据未解析 | 服务器状态 `waiting-credentials`，不连接 |
| 已解析的凭据值 | 在状态错误、探测错误、日志中显示为 `[redacted]` |

## 凭据模板（`templates.py`）

| 项 | 契约 |
|---|---|
| 语法 | `${credential:REF}`；`REF` 遵循 `pyxis_harness.credentials.REFERENCE` |
| 字段 | `command`、`args`、`env` 的值、`cwd`、`url`、`headers` 的值 |
| 混合 | 一个值含字面文本与任意数量的模板（`Bearer ${credential:GH_TOKEN}`） |
| 其余文本 | 字面量；`REF` 非法的 `${credential:...}` 亦然 |
