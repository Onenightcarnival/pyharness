# pyxis-harness-web-ui

Web UI 页面，以及供插件使用的客户端模块注册表。

| 项 | 值 |
|---|---|
| 条目 | `web-ui`（`base` bundle） |
| 服务 | `WebUIService`，`ctx.webui` |
| 注入 | `http`；`prompt`（可选） |
| 页面 | `ctx.http` 上的 `config.path` |
| 数据 | `<profile data>/web-ui/prefs.json` |

## 文件

| 文件 | 内容 |
|---|---|
| `__init__.py` | 导出 |
| `service.py` | `WebUIService`、`Config`、`SLOTS`、`SEATS`、`PAGE_API`、`ClientModule`、`PrefsStore`、路由 |
| `index.html` | 图标、框架与设置的席位、提示条，样式表与入口模块的链接 |
| `page/` | 页面的脚本模块（`.js`）与样式表（`.css`）：入口 `main.js`，公开模块 `api/`，其余每个区域一个目录 |
| `types/` | 类型声明：`page.d.ts`（页面对插件的接口）、`dom.d.ts`（页面脚本对 DOM 的宽松约定） |
| `prompts.toml` | 模型可见的文本：`PANEL` |
| `vendor/` | `VENDOR_FILES` 的脚本 |

## 服务

| 成员 | 契约 |
|---|---|
| `register_client(path, calls=, inject=, modules=)` | 为调用方提供 `path`；`calls` 应答 `ctx.host.call`；`modules`：脚本用 `ctx.module(名)` 导入的 ES 模块，各自名为 `[a-z0-9-]+.js`；字符串是与 `path` 同目录的文件名，`Path` 是任意位置的文件，以其文件名提供 |
| `clients()` | 已注册的客户端模块：条目 id、修订号、calls、modules |
| `slots()` | 页面的扩展槽及其种类与 props（`SLOTS`） |
| `seats()` | 页面的席位及其区域（`SEATS`） |
| `page_api` | 页面接口的版本（`PAGE_API`） |
| `prefs` | profile 的页面偏好（`PrefsStore`） |

## 提示词

| section | 条件 | 内容 |
|---|---|---|
| `plugin:web-ui`（`PANEL`，`order` 140） | `prompt` 服务存在 | 会话旁的面板显示工作区文件；`<attached-selection>`、`<attached-edit>` 块的含义 |

## 路由

| 路由 | 内容 |
|---|---|
| `GET /` | 页面；`window.__PYH_BOOT__` 携带客户端模块清单与席位的选择；导入映射把 `pyxis-harness/` 指向 `/page/api/`；预加载页面自己用到的模块 |
| `GET /page/{path}` | `page/` 之下的 `.js`、`.css`；`ETag` 相同时 304；其余 404 |
| `GET /plugins/boot.json` | 同一份清单；供未内嵌清单的页面获取 |
| `GET /plugins/{entry}/client.js` | 插件的浏览器模块（`?rev=`：文件的 mtime 与大小） |
| `GET /plugins/{entry}/{name}` | 该插件登记的另一个模块文件；未登记的名称 404 |
| `POST /plugins/{entry}/call/{m}` | JSON body → `calls[m](args)` → `{"result": ...}` |
| `GET /vendor/{name}` | `VENDOR_FILES` 中的脚本，可缓存一年；其余 404 |
| `GET /api/webui/prefs` | `{"unpinnedPanels": [ids]}` |
| `PUT /api/webui/prefs` | `{"unpinnedPanels": [ids]}` → 存储后的对象；body 非法 → 400 |
| `GET /api/webui/seats` | `{席位: 条目 id}`：选了非内置模块的席位 |
| `PUT /api/webui/seats` | 整份选择 → 存储后的对象；body 非法 → 400 |

## 页面模块

`page/` 中的脚本是浏览器原生模块，没有构建步骤：模块之间以 `import` 声明依赖，页面只链接入口 `main.js`。

