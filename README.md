# PyxisHarness

一切皆插件的 agent harness，Python 实现；架构对照 [DeepSeek Harness (dsh)](https://github.com/deepseek-ai/deepseek-harness)。

| 层 | 实现 |
|---|---|
| 内核 | `pyxis-harness-core`：服务容器、类型化事件、分层组合、Loader、supervisor |
| agent loop | deepagents；插件，可替换 |
| 持久化 | LangGraph checkpointer + store：SQLite 或 Postgres；插件，patch 切换。临时会话：进程内存 |
| HTTP | FastAPI + uvicorn；插件 |
| 变更生效 | 新一代 worker 进程：预检、回滚、会话续跑 |
| 版本与回滚 | profile 是一个 uv 项目：harness 与插件由同一份 `uv.lock` 记录，启动失败时一起回到上一次能启动的状态 |

```
┌────────────────────── launcher: pyh · uv · supervisor ───────────────────────┐
│ profile: a uv project · pyproject.toml → uv.lock → envs/<key>                │
│ exit 75 → next generation · boot failure → last-known-good, start again      │
└───────────────┬──────────────────────────────────────────────────────────────┘
                │ spawn: the interpreter of the environment of uv.lock
┌───────────────▼──────────────────── worker (generation N) ───────────────────┐
│ compose: bundles → profile patch → home patch → --patch                      │
│ Loader: start by inject · missing service → PENDING · error → FAILED         │
│ app/ready → app/serve → commit → app/started                                 │
│                                                                              │
│ ctx.llm  ctx.tools  ctx.prompt  ctx.checkpointer  ctx.store  ctx.backend     │
│ ctx.agentLoop  ctx.agents  ctx.http        provided by plugins, keyed lookup │
└──────────────────────────────────────────────────────────────────────────────┘
```

## 快速开始

| 方式 | 依赖 |
|---|---|
| 发布版 | uv；Python 3.12 及以上（uv 可代为安装）；PyPI 上为预发布版本，`uv add` 直接取最新的一个；首次运行联网下载 harness |
| 源码 | Python 3.12（`.python-version`）、uv |

| 平台 | agent 的 shell 工具 | 终端标签页 | `pyh restart` |
|---|---|---|---|
| macOS、Linux | `bash` | 有 | 有 |
| Windows | `pwsh`：PowerShell 7，否则系统自带的 Windows PowerShell 5.1 | 无 | 无 |

发布版：

```bash
uv init --python 3.12 my-harness && cd my-harness
uv add pyxis-harness-launcher
uv run pyh init             # profile: ~/.pyharness/profiles/web；首次：把 harness 装进 profile 的环境
uv run pyh run              # supervisor + worker: http://127.0.0.1:8765
```

下文的 `pyh` 在该项目里写作 `uv run pyh`。

| 安装 | 内容 | 版本 |
|---|---|---|
| 启动器（`pyxis-harness-launcher`） | `pyh`、uv、supervisor；是该项目的依赖 | 项目的 `uv.lock` |
| profile 的环境（`~/.pyharness/profiles/<name>/envs/`） | harness（`pyxis-harness`）与装进 profile 的包 | profile 的 `uv.lock`；`pyh upgrade` 更换 |
| bun（`~/.pyharness/bun/`） | JavaScript 的运行时与工具：首次启动时从 npm 源下载并校验 | `pyxis-harness-bun` 固定 |

源码：

```bash
uv sync
uv run pyh init
uv run pyh run
```

源码检出里的启动器把 profile 的 harness 指向该检出目录（可编辑安装）：改源码后重启即生效。

默认工作区：`~/Documents/pyharness/<profile>/default-workspace/`；每个会话可另选目录。

默认模型：`echo:echo`，无需凭据。真实模型：

```bash
export DEEPSEEK_API_KEY=...         # 预置提供方 openai、anthropic、deepseek、google_genai、openrouter 的集成包随 pyxis-harness-llm 安装
export PYH_MODEL=deepseek:deepseek-chat
pyh run
```

`PYH_MODEL`：`init_chat_model` 可识别的任意 `provider:model`。

也可在 Web 界面左下角「设置 → 模型」里添加提供方：预置提供方（OpenAI、Anthropic、DeepSeek、Google Gemini、OpenRouter）或自定义 OpenAI / Anthropic 兼容端点；获取模型列表、测试连接、应用即生效，无需重启。每个会话可在输入框的模型菜单里切换模型。路由配置写入 profile 补丁的 `llm` 条目（`providers.<route>`，模型规格为 `route:model`），优先于 `PYH_MODEL`；API Key 存入 `~/.pyharness/profiles/web/credentials.yaml`，配置只记录引用名（环境变量同名时优先）。

## 命令

| 命令 | 效果 |
|---|---|
| `pyh init [--template web\|creator\|empty]` | 创建 profile；`creator`：新会话默认使用「创造」预设，agent 获得插件编写 skills |
| `pyh run [--patch FILE] [--no-supervisor]` | 运行 profile |
| `pyh upgrade [--to VERSION]` | 把 profile 的 harness 换到启动器的版本或指定版本：锁定、构建新环境、预检，失败即恢复 |
| `pyh dump-config` | 组合后的配置树；每个条目标注来源层 |
| `pyh preflight [-v]` | 独立进程启动当前配置，输出报告 |
| `pyh exec "<prompt>" [--mode ID] [--approvals stop\|reject]` | 无 HTTP 运行一轮；`http` 停用，`api`、`web-ui` 为 `PENDING`。需要审批的工具调用：`stop`（默认）以退出码 2 结束，`reject` 拒绝后继续 |
| `pyh acp [--data DIR]` | profile 的自有引擎作为 ACP 智能体，经标准输入输出服务一个客户端；HTTP 不监听 |
| `pyh plugin list` | 条目与状态 |
| `pyh plugin install <dir>` / `uninstall <bundle>` | 安装 / 卸载 bundle；预检，失败即恢复 |
| `pyh plugin enable <id>` / `disable <id>` | 启用 / 停用条目 |
| `pyh plugin enable-bundle <bundle>` / `disable-bundle <bundle>` | 启用 / 停用 bundle |
| `pyh restart` | 运行中的 supervisor 重启 worker（SIGHUP；POSIX） |

## 环境变量

| 变量 | 默认 | 作用 |
|---|---|---|
| `PYH_HOME` | `~/.pyharness` | harness home |
| `PYH_PROFILE` | `web` | profile 名 |
| `PYH_MODEL` | `echo:echo` | 默认模型 |
| `PYH_HOST` | `127.0.0.1` | HTTP 地址 |
| `PYH_PORT` | `8765` | HTTP 端口 |
| `PYH_LOG_LEVEL` | `INFO` | 日志级别 |
| `PYH_POSTGRES_DSN` | — | `examples/patches/postgres.yaml` 的连接串 |

## 文档

| 文档 | 内容 |
|---|---|
| [manual/quick-start.md](manual/quick-start.md) | 图文快速上手：从启动到第一个自定义插件 |
| [docs/architecture.md](docs/architecture.md) | 内核：插件、Context、事件、Loader、组合 |
| [docs/plugins.md](docs/plugins.md) | 内核插件、事件清单、扩展方式、第三方 bundle |
| [docs/lifecycle.md](docs/lifecycle.md) | 代、重启、supervisor、预检、变更事务、续跑 |
| [docs/self-extension.md](docs/self-extension.md) | agent 自扩展流程、工具、审批边界 |
| [docs/web-ui.md](docs/web-ui.md) | Web 界面、HTTP API |
| [docs/dsh-comparison.md](docs/dsh-comparison.md) | 与 dsh 的对照 |
| [docs/packages.html](docs/packages.html) | 包的目标划分（草案）：底座、三个应用、各包的归属 |
| [CONTRIBUTING.md](CONTRIBUTING.md) | 开发环境、目录、测试、发布、提交 |
| [AGENTS.md](AGENTS.md) | 代码、文档、注释的统一风格要求 |

## 许可证

MIT，见 [LICENSE](LICENSE)。
