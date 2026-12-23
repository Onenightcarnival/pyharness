# pyxis-harness-llm

自有引擎的模型注册表：`pyxis_harness_models.ModelRegistry` 之上，把 `route:model` 解析成 LangChain 聊天模型。

| 项 | 值 |
|---|---|
| 条目 | `llm`（`base` bundle） |
| 服务 | `LLMService`，`ctx.llm`；基类 `ModelRegistry`（`pyxis-harness-web` 的 `pyxis_harness_models`） |
| 路由、凭据、失败码、重试、设置的 HTTP 路由 | 见 `pyxis_harness_models` 的文档；本包照原名再导出它的名称 |

## 文件

| 文件 | 内容 |
|---|---|
| `__init__.py` | 导出：本包的，加 `pyxis_harness_models` 的 |
| `service.py` | `LLMService`：provider 类型的注册、模型的构造与缓存、用模型探测；`EchoChatModel`；`ModelFactory` |
| `transport.py` | 各 provider 的 HTTP 客户端：`client_options`、`replace_clients` |
| `chat_completions.py` | Chat Completions 路由的用量与思考文本：`ChatCompletions`、`model_class`、`RunningUsage` |

## 服务

| 成员 | 契约 |
|---|---|
| `register(provider, factory)` | 注册 provider 类型：`factory(model_name, **options) -> BaseChatModel`；返回 disposer |
| `providers()` | 已注册的类型：`type -> 所属条目` |
| `resolve(spec=None, **overrides)` | spec 对应的聊天模型；`None` 取默认；实例有缓存 |
| `build(spec=None, **overrides)` | 新建一个，不缓存：按请求带参数时用 |
| `probe(route, model, **overrides)` | 用建出的模型做一次短补全 |
| `invalidate()` | 丢弃缓存的模型：路由更新、发布、撤销之后 |
| 内置 `echo` | 没有凭据时的占位模型：回复最后一条用户消息 |

## Chat Completions（`chat_completions.py`）

`openai`、`deepseek` 两类路由的模型类混入 `ChatCompletions`；做法对照 dsh 的 `openai-completions`。

| 项 | 契约 |
|---|---|
| 请求 | 流式请求带 `stream_options: {include_usage: true}`；路由的 `stream_usage: false` 关闭 |
| 流的用量 | 取最后一次上报：服务在每个分片上报累计值时不重复计入 |
| 用量的位置 | 分片的 `usage`；没有时取 `choices[0].usage` |
| 缓存读取 | `prompt_tokens_details.cached_tokens`，否则 `prompt_cache_hit_tokens`，否则 `cached_tokens` |
| 思考文本 | `reasoning_content`、`reasoning`、`reasoning_text` 中第一个有文本的字段 → `additional_kwargs["reasoning_content"]` |
| 非流式应答 | 同样的缓存读取与思考文本 |
| Responses API | 不经过这里 |

| 用量字段 | 含义 |
|---|---|
| `input_tokens` | 整个提示，含缓存读取 |
| `output_tokens` | 含思考 token |
| 上下文占用 | `input_tokens + output_tokens`，由 `pyxis-harness-compaction` 的 `measure` 计算 |

## HTTP 客户端（`transport.py`）

模型的 HTTP 客户端一律 `trust_env=False`：环境变量与系统的代理设置不生效。

| provider | 做法 |
|---|---|
| `openai`、`deepseek` | 构造参数 `http_client`、`http_async_client`：SDK 的默认客户端 |
| `google_genai` | 构造参数 `client_args`：`trust_env` 与路由自己的 `client_args` 合并 |
| `anthropic` | 构造后替换模型的 SDK 客户端；构造函数不接受 HTTP 客户端 |
| `openrouter` | 构造后替换 SDK 配置里的 HTTP 客户端，保留原有请求头 |
| 插件注册的 factory | 由 factory 自己负责 |

| 路由带有 | 结果 |
|---|---|
| `openai_proxy`、`anthropic_proxy`、`http_client`、`http_async_client`、`client` 之一 | 保留 provider 自己构造的客户端：路由自行指定代理 |
| `google_genai` 的 `client_args: {proxy: ...}` | 代理生效 |