| 约定 | 内容 |
|---|---|
| 声明 | 模块的顶层只有声明；被其它模块使用的才 `export` |
| `wire()` | 模块对页面的接线：事件绑定、订阅、插槽登记、命令登记、动作的实现 |
| `mount(el)` | 区域的入口模块（与目录同名）：把 `markup.js` 的标记写进席位，再调用本区域各模块的 `wire()` |
| 接线顺序 | `main.js` 的 `WIRED`（基础），然后各席位挂载时区域入口的 `WIRED`；一个事件的订阅者按此顺序被通知 |
| 启动 | `main.js`：接线，登记内置区域，安放框架与设置的席位，读取健康状态、会话、模型目录，加载插件的客户端模块，发出 `ready` |
| 区域 | 页面分为几个区域，各占 `page/` 下的一个目录；区域的模块只引用 `base/` 与本目录的模块 |
| 区域之间 | 状态在 `state`；状态变了发事件；要另一个区域做事用动作；要在别的区域里放东西用插槽 |
| 元素 | 区域只按 id 取自己的标记与脚本建出的元素；`base/` 只取 `index.html` 的 |
| 样式表 | `index.html` 中链接的先后即层叠顺序 |

| 目录 | 模块 | 内容 |
|---|---|---|
| `page/` | `main.js` | `WIRED`、启动 |
| `base/` | `state.js`、`events.js`、`actions.js`、`seats.js` | 状态；事件 `on`、`emit`；动作 `provide`、`act`；席位 `occupy`、`seatAt`、`seatList` |
| `base/` | `session.js` | 健康状态、会话列表、当前会话、视图：`refreshHealth`、`refreshSessions`、`newSession`、`openSession`、`enterSession`、`openPanel`、`useWorkspace` |
| `base/` | `agent.js`、`directory.js`、`pins.js`、`prefs.js` | agent 的选项；模型目录；侧栏固定的入口；显示偏好 |
| `base/` | `slots.js`、`plugins.js`、`commands.js` | 插槽（`showSlot`：把一个列表插槽的条目一直显示在给定位置）；插件的条目清单与客户端模块；斜杠命令的登记表 |
| `base/` | `i18n.js`、`dom.js`、`api.js`、`theme.js`、`layout.js` | 界面文本与 `localize`；元素与标记的工具；`/api` 请求；主题；`mobile()` |
| `base/` | `markdown.js`、`highlight.js`、`filetype.js`、`format.js`、`time.js`、`clipboard.js` | Markdown 与公式；代码高亮；文件类型；数字、金额、时长、大小；相对时间；剪贴板 |
| `base/` | `dialogs.js`、`tooltips.js`、`restart.js`、`reload.js` | 对话框与目录选择；提示气泡；重启交接；刷新页面与插件变更的提示 |
| `sidebar/` | `sidebar.js`、`markup.js` | 入口列表、会话列表、行菜单、「更多」菜单、健康状态 |
| `frame/` | `frame.js`、`markup.js` | 栅格、顶栏（标题与 `topbar` 插槽）、全局面板；安放侧栏、对话、右侧栏的席位 |
| `conversation/` | `conversation.js`、`markup.js` | 当前会话换了之后对话区的重绘；随视图显隐；重启提示 |
| `conversation/` | `transcript.js`、`turns.js`、`streaming.js`、`approvals.js` | 消息、工具行、历史；轮次分组与用量行；事件流；审批与提问卡片 |
| `conversation/` | `composer.js`、`composer-menu.js`、`slash.js` | 输入区：附件、选区、发送、停靠槽；`/` 与 `@` 菜单；内置斜杠命令 |
| `conversation/` | `models.js`、`session-chips.js`、`stats.js`、`trajectory.js`、`changes.js` | 模型选择；工作区、权限模式、预设、引擎的标签；会话统计；轨迹视图；改动卡片与改动标签 |
| `rightbar/` | `rightbar.js`、`markup.js`、`tabs.js` | 每个会话的标签布局；内置标签与文件渲染器的登记 |
| `rightbar/` | `guide.js`、`files.js`、`preview.js`、`pdf.js`、`info.js` | 标签：起始页、文件树、文件预览、PDF、会话信息 |
| `settings/` | `settings.js`、`markup.js`、`settings-models.js` | 设置对话框；模型路由与重试策略 |
| `pages/` | `plugins-page.js` | 插件页；设置里的「内置插件」一节 |

| 目录 | 样式表（按 `index.html` 中的链接顺序层叠） |
|---|---|
| `base/` | `dsh.css`（DeepSeek Harness 0.2.2-rc.5 的设计变量，MIT，许可在 `vendor/deepseek-harness.LICENSE`；从它的样式表移植过来的规则直接引用这些变量）、`tokens.css`（本页面的设计变量）、`markdown.css`、`toast.css`、`motion.css`（按 dsh 的时长与曲线：菜单、对话框、提示条的进出场，行与控件的过渡，加载骨架）、`media.css`（悬停、窄屏、减少动效） |
| `frame/` | `frame.css`（栅格与宿主窗口）、`header.css` |
| `sidebar/` | `sidebar.css` |
| `conversation/` | `conversation.css`、`disclosure.css`、`composer.css`、`approvals.css`、`turns.css`、`stats.css`、`changes.css` |
| `rightbar/` | `rightbar.css`、`files.css` |
| `settings/` | `settings.css`、`settings-models.css` |
| `pages/` | `plugins-page.css` |

