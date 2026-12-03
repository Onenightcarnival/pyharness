# pyxis-harness-api

`ctx.agents` 之上的 REST 与 SSE API：`ctx.http` 的 `/api` 下。

| 项 | 值 |
|---|---|
| 条目 | `api`（`base` bundle） |
| 插件 | `apply`（函数插件） |
| 注入 | `http`、`agents`、`llm` |
| 路由前缀 | `/api` |

## 文件

| 文件 | 内容 |
|---|---|
| `__init__.py` | 导出 |
| `plugin.py` | `Config`、路由器组合、`apply` |
| `models.py` | 请求体（pydantic 模型）、图片附件的上限 |
| `routes_harness.py` | health、插件、重启、MCP 设置、高亮 |
| `routes_sessions.py` | 会话、SSE 运行、轮次、变更 |
| `routes_workspaces.py` | 工作区注册表与文件 |
| `preview.py` | 文件预览：工作区的 key、CSP、变更戳 |
| `preview_client.js` | 注入被预览文档的脚本 |
| `edits.py` | 用户手改：带版本的整文件写入；HTML 页面上的一段文字在源码中的位置 |
| `routes_settings.py` | agent 默认值、压缩、模型路由与凭据 |
| `references.py` | 随消息发送的引用：`@path`、选区、手改 |
| `highlight.py` | Pygments 高亮 |
| `config.toml` | `pyxis_harness_api` 的数据；每个模块一张表；`package_toml(__file__)` 读取 |

## 插件入口（`plugin.py`）

| 路由器 | 路由 |
|---|---|
| `build_router` | harness、会话、工作区路由（一个 `APIRouter`） |
| `build_settings_router` | agent 默认值、压缩、模型路由 |

`apply`：两个路由器都挂到 `ctx.http`。

| 配置 | 含义 |
|---|---|
| `llm_entry` | 模型注册表的条目 id；设置路由持久化的是它的配置 |

## Harness 路由（`routes_harness.py`）

| 方法 | 路径 | 请求 | 应答 | 处理函数 |
|---|---|---|---|---|
| GET | `/health` | | generation、重启状态、模型、工作区 | `health` |
| GET | `/plugins` | | Loader 条目、已安装的 bundle（用户 bundle 带 `origin`） | `plugins` |
| POST | `/plugins/install` | `{"path"}` | 安装一个 bundle 目录；排定重启 | `install_plugin` |
| POST | `/plugins/install` | `{"package", "index_url"?}` | 安装一个 PyPI 包；排定重启 | `install_plugin` |
| PUT | `/plugins/bundles/{name}` | `{"enabled"}` | 启用或停用一个安装在 profile 中的或可选的 bundle | `toggle_bundle` |
| DELETE | `/plugins/bundles/{name}` | | 卸载一个安装在 profile 中的 bundle | `uninstall_plugin` |
| PUT | `/plugins/entries/{id}` | `{"enabled"}` | 启用或停用安装在 profile 中的 bundle 的一个条目 | `toggle_entry` |
| POST | `/restart` | | 运行中的轮次结束后重启（受托管） | `restart_now` |
| GET | `/settings/mcp` | | MCP 服务器（密钥已掩码）与状态 | `get_mcp_settings` |
| PUT | `/settings/mcp` | `{"servers": {name: server}}` | 替换 MCP 服务器列表；排定重启 | `put_mcp_settings` |
| POST | `/highlight` | `{"items": [{code, lang?, filename?}]}` | 每项的 Pygments token span | `highlight_code` |
| GET | `/highlight.css` | | 明、暗主题的 token 颜色 | `highlight_css` |

`/plugins/bundles/{name}`、`/plugins/entries/{id}`：内置的 bundle 或条目 → 409。

## 会话路由（`routes_sessions.py`）

