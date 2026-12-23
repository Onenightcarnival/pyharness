# pyxis-harness-html

工作区里的 HTML 文档：在会话旁显示为实际页面，选取元素交给 agent，就地改字，导出为 PDF、图片、单文件 HTML。

| 项 | 值 |
|---|---|
| 条目 | `html`（`base` bundle） |
| 服务 | `HtmlService`，`ctx.html` |
| 注入 | 无；`tools`、`prompt`、`http`、`webui`、`workspace`、`agents`、`profile`（可选） |
| 工具 | `html_export` |
| 路由 | `/api/html` |
| 渲染（导出） | 本机已安装的 Chromium 系浏览器（Chrome、Chromium、Edge、Brave），无头运行 |
| 数据 | `<profile data>/html/`：浏览器的临时 profile，每次导出后删除 |

| 层次 | 功能 | 模块 |
|---|---|---|
| 看 | 预览：隔离框架里的实际页面，随文件变化重新加载 | `preview.py`、`document.js`、`client.js` |
| 指 | 选取页面元素，随下一条消息交给 agent | `document.js`、`client.js` |
| 改 | 点页面上的文字就地修改，写回源码 | `document.js`、`source.py`、`client.js` |
| 导出 | PDF、PNG、单文件 HTML | `browser.py`、`render.py`、`standalone.py` |

## 文件

| 文件 | 内容 |
|---|---|
| `__init__.py` | 导出 |
| `config.py` | `Config` |
| `config.toml` | 上限与默认值；每个模块一张表 |
| `errors.py` | `HtmlError`、`NoBrowser` |
| `files.py` | 文档眼中的工作区：`workspace_file`、`virtual_path`、`media_type` |
| `preview.py` | 预览：工作区的 key、CSP、变更戳、向文档注入脚本 |
| `document.js` | 注入被预览文档的脚本：报告加载、滚动位置、选取、改字、定位 |
| `source.py` | 页面上的一段文字在 HTML 源码中的位置与替换 |
| `browser.py` | 浏览器的查找、启动与 DevTools 协议（`Tab`） |
| `render.py` | 在浏览器里打开工作区文档；打印、整页截图 |
| `standalone.py` | 单文件 HTML：把链接的工作区文件写进文档 |
| `service.py` | `HtmlService`、`FORMATS` |
| `routes.py` | 路由 |
| `tools.py` | `html_export` |
| `prompts.toml` | 模型可见的文本：`PREVIEW`、`EXPORT`、工具描述 |
| `client.js` | Web UI 的浏览器模块：HTML 渲染器、写入后自动打开、导出菜单项 |

## 配置

| 字段 | 默认 | 含义 |
|---|---|---|
| `browser` | 无 | 浏览器的路径或命令；缺省时在本机查找 |
| `arguments` | 无 | 追加给浏览器的命令行参数；容器内、root 用户下为 `--no-sandbox` |
| `agent_tool` | `true` | 为 agent 注册 `html_export` |
| `approval` | `false` | `html_export` 的审批 |
| `concurrency` | 2 | 同时渲染的导出数 |

## 预览（`preview.py`）

`GET、HEAD /api/html/preview/{key}/{path}`：工作区内的文件，按浏览器加载它的方式给出；文档的相对链接解析到同一 `key` 之下。

| 项 | 值 |
|---|---|
| `key` | `_`：默认工作区；其余：工作区根路径的 URL 安全 base64（`root_key`、`root_of`） |
| 类型 | 按扩展名；文本类带 `charset=utf-8` |
| HTML 文档 | `</body>` 之前注入 `CLIENT`（`document.js`） |
| 文件 | 工作区根之内、其保护目录之外（`files.workspace_file`）；其余 404 |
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

## 文档内的脚本（`document.js`）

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

## 改字（`source.py`）

`POST /api/html/text`：把页面上一个文本节点的改动写进 HTML 文件的源码；经 `pyxis_harness_workspaces`（`pyxis-harness-web`）的 `files` 判定位置并写入。