| 事件 | 时机 | 数据 |
|---|---|---|
| `health` | 读到健康状态 | 健康状态 |
| `offline` | 健康状态读取失败 | – |
| `sessions` | 读到会话列表与工作区 | – |
| `session` | 当前会话换了：打开、新建、回到空白 | 会话记录或 `null` |
| `view` | 视图换了：对话或某个全局面板（`state.view`、`state.panel`） | – |
| `layout` | 布局算过一遍（`state.sidebar`：`wide`、`rail`、`hidden`；`state.sidebarWidth`） | – |
| `phase` | 对话区在欢迎页与会话之间换了（`state.phase`：`hero`、`active`） | – |
| `title` | 当前会话改名了 | – |
| `restart` | 重启交接的进展 | `{phase: waiting \| done \| failed, generation?}` |
| `draft` | 下一个会话的工作区换了 | – |
| `directory` | 读到模型目录 | – |
| `agent` | agent 的选项读到或改了 | – |
| `entries` | 读到插件条目清单 | 清单 |
| `pins` | 侧栏固定的入口变了 | – |
| `prefs` | 显示偏好保存了 | – |
| `dismiss` | 设置对话框打开：各菜单收起 | – |
| `ready` | 插件的客户端模块加载完 | – |
| `run` | 运行事件流中的一个事件 | 事件 |
| `reveal` | 请求在文件预览中定位 | `{path, element}` |

| 动作 | 实现方 | 内容 |
|---|---|---|
| `showSidebar()`、`hideSidebar()`、`collapseSidebar()` | `frame/` | 让侧栏可见；收起抽屉（不是抽屉时不动）；收起侧栏 |
| `dockRightbar({shown, width, resizing?})` | `frame/` | 右侧栏是否占一列、列宽（px）、是否正在拖动改宽 |
| `openSettings(tab)` | `settings/` | 打开设置对话框的一个标签 |
| `openTab(kind, opts)` | `rightbar/` | 打开一个标签；返回标签 id，没有当前会话时 `null` |
| `openFile(path, params)` | `rightbar/` | 在预览标签中打开文件 |
| `closeTab(id)` | `rightbar/` | 关闭标签 |
| `revealSpot(path, element)` | `rightbar/` | 打开文件并定位到元素 |
| `hasFile(path)` | `rightbar/` | 文件是否已有预览标签 |
| `rightbarOpen()`、`toggleRightbar()` | `rightbar/` | 是否展开；展开或收起 |
| `addSelection(spot)` | `conversation/` | 把选取的位置加入输入区 |
| `noteHandEdit(path, change)` | `conversation/` | 记下用户就地改过的文件 |
| `sendMessage(text)` | `conversation/` | 把 `text` 作为当前会话的下一条用户消息发出，与在输入框里发送相同；输入框里的草稿不动。harness 收下后兑现；有回合在运行、有审批或提问在等、请求失败时拒绝 |
| `cancelRun()` | `conversation/` | 取消当前会话正在运行的回合 |

插件的 `ctx.on`、`ctx.rightbar`、`ctx.commands` 与 `require("pyxis-harness")` 建立在同一组事件、动作与基础模块上。

## 工具行

对话里的一次工具调用（`conversation/transcript.js` 的 `addTool`）：标题、摘要、展开后的输入与输出。

| 调用 | 显示 |
|---|---|
| 标题 | 调用的 `name`：工具名，或智能体自己起的标题 |
| 图标 | 按工具名；不认识的名字按 `kind`（`read`、`edit`、`delete`、`move` → 文件，`search` → 搜索，`execute` → 终端） |
| 摘要 | 参数里的路径、命令、查询 …；标题里已有同样的文字时不重复 |
| `args.todos`（`{content, status}` 的列表） | 摘要：`已完成/总数 · 进行中的那一项`；输入：清单，三种状态各有标记 |
| `args.old_string` 与 `args.new_string` | 输入：删去的行与加上的行 |
| 其余 | 输入：参数的 JSON |
| 成功而没有输出的结果 | 不显示输出一栏 |
| 文件类调用，有 `path` 或 `args.file_path`，且有工作区服务 | 行尾的「在侧边栏打开文件」：`openFile` |