| 方法 | 路径 | 请求 | 应答 | 处理函数 |
|---|---|---|---|---|
| GET | `/sessions` | | 会话列表；临时会话带 `temporary: true` | `list_sessions` |
| POST | `/sessions` | `{"title"?, "model"?, "workspace"?, "mode"?, "preset"?, "temporary"?}` | 会话；`temporary: true`：临时会话，不带 `workspace`、`mode`、`preset` | `create_session` |
| PUT | `/sessions/{id}` | `{"title"}` | 重命名会话 | `rename_session` |
| PUT | `/sessions/{id}/model` | `{"model"}` | 为会话选择 `route:model` | `set_session_model` |
| PUT | `/sessions/{id}/mode` | `{"mode"}` | 权限模式；下一次运行起 | `set_session_mode` |
| PUT | `/sessions/{id}/preset` | `{"preset"}` | agent 预设；下一次运行起 | `set_session_preset` |
| GET | `/sessions/{id}` | | 会话、busy、消息、待处理的审批及其期限 `approval_deadline` | `get_session` |
| GET | `/sessions/{id}/turns` | | 每轮的统计与轨迹记录 | `session_turns` |
| GET | `/sessions/{id}/changes` | | 每轮的变更文件摘要 | `session_changes` |
| GET | `/sessions/{id}/changes/{run}/diff` | `?index=` | 所列的一个文件的 hunk；行已高亮 | `session_changes_diff` |
| POST | `/sessions/{id}/messages` | `{"content", "images"?, "selections"?, "edits"?}` | SSE：运行事件 | `post_message` |
| POST | `/sessions/{id}/approvals` | `{"decisions": [decision]}` | SSE：运行事件 | `post_approvals` |
| POST | `/sessions/{id}/compact` | | SSE：一次手动压缩运行（`compact`、`done`） | `post_compact` |
| POST | `/sessions/{id}/retry` | | SSE：接续失败的上一轮的运行 | `post_retry` |
| POST | `/sessions/{id}/answers` | `{"answers", "interrupt_id"?}` | SSE：恢复后的运行 | `post_answers` |
| POST | `/sessions/{id}/cancel` | | `{"cancelled"}` | `cancel` |
| DELETE | `/sessions/{id}` | | `{"deleted"}` | `delete` |
| GET | `/sessions/{id}/stream` | | SSE：运行中的轮次；空闲时 204 | `attach` |

| 项 | 契约 |
|---|---|
| 单个会话的应答 | 会话记录与 `context_window`：会话模型的上下文窗口（`compaction` 采用的值；无该服务时为模型声明的值） |
| `/sessions/{id}/messages` 的 `images` | data URL |
| `/sessions/{id}/messages` 的 `@path` | 引用被展开（`references.py`）；临时会话不展开 |
| `/sessions/{id}/messages` 的 `selections` | 至多 8 处，各追加一个块（`references.py`）；临时会话不追加 |
| `/sessions/{id}/messages` 的 `edits` | 至多 20 个文件，各追加一个块（`references.py`）；临时会话不追加 |
| `/sessions/{id}/answers` | 回答待处理的 `ask_user_question` |
| `decision` | `{"type": "approve"}` 或 `{"type": "reject"}` |
| `_sse` | 运行事件，`text/event-stream`；每个事件一行 `data:` |

| 状态码 | 条件 |
|---|---|
| 404 | 会话不存在 |
| 409 | 有运行中的轮次；审批待处理，或没有待处理的审批 |
| 422 | 向不接受图片输入的模型发送图片；没有 `ctx.temporary` 时创建临时会话；临时会话带工作区、权限模式或预设，或对它设置模式、预设 |
| 503 | 重启待执行（`Retry-After: 2`） |

## 工作区路由（`routes_workspaces.py`）

