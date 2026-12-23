# pyxis-harness-llm

聊天模型路由：LangChain provider 集成之上的 `route:model` 解析。

| 项 | 值 |
|---|---|
| 条目 | `llm`（`base` bundle） |
| 服务 | `LLMService`，`ctx.llm` |

## 文件

| 文件 | 内容 |
|---|---|
| `__init__.py` | 导出 |
| `service.py` | `LLMService`：provider 注册表、路由解析与模型缓存、设置视图、探测、模型列表 |
| `config.py` | 配置模型：路由、模型目录条目、`route:model` spec 的辅助函数 |
| `catalog.py` | provider 目录：线路协议、设置页预设、各 LangChain provider 类型的事实 |
| `config.toml` | provider 目录与失败码集合；`catalog.py`、`failures.py` 读取 |
| `failures.py` | 模型调用的失败码 |
| `transport.py` | 各 provider 的 HTTP 客户端：`client_options`、`replace_clients` |
| `routes.py` | 模型目录与模型设置的 HTTP 路由；有 `ctx.http` 时在 `app/ready` 挂到 `/api` |
| `chat_completions.py` | Chat Completions 路由的用量与思考文本：`ChatCompletions`、`model_class`、`RunningUsage` |
| `prompts.toml` | 模型可见文本 |

## 路由

| 概念 | 定义 |
|---|---|
| 路由 | `config.providers[route]` 下配置的一个 provider：`type`、连接事实、模型目录 |
| `type` | LangChain provider（`init_chat_model` 的 `model_provider`），或 `LLMService.register` 注册的工厂 |
| 连接事实 | `base_url`、`api_key_env` |
| 模型 spec | `"route:model"` |
| 模型条目的 `input` | 输入模态：`text`、`image`；选择器与附件处理读取 |

| 模型的输出上限（`max_tokens`） | 来源 |
|---|---|
| 已配置的路由 | 模型条目的 `max_tokens`；否则 `config.default_max_tokens`（默认 128K；`None`：不发送） |
| 已发布的路由 | 模型条目的 `max_tokens`；否则不发送 |

| `type` | 来源 |
|---|---|
| 预设（`PRESETS`） | 设置页提供；其集成包是本插件的依赖 |
| 其余 LangChain 内置 | 配置中接受（`langchain.chat_models.base._BUILTIN_PROVIDERS`） |
| 已注册 | `LLMService.register`（内置 `echo`） |

## 路由的两种来源

| 来源 | 在 `config` 中 | `describe()` 列出 | 被保存 | 可解析、进 `directory()` |
|---|---|---|---|---|
| 已配置：`config.providers` | 是 | 是 | 是 | 是 |
| 已发布：插件 `publish()` | 否 | 否 | 否 | 是 |

| 同一个 route id | 结果 |
|---|---|
| 已配置与已发布 | 已发布的生效；`describe()` 不列出这条已配置的 |
| 两个插件发布 | `LLMConfigError` |

## 服务

| 方法 | 契约 |
|---|---|
| `resolve(spec)` | `route:model` 的聊天模型；实例缓存到下一次 `update` |
| `build(spec, ...)` | 带单次请求覆盖项的新聊天模型；不缓存 |
| `update(...)` | 替换运行中的配置；下一次请求生效 |
| `publish(routes)` | 设定调用方插件发布的路由，替换它此前发布的；返回 disposer |
| `published()` | 已发布的路由：`route id -> 所属条目` |
| `routes()` | 生效的全部路由：已配置的，加上已发布的 |
| `describe()` | 已配置的路由及凭据状态（不含值）、provider 目录 |
| `directory()` | 选择器用的模型选项，按生效的路由分组 |
| `probe(...)` | 一次简短补全 |
| `list_models(...)` | 端点提供的模型 id（OpenAI、Anthropic、Gemini、Ollama 的列表接口） |
| `retry_policy(spec)` | spec 所属路由的 `RetryPolicy`，否则全局策略，否则 `None` |

## HTTP 路由（`routes.py`）

设置写进本条目的配置（不含密钥）；不需要重启。