## 第一条消息

欢迎页上发出的第一条消息先建会话（`conversation/composer.js` 的 `ensureSession`），再发消息。引擎建一个会话可能要几秒。

| 建会话的请求在途时 | 行为 |
|---|---|
| 发送按钮 | 转圈、不可点，提示「正在创建会话…」 |
| 再次提交（再点发送、回车） | 不起作用：只有一个请求，一个会话，一条消息 |
| `sendMessage(text)` | 以「会话运行中」拒绝 |
| 请求失败 | 提示原因；输入框里的文字还在 |

## 随组合而变

页面只请求、只显示这个组合有的东西：`/api/health` 的 `features` 与 `/api/agent`。

| 组合里没有 | 页面 |
|---|---|
| 模型注册表（`features.models` 为假） | 不请求 `/models`；模型选择与设置的模型页不显示 |
| 工作区服务（`features.workspaces` 为假） | 不请求 `/workspaces`；工作区标签与右栏的文件标签不显示 |
| 临时会话（`features.temporary` 为假） | 「临时对话」不显示 |
| 预设（`/agent` 的 `presets` 为空） | 预设标签与设置的预设页不显示 |

| 组合里有 | 页面 |
|---|---|
| 引擎（`/agent` 的 `engines`） | 新会话的引擎标签：从中选一个，会话建立后不可改；权限模式菜单列该引擎自己的模式 |

## 公开约定

页面对插件承诺的全部内容，版本 `PAGE_API`（现为 1；`service.py` 与 `page/base/plugins.js` 各存一份，测试保证一致）。

| 公开的 | 内容 |
|---|---|
| `ctx` 与 `require("pyxis-harness")` | 「浏览器模块」一节 |
| 插槽、席位 | `SLOTS`、`SEATS`；`harness_inspect topic=ui` 列出 |
| 事件、动作 | 「页面模块」一节的两张表 |
| 公开模块 | `page/api/`：只含对 `page/base/` 的再导出；页面的导入映射把 `pyxis-harness/` 指向它 |
| `state` 的字段 | `sessions`、`workspaces`、`current`、`session`、`view`、`panel`、`phase`、`health`、`streaming`、`directory`、`agent`、`entries` |
| 类型声明 | `types/page.d.ts`（`TYPES`）：上面各项的类型，随包发布；经入口点 `pyxis_harness.types` 的 `page` 交给插件安装时的类型检查 |

| 公开模块 | 名字 |
|---|---|
| `pyxis-harness/state.js` | `state` |
| `pyxis-harness/events.js` | `on`、`emit` |
| `pyxis-harness/actions.js` | `act`、`provide` |
| `pyxis-harness/session.js` | `newSession`、`openSession`、`enterSession`、`openPanel`、`refreshSessions` |
| `pyxis-harness/slots.js` | `slotList`、`slotGet`、`onSlot`、`mountEntry`、`showSlot` |
| `pyxis-harness/seats.js` | `seatAt` |

| 项 | 规则 |
|---|---|
| 不公开 | `page/` 的其余模块、元素的 id 与类名、`state` 的其余字段 |
| 模块声明版本 | `window.__PyhModules__.load({id, pageApi, factory})`；缺省视为 `PAGE_API_MIN` |
| 页面接受 | `PAGE_API_MIN` ≤ 模块的版本 ≤ `PAGE_API`；否则不加载，提示条与插件页写明两边的版本 |
| 公开的内容增加 | `PAGE_API` 加一 |
| 公开的内容删除或改变含义 | `PAGE_API` 加一，`PAGE_API_MIN` 设为同一个数 |

| `types/page.d.ts` 中的类型 | 内容 |
|---|---|
| `PluginContext` | `apply(ctx)` 收到的 `ctx` |
| `PageModule` | 交给 `window.__PyhModules__.load` 的对象；`factory`、`apply` 的参数由此得到类型 |
| `Slots`、`SlotSpec<K>`、`SlotMount<K>` | 每个插槽的条目字段与 `mount` 收到的 props |
| `PageEvents` | 事件名 → 监听者收到的数据；`RunEvent` 按 `type` 区分 |
| `PageActions` | 动作名 → 函数签名 |
| `PageState`、`SessionRecord`、`Health`、`ModelDirectory`、`AgentOptions`、`PluginEntries` | `state` 与其中的记录 |
| `SeatName`、`Command`、`RightbarTab`、`FileProps`、`RendererProps` | 席位名、斜杠命令、右侧栏标签与文件渲染器的 props |

