# pyxis-harness-acp-client

会话与运行：由 Agent Client Protocol（ACP）智能体承载。每个智能体是一个引擎，本包是它们的客户端。

| 项 | 值 |
|---|---|
| 条目 | `agents`（`acp` bundle）；不在 `base` bundle 的默认组合里 |
| bundle | `acp`：ACP 客户端应用的组合；profile 模板 `acp`（`pyh init --template acp`） |
| 服务 | `AcpAgentService`，`ctx.agents`；`pyxis_harness_sessions.SessionService` 的子类 |
| 依赖 | `pyxis-harness-core`、`pyxis-harness-web`；不依赖 `pyxis-harness-deepagents` |
| 协议 | ACP v1，`agent-client-protocol` |

## 文件

| 文件 | 内容 |
|---|---|
| `__init__.py` | 导出 |
| `service.py` | `AcpAgentService`、`AcpClientConfig`、`EngineConfig`；`Engine`：一个引擎的记录与连接；`Peer`：智能体可以向 harness 提出的请求；`Live`、`Permission` |
| `transcript.py` | `events_of`、`shape_of`：一条 `session/update` 的运行事件；`Transcript`：一次运行的消息；`Steps`：一次运行的模型步 |
| `bundle.py`、`bundle.yaml` | `acp` bundle |

## `acp` bundle

页面加外部引擎，不含自有引擎：这个组合不导入 LangChain、LangGraph、deepagents。

| 条目 | 插件 |
|---|---|
| `llm` | `pyxis-harness-models`：模型注册表，设置里的模型页与输入框旁的模型菜单 |
| `agents` | `pyxis-harness-acp-client` |
| `workspace` | `pyxis-harness-workspaces`：工作区注册表与文件路由；侧栏的工作区、右栏的文件页签 |
| `workspace-changes` | `pyxis-harness-workspace-changes`：每轮改动的文件 |
| `http`、`api`、`web-ui` | `pyxis-harness-web` 的三个插件 |
| `mcp` | `pyxis-harness-mcp-servers`：MCP 服务器注册表 |
| `config-center` | `pyxis-harness-config-center`：MCP 页与技能页 |
| `acp-config` | `pyxis-harness-acp-config`：配置下发 |
| `market`、`otel`、`voice`、`livechat` | 只依赖内核与页面的插件 |

引擎写在 profile 的 patch 里：`{id: agents, merge: true, config: {engines: {<id>: {command, args, env}}}}`。

## 引擎

| 项 | 契约 |
|---|---|
| 配置 | `config.engines`：引擎 id → `EngineConfig` |
| id | 小写字母、数字、`-`、`_`；同时是它的数据目录名 |
| `command` | 以它启动进程，经其标准输入输出通信；`args` 为参数 |
| 进程的环境 | `HOME`、`LOGNAME`、`PATH`、`SHELL`、`TERM`、`USER`（Windows 上为其对应的一组），加上 `env`；harness 进程的其余环境变量不传入 |
| `service` | 本 harness 里某个服务的 `connect()` 给出通道：进程内的智能体（如 `acpAgent`） |
| `command` 与 `service` | 二选一 |
| `harness` | 这个智能体是 `pyh acp`：配置以它所用 profile 的补丁下发（见 `pyxis_harness_acp_config`） |
| 启动时的追加 | 有 `ctx.acpConfig` 时：它给出的参数与环境变量并入启动命令；开会话时带上它给出的 MCP 服务器 |
| 连接 | 某个会话第一次用到该引擎时建立，随后 `initialize`：协议版本、客户端信息；不声明文件与终端能力 |
| `loads` | 智能体声明了 `loadSession`：上一代的会话可以再次载入 |
| 会话模式 | 取自智能体在 `session/new`、`session/load` 的应答；此前未知 |
| 引擎自己的状态 | 归引擎：其位置由它的参数或环境变量指定，协议里没有这一项 |
| `list_engines()` | 每个引擎：`id`、`title`、`kind`（`process`、`service`）、`connected`、`default`、`modes`、`harness` |
| `describe_engines()` | 上一项加启动方式（`command`、`args`、`env`、`service`）与 `provided`：不在 profile 自己的 patch 里，由 bundle 或更后的一层给出 |
| `set_engine(id, config)` | 新增引擎，或修改启动方式（运行中的先结束）；写进 profile 的 patch |
| `remove_engine(id)` | 删除 profile 自己的引擎；数据目录保留 |
| `restart_engine(id)` | 结束引擎进程，下次用到时以当时的配置再启动；它有会话正在运行一轮时抛 `SessionBusy` |
| `connect_engine(id)` | 立即启动 |
| 配置变了之后 | 会话下一次用到引擎时，它得到的配置已不是当前的（`ctx.acpConfig.is_current`）：能再次载入会话的引擎自动重新启动，会话随后 `session/load`；它有别的会话正在运行一轮时不动，照旧运行到手动应用 |
| 停止 | 关闭每条连接；进程随之结束 |