| 结果 | 条件 |
|---|---|
| `{"path", "size", "version"}` | 已写入 |
| 409 | 源码中没有这段文字（页面的脚本生成的）；文件不是 UTF-8 |
| 422、404 | 不在工作区根之内；不是已存在的文件 |

| 函数 | 契约 |
|---|---|
| `text_runs(source)` | HTML 源码中的文字段：位置、所在元素的标签、浏览器由它得到的文字（字符引用已解码，换行为 `\n`）；`script`、`style` 的内容不计 |
| `replace_text(source, old, new, occurrence, parent)` | 替换一段文字；`new` 中的 `&`、`<`、`>` 转义；保留文件的换行风格 |

`replace_text` 的定位：

| 步骤 | 规则 |
|---|---|
| 候选 | 文字与 `old` 相同、所在元素为 `parent` 的文字段，按源码顺序 |
| 选中 | 第 `occurrence` 个：页面上同样文字、同样父元素的文本节点中的序号，自 0 起 |
| 没有候选而全文只有一处相同文字 | 取这一处：浏览器在文字与其标签之间补了元素 |
| 其余 | `HtmlError` |


## 格式（`FORMATS`）

来源：工作区内的 `.html`、`.htm` 文件。

| 格式 | 文件 | 由谁生成 | 内容 |
|---|---|---|---|
| `pdf` | `<名称>.pdf` | 浏览器打印 | 文档自己的 `@page` 纸张与边距；没有时 A4、边距 0.4 英寸；保留背景 |
| `png` | `<名称>.png` | 浏览器截图 | 整页，窗口宽 1280 CSS 像素，2 倍像素密度；高于 20000 CSS 像素处截断 |
| `html` | `<名称>.standalone.html` | `standalone.single_file` | 单个文件；不需要浏览器 |

## 浏览器（`browser.py`）

`find_browser(configured)`：

| 平台 | 查找 |
|---|---|
| 任意 | `configured`：路径或命令；给出时只看它 |
| macOS | `/Applications`、`~/Applications` 下的 `APPLICATIONS` |
| Windows | Program Files 与本地应用目录下的 `WINDOWS` |
| 任意 | `PATH` 上的 `COMMANDS` |

`open_tab(launch)`，`Launch(executable, arguments, scratch)`：

| 项 | 行为 |
|---|---|
| 进程 | 每次导出一个：`ARGUMENTS`（`--headless=new` 等）、`launch.arguments`、`scratch` 下自己的 `--user-data-dir`；POSIX 上是自己进程组的组长 |
| 结束 | 依次：`Browser.close` 让浏览器自行退出（等至多 `CLOSE_TIMEOUT` 秒）；POSIX 上结束整个进程组（浏览器与它启动的全部子进程），Windows 上结束浏览器进程；删除 profile 目录，删不掉时重试（至多 `REMOVE_TRIES` 次） |
| 未能启动 | `HtmlError`：退出码与浏览器自己的输出（末尾 `LOG_CHARS` 个字符）；输出提到 sandbox 时附上 `--no-sandbox` 的提示 |
| 连接 | `DevToolsActivePort` 文件给出的 WebSocket；不经代理 |
| 钥匙串 | `--use-mock-keychain`、`--password-store=basic`：不访问用户的钥匙串与密钥环 |
| `Tab` | `call(method, **params)`、`evaluate(expression)`、`on(event, handler)` |

没有浏览器：`pdf`、`png` 抛出 `NoBrowser`；`html` 照常。

## 渲染（`render.py`）

文档在浏览器里的地址：`https://workspace.invalid/<工作区内路径>`；该域名不解析，请求由本模块应答。

| 文档发出的请求 | 应答 |
|---|---|
| `https://workspace.invalid/…` | 工作区根之内、其保护目录之外的文件；没有时 404 |
| 其它 `https:` | 网络 |
| 其余（本机地址、`http:`、`file:`） | 拒绝 |

| 步骤 | 行为 |
|---|---|
| 加载 | `load` 事件，至多 `LOAD_TIMEOUT` 秒 |
| 稳定 | 网络空闲（至多 `IDLE_TIMEOUT` 秒）；全部图片加载；字体就绪；再等 100 毫秒 |

