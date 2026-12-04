# pyxis-harness-desktop

桌面壳：Electron 主进程启动 harness，在窗口里显示它的 Web UI。

| 项 | 值 |
|---|---|
| 运行时 | Electron 44（Chromium 152）；主进程为无构建步骤的 CommonJS |
| 后端 | `pyh run`：一个子进程，自成进程组 |
| 安装包 | macOS arm64 的 DMG；ad-hoc 签名，未公证 |
| 版本 | 与 harness 相同，写成语义化版本；`scripts/set_version.py` 设置 |
| 状态 | 没有托盘、菜单；壳自身不自动更新；Windows 与 Linux 未构建 |

## 文件

| 文件 | 内容 |
|---|---|
| `main.js` | 单实例、端口、后端的启动与结束、窗口、失败页 |
| `splash.html` | 启动页 |
| `probe.js` | 探测模式下在窗口里运行的检查 |
| `resources/icon.svg`、`resources/icon.png` | 应用图标：源文件与 1024 像素的渲染结果 |
| `icon.js` | 把 `icon.svg` 渲染成 `icon.png`：`bun run --bun icon` |
| `package.json` | 应用清单；`electron` 与 `electron-builder` 的版本；`build`：打包配置 |
| `bun.lock` | 构建工具的锁文件 |

## 启动

| 步骤 | 契约 |
|---|---|
| 单实例 | 持有实例锁的进程启动后端；再次启动把已有窗口带到前面 |
| 端口 | 两个空闲的回环端口：`http`、`gateway` |
| patch | `<userData>/desktop.patch.yaml`：把端口写进这两个条目的配置；作为最后一层传给 `pyh run --patch` |
| 后端 | `pyh run --patch <patch>`；输出写入 `<userData>/logs/backend.log` |
| 就绪 | `GET /api/health` 应答 200；至多等 `BOOT_TIMEOUT_MS`（首次启动要构建 profile 的环境） |
| 窗口 | 先显示 `splash.html`，就绪后加载 `http://127.0.0.1:<http 端口>` |
| 启动失败 | 后端先退出或超时：窗口显示原因、日志路径与日志末尾 |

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
| `wheels/` | harness 的全部发行包与锁定的第三方包：`scripts/desktop_wheelhouse.py` | 90 MB，146 个 |
| `STAMP` | 这份运行时的标识：启动器版本、Python 版本、全部 wheel 内容的哈希 | |

| 安装 | 契约 |
|---|---|
| 位置 | `<userData>/runtime`：路径不随应用移动而变 |
| 时机 | 启动后端之前；`STAMP` 与应用所带的不同时整体替换 |
| 原因 | profile 的环境与锁文件记录运行时的路径；应用会从磁盘映像移到 `/Applications`，未公证的应用还会被 macOS 放到随机路径下运行 |
| 方式 | 复制到 `runtime.new` 再改名；APFS 上为克隆 |

| 给启动器的环境变量 | 作用 |
|---|---|
| `UV_FIND_LINKS=<运行时>/wheels` | uv 先离线解析与安装，wheel 目录里有的不问索引；没有的（之后装的插件）才联网 |
| `UV_PYTHON_DOWNLOADS=never` | uv 不下载 Python |

| 项 | 契约 |
|---|---|
| 首次启动 | `pyh run` 创建 profile，按 wheel 目录锁定并构建它的环境（326 MB）；不联网、不依赖已有的 uv 缓存 |
| 其他平台的包 | 锁定是跨平台的：只在其他平台安装的包（`pywin32`）也带一个 wheel，供读取元数据 |
| harness home | 与命令行相同：`$PYH_HOME`，默认 `~/.pyharness` |

## 更新

| 部分 | 更新方式 |
|---|---|
| harness、插件 | 应用内：市场页的提示与「升级」按钮（`pyxis-harness-market`）；uv 构建新环境，预检通过后重启。不改动应用包，与签名无关 |
| 运行时（Python、启动器、随包的 wheel） | 随壳：应用带来的 `STAMP` 不同时替换 |
| 壳（Electron、`main.js`） | 安装新的 DMG；没有自动更新 |

| 情形 | 契约 |
|---|---|
| profile 的 harness 比随包的新（应用内升级过） | 照常运行；运行时不动它 |
| 换了更新的壳，profile 的 harness 较旧 | 照常运行旧版本；升级仍由应用内发起 |

## 构建

```bash
bun install                                                   # desktop/：electron、electron-builder
uv run python scripts/desktop_runtime.py desktop/build/runtime
bun run --bun dist                                            # desktop/
```

| 产物 | 内容 |
|---|---|
| `desktop/dist/mac-arm64/PyxisHarness.app` | 421 MB：Electron 框架 238 MB，运行时 183 MB |
| `desktop/dist/PyxisHarness-<版本>-mac-arm64.dmg` | 234 MB |

| 项 | 契约 |
|---|---|
| 工具 | bun 运行 `electron-builder`；Electron 取自 `electron-builder` 的缓存，缺少时下载 |
| 图标 | `resources/icon.png`；`electron-builder` 由它生成各尺寸 |
| 签名 | ad-hoc（`mac.identity: "-"`）；`codesign --verify --deep --strict` 通过 |
| Gatekeeper | 未公证：下载得到的副本首次打开被拦截，需在「系统设置 → 隐私与安全性」里放行 |
| 应用内的源码 | `main.js`、`probe.js`、`splash.html`，打成 asar |

## 窗口

| 项 | 契约 |
|---|---|
| `webPreferences` | `contextIsolation`、`sandbox` 开，`nodeIntegration` 关；没有 preload |
| `plugins: true` | Chromium 自带的 PDF 查看器：文件预览用它显示 PDF |
| harness 的页面 | 留在窗口里 |
| 其他 http(s) 地址 | 交给系统浏览器；窗口不导航 |

## 退出

| 步骤 | 契约 |
|---|---|
| `before-quit` | 先结束后端，再退出应用 |
| 结束后端 | 向它的进程组发 `SIGTERM`；`STOP_TIMEOUT_MS` 后仍在则 `SIGKILL` |
| Windows | 只结束 `pyh` 进程；未验证 |

## 探测模式

`PYH_DESKTOP_PROBE=<目录>`：启动后在窗口里运行 `probe.js` 的检查，把结果写进该目录，然后退出。

| 产物 | 内容 |
|---|---|
| `probe.json` | 页面标题、`/api/health`、客户端模块数、PDF 查看器是否可用、两个预览 frame 是否加载、导出一份 PDF 的状态与耗时 |
| `probe.json` 的 `upgrade` | 设了 `PYH_DESKTOP_PROBE_UPGRADE` 时：索引上的最新版本、升级的应答、重启后的代数与版本 |
| `ui.png` | 加载后的窗口 |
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
