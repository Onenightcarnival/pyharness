# 参与开发

## 环境

Python 3.12（`.python-version`）与 uv；JavaScript 与 bun。

```bash
uv sync                         # workspace 与 dev 依赖组
uv run pytest -q                # 全部测试
uv run ruff format .            # 格式化
uv run ruff check --fix .       # lint；规则见 pyproject.toml [tool.ruff]
uv run ty check                 # 类型检查；配置见 pyproject.toml [tool.ty]
bun install                     # JavaScript 的工具：Biome、TypeScript（package.json，bun.lock）
bun run fix                     # JavaScript：格式化，并应用安全的修正；规则见 biome.json
bun run check                   # JavaScript：格式与 lint，只检查
bun run types                   # JavaScript：类型检查；配置见 jsconfig.json
bun run test                    # JavaScript：单元测试（tests/js）
uv run python scripts/gen_packages.py   # 新增或改动插件包后：重新生成 skills 的包清单
uv run python scripts/set_version.py X  # 发布前：全部发行包改为版本 X
uv run python scripts/format_pyproject.py  # 改动 pyproject.toml 的依赖后：依赖列表写成每行一项
uv run python scripts/page_smoke.py URL # 改动页面后：在无头浏览器里走一遍运行中实例的页面（实例需有可用模型）
```

| 测试 | 条件 |
|---|---|
| `tests/test_postgres.py` | `PYH_TEST_POSTGRES_DSN` 指向可写的 UTF8 数据库；未设置时跳过 |
| `tests/test_live.py`、`tests/test_supervisor.py` | 真实子进程；本机空闲端口 |
| `tests/test_terminal.py` | 本机的 shell：bash；Windows 上为 PowerShell |

```bash
PYH_TEST_POSTGRES_DSN=postgresql://user@127.0.0.1:5432/pyh_test uv run pytest -q tests/test_postgres.py
```

## 类型检查

| 项 | 内容 |
|---|---|
| 工具 | ty；配置在 `pyproject.toml` 的 `[tool.ty]` |
| 范围 | 整个仓库；诊断为零 |
| 平台 | `python-platform = "all"`：Windows 与 POSIX 的代码在任一平台上都检查 |
| `tests/` | 关闭三条判空规则：`not-subscriptable`、`missing-union-attribute`、`unsupported-operator` |
| 抑制 | 写在该行的 `# ty: ignore[规则]`，仅用于第三方库的签名表达不了的写法；不用 `# type: ignore` |

## JavaScript

| 项 | 内容 |
|---|---|
| 范围 | `packages/` 与 `examples/` 下的全部 `.js`（页面模块、各插件的 `client.js`、插件模板）与 `desktop/` 的脚本；`vendor/` 除外 |
| 格式与 lint | Biome：`recommended` 规则，另加未声明的变量与未使用的导入；行宽 120，双引号 |
| 抑制 | 写在该行之上：`// biome-ignore lint/<组>/<规则>: <原因>` |
| 类型 | TypeScript 检查 JavaScript（`checkJs`，`strict` 关闭）；`desktop/` 不在其中 |
| 类型声明 | `packages/web/pyxis_harness_web_ui/types/`：`page.d.ts` 是页面对插件的接口（`ctx`、帮助函数、插槽、事件、动作、公开模块），`dom.d.ts` 是页面脚本对 DOM 的宽松约定 |
| 类型注解 | JSDoc：`/** @type {...} */`、`/** @param {...} name */` |

## 目录