| 声明与实现的对应 | 由谁保证 |
|---|---|
| 公开模块与 `require("pyxis-harness")` 的名字 | `tests/test_webui.py`：声明、`page/api/`、`pluginRequire` 三者一致 |
| `ctx` 与帮助函数的形状 | 类型检查：`pluginContext`、`pluginRequire` 的返回值标注为声明中的类型 |
| 插件脚本的用法 | 类型检查：各包的 `client.js`、模板、示例 |

## 布局

内置的 `frame/` 按 dsh 的列规则排三列；数值与过渡取自它的 `ui-layout`、`ui-sidebar` 样式表。

| 项 | 值 |
|---|---|
| 侧栏宽度 | 默认 280px；拖动侧栏边框上 8px 宽的手柄，264 到 420px；存 `localStorage` 的 `pyh-layout` |
| 收起 | 56px 的图标条；macOS 无标题栏窗口里整列离开屏幕 |
| 窗口窄于 1024px | 侧栏自动收起；手动展开后保持，直到再次收起 |
| 窗口窄于 768px | 侧栏是抽屉，宽 `min(300px, 86vw)`，带遮罩；选中会话后收回 |
| 列宽的缓动 | 只在开合的那一次（`data-animating`，0.3s）；拖动与窗口缩放时列宽即时变化 |
| 收起的两段 | 前 150ms：宽布局保持原宽、在滑动的列里淡出；后 150ms：图标条的控件自右侧滑入 |
| 展开 | 宽布局以目标宽度淡入（200ms） |
| 图标条的标志行 | 平时是标志；悬停时换成展开按钮 |
| 前导席位 | 主区左上角；侧栏是抽屉或整列隐藏时显示 `topbar` 插槽 `lead` 位置的条目，顶栏与全局面板让出位置 |

## 动效

时长与曲线取自 dsh 的样式表；`prefers-reduced-motion` 时全部关闭（`media.css`）。

| 部件 | 动效 |
|---|---|
| 菜单（`.menu`、`.composerMenu`） | 进场淡入 40ms；离场淡出 80ms：`dismiss(el)` 标记 `data-dismiss`，淡出后移除 |
| 对话框（`.modal`） | 与遮罩一起淡入 0.2s |
| 提示条 | 顶部 40px 处落下 160ms，停留 3s，淡出 1s |
| 提示气泡 | 淡入 150ms |
| 开关 | 滑块 120ms |
| 选择标签（模型、权限模式等） | 菜单打开时箭头翻转，120ms |
| 发送按钮 | 底色 100ms |
| 折叠行、过程组 | 文字颜色与图标 100ms；消息下的操作按钮 80ms |
| 改动卡片、轨迹的行 | 底色 120ms |
| 文字微光 | 1.5s 一轮，前三分之二扫过，后三分之一静止 |
| 加载骨架（`.skeleton`） | 透明度 1 → 0.6 → 1，2s 一轮；插件页在条目读到之前显示 |

## 席位

席位是页面上由一个模块独占的区域；内置区域与插件用同一个接口占用它。

| 席位 | 安放者 | 内置模块 |
|---|---|---|
| `frame` | `index.html` 的 `#frame` | `frame/` |
| `sidebar`、`conversation`、`rightbar` | 占用 `frame` 的模块 | `sidebar/`、`conversation/`、`rightbar/` |
| `settings` | `index.html` 的 `#settingsSeat` | `settings/` |

| 项 | 契约 |
|---|---|
| 占用 | `occupy(owner, {seat, label?}, mount)`；`mount(el)` 在席位的元素里建自己的界面，并按当前的 `state` 画一遍：挂载可能晚于数据的读取 |
| 安放 | `seatAt(name, el)`：席位在此元素上；被选中的模块已登记则立即挂载，否则等它登记 |
| 选择 | 每个席位一个模块：`window.__PYH_BOOT__.seats[席位]` 的条目 id，没有则内置（`web-ui`） |
| 设置 | 「外观」中的「界面区域」：有多个模块可选的席位各一个下拉框；保存后页面重新加载 |
| 回退 | 被选中的模块挂载时抛出异常，或到 `ready` 仍未登记：席位由内置模块显示 |
| `?seats=default` | 本次访问全部席位用内置模块 |
| 占用 `frame` 的模块 | 给 `#frame` 自己的类名；先实现四个布局动作，再安放 `sidebar`、`conversation`、`rightbar`；显示 `topbar` 插槽（`showSlot`）与 `main` 插槽；显示标题 |
| 模块可用的 | 「公开约定」一节的公开模块：`import("pyxis-harness/<模块>.js")` |