| 函数 | 版面 | 产物 |
|---|---|---|
| `pdf` | 1280×800 的窗口，打印 | PDF |
| `png` | 1280×800 的窗口，屏幕 | 整页 PNG |

## 单文件 HTML（`standalone.py`）

| 链接 | 变为 |
|---|---|
| `<link rel="stylesheet" href>` | `<style>`；其中的 `url(…)` 为 data URL |
| `<script src></script>` | 内联脚本 |
| `img`、`source`、`video`、`audio` 的 `src`、`poster` | data URL |
| `<link rel="icon" href>` | data URL |
| `<style>` 里的 `url(…)` | data URL |
| 远程地址、不存在的文件、超过 `MAX_ASSET_BYTES` 的文件 | 保持原样 |

## 服务

| 成员 | 契约 |
|---|---|
| `export(workspace, path, kind)` | `Exported(name, media_type, data)`；失败抛出 `HtmlError` |
| `export_into(session_id, path, kind, output)` | 导出并写入会话的工作区；`{"path", "bytes"}` |
| `describe()` | `{"browser", "sources", "formats"}` |
| `browser()` | 浏览器的可执行文件；没有时 `None` |
| `workspace(root)` | `root` 处的工作区；缺省为默认工作区 |

| 存在 | 加入 |
|---|---|
| `tools` 服务 | `html_export` 与提示词 `EXPORT` |
| HTTP 服务 | `/api/html` 下的路由 |
| Web UI | 浏览器模块与提示词 `PREVIEW` |

## 路由

| 方法 | 路径 | 请求 | 应答 |
|---|---|---|---|
| GET、HEAD | `/api/html/preview/{key}/{path}` | | 工作区内的文件，带沙箱 CSP 与 `X-Preview-Stamp` |
| POST | `/api/html/text` | `{"path", "root"?, "old", "new", "occurrence"?, "parent"?}` | `{"path", "size", "version"}` |
| GET | `/api/html/export/formats` | | `describe()` |
| GET | `/api/html/export` | `?path=&format=&root=` | 文件，`Content-Disposition: attachment`；`HtmlError` → 422；`NoBrowser` → 503 |

## 工具与提示词

| 名称 | 内容 |
|---|---|
| `html_export(file_path, format, output_path?)` | 导出并写入工作区：默认与来源同目录同名；不覆盖来源；返回路径与字节数，失败时返回原因 |
| section `plugin:html:preview`（`PREVIEW`，`order` 141） | 写进工作区的 HTML 文件显示在会话旁；适用的产物；沙箱的限制 |
| section `plugin:html:export`（`EXPORT`，`order` 142） | 三种格式；PDF 的 `@page` 与分页；幻灯片导出 PDF 时的结构与打印样式 |

## 浏览器模块（`client.js`）

| 注册 | 行为 |
|---|---|
| `file.renderers` 的 `html`（`.html`、`.htm`） | `<iframe sandbox="allow-scripts allow-popups allow-popups-to-escape-sandbox">`，地址为预览路由；页签头的改字、选取按钮 |
| `file.exports` 的 `html:<格式>` | 选中后 `GET /api/html/export`，把应答存为下载 |
| `run` 事件 | `write_file`、`edit_file` 写入 `.html` 文件且成功后，打开其预览页签；已打开时不重复 |

渲染器：

| 项 | 行为 |
|---|---|
| 刷新 | 每个 `tool_result` 与 `done` 事件后 `HEAD` 一次；`X-Preview-Stamp` 变化时重新加载 |
| 未显示 | 文档加载后发 `shown`；4 秒内未收到时显示提示与「在新标签页打开」 |
| 选取 | `picked` → `props.point({element, text, excerpt})` |
| 改字 | `edited` → `POST /api/html/text`；成功后 `props.edited({old, new})` 并答复 `saved`，失败时答复 `ok: false` 并提示原因；页面不重新加载 |
| 定位 | `props.takeReveal()` 与 `reveal` 事件给出的元素 → `reveal` |
