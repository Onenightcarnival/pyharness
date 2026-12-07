# pyxis-harness-bun

PyxisHarness 的 bun：固定一个版本，首次使用时从 npm 源下载、校验、放进 harness home。

| 项 | 值 |
|---|---|
| 分发包 | `pyxis-harness-bun`；一个通用 wheel，不含 bun 的可执行文件 |
| 模块 | `pyxis_harness_bun` |
| 版本 | 与它固定的 bun 版本相同；不随其他发行包变动 |
| 依赖 | 无；只用标准库 |
| 命令 | `python -m pyxis_harness_bun <bun 的参数>` |
| 插件 entry point | 无 |

## 文件

| 文件 | 内容 |
|---|---|
| `__init__.py` | 公开名称 |
| `runtime.py` | 平台对应的构建、下载、校验、安装、查找 |
| `__main__.py` | 以本进程的参数运行 bun |
| `config.toml` | bun 版本、npm 源、各平台的包名与校验值、上限 |

## 位置

| 路径 | 内容 |
|---|---|
| `<harness home>/bun/<版本>/bin/bun` | 安装的 bun；Windows 上是 `bun.exe` |
| `<harness home>/bun/install/` | bun 自己的状态：包缓存（`cache/`）、全局安装 |
| `<harness home>/bun/tools/` | 内核按锁文件安装的 JavaScript 工具：见 `pyxis-harness-core` 的「JavaScript 工具」 |

harness home：`$PYH_HOME`，默认 `~/.pyharness`。同一个 home 下的全部 profile 共用。

## 接口

| 名称 | 结果 |
|---|---|
| `VERSION` | 固定的 bun 版本 |
| `TARGETS` | 全部受支持的构建：`Target(system, machines, libc, name, integrity)` |
| `target()` | 本机对应的构建；没有时 `None` |
| `registry()` | 使用的 npm 源 |
| `find(home=None)` | 可运行的 bun；未安装时 `None` |
| `ensure(home=None, progress=None)` | 可运行的 bun；未安装时先安装；失败抛 `BunError` |
| `reported(exe)` | `exe --version` 的输出；以非零退出时为空 |
| `environment(home=None)` | bun 进程的环境变量：`BUN_INSTALL`、`BUN_INSTALL_CACHE_DIR`、`NO_UPDATE_NOTIFIER` |
| `command(name, home=None)` | `bun` → `[<bun>]`；`bunx` → `[<bun>, "x"]`；其他名称或未安装时 `None` |
| `bun_home(home=None)`、`install_root(home=None)` | `<harness home>/bun`、`<harness home>/bun/<版本>` |

## 安装（`ensure`）

| 步骤 | 内容 | 不成立时 |
|---|---|---|
| 1. 构建 | `sys.platform`、`platform.machine()`、Linux 的 libc → `TARGETS` 的一行 | `BunError`：本机没有构建 |
| 2. 下载 | `<npm 源>/@oven/bun-<构建>/-/bun-<构建>-<版本>.tgz` | `BunError`：源无应答，或超过 `DOWNLOAD_BYTES` |
| 3. 校验 | 归档的 sha512 等于 `config.toml` 里该构建的 `integrity`（npm 发布的值） | `BunError` |
| 4. 解包 | 取归档里的 `bun` / `bun.exe`，放进同一目录下的临时目录 | `BunError`：归档里没有 |
| 5. 运行 | `bun --version` 输出 `VERSION` | `BunError` |
| 6. 就位 | 临时目录改名为 `<版本>`；另一个进程已先完成时保留它的 | `BunError`：未能就位 |

目录要么完整出现，要么不出现。

## 环境变量

| 变量 | 作用 |
|---|---|
| `PYH_HOME` | harness home |
| `PYH_BUN` | 一个已有的 bun 可执行文件；存在时直接用它，不下载 |
| `NPM_CONFIG_REGISTRY` | npm 源；未设置时 `https://registry.npmjs.org` |

## 构建（`config.toml` 的 `TARGETS`）

| 系统 | 机器 | libc | 构建 |
|---|---|---|---|
| macOS | arm64 | | `darwin-aarch64` |
| macOS | x86_64 | | `darwin-x64` |
| Linux | x86_64 | glibc | `linux-x64` |
| Linux | aarch64 | glibc | `linux-aarch64` |
| Linux | x86_64 | musl | `linux-x64-musl` |
| Linux | aarch64 | musl | `linux-aarch64-musl` |
| Windows | x86_64 | | `windows-x64` |
| Windows | arm64 | | `windows-aarch64` |

## 换 bun 版本

| 步骤 | 做法 |
|---|---|
| 1 | `config.toml` 的 `VERSION` 与 `pyproject.toml` 的 `version` 改成新版本 |
| 2 | 每个构建的 `integrity` 改成 `https://registry.npmjs.org/@oven/bun-<构建>/<版本>` 的 `dist.integrity` |
| 3 | 依赖它的发行包里的 `pyxis-harness-bun==<版本>` 随之更新；`uv lock` |

不变量：`tests/test_bun.py`、`tests/test_release.py`。