| 顶栏插槽 `topbar` 的条目 | 登记者 | 位置 `place` |
|---|---|---|
| `sidebar.expand`、`sidebar.new` | `sidebar/` | `lead`：前导席位，侧栏不在屏幕上时显示（展开侧栏、新会话） |
| `conversation.tags` | `conversation/` | `title`：标题之后 |
| `rightbar.expand` | `rightbar/` | `trail`：行尾 |
| `conversation.views` | `conversation/` | `below`：标题行之下 |

示例：[`examples/pyxis-harness-plain-sidebar`](../../../examples/pyxis-harness-plain-sidebar)（侧栏）、[`examples/pyxis-harness-drawer-layout`](../../../examples/pyxis-harness-drawer-layout)（整体布局）。

## 刷新页面

页面只在加载时取插件的浏览器模块与席位的归属：harness 重启后换了一组模块，页面要刷新才用上。

| 项 | 契约 |
|---|---|
| 检查 | 页面等到的每一次重启之后（`waitForRestart`）：取 `GET /plugins/boot.json`，与页面加载时的那份比较 |
| 比较的内容 | 各浏览器模块的条目 id、脚本与各模块文件带修订号的地址；各席位的归属 |
| 不同 | 页面顶部出现提示「插件有变更，刷新页面后生效」，带「刷新页面」与关闭两个按钮；不自动消失 |
| 相同 | 无提示：重启没有改动页面运行的东西 |
| 「刷新页面」 | 提示里的按钮；侧边栏「更多」菜单里的同名一项，随时可用 |
| 刷新之后 | 回到刷新前的会话或全局面板（`sessionStorage` 的 `pyh.place.v1`，用一次即清）；面板已不存在时回到会话 |
| 提示的元素 | `index.html` 的 `#pageNotice`，在各席位之外：换了布局的插件不影响它 |

宿主窗口没有地址栏与刷新按钮（桌面壳）时，这是刷新页面的途径。

## 宿主窗口

页面可以显示在没有标题栏的窗口里（桌面壳）：系统的窗口按钮画在页面顶边之上，页面的第一行与它们同在一行。

| 项 | 契约 |
|---|---|
| 标记 | 宿主在 `<html>` 上设 `data-window`，值为平台：`darwin`、`win32` |
| 拖动窗口 | 各栏的第一行：标志行、中间栏的顶栏、页面的 `pageHead`、右侧栏的标签条；其中的按钮、链接、输入框、会话标题照常可点 |
| `--window-lead`（macOS：78px） | 左上角窗口按钮所占的宽度；与按钮同在一行的内容从它之后开始 |
| `--window-trail`（Windows：146px） | 右上角让给窗口按钮的宽度：没有右侧栏时中间栏的顶栏、有右侧栏时它的标签条，右端留出这段 |
| 标志行 | 贴着窗口顶边，第一行高 52px。macOS：第一行是窗口按钮与折叠按钮，标志与名称在其下一行（高 44px），左端与窗口按钮对齐；其余平台与全屏：标志、名称、折叠按钮同在第一行 |
| 侧边栏收起（macOS） | 整列离开屏幕；前导席位排在窗口按钮之后（左 88px），顶栏左端让出 160px；全屏时分别为 12px 与 84px |
| 全屏 | 宿主另设 `data-window-fullscreen`：两段让位都为 0 |
| 宿主一侧 | 窗口按钮放在这一行之内：macOS 的按钮在 52px 的行里垂直居中 |

## 页面偏好

| 键 | 值 |
|---|---|
| `unpinnedPanels` | 列在「更多」菜单中的 `sidebar.panellist` id |
| `seats` | 席位 → 占用它的条目 id；没有选择时不写这个键 |

| `unpinnedPanels` | 规则 |
|---|---|
| 数量 | 至多 200 个字符串 |
| 长度 | 每个至多 200 个字符 |
| 没有已注册面板的 id | 保留在存储中 |

| `seats` | 规则 |
|---|---|
| 数量 | 至多 16 个席位 |
| 长度 | 席位名与条目 id 各 1 到 200 个字符 |
| 条目未登记该席位 | 保留在存储中；页面用内置模块 |