## 数据

每个引擎一个目录：`<data>/<引擎 id>/`；`<data>` 为 `config.data`，缺省是 profile 的数据目录。

| 路径 | 内容 |
|---|---|
| `sessions/<会话 id>.json` | 会话记录；`engine` 字段是引擎 id |
| `turns/<会话 id>/<运行 id>.json` | 每轮记录：统计与轨迹 |
| `transcripts/<会话 id>/<运行 id>.json` | 对话记录：`{at, messages}`，这次运行的消息 |
| `approvals/<会话 id>.json` | 审批时限 |

存放：`pyxis_harness_sessions.FileRecords`。这里只有 harness 一侧的记录；智能体的会话状态在它自己那里。

## 会话

| 操作 | ACP |
|---|---|
| 新建 | 引擎：请求里的 `engine`，缺省 `config.default`，再缺省第一个；`session/new`，`cwd` 为会话的工作目录；返回的 id 即会话 id |
| 工作目录 | 有 `ctx.workspace` 时：请求里的 `workspace` 经 `open` 校验并记住，缺省为默认工作区；`cwd` 为该工作区的根。没有时：请求里的 `workspace`（绝对路径的目录），缺省 `config.workspace`，再缺省 profile 文档目录下的 `default-workspace` |
| 权限模式 | 会话记录的 `mode` 与智能体的会话模式同名；新建时缺省取智能体的当前模式；运行开始前不一致则 `session/set_mode` |
| 模型 | 会话记录的 `model`（缺省：`ctx.llm` 的默认模型）对应智能体的会话选项 `model`；运行开始前不一致则 `session/set_config_option`。智能体提供的值里有它（按 `路由:模型`，或模型自己的 id）才设；自有引擎没有它时该轮以 `error` 结束，提示应用配置；其他智能体没有它或没有这个选项时保持自己的模型 |
| 本代第一次使用上一代的会话 | `session/load`；回放的历史更新不作为运行事件 |
| 智能体不支持载入，或载入被拒 | 该轮以 `error` 结束，说明原因 |
| 删除 | 删除该会话在引擎目录下的全部记录 |

## 运行

| 运行的来由 | 行为 |
|---|---|
| 一条消息（含重启后的续跑消息） | 一次 `session/prompt`：文本与图片 |
| 审批决定 | 应答等待中的 `session/request_permission`；同一次 prompt 继续，其后的更新归这次运行 |

| `session/update` | 运行事件 |
|---|---|
| `agent_message_chunk` | `token` |
| `agent_thought_chunk` | `reasoning` |
| `tool_call` | `tool_call`：`id`、`name`（调用的标题）、`args`、`kind`?、`path`?（`shape_of`） |
| `tool_call_update`，`completed` 或 `failed` | `tool_result`：`id`、`name`、`status`（`success`、`error`）、`content`（至多 4000 个字符） |
| `plan` | 无：待办清单随写它的那次工具调用（`args.todos`）到达 |
| 其余 | 无 |

