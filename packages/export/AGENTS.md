# pyxis-harness-export

工作区文档的导出：HTML 文件导出为 PDF、图片、演示文稿、单文件 HTML。

| 项 | 值 |
|---|---|
| 条目 | `export`（`base` bundle） |
| 服务 | `ExportService`，`ctx.export` |
| 注入 | 无；`tools`、`prompt`、`http`、`webui`、`workspace`、`agents`、`profile`（可选） |
| 工具 | `export_file` |
| 路由 | `/api/export` |
| 渲染 | 本机已安装的 Chromium 系浏览器（Chrome、Chromium、Edge、Brave），无头运行 |
| 数据 | `<profile data>/export/`：浏览器的临时 profile，每次导出后删除 |

## 文件

| 文件 | 内容 |
|---|---|
| `__init__.py` | 导出 |
| `config.py` | `Config` |
| `config.toml` | 上限与默认值；每个模块一张表 |
| `browser.py` | 浏览器的查找、启动与 DevTools 协议（`Tab`） |
| `render.py` | 在浏览器里打开工作区文档；打印、整页截图、逐张幻灯片截图 |
| `pptx.py` | 由幻灯片图片写出 PowerPoint 文件（Office Open XML） |
| `standalone.py` | 单文件 HTML：把链接的工作区文件写进文档 |
| `service.py` | `ExportService`、`FORMATS` |
| `routes.py` | 路由 |
| `tools.py` | `export_file` |
| `prompts.toml` | 模型可见的文本：`GUIDANCE`、工具描述 |
| `client.js` | 浏览器模块：预览页签的导出菜单项 |

## 配置

| 字段 | 默认 | 含义 |
|---|---|---|
| `browser` | 无 | 浏览器的路径或命令；缺省时在本机查找 |
| `agent_tool` | `true` | 为 agent 注册 `export_file` |
| `approval` | `false` | `export_file` 的审批 |
| `concurrency` | 2 | 同时渲染的导出数 |

## 格式（`FORMATS`）

来源：工作区内的 `.html`、`.htm` 文件。

| 格式 | 文件 | 由谁生成 | 内容 |
|---|---|---|---|
| `pdf` | `<名称>.pdf` | 浏览器打印 | 文档自己的 `@page` 纸张与边距；没有时 A4、边距 0.4 英寸；保留背景 |
| `png` | `<名称>.png` | 浏览器截图 | 整页，窗口宽 1280 CSS 像素，2 倍像素密度；高于 20000 CSS 像素处截断 |
| `pptx` | `<名称>.pptx` | 浏览器逐张截图，`pptx.presentation` | 每张幻灯片一张图片，图片的替代文字为该页文字 |
| `html` | `<名称>.standalone.html` | `standalone.single_file` | 单个文件；不需要浏览器 |

## 浏览器（`browser.py`）

`find_browser(configured)`：

| 平台 | 查找 |
|---|---|
| 任意 | `configured`：路径或命令；给出时只看它 |
| macOS | `/Applications`、`~/Applications` 下的 `APPLICATIONS` |
| Windows | Program Files 与本地应用目录下的 `WINDOWS` |
| 任意 | `PATH` 上的 `COMMANDS` |

`open_tab(executable, scratch=)`：

| 项 | 行为 |
|---|---|
| 进程 | 每次导出一个：`--headless=new`，自己的 `--user-data-dir`，结束后终止并删除该目录 |
| 连接 | `DevToolsActivePort` 文件给出的 WebSocket；不经代理 |
| 钥匙串 | `--use-mock-keychain`、`--password-store=basic`：不访问用户的钥匙串与密钥环 |
| `Tab` | `call(method, **params)`、`evaluate(expression)`、`on(event, handler)` |

没有浏览器：`pdf`、`png`、`pptx` 抛出 `NoBrowser`；`html` 照常。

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
| `deck` | 1280×720 的窗口，按打印媒体排版 | `Deck`：每张幻灯片的 PNG、尺寸、文字 |

幻灯片（`deck`）：

| 项 | 规则 |
|---|---|
| 一张幻灯片 | 匹配 `SLIDES.SELECTOR`（`section.slide, [data-slide]`）的元素；嵌在另一张里的不计 |
| 没有匹配 | `ExportError`：文档没有幻灯片 |
| 有幻灯片在打印媒体下不显示 | `ExportError`，给出页码 |
| 超过 `SLIDES.MAX` 张 | `ExportError` |

## 演示文稿（`pptx.py`）

| 部件 | 内容 |
|---|---|
| 幻灯片尺寸 | 第一张幻灯片的尺寸；1 CSS 像素 = 9525 EMU |
| 幻灯片 | 一张图片，等比缩放并居中；替代文字为该页文字 |
| 母版、版式、主题 | 空白 |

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
| `export(workspace, path, kind)` | `Exported(name, media_type, data)`；失败抛出 `ExportError` |
| `export_into(session_id, path, kind, output)` | 导出并写入会话的工作区；`{"path", "bytes"}` |
| `describe()` | `{"browser", "sources", "formats"}` |
| `browser()` | 浏览器的可执行文件；没有时 `None` |

## 路由

| 方法 | 路径 | 请求 | 应答 |
|---|---|---|---|
| GET | `/api/export/formats` | | `describe()` |
| GET | `/api/export` | `?path=&format=&root=` | 文件，`Content-Disposition: attachment`；`ExportError` → 422；`NoBrowser` → 503 |

## 工具与提示词

| 名称 | 内容 |
|---|---|
| `export_file(file_path, format, output_path?)` | 导出并写入工作区：默认与来源同目录同名；不覆盖来源；返回路径与字节数，失败时返回原因 |
| section `plugin:export`（`GUIDANCE`，`order` 141） | 四种格式；PDF 的 `@page` 与分页；幻灯片的结构与打印样式 |

## 浏览器模块（`client.js`）

向 `file.exports` 槽位为每种格式注册一项（`match`：`.html`、`.htm`）；选中后 `GET /api/export`，把应答存为下载。
