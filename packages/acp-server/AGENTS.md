# pyxis-harness-acp-server

把 harness 的 deepagents 循环作为 Agent Client Protocol（ACP）智能体提供，经 `deepagents-acp`。

| 项 | 值 |
|---|---|
| 条目 | `acp-server`；不在 `base` bundle 的默认组合里；`pyxis-harness-acp-client` 以引擎 `{service: acpAgent}` 接它 |
| 服务 | `DeepAgentsAcp`，`ctx.acpAgent` |
| 注入 | `agentLoop` |
| 可选 | `workspace`：默认工作区的根目录；`checkpointer`：会话能否再次载入 |
| 依赖 | `deepagents-acp` 的 `AgentServerACP`，`agent-client-protocol` |

## 文件

| 文件 | 内容 |
|---|---|
| `__init__.py` | 导出 |
| `pipe.py` | `Pipe`、`pipe()`：进程内的一对消息通道 |
| `service.py` | `DeepAgentsAcp`；`Graphs`：按工作目录与权限模式备好的图；`HarnessAgent`：`AgentServerACP` 的子类 |

## 服务

| 成员 | 契约 |
|---|---|
| `connect()` | 新建一个智能体并返回通道的另一端；调用方是它的 ACP 客户端 |
| `serve(stdout?)` | 在本进程的标准输入输出上服务一个客户端，直到对方关闭；`stdout`：`sys.stdout` 已被指向别处时承载协议的那个流 |
| 停止（`app/stopping`） | 关闭每条通道，结束各智能体的任务 |

## 独立进程：`pyh acp`

一个 profile 的自有引擎作为 ACP 智能体，供一个客户端使用：编辑器，或 `pyxis-harness-acp-client` 的一个引擎。

```bash
pyh acp -p <profile> [--data DIR] [--patch FILE]...
```

| 项 | 契约 |
|---|---|
| 组合 | 该 profile 的组合；HTTP 服务器不监听；没有 `acp-server` 条目时补上 |
| 标准输出 | 只有协议；进程打印的内容去标准错误（Windows 上不改道） |
| `--data` | 这次运行的数据目录：检查点与各插件的数据放在这里，与 profile 自己的分开 |
| 模型、工具、插件、密钥 | 该 profile 的 |
| 结束 | 客户端关闭标准输入输出 |
| 监督 | 无：不重启，不接受需要重启才生效的变更 |

作为 ACP 客户端应用的一个引擎：

```yaml
- id: agents
  merge: true
  config:
    engines:
      deepagents:
        command: pyh
        args: [acp, -p, web, --data, "${data_dir}/deepagents/agent"]
```

## 通道（`pipe.py`）

| 项 | 契约 |
|---|---|
| 形状 | ACP 连接类接受的消息通道：`send`、`receive`、`close` |
| 传递 | 一端发出的，另一端收到；消息以 JSON 文本过界 |
| 关闭 | 两端的 `receive` 此后返回 `None`；`send` 抛 `ConnectionError` |

## 图（`Graphs`）

`AgentServerACP` 的工厂函数是同步的，而循环的 `build` 是异步的：图在需要它的调用之前备好。

| 成员 | 契约 |
|---|---|
| `modes()` | 循环的权限模式，作为 ACP 的会话模式；当前模式为循环的默认模式 |
| `prepare(cwd, mode?)` | 构建某工作目录、某模式的图；不给模式：每个模式 |
| `refresh(cwd)` | 重建该工作目录下已过期的图 |
| `get(context)` | 工厂函数：会话的图 |
| `invalidate()` | 全部过期：`tools/changed` |
| `durable` | 有 `ctx.checkpointer`：会话在重启后可以再次载入 |

| 项 | 契约 |
|---|---|
| 工作目录 | ACP 的 `cwd`；等于默认工作区的根时，用循环的默认工作区 |
| agent 预设 | 循环的默认预设 |
| 线程 | ACP 的会话 id 即 LangGraph 的 `thread_id` |
| 模型 | `models()`：模型注册表（`ctx.llm`）的目录，作为会话选项 `model` 的可选值，默认模型在前；会话选了哪个，它的图就以 `configurable.model_spec` 带上哪个（`WithModel`） |

## 智能体（`HarnessAgent`）

各调用先备图，再交给 `AgentServerACP`：

| 调用 | 先备好 |
|---|---|
| `new_session` | 该工作目录、默认模式 |
| `load_session` | 该工作目录的每个模式：会话的模式在载入时才读出 |
| `set_session_mode`、`set_config_option` 的 `mode` | 该工作目录、新模式 |
| `prompt` | 该工作目录下过期的图 |

其余行为是 `deepagents-acp` 的：

| 项 | `deepagents-acp` 0.1.1 |
|---|---|
| 图的驱动 | 它自己调用图的流式接口 |
| 更新 | 正文、思考、工具调用及其结果、计划（来自待办） |
| 工具调用的识别 | 取自模型流式输出的工具调用分片 |
| 审批 | 图的人工审批中断 → `session/request_permission`，逐项询问 |
| 其他形式的中断（提问） | 以错误结束该 prompt |
| 取消 | 在流的下一个分片处停止 |
| 载入会话 | 需要持久的检查点；回放历史 |
| 客户端传来的 MCP 服务器、追加的系统提示词 | 不使用 |

图内的东西照常生效：模型路由、工具管线及其事件、压缩、技能、审批门的配置。

不变量：`tests/test_acp.py`。