| `tool_call` 更新里的 | 运行事件的字段（`shape_of`） |
|---|---|
| `kind`，`other` 除外 | `kind`：`read`、`edit`、`search`、`execute` …；页面据此选图标 |
| `content` 里的 `diff` | `args`：`file_path`、`old_string`、`new_string`；`path`。智能体自己的 `rawInput` 不用 |
| 否则 `rawInput`（对象） | `args` |
| 没有 `diff` 时的第一个 `locations` | `path` |

| 智能体不给结果的调用（`Live.events`、`Live.results`） | 它的 `tool_result` |
|---|---|
| 带着 `diff` 来的编辑 | 智能体接着往下走时：它的下一段文字或思考 |
| 任何调用 | prompt 以 `end_turn` 结束时 |
| 状态 | `success`，内容为空；用户拒绝过的：`error`，`rejected` |
| 新的 prompt 开始 | 上一次 prompt 留下的无结果调用不再算 |

| 模型步（`Steps`） | 契约 |
|---|---|
| 一步 | 一段连续的 `token`、`reasoning`、`tool_call` 事件 |
| 结束于 | 其后的第一个 `tool_result`；运行停下等审批；prompt 结束 |
| 时长 | 到这一段的最后一个事件为止 |
| 记入 | 轮次记录：`TurnRecorder.observe_step`；token 用量不记，协议不带 |

| prompt 的结束 | 运行的 outcome |
|---|---|
| `end_turn` | `completed` |
| `cancelled` | `cancelled` |
| `max_tokens`、`max_turn_requests`、`refusal` | `error`，说明原因 |
| 智能体以错误应答 | `error`，带其消息 |
| 途中收到 `session/request_permission` | `interrupted`；prompt 保持未结束 |

## 审批

| 项 | 契约 |
|---|---|
| 请求 | 一次 `session/request_permission` 对应一个待审批项；智能体一次问一个 |
| `pending()` 的形状 | `{id, value: {action_requests: [{name, args, description}], review_configs: [{action_name, allowed_decisions}]}}`；`name` 为请求的标题 |
| 可选的决定 | `approve`、`reject` |
| `approve` | 选第一个 `allow_once`，没有则 `allow_always` |
| `reject` | 选第一个 `reject_once`，没有则 `reject_always` |
| 没有对应的选项 | 以「已取消」作答 |
| 重启 | 等待中的请求不保留；此后的审批决定以 `error` 结束 |

## 取消

| 步骤 | 行为 |
|---|---|
| 1 | 发 `session/cancel` |
| 2 | 等待中的权限请求以「已取消」作答 |
| 3 | 等 prompt 结束，至多 `CANCEL_GRACE` 秒；之后不再等 |

一次运行不论因何提前结束（取消、订阅方出错），未结束的 prompt 都按上表收尾：`_events` 的 `finally`。

## 对话记录（`transcript.py`）

| 项 | 契约 |
|---|---|
| 消息的形状 | 页面读的那一种：`human`、`ai`（`content`、`reasoning`、`tool_calls`）、`tool` |
| `ai` 消息的分段 | 一个工具结果之后的文本另起一条 |
| `messages()` | 各次运行的消息按 `at` 相接 |

## 不提供的

| 项 | 行为 |
|---|---|
| 临时会话、agent 预设 | `create_session`、`set_preset`：`ValueError` |
| 回答提问、手动压缩 | 该轮以 `error` 结束 |
| 继续失败的轮次 | `retry_run`：`NotContinuable` |
| 每轮记录里的 token 用量、上下文占用 | 协议不带：为 0；步数由事件数出（`Steps`） |

## 配置

`SessionConfig` 的字段之外：

| 字段 | 默认 | 含义 |
|---|---|---|
| `engines` | `{}` | 引擎 id → `{title?, command?, args?, env?, service?}` |
| `default` | 第一个引擎 | 新会话未指明时的引擎 |
| `workspace` | profile 文档目录下的 `default-workspace` | 新会话未指明时的工作目录 |
| `data` | profile 的数据目录 | 各引擎数据目录所在的目录 |

不变量：`tests/test_acp.py`。
