# pyxis-harness-acp-config

配置下发：模型、MCP 服务器、技能各在自己的页面里配，这里按每个引擎自己的方式把它们交给引擎，并记下每个引擎拿到了什么。

| 配在哪 | 服务 | 页面 |
|---|---|---|
| 模型路由、密钥、默认模型 | `ctx.llm`（`pyxis_harness_models`） | 设置 → 模型 |
| MCP 服务器及其凭据 | `ctx.mcp`（`pyxis_harness_mcp_servers`） | MCP 页（配置中心） |
| 技能 | `ctx.configCenter.skills`（配置中心的 `SkillStore`） | 技能页（配置中心） |

| 项 | 值 |
|---|---|
| 条目 | `acp-config`（`acp` bundle） |
| 服务 | `AcpConfigService`，`ctx.acpConfig` |
| 注入 | `http`、`webui`；可选 `llm`、`mcp`、`configCenter`、`agents`（`pyxis-harness-acp-client`）、`profile`；缺哪个就不下发哪一类 |
| 页面 | 侧栏「配置下发」：`client.js` |
| 接口 | `/api/acp-config` |

## 文件

| 文件 | 内容 |
|---|---|
| `__init__.py` | 导出 |
| `config.py` | `Config`、`Delivery` |
| `delivery.py` | 下发的规则：`harness_patch`、`harness_routes`、`model_env`、`acp_servers`、`enabled_servers`、`chosen_model`、`selected` |
| `skills.py` | 技能目录的读取与向引擎的同步：`listing`、`sync` |
| `service.py` | `AcpConfigService`：定义的存取、引擎启动与开会话时的下发、下发记录 |
| `routes.py` | HTTP 路由 |
| `client.js` | 页面 |

## 配置（`Config`）

| 字段 | 内容 |
|---|---|
| `engines` | 每个引擎的 `Delivery`，按引擎 id |

| 项 | 契约 |
|---|---|
| 存放 | 本条目的配置，写在 profile 的 patch 里；改动立即生效于本服务，不需要重启 harness |
| `${…}` | profile 的 patch 把它读作 harness 的变量：保存含未知变量的值 → 422 |

## 每个引擎得到什么（`Delivery`）

| 字段 | 含义 |
|---|---|
| `model` | 引擎启动时的模型，`路由:模型`；缺省：注册表的默认模型。某个会话用哪个模型不在这里：会话服务把它设为智能体的 `model` 选项 |
| `mcp` | MCP 服务器的名称；缺省：全部已启用的 |
| `skills` | 技能的名称；缺省：全部已启用的 |
| `model_env` | 从环境变量取模型的智能体：变量名 → 模板；`{base_url}`、`{api_key}`、`{model}`、`{route}` 代入该模型的值，结果为空的变量不设 |
| `skills_dir` | 从自己的目录读技能的智能体：那个目录 |

## 下发的方式

引擎配置里的 `harness`（`pyxis-harness-acp-client` 的 `EngineConfig`）决定用哪一种。

| | `harness`：`pyh acp` 启动的自有引擎 | 其余 ACP 智能体 |
|---|---|---|
| 模型路由 | 一份补丁，取代它所用 profile 的 `llm` 配置：注册表里配置的全部路由，`default` 为该引擎启动时的模型；注册表里没有路由时不动它的 | `model_env` 得出的环境变量，只针对启动时的模型 |
| 路由的密钥 | 进程的环境变量，名为注册表里该密钥的引用；补丁里以 `api_key_env` 指向它，不含密钥本身 | 模板里的 `{api_key}` |
| MCP 服务器 | 同一份补丁，并入它的 `mcp` 条目：照注册表里写的样子，凭据模板不展开 | `session/new`、`session/load` 的 `mcpServers`：凭据模板已展开；地址类的只在智能体声明了该传输时给；凭据未设的不给 |
| MCP 的凭据 | 进程的环境变量，名为模板里的引用 | 已写进上一行的值里 |
| 技能 | 从技能页启用的那些里，复制进它的用户技能目录：`--data` 所指目录下的 `toolkit/skills` | 复制进 `skills_dir`；未设则不下发 |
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
| `fingerprint()` | 现在会下发的内容的摘要：每个引擎的 `Delivery`、模型路由与哪些密钥已设、MCP 服务器与哪些凭据已设、已启用的技能名 |
| `delivered[引擎]` | 该引擎上次启动时得到的：`fingerprint`、`at`、`adapter`、`model`、`patch` 或 `env`、`mcp`、`mcp_left`（没给出去的）、`skills` |
| 已是当前配置 | `delivered[引擎].fingerprint == fingerprint()`；在模型设置、MCP 页、技能页里的改动都算 |
| `is_current(引擎)` | 该引擎上次启动时得到的是否仍是当前配置；没启动过算是 |
| 改动之后 | 已启动的引擎照旧运行；下次启动才带上。会话服务在会话下一次用到引擎时替它重新启动（能再次载入会话、且没有别的会话在运行时） |
| 应用（`POST /engines/{id}/apply`） | 结束该引擎的进程并立即重新启动；它有会话正在运行一轮时拒绝（409） |

## 接口

| 方法 | 路径 | 请求 | 作用 |
|---|---|---|---|
| GET | `/api/acp-config` | | 默认模型与可选模型、已启用的 MCP 服务器名、已启用的技能、各引擎及其 `Delivery` 与下发记录 |
| PUT | `/engines/{id}` | `{engine?, delivery?}` | `engine`：新增引擎或修改它的启动方式（`title`、`command`、`args`、`env`、`harness`）；`delivery`：它得到什么 |
| DELETE | `/engines/{id}` | | 删除 profile 自己的引擎；别的层给的引擎（`provided`）不可删 |
| POST | `/engines/{id}/apply` | | 以当前配置重新启动引擎 |

每个改动的应答都是 `GET` 的那份视图。

不变量：`tests/test_acp_config.py`。