| 方法 | 路径 | 请求 | 应答 | 处理函数 |
|---|---|---|---|---|
| GET | `/workspaces` | | 默认与最近的工作区、选择器种类 | `list_workspaces` |
| POST | `/workspaces/pick` | `{"path"?: prompt}` | 本机的系统文件夹对话框；null = 已取消 | `pick_workspace` |
| POST | `/workspaces` | `{"path"}` | 校验并记住一个工作区 | `add_workspace` |
| PUT | `/workspaces` | `{"path", "name"}` | 工作区的显示名 | `rename_workspace` |
| DELETE | `/workspaces` | `?path=` | 忘记一个工作区 | `forget_workspace` |
| POST | `/workspaces/browse` | `{"path"?}` | 一层目录；供选择器使用 | `browse_workspaces` |
| GET | `/workspaces/files` | `?path=&root=` | 工作区内的目录条目 | `list_files` |
| GET | `/workspaces/search` | `q`、`root`?、`limit`?、`hidden`?、`fuzzy`? | 匹配 `q` 的路径 | `search_files` |
| GET | `/workspaces/file` | `?path=&root=&limit=` | 工作区内一个文件的文本与 `version` | `read_file` |
| PUT | `/workspaces/file` | `{"path", "root"?, "text", "version"?}` | 写入整个文本；`{"path", "size", "version"}` | `write_file` |
| POST | `/workspaces/file/text` | `{"path", "root"?, "old", "new", "occurrence"?, "parent"?}` | 在 HTML 文件的源码里替换页面上的一段文字 | `replace_text` |
| GET | `/workspaces/file/raw` | `?path=&root=` | 工作区内一个文件的字节（图片） | `read_file_raw` |
| GET、HEAD | `/workspaces/preview/{key}/{path}` | | 工作区内一个文件，按浏览器加载它的方式给出 | `preview_file` |

### 文件预览（`preview.py`）

`/workspaces/preview/{key}/{path}`：文档的相对链接解析到同一 `key` 之下。

| 项 | 值 |
|---|---|
| `key` | `_`：默认工作区；其余：工作区根路径的 URL 安全 base64（`root_key`、`root_of`） |
| 类型 | 按扩展名；文本类带 `charset=utf-8` |
| HTML 文档 | `</body>` 之前注入 `CLIENT`（`preview_client.js`） |
| 上限 | `MAX_BYTES`（50 MB） |
| HEAD | 同样的头，无正文 |

| 应答头 | 值 |
|---|---|
| `Content-Security-Policy` | `policy(base)`，`base` 为该 `key` 的预览地址前缀 |
| `X-Preview-Stamp` | `stamp(文档所在目录)`：目录树内任一文件写入、增删后变化；至多遍历 `STAMP_FILES` 个文件，跳过 `SKIPPED` |
| `Cache-Control` | `no-store` |
| `X-Content-Type-Options` | `nosniff` |
| `Referrer-Policy` | `no-referrer` |

| CSP 指令 | 效果 |
|---|---|
| `sandbox allow-scripts allow-popups allow-popups-to-escape-sandbox` | 文档的源是独立的：读不到 harness 页面、它的存储与 cookie；作为顶层页面打开时同样生效 |
| `default-src 'none'` | 未列出的来源一律拒绝：`/api` 的其余地址不可达 |
| `script-src`、`style-src`、`img-src`、`font-src`、`media-src`、`frame-src` | `base`、`https:`，以及各自的内联、`data:`、`blob:` |
| `connect-src` | `base`、`https:`、`data:`、`blob:`；文档的源独立，对 `base` 的 `fetch` 仍受同源策略拦截 |
| `form-action 'none'`、`base-uri 'none'` | 表单不提交；`<base>` 不改写链接 |

### 手改（`edits.py`）

用户在界面上直接改工作区文件；只写工作区根之内已存在的文件。

| 路由 | 结果 |
|---|---|
| `PUT /workspaces/file` | `version` 与文件当前的不同 → 409；缺省 `version` 时直接写入 |
| `POST /workspaces/file/text` | 源码中没有这段文字（页面的脚本生成的）、文件不是 UTF-8 → 409 |
| 两者 | 不在工作区根之内 → 422；不是已存在的文件 → 404 |

