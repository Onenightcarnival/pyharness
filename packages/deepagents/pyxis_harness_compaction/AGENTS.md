# pyxis-harness-compaction

上下文压缩：一条检查点摘要替换较早的历史。

| 项 | 值 |
|---|---|
| 条目 | `compaction`（`base` bundle） |
| 服务 | `CompactionService`，`ctx.compaction` |
| 注入 | `agentLoop`、`llm`；`http`、`webui`（可选） |
| 路由 | `/api/settings/compaction` |
| 界面 | 设置 → 通用里的「上下文压缩」块（`settings.general` 槽位） |

## 文件

| 文件 | 内容 |
|---|---|
| `__init__.py` | 导出 |
| `service.py` | `CompactionService` 及其中间件：压力下的自动压缩、`/compact` 命令 |
| `checkpoint.py` | 检查点消息：标记、摘要提示词、上下文测量、切点选择、对话记录渲染 |
| `routes.py` | 设置路由 |
| `client.js` | 客户端模块：设置块 |
| `prompts.toml` | 模型可见的文本 |

## 设置

| 方法 | 路径 | 请求 | 应答 |
|---|---|---|---|
| GET | `/settings/compaction` | | `auto`、`threshold_ratio`、`retain_ratio`、`default_context_window`、`summary_model` |
| PUT | `/settings/compaction` | 上述字段的任一部分 | 保存后的设置与 `application: "applied"` |

| 项 | 契约 |
|---|---|
| 生效 | 立即：下一次模型调用 |
| 持久化 | `CompactionService.save`：写入 profile 补丁中本条目的配置；无 profile 时只就地生效 |
| `summary_model` | `route:model`；`null`：会话的模型；注册表解析不了 → 422 |

## 触发

| 方式 | 时机 | 原样保留 |
|---|---|---|
| 自动 | 模型调用之前；测得的上下文达到 `threshold_ratio` × 窗口 | 尾部，量为 `retain_ratio` × 窗口 |
| 手动 | `/compact`：一次 `compact` 类型的运行（`POST /sessions/{id}/compact`） | 无；整段历史进入摘要 |

| 失败 | 结果 |
|---|---|
| 自动压缩 | 记入日志；该轮继续 |
| 手动压缩 | 运行失败 |

## 测量

| 情况 | 上下文 token 数 |
|---|---|
| 有 usage | 最近一次模型应答的 usage（输入 + 输出 token）+ 其后消息的估算 |
| 无 usage（最初几步、刚压缩之后） | 全部消息的估算 |

| 窗口 | 来源 |
|---|---|
| 首选 | 模型声明的 `context_window`（设置 → 模型） |
| 否则 | `default_context_window`（默认 1M） |

## 检查点

| 项 | 契约 |
|---|---|
| 切点 | 不拆开一次工具调用与它的结果 |
| 摘要模型 | 会话的模型；`summary_model` 覆盖 |
| 摘要提示词 | 结构化的检查点模板 |
| 替换消息 | 用户消息；`additional_kwargs["pyharness"]` 为 `{"kind": "compact-checkpoint", ...}` |
| Web UI | 显示为标记 |
| 运行流 | `compact` 事件 |
| 轮次记录 | `compact` 条目 |

## `prompts.toml`

| 项 | 契约 |
|---|---|
| 表 | 以使用它的模块命名：`[checkpoint]`、`[service]` |
| 读取 | `pyxis_harness.package_prompts`；每个字符串值去掉首尾空白 |
| 占位符 | `string.Template` 语法（`${name}`） |