| 方法 | 路径 | 请求 | 应答 | 处理函数 |
|---|---|---|---|---|
| GET | `/models` | | 选择器目录：路由、模型、默认值 | `model_directory` |
| GET | `/settings/models` | | 已配置的路由及其凭据状态、目录、`groups`（全部可选模型，含插件发布的路由）、未声明时的 `default_context_window` 与 `default_max_tokens` | `get_model_settings` |
| PUT | `/settings/models` | `{"default"}` | 新会话的默认模型 | `put_default_model` |
| PUT | `/settings/model-retry` | `{"retry"}` | 没有自有策略的路由的重试策略 | `put_model_retry` |
| PUT | `/settings/models/{route}` | `route settings` | 创建或编辑一条路由；立即生效；route id 属于插件发布的路由 → 409 | `put_route` |
| DELETE | `/settings/models/{route}` | | 删除一条路由及其已存的凭据 | `delete_route` |
| POST | `/settings/models/{route}/discover` | `route settings` | 端点提供的模型 id | `discover_models` |
| POST | `/settings/models/{route}/test` | `route settings` | 用 `model` 做一次短补全 | `test_route` |

### `route settings`

```
{"type"?, "title"?, "protocol"?, "base_url"?, "api_key"?, "models"?, "options"?, "retry"?, "model"?}
```

| `api_key` | 契约 |
|---|---|
| 有值 | 存入 profile 凭据库；配置中引用它 |
| `""` | 删除已存的值 |
| 缺省 | 保留已存的值 |
| 应答 | 不返回凭据值 |

| 凭据名 | 条件 |
|---|---|
| 路由的 `api_key_env` | 已设置 |
| provider 类型的环境变量名 | 路由 id 等于 provider 类型 |
| `<ROUTE>_API_KEY` | 其余情况 |

已保存的设置：下一次模型请求起生效，无需重启。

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

## 凭据

| 配置键 | 契约 |
|---|---|
| `api_key_env` | 凭据引用；解析顺序：环境变量，profile 凭据库 |
| `api_key` | 配置中的明文 key；接受，不推荐 |

## 失败码（`failures.py`）

一次失败的模型调用对应一个稳定的失败码，取自 provider 抛出的异常。

| 失败码 | 失败 |
|---|---|
| `RATE_LIMIT` | HTTP 429 |
| `SERVER` | 504 以外的 HTTP 5xx |
| `TIMEOUT` | 请求或流超时；HTTP 408、504 |
| `TRANSPORT` | 连接建立失败或中断 |
| `STREAM_CLOSED` | 响应流提前结束或违反协议 |
| `EMPTY_RESPONSE` | provider 的应答没有内容 |
| `AUTH` | HTTP 401、403 |
| `CONTEXT_WINDOW_EXCEEDED` | HTTP 400，消息指明上下文窗口 |
| `CONFIG` | 路由不可用：无模型、无凭据、未知 provider |
| `HTTP_<status>` | 其余 HTTP 错误状态 |
| `UNKNOWN` | 以上皆非 |

| 名称 | 契约 |
|---|---|
| `failure_code()` | 异常的失败码；优先级：属于本词表的 `code` 属性，HTTP 状态，异常类型；沿 cause 链查找 |
| `retry_after_ms()` | provider 要求的等待：异常的 `retry_after_ms`，否则其 `Retry-After` 响应头（秒）；都没有 → `None` |
| `TRANSIENT_CODES` | 重试策略默认重试的失败码 |
| `RETRY_CHOICES` | 设置表单为重试策略提供的失败码 |
| `CONTINUABLE_CODES` | 失败回合可手动继续的失败码 |

## 重试

| 项 | 契约 |
|---|---|
| 重试对象 | 策略列出的失败码 |
| 间隔 | 退避 |
| 层次 | 叠加在 provider 客户端自身的重试之上 |
| 无策略的路由 | 继承 `config.retry` |

## `config.toml`

| 键 | 含义 |
|---|---|
| `[PROTOCOLS.<id>]` | 自定义端点的线路协议：标题、LangChain 类型、模型选项、模型列表 API |
| `[failures]` | `failures.py` 的失败码集合 |
| `PRESETS` | 设置页提供的 provider 类型；其集成包是本插件的依赖 |
| `[CURATED.<type>]` | 各 LangChain provider 类型的事实；缺 `models_api` → 无模型列表 |

## `prompts.toml`

| 项 | 规则 |
|---|---|
| 表名 | 使用该文本的模块 |
| 加载 | `pyxis_harness.package_prompts`；每个字符串值去除首尾空白 |
| 占位符 | `string.Template` 语法（`${name}`） |
