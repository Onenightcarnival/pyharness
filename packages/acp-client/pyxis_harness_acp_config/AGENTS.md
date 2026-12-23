# pyxis-harness-acp-config

配置下发：模型服务、MCP 服务器、技能定义一次，按每个引擎自己的方式交给它。

| 项 | 值 |
|---|---|
| 条目 | `acp-config`（`acp` bundle） |
| 服务 | `AcpConfigService`，`ctx.acpConfig` |
| 注入 | `http`、`webui`；可选 `agents`（`pyxis-harness-acp-client`）、`profile` |
| 页面 | 侧栏「配置下发」：`client.js` |
| 接口 | `/api/acp-config` |

## 文件

| 文件 | 内容 |
|---|---|
| `__init__.py` | 导出 |
| `config.py` | `Config`：`ModelService`、`McpServer`、`Delivery` |
| `delivery.py` | 下发的规则：`harness_patch`、`model_env`、`acp_servers`、`chosen_model`、`selected`、`key_reference` |
| `skills.py` | 技能目录的读取与同步：`listing`、`sync` |
| `service.py` | `AcpConfigService`：定义的存取、引擎启动与开会话时的下发、下发记录 |
| `routes.py` | HTTP 路由 |
| `client.js` | 页面 |

## 集中定义（`Config`）

| 字段 | 内容 |
|---|---|
| `models` | 模型服务，按名称：`title`、`protocol`（`openai-chat`、`openai-responses`、`anthropic-messages`、`gemini`）、`base_url`、`models`（模型 id，第一个为该服务的默认） |
| `mcp` | MCP 服务器，按名称：`command`、`args`、`env`，或 `url`、`transport`（`http`、`sse`）、`headers`；命令与地址二选一 |
| `skills_dir` | 技能目录；缺省为 profile 文档目录下的 `skills`。目录下每个带 `SKILL.md` 的文件夹是一个技能 |
| `engines` | 每个引擎的 `Delivery`，按引擎 id |

| 项 | 契约 |
|---|---|
| 名称 | 模型服务与 MCP 服务器：小写字母、数字、`-`、`_` |
| 密钥 | 模型服务的密钥在 profile 的凭据库，名为 `ACP_MODEL_<名称>_API_KEY`；配置与接口的应答里只有是否已设置 |
| 存放 | 本条目的配置，写在 profile 的 patch 里；改动立即生效于本服务，不需要重启 harness |
| `${…}` | profile 的 patch 把它读作 harness 的变量：保存含未知变量的值 → 422 |

## 每个引擎得到什么（`Delivery`）

| 字段 | 含义 |
|---|---|
| `model` | `服务:模型`；缺省：第一个模型服务的第一个模型 |
| `mcp` | MCP 服务器的名称；缺省：全部 |
| `skills` | 技能的名称；缺省：全部 |
| `model_env` | 从环境变量取模型的智能体：变量名 → 模板；`{base_url}`、`{api_key}`、`{model}`、`{service}` 代入该模型的值，结果为空的变量不设 |
| `skills_dir` | 从自己的目录读技能的智能体：那个目录 |

## 下发的方式

引擎配置里的 `harness`（`pyxis-harness-acp-client` 的 `EngineConfig`）决定用哪一种。

| | `harness`：`pyh acp` 启动的自有引擎 | 其余 ACP 智能体 |
|---|---|---|
| 模型服务 | 一份补丁，取代它所用 profile 的 `llm` 路由：每个模型服务一条路由，`default` 为该引擎的模型；没有定义模型服务时不动它的路由 | `model_env` 得出的环境变量 |
| 模型服务的密钥 | 进程的环境变量 `ACP_MODEL_<名称>_API_KEY`，补丁里以 `api_key_env` 引用 | 模板里的 `{api_key}` |
| MCP 服务器 | 同一份补丁，并入它的 `mcp` 条目 | `session/new`、`session/load` 的 `mcpServers`；地址类的只在智能体声明了该传输时给 |
| 技能 | 复制进它的用户技能目录：`--data` 所指目录下的 `toolkit/skills` | 复制进 `skills_dir`；未设则不下发 |
| 补丁的位置 | 引擎数据目录下的 `delivered.patch.yaml`，以 `--patch` 追加到它的启动参数 | |
| 时机 | 引擎进程启动时 | 进程启动时；MCP 在每次开会话时 |

| 技能的同步（`skills.sync`） | 结果 |
|---|---|
| 选中的技能，目标处没有，或是这里写的 | 从技能目录重新写入 |
| 选中的技能，目标处已有别人放的同名目录 | 保留原样 |
| 这里写过、现在未选中的 | 删除 |
| 其余 | 不动 |

这里写的目录带标记文件 `.pyxis-harness-delivered`。

## 生效

| 项 | 契约 |
|---|---|
| `revision` | 每次改动加一 |
| `delivered[引擎]` | 该引擎上次启动时得到的：`revision`、`at`、`adapter`、`patch` 或 `env`、`mcp`、`skills` |
| 已是当前配置 | `delivered[引擎].revision == revision` |
| 改动之后 | 已启动的引擎照旧运行；下次启动才带上 |
| 应用（`POST /engines/{id}/apply`） | 结束该引擎的进程并立即重新启动；它有会话正在运行一轮时拒绝（409） |

## 接口

| 方法 | 路径 | 请求 | 作用 |
|---|---|---|---|
| GET | `/api/acp-config` | | 全部定义、技能目录里的技能、各引擎及其下发记录 |
| PUT | `/models/{name}` | `{title?, protocol, base_url?, models, api_key?}` | 新增或修改模型服务；`api_key`：存入；`""`：删除已存的；缺省：不变 |
| DELETE | `/models/{name}` | | 删除模型服务及其密钥 |
| PUT | `/mcp/{name}` | `McpServer` | 新增或修改 MCP 服务器 |
| DELETE | `/mcp/{name}` | | 删除 |
| PUT | `/skills` | `{directory?}` | 技能目录 |
| PUT | `/engines/{id}` | `{engine?, delivery?}` | `engine`：新增引擎或修改它的启动方式（`title`、`command`、`args`、`env`、`harness`）；`delivery`：它得到什么 |
| DELETE | `/engines/{id}` | | 删除 profile 自己的引擎；别的层给的引擎（`provided`）不可删 |
| POST | `/engines/{id}/apply` | | 以当前配置重新启动引擎 |

每个改动的应答都是 `GET` 的那份视图。

不变量：`tests/test_acp_config.py`。
