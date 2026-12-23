# pyxis-harness-agent-acp

会话与运行：由一个 Agent Client Protocol（ACP）智能体承载，本包是它的客户端。

| 项 | 值 |
|---|---|
| 条目 | 取代 `agents` 条目的插件：`{id: agents, name: pyxis-harness-agent-acp}`；不在 `base` bundle 的默认组合里 |
| 服务 | `AcpAgentService`，`ctx.agents`；`pyxis_harness_agent.AgentService` 的子类 |
| 注入 | `store` |
| 智能体 | `config.command` 启动的进程，否则本进程里的 `ctx.acpAgent`（`pyxis-harness-deepagents-acp`） |
| 协议 | ACP v1，`agent-client-protocol` |

## 文件

| 文件 | 内容 |
|---|---|
| `__init__.py` | 导出 |
| `service.py` | `AcpAgentService`、`AcpAgentConfig`；`Peer`：智能体可以向 harness 提出的请求；`Live`、`Permission` |
| `transcript.py` | `events_of`：一条 `session/update` 的运行事件；`Transcript`：一次运行的消息 |

## 与 `AgentService` 的分工

| 留在 `AgentService` | 本包替换 |
|---|---|
| 会话记录（`ctx.store`）、标题、模型、模式字段 | 会话 id：智能体 `session/new` 给出的 id |
| `RunHandle`、订阅与回放、`busy`、`current_run` | 运行事件的来源：`_events` |
| 每轮记录与轨迹（`TurnRecorder`） | `messages()`：取自本包记下的对话 |
| `agent/turn-start`、`agent/turn-end`、`agent/session-delete` | `pending()`：等待中的权限请求 |
| lifecycle 的 hold、重启后的续跑消息 | `cancel()` 之后智能体一侧的收尾 |
| 审批时限 | |

## 连接

| 项 | 契约 |
|---|---|
| 时机 | `app/ready` |
| `config.command` | 以它启动进程，经其标准输入输出通信；`args` 为参数 |
| 进程的环境 | `HOME`、`LOGNAME`、`PATH`、`SHELL`、`TERM`、`USER`（Windows 上为其对应的一组），加上 `env`；harness 进程的其余环境变量不传入 |
| 未配置 `command` | `ctx.acpAgent.connect()`：本进程里的智能体，经内存里的一对消息通道 |
| `initialize` | 协议版本、客户端信息；不声明文件与终端能力 |
| `loads` | 智能体声明了 `loadSession`：上一代的会话可以再次载入 |
| 停止 | 关闭连接；进程随之结束 |

## 会话

| 操作 | ACP |
|---|---|
| 新建 | `session/new`，`cwd` 为会话工作区的根目录；返回的 id 即会话 id |
| 本代第一次使用上一代的会话 | `session/load`；回放的历史更新不作为运行事件 |
| 智能体不支持载入，或载入被拒 | 该轮以 `error` 结束，说明原因 |
| 权限模式 | 会话记录的 `mode` 与智能体的会话模式同名；运行开始前不一致则 `session/set_mode` |
| 删除 | 删除会话记录、每轮记录、对话记录；智能体保存的线程由 `AgentService` 的 `_forget` 处理 |

## 运行

| 运行的来由 | 行为 |
|---|---|
| 一条消息（含重启后的续跑消息） | 一次 `session/prompt`：文本与图片 |
| 审批决定 | 应答等待中的 `session/request_permission`；同一次 prompt 继续，其后的更新归这次运行 |

| `session/update` | 运行事件 |
|---|---|
| `agent_message_chunk` | `token` |
| `agent_thought_chunk` | `reasoning` |
| `tool_call` | `tool_call`：`id`、`name`（调用的标题）、`args`（`rawInput`） |
| `tool_call_update`，`completed` 或 `failed` | `tool_result`：`id`、`name`、`status`（`success`、`error`）、`content`（至多 4000 个字符） |
| 其余 | 无 |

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
| 位置 | `ctx.store`，命名空间 `("pyharness", "acp-transcripts", session_id)`，key 为 run id |
| 一条记录 | `{at, messages}`：这次运行的消息 |
| 消息的形状 | 同 `pyxis_harness_agent.serialize_message`：`human`、`ai`（`content`、`reasoning`、`tool_calls`）、`tool` |
| `ai` 消息的分段 | 一个工具结果之后的文本另起一条 |
| `messages()` | 各次运行的消息按 `at` 相接 |

## 不提供的

| 项 | 行为 |
|---|---|
| 临时会话 | `create_session(temporary=True)`：`ValueError` |
| agent 预设 | `set_preset`：`ValueError` |
| 回答提问、手动压缩、继续失败的轮次 | 该轮以 `error` 结束；`retry_run`：`NotContinuable` |
| 按会话选择模型 | 会话记录的 `model` 不传给智能体 |
| 每轮记录里的步数与 token 用量 | 取自图的更新，这里没有：为 0 |

## 配置

`AgentConfig` 的字段之外：

| 字段 | 默认 | 含义 |
|---|---|---|
| `command` | 空 | 要启动的 ACP 智能体的可执行文件；空：用 `ctx.acpAgent` |
| `args` | `[]` | 命令的参数 |
| `env` | `{}` | 加给智能体进程的环境变量 |

不变量：`tests/test_agent_acp.py`。
