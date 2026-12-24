# pyxis-harness-desktop

桌面壳：Electron 主进程启动 harness，在一个窗口里显示它的 Web UI。两个工作台，各是一个 profile 的 harness，窗口里一次显示一个。

| 项 | 值 |
|---|---|
| 运行时 | Electron 44（Chromium 152）；主进程为无构建步骤的 CommonJS |
| 后端 | 每个工作台一个 `pyh run -p <profile> --lifeline`：子进程，自成进程组；应用握着它的标准输入 |
| 安装包 | macOS arm64 的 DMG（ad-hoc 签名，未公证）；Windows x64 的 NSIS 安装程序（未签名） |
| 版本 | 与 harness 相同，写成语义化版本；`scripts/set_version.py` 设置 |
| 内核 | 固定为随包的那个 harness 版本；换内核即换壳 |
| 窗口 | 无边框：没有标题栏，保留系统的窗口按钮 |
| 状态 | 没有托盘、菜单；Linux 未构建；Windows 上的构建与启动只在发布流程的 Windows 机器上运行 |

## 文件

| 文件 | 内容 |
|---|---|
| `main.js` | 单实例、工作台、端口、后端的启动与结束、窗口与各工作台的视图、失败页 |
| `preload.js` | 在页面里：以平台标记宿主窗口、报告顶边颜色、接收全屏状态；`window.pyhDesktop`：工作台的列表与切换 |
| `splash.html` | 启动页 |
| `update.js` | 壳的新版本：读 GitHub Release，提示并打开下载页 |
| `probe.js` | 探测模式下在窗口里运行的检查 |
| `resources/icon.svg`、`resources/icon.png` | 应用图标：源文件与 1024 像素的渲染结果 |
| `resources/installer.nsh` | Windows 安装程序：安装过程中显示的步骤 |
| `icon.js` | 把 `icon.svg` 渲染成 `icon.png`：`bun run --bun icon` |
| `package.json` | 应用清单；`electron` 与 `electron-builder` 的版本；`updateRepo`：发布所在的 GitHub 仓库；`build`：打包配置 |
| `bun.lock` | 构建工具的锁文件 |

## 工作台

| 工作台 | profile | 组合 | 监听的条目 | 应用另加的 |
|---|---|---|---|---|
| `web`（Harness） | `web` | `base`：页面与自有引擎 | `http`、`gateway` | 目录选择 |
| `acp`（ACP） | `acp` | `acp`：页面与外部引擎 | `http` | 引擎 `pyxis-harness`：自有引擎，取 `web` profile 的配置；工作台的「配置下发」页定义的模型服务、MCP、技能以补丁下发给它 |

| 项 | 契约 |
|---|---|
| 窗口 | 一个；每个工作台一个视图，都铺满窗口，可见的只有一个 |
| 切换 | 换可见的视图；其余工作台的后端与页面照旧运行，切回来是离开时的那一页 |
| 启动的时机 | 第一次被显示时；此后运行到应用结束 |
| 应用启动时显示 | 上次显示的那个（`<userData>/workbench.json`）；首次为 `web` |
| 数据 | 各在自己的 profile：会话、设置、插件、密钥互不相通 |
| 窗口的颜色 | 取可见工作台页面的顶边颜色 |

| `window.pyhDesktop`（`preload.js`） | 契约 |
|---|---|
| `workbenches()` | `[{id, title, current}]`；`current`：发问的页面所属的那个 |
| `open(id)` | 显示该工作台 |
| 谁可以调用 | 工作台视图的主框架 |
| 页面里的入口 | Web UI 侧栏顶部的切换（宿主有几个工作台时才出现）；启动页与失败页上通往其他工作台的按钮 |

ACP 工作台的自带引擎，写进它的 patch：

```yaml
- id: agents
  merge: true
  config:
    engines:
      pyxis-harness:
        title: PyxisHarness
        harness: true
        command: <启动器>
        args: [acp, -p, web, --data, "${data_dir}/pyxis-harness/agent"]
        env: <启动器的环境变量>
```

## 启动

每个工作台第一次被显示时走一遍：