## token 数的输入

| 项 | 契约 |
|---|---|
| 字段 | 模型的「上下文」「最大输出」；压缩的「默认上下文窗口」 |
| 模型的空格 | 占位符是生效的默认值：压缩的 `default_context_window`、模型注册表的 `default_max_tokens` |
| 写法 | 正整数，可带 `K`、`M` 后缀：不分大小写，十进制（`1M` = `1000K`）；`1.5K` 这类小数倍数须得到整数；`,`、`_` 被忽略 |
| 显示 | 读回同一个数的最短写法：`128000` → `128K`，`2300000` → `2.3M`，`1048576` 原样 |
| 读不出的写法 | 输入框标红；不保存 |
| 存储 | 整数 |

## token 数的显示

| 位置 | 写法 |
|---|---|
| 统计条、每轮用量行 | 紧凑：`517`、`12.2K`、`517K`、`1.2M` |
| 用量明细 | 精确，带千分位，单位 `tok` |
| 上下文占用明细 | 紧凑；估算值前加 `~` |
| 缓存命中 | 整数百分比；未全部命中时不显示为 100 |

| 上下文占用 | 取值 |
|---|---|
| 已用 | 最近一次模型应答报告的输入 token；没有报告时为三部分估算之和 |
| 窗口 | 会话的 `context_window` |
| 占用条 | 长度为已用的百分比；各段按 `stats.context` 三部分的比例划分 |

## 浏览器模块

纯 JavaScript，无打包器。

```js
window.__PyhModules__.load({
  id: "<entry id>",
  factory(require) {
    const { h, icon, esc, toast } = require("pyxis-harness");
    return { apply(ctx) {
        ctx.slots.register({ slot: "main", key: "my-panel", label: "My panel", icon: "box" },
                           (el, props) => { el.textContent = "hi"; return () => {}; });
    } };
  },
});
```

`require("pyxis-harness")` 给出的函数：`h`、`icon`、`esc`、`toast`、`json`、`api`、`markdown`、`copyText`、`writeClipboard`、`confirmDialog`、`confirmRestart`、`promptDialog`、`waitForRestart`、`openPanel(key)`（打开一个 `main` 槽位的页面，如 `plugins`）、`modelSelect(attr, current, emptyLabel)`（模型目录的下拉框的 HTML）、`parseAmount`、`fmtAmount`、`amountAttrs`（token 数的输入：读、写、输入框属性）、`T`、`locale`。

| `id` | 规则 |
|---|---|
| 值 | patch 条目的 id |
| 只注册一个模块的文件 | 按其条目 id 接受 |

脚本较大时拆成多个文件：

| 文件 | 形态 | 加载 |
|---|---|---|
| `client.js` | 普通脚本，调用 `window.__PyhModules__.load` | 页面加载 |
| 同目录的其余模块（`register_client` 的 `modules`） | ES 模块，`export` 自己的名称，彼此用相对路径 `import` | `await ctx.module("<文件名>")` |

模块文件的地址带各自的修订号，列在清单该插件的 `modules` 里。

`main` 槽位的页面：

| 项 | 契约 |
|---|---|
| 根元素 | 模块在收到的容器内建自己的根元素；容器是各页面共用的 |
| 容器 | 每次挂载前复位 `class` 与 `style`：上一个页面留不下样式 |
| 工作台式页面（文件、数据库、请求） | 占满可用宽度 |
| 列表与卡片式页面 | 居中，最宽 `--page-max`（1440px）；卡片用 `auto-fill` 的网格，随宽度增减列数 |
| 会话 | 正文列宽随窗口在 680px 到 920px 之间变化 |

页签图标：`<head>` 里的内联 SVG，与侧栏的标志相同。

## 文件预览

右侧栏的预览页签按渲染器显示一个工作区文件。

| 渲染器 | 文件 | 显示 |
|---|---|---|
| `file.renderers` 槽位中 `match(name)` 为真的 | 由注册方决定 | 排在内置渲染器之前，按 `order` |
| `html`（`pyxis-harness-html` 注册） | `.html`、`.htm` | 隔离框架里的实际页面 |
| `pdf`（内置，注册在 `file.renderers`） | `.pdf` | `<iframe>` 里浏览器自带的 PDF 查看器，地址为 `GET /api/workspaces/file/raw`（至多 20 MB） |
| Markdown、代码、纯文本、图片 | 其余 | 页面内 |

