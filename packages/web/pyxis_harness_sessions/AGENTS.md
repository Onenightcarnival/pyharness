# pyxis_harness_sessions

会话与运行：页面所依赖的那部分，与引擎无关。库模块，不是插件；引擎以子类接入。

| 项 | 值 |
|---|---|
| 发行包 | `pyxis-harness-web` |
| 基类 | `SessionService`，服务名 `ctx.agents` |
| 子类 | `pyxis_harness_agent.AgentService`（自有引擎）、`pyxis_harness_acp_client.AcpAgentService`（ACP 智能体） |
| 依赖 | 内核；不依赖任何引擎框架 |

## 文件

| 文件 | 内容 |
|---|---|
| `__init__.py` | 导出 |
| `service.py` | `SessionService`、`SessionConfig`、`rejectable`、`NAMESPACE`、`APPROVALS` |
| `runs.py` | 一次运行：`RunHandle`、`RunInput`、`Turn`、`TurnRecorder`、`SessionBusy`、`RestartPending`、`NotContinuable`、`TURNS`、`jsonable` |
| `records.py` | 记录的存放：`Records`（接口）、`FileRecords`（文件）、`Record` |
| `attachments.py` | 消息里的附件块 |
| `prompts.toml` | 重启后的续跑消息、回滚说明、审批超时的理由 |

## 分工

| `SessionService` | 引擎的子类 |
|---|---|
| 会话记录：新建、读取、列出、标题、模型、模式、预设、删除 | `records`：记录存在哪 |
| `RunHandle`：事件日志、订阅与回放、`busy`、`current_run`、`cancel` | `_events(handle, run, record, model)`：一次运行的事件 |
| 每轮记录与轨迹（`TurnRecorder`） | `messages(id)`、`pending(id)`：历史、待处理的中断 |
| `agent/turn-start`、`agent/turn-end`、`agent/session-delete` | `_build()`、`_require_ready()`：引擎就绪 |
| lifecycle 的 hold；重启后的续跑消息 | `_admit(...)`、`_new_session_id(...)`：新会话的校验与 id |
| 审批时限：到期自动拒绝，重启后恢复 | `_forget(record)`：删除会话时引擎一侧的清理 |
| `failure`、`retry_run` | `continuable`、`_resumable(id)`、`_failure_code(exc)` |

## 记录（`records.py`）

| 项 | 契约 |
|---|---|
| `Records` | 四个方法：`aget`、`aput`、`adelete`、`asearch`；按命名空间与 key 存取；LangGraph 的 store 即是一个 |
| 命名空间 | `("pyharness", "sessions")` 会话；`("pyharness", "turns", session_id)` 每轮记录；`("pyharness", "approvals")` 审批时限 |
| `FileRecords(root)` | 一条记录一个文件：`<root>/<命名空间…>/<key>.json`；开头的 `pyharness` 不进路径 |
| 写入 | 先写旁边的临时文件，再改名覆盖 |
| `asearch` | 恰好该命名空间下的记录，新文件在前 |
| 名字 | 命名空间的每一段与 key 各是一个路径段：不含分隔符，不是 `.`、`..` |

## 运行（`runs.py`）

| 类型 | 契约 |
|---|---|
| `RunHandle` | 一次运行的事件日志；每个订阅者从头收到全部事件 |
| `RunInput` | 一次运行的来由：`kind`、`content`、`images`、`decisions`、`resume`、`marker` |
| `Turn` | 回合事件携带的对象：会话、运行、种类、输入、结果、`extras` |
| `TurnRecorder` | 由运行事件（`observe_event`）与引擎报告的模型步（`observe_step`；`ended`：事后才得知的结束时刻）得出统计与轨迹 |

| 运行事件 `type` | 字段 |
|---|---|
| `reasoning`、`token` | `text` |
| `tool_call` | `id`、`name`、`args` |
| `tool_result` | `id`、`name`、`status`、`content` |
| `interrupt` | `interrupts`、`deadline`？ |
| `error` | `code`、`message`、`continuable` |
| `done` | `outcome`（`completed`、`interrupted`、`cancelled`、`error`）、`restart_pending`、`extras` |

引擎可以再发自己的事件（自有引擎：`context`、`compact`、`retry`、`image`）。

## 配置（`SessionConfig`）

| 字段 | 默认 | 含义 |
|---|---|---|
| `resume_on_restart` | `true` | 重启后向交接清单里的会话发续跑消息 |
| `resume_message` | `prompts.toml` | 续跑消息；占位符 `${generation}`、`${reasons}`、`${rollback}` |
| `title_chars` | 60 | 标题的长度上限 |
| `approval_timeout` | 无 | 审批等待的秒数，到期拒绝 |

不变量：`tests/test_agent.py`、`tests/test_approval_timeout.py`、`tests/test_sessions_records.py`。