| 步骤 | 契约 |
|---|---|
| 单实例 | 持有实例锁的进程启动后端；再次启动把已有窗口带到前面 |
| 端口 | 该工作台监听的条目各一个空闲的回环端口 |
| 运行时 | 安装或替换 `<userData>/runtime`（见「运行时」）；各工作台共用，只做一次 |
| 内核 | 该工作台用到的 profile（`acp` 还用到 `web`）：声明的 harness 版本与随包的不同，或版本相同而上次是由另一份运行时建成的（`<userData>/built.json` 按 profile 记着运行时的 `STAMP`）→ `pyh upgrade -p <profile>` 把它移到随包的这一份：重新锁定、构建、试启动。还没有的 profile 由 `pyh run` 从这份运行时建出；不声明版本的（源码检出）不动 |
| 目录选择 | 一个回环端点，供 harness 的目录对话框命令调用（见「目录选择」）；各工作台共用 |
| patch | `<userData>/desktop.<工作台>.patch.yaml`：端口；关闭 `market` 的 `harness_updates`；`web`：把 `workspace` 的 `picker_command` 设为应用的目录对话框；`acp`：自带引擎。作为最后一层传给 `pyh run --patch` |
| 后端 | `pyh run -p <profile> --lifeline --patch <patch>`；启动器各命令的输出写入 `<userData>/logs/<工作台>.log`，每次运行应用一份 |
| 就绪 | `GET /api/health` 应答 200；至多等 `BOOT_TIMEOUT_MS`（首次启动要构建 profile 的环境） |
| 视图 | 先显示 `splash.html`，就绪后加载 `http://127.0.0.1:<http 端口>` |
| 启动失败 | 后端先退出或超时：该工作台的视图显示原因、日志路径与日志末尾，以及通往其他工作台的按钮 |

| 启动器的来源 | 命令 | 条件 |
|---|---|---|
| `PYH_DESKTOP_PYH` | 该可执行文件 | 已设置 |
| 已安装的运行时 | `<运行时>/python/bin/python3 -m pyxis_harness_launcher.cli` | 应用带有运行时 |
| `PATH` | `pyh` | 其余情况 |

## 运行时

`scripts/desktop_runtime.py <目录>` 组装，`electron-builder` 把它放进应用的 `Resources/runtime`。

| 部分 | 内容 | 大小（macOS arm64） |
|---|---|---|
| `python/` | Python 3.12（uv 的可搬迁构建），其中装有 `pyxis-harness-launcher` 与 `uv` | 123 MB |
| `wheels/` | harness 的全部发行包与锁定的第三方包：`scripts/desktop_wheelhouse.py` | 91 MB，147 个 |
| `bun/bin/` | 固定版本的 bun（`pyxis-harness-bun`）：构建时下载并校验 | 85 MB |
| `STAMP` | 这份运行时的标识：启动器版本、Python 版本、bun 版本、全部 wheel 内容的哈希 | |

| 安装 | 契约 |
|---|---|
| 位置 | `<userData>/runtime`：路径不随应用移动而变 |
| 时机 | 启动后端之前；`STAMP` 与应用所带的不同时整体替换 |
| 原因 | profile 的环境与锁文件记录运行时的路径；应用会从磁盘映像移到 `/Applications`，未公证的应用还会被 macOS 放到随机路径下运行 |
| 方式 | 复制到 `runtime.new` 再改名；APFS 上为克隆 |
| 替换之后 | profile 的环境在下次启动时重建，版本号相同也一样：环境的键含运行时里各 wheel 的大小与写入时间（`pyxis-harness-launcher`） |

| 给启动器的环境变量 | 作用 |
|---|---|
| `PYH_BUN=<运行时>/bun/bin/bun` | harness 用运行时带的 bun，不下载 |
| `UV_FIND_LINKS=<运行时>/wheels` | uv 先离线解析与安装，wheel 目录里有的不问索引；没有的（之后装的插件）才联网 |
| `UV_PYTHON_DOWNLOADS=never` | uv 不下载 Python |

| 项 | 契约 |
|---|---|
| 首次启动 | `pyh run` 创建 profile，按 wheel 目录锁定并构建它的环境（326 MB）；不联网、不依赖已有的 uv 缓存 |
| 其他平台的包 | 锁定是跨平台的：只在其他平台安装的包（`pywin32`）也带一个 wheel，供读取元数据 |
| harness home | 与命令行相同：`$PYH_HOME`，默认 `~/.pyharness` |

## 更新

壳固定内核版本：一个版本的壳带一个版本的 harness，两者版本号相同。更新的单位是壳。

| 部分 | 更新方式 |
|---|---|
| 壳、运行时、harness | 安装新版本的安装包 |
| 同一版本号重新构建的安装包 | 同样生效：运行时的 `STAMP` 含全部 wheel 内容的哈希，变了就替换运行时并把各 profile 重新移到它上面 |
| 插件 | 应用内：市场页 |
| harness 单独升级 | 关闭：`market` 的 `harness_updates` 为 `false`，市场页不提示，升级接口拒绝 |