| 路径 | 内容 |
|---|---|
| `packages/core` | 内核：服务容器、事件、组合、Loader、生命周期、CLI |
| `packages/*` | 发行包：一个或几个插件；每个插件一个模块、一个 entry point |
| `AGENTS.md` | 代码、文档、注释的统一风格要求 |
| `packages/*/AGENTS.md` | 发行包的设计文档；带几个插件的发行包：各插件的在其模块目录里（`packages/*/<模块>/AGENTS.md`），发行包的只列出它们。代码文件不带文件头文档 |
| `packages/*/<模块>/__init__.py` | 导入与 `__all__`；实现在具名模块中（`service.py`、`plugin.py`、`bundle.py`） |
| `packages/meta` | `pyxis-harness`：入口发行包；依赖全部插件包，带 `base` bundle |
| `packages/plugin-manager/pyxis_harness_plugin_manager/skills` | agent 可读的 skills；`references/packages.md` 由 `scripts/gen_packages.py` 生成 |
| `scripts/` | 维护脚本 |
| `package.json`、`bun.lock`、`biome.json`、`jsconfig.json` | JavaScript 的工具及其配置 |
| `desktop/` | 桌面壳（Electron）与安装包的构建；设计见 `desktop/AGENTS.md`；不属于 workspace |
| `examples/pyxis-harness-audit` | 第三方 bundle 示例；不属于 workspace |
| `examples/pyxis-harness-plain-sidebar` | 第三方 bundle 示例：占用页面的侧栏席位；不属于 workspace |
| `examples/pyxis-harness-drawer-layout` | 第三方 bundle 示例：占用页面的整体布局席位；不属于 workspace |
| `examples/patches` | patch 示例：Postgres、shell |
| `tests/` | 测试 |
| `tests/testkit` | 测试用插件 |
| `docs/` | 设计文档 |
| `manual/` | 用户手册；`images/`：界面的整页截图，1280×800，8 位调色板 PNG |
| `.github/workflows/ci.yml` | CI，Python 3.12：lint、格式、类型、全量测试；Windows 上的终端测试；Postgres 测试 |
| `.github/workflows/release.yml` | 发布：构建全部发行包与桌面包；标签触发时上传 PyPI、创建 GitHub Release 并附上它们；手动运行只构建 |

## 发布

| 项 | 内容 |
|---|---|
| 发行包 | `packages/*` 各一个；入口 `pyxis-harness`（`packages/meta`）依赖内核与全部插件：profile 的环境装的是它 |
| 启动器 | `pyxis-harness-launcher`（`packages/launcher`）：`pyh` 命令，只依赖 `uv` 与 `pyxis-harness-bun`；用户 `uv add` 的是它 |
| 工具链 | 发行包带着检查插件源码的工具：`uv`（启动器）；`ruff` 与 `ty`（内核的依赖，版本与开发依赖组一致）；bun（`pyxis-harness-bun`，首次启动时下载）；Biome 与 TypeScript（内核的 `tools/package.json`、`tools/bun.lock` 固定版本，首次检查带脚本的插件时安装） |
| JavaScript 工具的版本 | 根 `package.json` 与 `packages/core/pyxis_harness/tools/package.json` 同时改；后者的锁文件用固定版本的 bun 重写：在该目录里 `uv run python -m pyxis_harness_bun install`，只留 `package.json` 与 `bun.lock` |
| 版本 | 发行包同一个版本，互相以 `==` 锁定；`scripts/set_version.py` 一次改完并更新 `uv.lock`；`pyxis-harness-bun` 例外：版本即它固定的 bun 版本，换 bun 时才改（见 `packages/bun/AGENTS.md`），已上传的版本在发布时跳过；桌面壳的 `desktop/package.json` 随之写成语义化版本（`0.1.1.dev11` → `0.1.1-dev.11`） |
| 兼容 | 同一个次版本号之内（`0.1.x`）对插件的接口保持兼容；插件声明 `pyxis-harness-core>=0.1.0,<0.2.0`。改次版本号时：`examples/` 的声明随之更新（`tests/test_manage.py` 校验） |
| 元数据 | PyPI 页面取各包的 `AGENTS.md`；`LICENSE` 经源码包进入 wheel |
| 不变量 | `tests/test_release.py` |

| 步骤 | 做法 |
|---|---|
| 1. 定版本 | `uv run python scripts/set_version.py <version>`，单独一个提交 |
| 2. 演练 | Actions 页手动运行 `release`：构建与检查，不发布；发行包与桌面安装包作为工作流产物 |
| 3. 发布 | 推送标签 `v<version>`：`release` 校验标签与版本一致，构建、检查、上传 PyPI，再创建 GitHub Release（自动生成说明，附全部发行包；预发布版本标为 pre-release） |
| 4. 桌面包 | 同一次运行的 `desktop` 任务（macOS arm64、Windows x64）：用这个提交的 harness 组装运行时，打出安装包，启动一次打好的应用，再附到同一个 GitHub Release |

| 仓库 secret | 用途 |
|---|---|
| `PYPI_API_TOKEN` | 上传 PyPI |

本地构建与检查：

```bash
uv build --all-packages          # dist/：每个发行包一个源码包、一个 wheel
uvx twine check --strict dist/*
```

## 提交

| 规则 | 内容 |
|---|---|
| 粒度 | 一个提交一件事 |
| 说明首行 | 英文祈使句，不超过 72 个字符 |
| 提交前 | `uv run ruff format .`、`uv run ruff check .`、`uv run ty check`、`uv run pytest -q` 通过；改动 JavaScript 时 `bun run check`、`bun run types`、`bun run test` 通过；CI 检查格式、lint 与类型 |