| 函数 | 契约 |
|---|---|
| `version(real)` | 修改时间与大小；文件被写入后变化 |
| `write_text(real, text, expected)` | 经同目录的临时文件替换；保留文件的权限位；`expected` 与当前版本不同时 `EditError` |
| `text_runs(source)` | HTML 源码中的文字段：位置、所在元素的标签、浏览器由它得到的文字（字符引用已解码，换行为 `\n`）；`script`、`style` 的内容不计 |
| `replace_text(source, old, new, occurrence, parent)` | 替换一段文字；`new` 中的 `&`、`<`、`>` 转义；保留文件的换行风格 |

`replace_text` 的定位：

| 步骤 | 规则 |
|---|---|
| 候选 | 文字与 `old` 相同、所在元素为 `parent` 的文字段，按源码顺序 |
| 选中 | 第 `occurrence` 个：页面上同样文字、同样父元素的文本节点中的序号，自 0 起 |
| 没有候选而全文只有一处相同文字 | 取这一处：浏览器在文字与其标签之间补了元素 |
| 其余 | `EditError` |

### 文档内的脚本（`preview_client.js`）

在被预览的文档里运行；文档不是顶层页面时与外层页面以 `postMessage` 通信，消息为 `{pyxisPreview: <类型>, ...}`。

| 方向 | 类型 | 内容 | 效果 |
|---|---|---|---|
| 文档 → 页面 | `shown` | | 文档已加载 |
| 页面 → 文档 | `pick` | `on` | 进入、退出选取：悬停的元素加框并标出标签与尺寸，点击选定；页面自身的点击、提交不生效 |
| 文档 → 页面 | `picked` | `element`、`text`、`excerpt` | 选定的元素：CSS 选择器、文字（200 字符）、HTML（4000 字符）；随后退出选取 |
| 文档 → 页面 | `pick` | `on: false` | 文档内按 Esc 退出了选取 |
| 页面 → 文档 | `reveal` | `element` | 滚动到该选择器的元素并加框 1.2 秒 |
| 页面 → 文档 | `edit` | `on` | 进入、退出改字：悬停的文字加框，点击后在原处出现输入框；Enter 或失焦提交，Esc 放弃 |
| 文档 → 页面 | `edited` | `id`、`old`、`new`、`occurrence`、`parent` | 一个文本节点改前与改后的全文、它在同文字同父元素的节点中的序号、父元素的标签；页面上已先行改动 |
| 页面 → 文档 | `saved` | `id`、`ok` | 文件是否接受了这次改动；`ok` 为假时文档撤回它 |
| 文档 → 页面 | `edit` | `on: false` | 文档内按 Esc 退出了改字 |

| 项 | 规则 |
|---|---|
| 选择器 | 自元素向上逐级：唯一的 `#id` 处停止；其余为标签、前两个 class、同名兄弟中的 `:nth-of-type` |
| 滚动位置 | 存于 `window.name`，重新加载后恢复 |
| 脚本自己的节点 | 带 `data-pyxis-preview`；不进入 `excerpt` |
| 改字的范围 | 一个文本节点；`script`、`style`、`noscript`、`textarea`、`title` 内的不改 |
| 改字时的空白 | 节点首尾的空白保留，中间的连续空白显示为一个空格；`white-space: pre*` 的元素原样编辑 |

## 设置路由（`routes_settings.py`）