| 新版本的检查（`update.js`） | 契约 |
|---|---|
| 时机 | 界面加载之后；只在打包后的应用里 |
| 来源 | `https://api.github.com/repos/<updateRepo>/releases`；`PYH_DESKTOP_RELEASES_URL` 可换 |
| 候选 | 非草稿、带本构建可装的资产（macOS：`-mac-<架构>.dmg`；Windows：`-win-<架构>.exe`）的 Release；当前是正式版时不含 pre-release |
| 版本 | 标签 `v<harness 版本>` 换成语义化版本后比较，取最高的；比当前新才算 |
| 有新版本 | 对话框：前往下载（在系统浏览器打开该 Release 的页面）、以后再说 |
| 读取失败 | 记入日志，不提示 |
| 安装 | 用户下载安装包并安装；没有原地安装 |

| 换壳之后的首次启动 | 契约 |
|---|---|
| 运行时 | `STAMP` 不同：整体替换 |
| profile 的 harness | 声明的版本与随包的不同：`pyh upgrade` 到随包的版本；先只用随包的 wheel（不联网），不够时（装过索引上的插件）再联网 |
| 升级被拒绝（预检失败） | profile 保持原样，照常以原版本启动 |
| 已是随包的版本 | 不运行升级 |

## 构建

```bash
bun install                                                   # desktop/：electron、electron-builder
uv run python scripts/desktop_runtime.py desktop/build/runtime
bun run --bun dist                                            # desktop/
```

`dist` 构建当前平台的安装包；运行时也取自当前平台，所以每个平台在自己的机器上构建。

| 平台 | 产物 | 解包后的应用 |
|---|---|---|
| macOS arm64 | `PyxisHarness-<版本>-mac-arm64.dmg` | `dist/mac-arm64/PyxisHarness.app` |
| Windows x64 | `PyxisHarness-Setup-<版本>-win-x64.exe`：NSIS，可选安装目录，建桌面快捷方式；安装页显示步骤列表，每个阶段一行说明（`resources/installer.nsh`） | `dist/win-unpacked/PyxisHarness.exe` |

`scripts/desktop_probe.py <应用的可执行文件>`：以探测模式启动打好的应用一次；harness 启动、界面加载、bun 是应用所带的那份，并且切到另一个工作台、在自带引擎上跑完一轮、切回来原页面还在，则通过；否则打印原因与各工作台日志的末尾并以 1 退出。

打标签发布时由 `.github/workflows/release.yml` 的 `desktop` 任务在两个平台上各执行这三步，用 `desktop_probe.py` 启动打好的应用，再把安装包附到该标签的 GitHub Release。

| 产物 | 内容 |
|---|---|
| `desktop/dist/mac-arm64/PyxisHarness.app` | 421 MB：Electron 框架 238 MB，运行时 183 MB |
| `desktop/dist/PyxisHarness-<版本>-mac-arm64.dmg` | 234 MB |

| 项 | 契约 |
|---|---|
| 工具 | bun 运行 `electron-builder`；Electron 取自 `electron-builder` 的缓存，缺少时下载 |
| 图标 | `resources/icon.png`；`electron-builder` 由它生成各尺寸 |
| 签名 | ad-hoc（`mac.identity: "-"`）；`codesign --verify --deep --strict` 通过 |
| 权限（macOS） | `resources/entitlements.mac.plist`：JIT、未签名的可执行内存、关闭库校验、音频输入；`Info.plist` 的 `NSMicrophoneUsageDescription`：语音模式或语音助手首次用到麦克风时，系统据此询问权限 |
| Gatekeeper | 未公证：下载得到的副本首次打开被拦截，需在「系统设置 → 隐私与安全性」里放行 |
| 应用内的源码 | `main.js`、`preload.js`、`update.js`、`probe.js`、`splash.html`，打成 asar |

## 目录选择

harness 选择目录（工作区、本地 bundle）时打开的是应用自己的系统对话框，挂在应用窗口上。

| 环节 | 契约 |
|---|---|
| harness 一侧 | `workspace` 的 `picker_command`：运行时的 Python 执行一段脚本，`POST` 应用的端点，把应答打印出来 |
| 应用一侧 | `http://127.0.0.1:<端口>/<随机路径>`：`dialog.showOpenDialog`（选目录、可新建）；应答为所选目录，取消为空 |
| 端点 | 只监听回环地址；路径是这次运行的随机值，只经 patch 交给 harness |
| 代理 | 脚本不走环境变量与系统的代理 |
| 探测模式 | 不弹对话框，应答探测目录 |

