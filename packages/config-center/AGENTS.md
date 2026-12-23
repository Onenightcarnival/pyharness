# pyxis-harness-config-center

配置中心：MCP 页、用户技能、bun 的状态。

| 项 | 值 |
|---|---|
| 条目 | `config-center`（`base` bundle） |
| 服务 | `ConfigCenterService`，`ctx.configCenter` |
| 注入 | `http`、`webui`；`mcp`、`agentLoop`（可选）。不依赖任何引擎：`base` 与 `acp` 两个 bundle 都挂它 |
| 路由前缀 | `/api/config-center` |
| 数据根 | `<profile data>/toolkit/` |

## 文件

| 文件 | 内容 |
|---|---|
| `__init__.py` | 导出 |
| `service.py` | `ConfigCenterService`、`Config`、路由 |
| `skills.py` | `SkillStore`：用户技能 |
| `environment.py` | `BunManager`：bun 的状态与安装 |
| `client.js` | 浏览器模块 |

## 服务

| 成员 | 契约 |
|---|---|
| `skills` | `SkillStore`：`toolkit/skills/` 与 `toolkit/disabled-skills/` |
| `bun` | `BunManager`：harness home 下固定版本的 bun（`pyxis_harness_bun`） |

| 配置 | 含义 | 默认 |
|---|---|---|
| `skills_presets` | 能看到用户技能的 agent 预设 | 全部 |

## 路由

| 路径 | 方法 | 作用 |
|---|---|---|
| `mcp` | GET | 服务器列表、连接状态、启动等待秒数 |
| `mcp/test` | POST | 连接一份服务器配置，列出它的工具 |
| `mcp/timeout` | PUT | 启动等待秒数 |
| `mcp/credentials` | PUT、DELETE | 凭据值 |
| `skills` | GET、POST、DELETE | 列表、启停、删除 |
| `skills/detail` | GET | 一个技能的信息与文件树 |
| `skills/file` | GET | 一个技能里的文件 |
| `skills/install` | POST | ZIP 安装 |
| `skills/open` | POST | 在系统文件管理器中打开目录 |
| `environment` | GET、POST | bun 状态、安装 |

MCP 服务器列表的保存：`ctx.mcp` 的 `PUT /api/settings/mcp`；何时生效由它决定（`applied`）：连着工具的注册表在重启后生效，只存数据的即刻生效。连接测试中的掩码值：`ctx.mcp.restore`。

### `mcp/credentials`

| 请求 | 契约 |
|---|---|
| `PUT` `{reference, value}` | 值存入 profile 凭据库；名称或值非法 → 400 |
| `DELETE ?reference=` | 删除已存的值 |
| 应答 | `{credential: {reference, configured, source}, application}` |

| `application` | 条件 |
|---|---|
| `ctx.mcp.applied(None, …)` 的返回 | 凭据库有变化，且被启用的 MCP 服务器引用：连着工具的注册表 `restart-scheduled`（受托管）或 `saved-restart-required`；只存数据的 `saved` |
| `saved` | 其余情况 |

## 用户技能（`skills.py`）

| 目录 | 状态 |
|---|---|
| `<profile data>/toolkit/skills/<name>/SKILL.md` | 启用；有 `ctx.agentLoop` 时挂载给 agent：`/skills/user/`；没有时由 `pyxis-harness-acp-config` 复制给各引擎 |
| `<profile data>/toolkit/disabled-skills/` | 停用；保留，不挂载 |

| 操作 | 方式 |
|---|---|
| 启用、停用 | 在两个目录之间移动技能目录 |
| 安装 | ZIP |
| 删除、读文件 | 按技能名 |
| 列表 | 含 `SKILL.md` 的目录 |

| 技能名 | 规则 |
|---|---|
| 形式 | 一个可见、可移植的路径段 |
| 长度 | 至多 128 个字符 |

| ZIP 安装 | 规则 |
|---|---|
| 解压 | 每个条目保留路径与字节；不读取文件内容 |
| 安装单元 | 每个顶层条目一个，以条目名命名；同名的已有条目整体替换 |
| 顶层 `.md` | 存为 `<name>/SKILL.md` |
| 可执行位 | 归档记录了才设置（Unix 或 macOS 主机写出的归档） |
| `__MACOSX` | 不解压 |
| 上限 | 归档 32 MB；解压后 100 MB、4000 个条目 |

## bun（`environment.py`）

bun 由 `pyxis-harness-bun` 固定版本、下载、校验，启动器在每一代启动前确保它就位；`BunManager` 给出它的状态，并在未安装时重新安装。

| 项 | 契约 |
|---|---|
| 位置 | `<harness home>/bun/`；同一个 home 下的全部 profile 共用 |
| 版本 | `pyxis_harness_bun.VERSION` |
| 使用方 | 命令为裸 `bun` / `bunx` 的 MCP 服务器：`pyxis_harness_mcp.connection_of` |
| `PATH` | 不改动 |

| `status()` 的键 | 含义 |
|---|---|
| `state` | `ready`、`downloading`、`error`、`missing`、`unsupported` |
| `ready`、`supported` | 已安装；本机有构建或已安装 |
| `target` | 本机的构建；没有时 `null` |
| `recommendedVersion` | 固定的版本 |
| `path`、`dataDirectory` | 可执行文件（未安装时 `null`）；`<harness home>/bun` |
| `version` | 已安装时：可执行文件报告的版本 |
| `progress` | 下载中：百分比；源未给出长度时 `null` |
| `error` | 上一次安装失败的原因 |

## 浏览器模块（`client.js`）

| 位置 | 内容 |
|---|---|
| 左侧栏「MCP」页 | 服务器、编辑器、凭据、连接测试、启动等待 |
| 左侧栏「技能」页 | 用户技能、ZIP 安装、文件 |
| 设置 →「环境依赖」 | bun 的状态；未安装时的安装按钮 |