| 方法 | 路径 | 请求 | 应答 | 处理函数 |
|---|---|---|---|---|
| GET | `/models` | | 选择器目录：路由、模型、默认值 | `model_directory` |
| GET | `/agent` | | 预设、模式、新会话的默认值、审批时限 `approval_timeout` | `agent_options` |
| PUT | `/settings/agent` | `{"default_preset"?, "default_mode"?, "approval_timeout"?, "max_steps"?, "max_parallel_tool_calls"?}` | 新会话的默认值；审批时限（秒，`null`：不超时）；每轮步数上限（`null`：不限）；并行工具调用数；立即生效；持久化 | `put_agent_defaults` |
| GET | `/settings/review` | | 自动审查的模型：`{"model"}` | `get_review_settings` |
| PUT | `/settings/review` | `{"model"}` | 审查模型（`route:model`；`null`：与被审调用相同）；立即生效；持久化；未知模型 → 422 | `put_review_settings` |
| GET | `/settings/compaction` | | 压缩设置 | `get_compaction_settings` |
| PUT | `/settings/compaction` | `{"auto"?, "threshold_ratio"?, "retain_ratio"?, "default_context_window"?, "summary_model"?}` | 压缩设置；立即生效；持久化 | `put_compaction_settings` |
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

## `@path` 引用（`references.py`）

用户消息中的 `@path` 引用：被引用的文件与目录随提示词一起发送。

| 项 | 契约 |
|---|---|
| 记号 | `@path` 或 `@"path with spaces"` |
| 位置 | 文本开头，或空白、开括号、逗号、顿号之后 |
| 指向 | 会话工作区内的文件或目录；`/` 起始，或相对其根 |
| 可解析的文件 | 追加 `<attached-file path=...>` 块：文本，截断 |
| 可解析的目录 | 追加 `<attached-directory path=...>` 列表 |
| `@path` 文本本身 | 留在原处 |
| 无法解析的记号（邮箱地址、handle） | 不处理 |

## 选区（`references.py`）

用户消息的 `selections`：消息所指的工作区文件中的一处，随提示词一起发送（`point`）。

| 字段 | 上限 | 含义 |
|---|---|---|
| `path` | 1024 字符 | 会话工作区内的文件 |
| `element` | 600 字符 | 所指元素的 CSS 选择器；HTML 文档 |
| `lines` | | 所选文本的首行与末行 |
| `excerpt` | 8000 字符 | 元素的 HTML，或所选文本 |

| 项 | 契约 |
|---|---|
| 可解析的文件 | 追加 `<attached-selection path=… element=…>` 或 `<attached-selection path=… lines="首-末">` 块，正文为 `excerpt` |
| 属性值 | HTML 转义；空白折叠为单个空格 |
| 正文中的 `</attached-` | 写作 `<\/attached-` |
| 无法解析的路径、目录 | 不追加 |
| 次序 | `@path` 的附件块之后 |
| `references` 事件 | 每处一项：`path`、`kind: "selection"`、`element`、`lines`、`text`（`excerpt` 的前 80 字符） |

`ATTACHMENT` 匹配四种块（`attached-file`、`attached-directory`、`attached-selection`、`attached-edit`）：轮次记录与审查方看到的是键入的文本。

## 手改的告知（`references.py`）

用户消息的 `edits`：自上一条消息以来用户直接改过的工作区文件，随提示词一起发送（`note_edits`）。

| 字段 | 上限 | 含义 |
|---|---|---|
| `path` | 1024 字符 | 会话工作区内的文件 |
| `changes` | 50 项，`old`、`new` 各 2000 字符 | 被替换的文字；整文件改写时为空 |

| 项 | 契约 |
|---|---|
| 可解析的文件 | 追加 `<attached-edit path=…>` 块；每处改动一行：`"old" → "new"`（JSON 字符串，空白折叠） |
| 次序 | 选区的块之后 |
| `references` 事件 | 每个文件一项：`path`、`kind: "edit"`、`changes`（处数） |

## 高亮（`highlight.py`）

Web UI 的服务端语法高亮（Pygments）：带 `hl-` class 的 token span，无内联颜色。

| 函数 | 结果 |
|---|---|
| `render(code, lang, filename)` | `{"html": <以 \n 连接的各行>, "lang": 别名或 None}`；没有匹配时 `html` 为空 |
| `lines(code, lang, filename)` | 每个源码行一个 HTML 字符串；span 不跨行 |
| `style_css()` | `.hl`（明）与 `[data-theme="dark"] .hl` 的 token 颜色 |