`file.renderers` 的条目与 props：`SLOTS`（`service.py`）。

| 项 | 行为 |
|---|---|
| 标签页打开时的渲染器 | 匹配的第一个；用户从菜单选过后保持所选 |
| 标签页显示之后才注册的渲染器 | 标签页重新挂载，由它接手 |

导出菜单：页签头的导出按钮列出 `file.exports` 槽位中 `match(name)` 为真的项，选中后调用其 `run({path, root, name, session})`；没有匹配项时不显示按钮。`.html` 文件的条目由 `pyxis-harness-html` 的浏览器模块注册。

PDF 渲染器：

| 项 | 行为 |
|---|---|
| 版面 | `#toolbar=0&navpanes=0&view=FitH`：查看器自己的工具条隐藏，页面按面板宽度 |
| 工具 | 页签头：在新标签页打开 |
| 刷新 | 每个 `tool_result` 与 `done` 事件后读所在目录的条目；文件的修改时间或大小变化时重新加载 |
| 其它二进制文件 | 没有匹配的渲染器：提示不支持 |

## 指向文件中的一处

渲染器把文件中的一处交给会话：`props.point({element?, lines?, excerpt, text?})`。

| 渲染器 | 操作 | 交出 |
|---|---|---|
| `html`（`pyxis-harness-html`） | 在页面里点选一个元素 | `element`：CSS 选择器；`excerpt`：元素的 HTML |
| 代码、纯文本 | 选中文本，点「引用到对话」 | `lines`：首行与末行；`excerpt`：所选文本 |
| Markdown | 同上 | `excerpt`：所选文本 |
| `file.renderers` 中的其余渲染器 | 由渲染器决定 | 同一接口 |

| 项 | 行为 |
|---|---|
| 输入框 | 每处一个胶囊：`文件名 › 末级选择器`、`文件名 › L首–末`、`文件名 › “开头的文字”`；可移除；至多 8 处；切换会话时清空 |
| 发送 | `POST /api/sessions/{id}/messages` 的 `selections`；消息仍需文本或图片 |
| 已发送的消息 | 气泡下的胶囊；带 `element` 的点击后打开该文件，并把该元素交给渲染器：`props.takeReveal()` 取一次，`reveal` 事件（`{path, element}`）通知已打开的文件 |

## 直接修改

| 渲染器 | 操作 | 写入 |
|---|---|---|
| `html`（`pyxis-harness-html`） | 点页面上的一段文字，在原处输入 | 源码里的那一段文字 |
| 代码、纯文本、Markdown | 页签头的编辑按钮；文本框里改源文件，保存（⌘S / Ctrl+S）或取消（Esc） | `PUT /api/workspaces/file`：整个文本，带读取时的 `version` |
| `file.renderers` 中的其余渲染器 | 由渲染器决定 | 写入后调用 `props.edited({old, new}?)` |

| 项 | 行为 |
|---|---|
| 保存时文件已被改写（409） | 询问是否覆盖 |
| 编辑中的草稿 | 存于标签页的状态；轮次结束时不重新读取文件 |
| 截断显示的文件、二进制文件 | 不能编辑 |
| 手改记录 | 每个文件一项，存于 `localStorage`（`pyh.handedits.v1.<会话>`）；输入框上方的胶囊；随下一条消息的 `edits` 发送后清空 |
| 已发送的消息 | 气泡下的胶囊：`文件名 · 手动改了 N 处` |

已发送消息的胶囊取自服务端对消息的描述：发送时为 `references` 事件，历史中为用户消息的 `attachments`；页面不解析消息全文。

文件链接：

| Markdown | 点击 |
|---|---|
| `[文字](相对路径或 / 开头的路径)` | 在预览页签打开该文件 |
| 路径的基准 | 会话中为工作区根；Markdown 文件预览中为该文件所在目录 |
| 带协议的地址 | 新标签页打开 |

| 页面中的 `ctx` | 成员 |
|---|---|
| `slots` | `register(spec, mount?)` |
| `api` | `api(path, init)` |
| `host` | `call(method, args)` |
| `on` | `on(event, fn)`；事件：`session`、`run`、`health`、`reveal` |
| `effect` | `effect(cleanup)` |
| `locale` | 属性 |
| `theme` | `theme()` |
| `rightbar` | `openTab(kind, {params})`、`openFile(path)`、`hasFile(path)`、`close(tabId)`、`isExpanded()`、`toggle()` |