## 窗口

| 项 | 契约 |
|---|---|
| 边框 | 没有标题栏，页面顶到窗口上沿；系统的窗口按钮与页面的第一行同在一行（Web UI 的「宿主窗口」契约） |
| macOS | `titleBarStyle: hiddenInset`；红绿灯在侧栏的第一行（高 52px）里垂直居中，与折叠按钮同行；标志与名称在下一行；侧栏收起后整列隐藏，红绿灯之后是「展开侧栏」「新会话」两个按钮 |
| Windows | `titleBarStyle: hidden` 加 `titleBarOverlay`：右上角，高 32px，底色取页面顶边的颜色，按钮符号按底色深浅取浅色或深色 |
| Linux | 系统自己的标题栏 |
| 颜色 | 页面加载后与主题变化时，`preload.js` 报告页面顶边的颜色；窗口背景与 Windows 的按钮底色随之更新 |
| 全屏 | 进入、退出时通知页面：全屏时页面不再让位 |
| 启动页、失败页 | 整页可拖动窗口；失败页的文字可选中 |
| `webPreferences` | `contextIsolation`、`sandbox` 开，`nodeIntegration` 关；`preload.js` |
| `plugins: true` | Chromium 自带的 PDF 查看器：文件预览用它显示 PDF |
| harness 的页面 | 留在窗口里 |
| 刷新页面 | 窗口没有地址栏与刷新按钮：由页面自己提供（Web UI 的「刷新页面」契约） |
| 其他 http(s) 地址 | 交给系统浏览器；窗口不导航 |

## 退出

后端的标准输入是一根管道，写端在应用手里（启动器的 `lifeline`）：写端一关，后端自行停止。

| 情形 | 契约 |
|---|---|
| 退出应用（`before-quit`） | 关闭写端，等后端结束，再退出应用 |
| 应用进程被强行结束、崩溃 | 写端随进程关闭：后端同样停止，不留在后台 |
| POSIX 上另外 | 向后端的进程组发 `SIGTERM`；`STOP_TIMEOUT_MS` 后仍在则 `SIGKILL` |
| Windows 上 | `STOP_TIMEOUT_MS` 后仍在：`taskkill /T /F` 结束它的进程树 |

## 探测模式

`PYH_DESKTOP_PROBE=<目录>`：从 `web` 工作台启动，在它的页面里运行 `probe.js` 的检查，再切到另一个工作台检查并切回，把结果写进该目录，然后退出。

| 产物 | 内容 |
|---|---|
| `probe.json` | 页面标题、`/api/health`、客户端模块数、PDF 查看器是否可用、两个预览 frame 是否加载、导出一份 PDF 的状态与耗时 |
| `probe.json` 的 `harness`、`update` | `/api/market/harness` 的应答；`update.js` 查到的新版本（`{version, page}` 或 `null`） |
| `probe.json` 的 `bun` | `/api/config-center/environment` 的应答：bun 的状态、版本、路径 |
| `probe.json` 的 `window` | 页面上的宿主窗口标记；标志行、标志、名称、折叠按钮的位置，名称是否放得下，拖动区域；侧边栏收起后标志行、标志与中间栏的位置 |
| `probe.json` 的 `pick` | `POST /api/workspaces/pick` 的应答：经应用的端点选到的目录 |
| `probe.json` 的 `workbenches` | `listed`：页面得到的工作台列表；`shown`、`back`：切过去与切回后各视图是否可见；`page`：另一个工作台的 `/api/health`、引擎列表、侧栏切换的状态、在自带引擎上一轮的结果；`kept`：切回后是不是离开时的那一页 |
| `acp.png` | 另一个工作台加载后的视图 |
| `ui.png` | 加载后的窗口；屏幕未点亮（锁屏、无显示器）时没有，原因记在 `probe.json` 的 `pictures`，不影响检查结果 |
| `previews.png` | 沙箱 frame 里的 HTML 预览与 PDF 查看器，按 Web UI 嵌入它们的方式 |
| `user-data/` | 这次运行的 `userData` |

| 探测模式下 | 契约 |
|---|---|
| Chromium | 使用 mock keychain |
| 后端 | harness home 为 `<目录>/pyh-home`，用户目录为 `<目录>/home` |

```bash
PYH_DESKTOP_PROBE=/path/to/out PYH_DESKTOP_PYH=/path/to/pyh electron desktop
PYH_DESKTOP_PROBE=/path/to/out desktop/dist/mac-arm64/PyxisHarness.app/Contents/MacOS/PyxisHarness
```
