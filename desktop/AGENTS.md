# pyxis-harness-desktop

桌面壳：Electron 主进程启动 harness，在窗口里显示它的 Web UI。

| 项 | 值 |
|---|---|
| 运行时 | Electron 44（Chromium 152）；主进程为无构建步骤的 CommonJS |
| 后端 | `pyh run`：一个子进程，自成进程组 |
| 状态 | 最小可运行的壳：没有安装包、更新、托盘、菜单 |

## 文件

| 文件 | 内容 |
|---|---|
| `main.js` | 单实例、端口、后端的启动与结束、窗口、失败页 |
| `splash.html` | 启动页 |
| `probe.js` | 探测模式下在窗口里运行的检查 |
| `package.json` | 应用清单；`electron` 的版本 |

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

| `pyh` 命令的来源 | 条件 |
|---|---|
| `PYH_DESKTOP_PYH` | 已设置 |
| `<resources>/runtime/bin/pyh` | 存在：随应用分发的运行时 |
| `PATH` 上的 `pyh` | 其余情况 |

## 随应用分发的运行时

| 部分 | 内容 | 大小（macOS arm64） |
|---|---|---|
| Python | 3.12 | 72 MB |
| 启动器的环境 | `pyxis-harness-launcher` 与 `uv`；提供 `pyh` | 28 MB |
| wheel 目录 | harness 的全部发行包与锁定的第三方包：`scripts/desktop_wheelhouse.py <目录>` | 91 MB，146 个 |

| 环境变量（给 `pyh` 的进程） | 作用 |
|---|---|
| `UV_FIND_LINKS=<wheel 目录>`、`UV_NO_INDEX=1`、`UV_OFFLINE=1` | uv 只从 wheel 目录解析与安装 |
| `UV_PYTHON_DOWNLOADS=never` | uv 不下载 Python |

| 项 | 契约 |
|---|---|
| 首次启动 | `pyh run` 创建 profile，按 wheel 目录锁定并构建它的环境（326 MB），不联网、不依赖已有的 uv 缓存 |
| 其他平台的包 | 锁定是跨平台的：只在其他平台安装的包（`pywin32`）也带一个 wheel，供读取元数据 |
| 之后的安装、升级、回滚 | harness 自己的机制；联网时去掉上面的离线变量 |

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
| `ui.png` | 加载后的窗口 |
| `previews.png` | 沙箱 frame 里的 HTML 预览与 PDF 查看器，按 Web UI 嵌入它们的方式 |
| `user-data/` | 这次运行的 `userData` |

探测模式下 Chromium 使用 mock keychain。

```bash
PYH_DESKTOP_PROBE=/path/to/out PYH_DESKTOP_PYH=/path/to/pyh electron desktop
```
