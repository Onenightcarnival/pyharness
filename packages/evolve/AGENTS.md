# pyxis-harness-evolve

智能体维护的技能与插件：每次改动是一个版本，先过门禁，可回滚。

| 项 | 值 |
|---|---|
| 条目 | `evolve`（`base` bundle） |
| 服务 | `EvolveService`，`ctx.evolve` |
| 注入 | `tools`、`prompt`、`agentLoop`、`agents`、`http` |
| 可选 | `webui`：浏览器模块；`workspace`：工作副本的位置；`configCenter`：用户技能目录 |
| 数据 | `<profile data>/evolve/`；`config.home` 可改 |
| 对照 | dsh-toolkit 的 `dsh-evolve` |

## 文件

| 文件 | 内容 |
|---|---|
| `__init__.py` | 导出 |
| `model.py` | 词汇：`Record`、`Managed`、`Version`、`Check`、`File`、`EvolveError`；`LIMITS` |
| `config.py` | 条目配置 |
| `config.toml` | 上限、信号的阈值 |
| `files.py` | 目录与内容互转：`read_directory`、`write_directory`、`changed_paths` |
| `repo.py` | `Repo`：内容存为 bare git 仓库里的提交 |
| `gate.py` | 门禁的检查：格式校验、是否需要批准 |
| `apply.py` | 生效：`LiveSkills`（技能目录）、`ProfileHost`（插件的安装与卸载） |
| `store.py` | `Evolve`：账本与状态机 |
| `signals.py` | `SignalLog`、`SignalFeed`：使用与信号 |
| `adopt.py` | 用户技能目录里可纳入的技能 |
| `skills.py` | `SkillRefresh`：技能清单随托管技能的变化重读 |
| `tools.py` | 六个 agent 工具 |
| `service.py` | `EvolveService`：接线、设置、路由 |
| `prompts.toml` | 模型可见的文本 |
| `client.js` | 浏览器模块的入口：右侧栏「演进」页、输入框旁的待批准数、设置分区「演进」 |
| `diff.js` | ES 模块：按行比较两段文本 |

## 托管对象

| 种类 | 内容 | 生效方式 |
|---|---|---|
| `skill` | 目录：`SKILL.md` 及其附带文件 | 写入 `live/skills/<id>/`，挂载在 `/skills/evolve/`；立即生效 |
| `plugin` | 插件的发行目录：`pyproject.toml` 与模块 | 装进 profile 的环境；下一代运行 |

| 项 | 契约 |
|---|---|
| id | 小写字母与数字，分组之间用单个连字符；至多 63 个字符；技能的 id 即技能名 |
| 插件的发行名 | `pyh-<id>`：插件模板的命名 |
| 内容 | 一次改动提交整个目录；至多 400 个文件、单个 1 MiB、合计 8 MiB；不含符号链接 |
| 不入内容 | `.git`、`.venv`、`.ruff_cache`、`__pycache__`、`node_modules`、`.DS_Store`、`*.egg-info`、`*.pyc` |

## 存储

| 位置 | 内容 |
|---|---|
| `repo/` | bare git 仓库：每个内容一个提交 |
| `ledger.jsonl` | 追加写的记录行与对象行；同一 id 以最后一行为准 |
| `live/skills/` | 生效中的技能 |
| `signals.jsonl` | 使用与信号 |
| `work/` | 源码检查与安装时的临时目录 |

| ref | 指向 |
|---|---|
| `refs/heads/<kind>/<id>` | 生效版本 |
| `refs/evolve/<kind>/<id>/v<n>` | 第 n 版 |
| `refs/evolve/<kind>/<id>/c/<record>` | 一条记录的内容，无论是否生效 |

提交的作者：`agent` 或 `user`；说明：改动的理由。

## 记录

一条记录是一次改动（`change`）或一次回滚（`rollback`）。

| 状态 | 含义 |
|---|---|
| `pending` | 已记录，等待用户批准 |
| `effective` | 已生效；改动有了版本号 |
| `rejected` | 被某项检查或用户拒绝 |
| `failed` | 生效失败；此前的版本仍在使用 |
| `rolled-back` | 曾经生效，后被回滚到另一版 |

| 字段 | 含义 |
|---|---|
| `base` | 记录产生时的生效版本；新对象为空 |
| `version` | 改动产生的版本、回滚恢复的版本 |
| `actor` | `agent`、`user` |
| `source` | `session:<id>`、`ui`、`manual` |
| `run` | 提交该记录的轮次 |
| `gate` | 各项检查的结果 |
| `package_version` | 插件内容的 `project.version` |

版本号从 1 起递增，回滚之后也不回退。

## 门禁

| 检查 | 对象 | 通过的条件 | 开关 |
|---|---|---|---|
| `format` | 技能 | `SKILL.md` 的 frontmatter 是 YAML，`name` 等于 id，`description` 非空、不是模板原文、至多 1024 个字符 | 始终 |
| `format` | 插件 | `pyproject.toml` 可解析；`project.name` 为发行名；`project.version` 静态、符合 PEP 440、高于已有的每个版本；`pyxis_harness.bundles` 入口点非空；依赖里的 `pyxis-harness-core` 的范围容纳当前 harness | 始终 |
| `checks` | 插件 | `pyxis_harness.checks.check`：格式、lint、类型（Python 与脚本） | 始终 |
| `approval` | 两者 | 用户在「演进」页批准 | `skill_approval`、`plugin_approval` |

| 情形 | 是否等待批准 |
|---|---|
| 用户自己的操作 | 否 |
| 插件的安装会运行构建代码：`setup.py`、`hatch_build.py`、hatch 的 hook、`backend-path`、`hatchling` 之外的构建后端或构建依赖 | 是 |
| 插件新增了第三方依赖（`pyxis-harness` 自己的发行包不计） | 是 |
| 其余 | 按该种类的开关 |

检查按表中顺序进行，一项未通过即止。回滚不做 `format` 与 `checks`，只看是否等待批准。

## 生效

| 对象 | 步骤 | 失败 |
|---|---|---|
| 技能 | 内容写到临时目录，再替换 `live/skills/<id>/` | 记录为 `failed` |
| 插件 | 内容写到 `work/`，`pyxis_harness.manage.install_bundle`：源码检查、构建 wheel、锁定、建环境、预检 | 事务还原 profile；记录为 `failed`，`error` 为被拒绝的阶段与原因 |

| 插件生效之后 | 行为 |
|---|---|
| 受 supervisor 管理 | 请求重启；运行中的轮次结束后进入下一代 |
| 未受管理 | 下次启动时运行；对象带 `restart` |
| 改动在提交它的轮次里直接生效 | 重启后该会话续跑 |
| 改动经用户批准后生效 | 重启后不续跑任何会话 |

技能清单：loop 每个 thread 读一次并存在 thread 的状态里；`SkillRefresh` 在每轮开始时比较托管技能的修订，变了就清掉存下的清单，loop 随即重读。技能的文件每次使用时从目录读取。

## 回滚、暂停、移出

| 操作 | 发起 | 行为 |
|---|---|---|
| 回滚 | 用户 | 立即把该版本的内容重新生效；原生效版本的记录变为 `rolled-back` |
| 回滚 | 智能体（`evolve_rollback`） | 按是否等待批准处理 |
| 暂停 | 用户 | 对象拒绝新的改动（`paused`），直到恢复 |
| 移出托管 | 用户 | 技能移到用户技能目录，该目录已有同名技能时拒绝（`occupied`）；插件保持安装 |
| 删除 | 用户 | 技能离开 `live/skills/`；插件被卸载 |

移出与删除：待批准的记录变为 `rejected`；版本留在仓库；对象从列表消失。同一 id 再次提交时对象回来，沿用原有历史与编号。

## 存储之外的变化

读取状态时核对，至多每 `SYNC_SECONDS` 秒一次。

| 发现 | 记录 |
|---|---|
| `live/skills/<id>/` 被手动改过，且通过格式校验 | 一个生效的版本：`actor` 为 `user`，`source` 为 `manual` |
| 手动改过但未通过格式校验 | 不记录；通过之后再记 |
| 托管插件已不在 profile 的环境里 | 对象以「删除」离开托管 |

## 纳入

| 项 | 契约 |
|---|---|
| 来源 | 用户技能目录：`ctx.configCenter` 的已启用技能 |
| 条件 | `<id>/SKILL.md`，frontmatter 的 `name` 等于目录名，有 `description`，id 合规，尚未托管 |
| 纳入 | 内容成为第 1 版（`actor` 为 `user`），原目录删除 |

## 信号

| 行 | 来源 | 强度 |
|---|---|---|
| 使用 | 一个轮次读了托管技能的 `SKILL.md`，或调用了托管插件的工具；每个对象每轮记一次 | 计数 |
| 用户停止 | 用过托管对象的轮次以 `cancelled` 结束 | 弱 |
| `tool-failure` | 托管插件的工具调用失败 | 强 |
| `problem` | 用户在「演进」页记下的问题 | 强 |

每行带对象与当时的生效版本。`signals` 关闭时不记使用与工具失败。

| 汇总（按生效版本） | 含义 |
|---|---|
| `uses`、`stopped`、`strong` | 使用次数、其中被用户停止的、强信号数 |
| `recent_strong` | 最近 `RECENT_USES`（10）次使用以来的强信号 |
| `needs_improvement` | `recent_strong` 达到 `THRESHOLD`（3） |
| `observation` | 该版本满 `OBSERVATION_USES`（5）次使用后：它的前 5 次与上一版的后 5 次比较，各自的信号为被停止的使用加上这段使用期间的强信号；`worse`：新版更多 |

| 事件 | 用途 |
|---|---|
| `agent/turn-start`、`agent/turn-end` | 会话当前的轮次；`cancelled` 记为用户停止 |
| `tools/result` | 使用与工具失败；插件按 `call.owner` 所属的发行包认定 |

## agent 工具

每个工具返回 JSON 文本，带 `ok`；被拒绝时 `error` 为 `{code, message, detail?}`。

| 工具 | 作用 |
|---|---|
| `evolve_list` | 托管对象：生效版本、版本数、待批准数、是否暂停、信号摘要、`restart`、未运行的原因（`host`）；`gate`：两个批准开关 |
| `evolve_checkout` | 把工作副本写到 `directory`：已有对象为其生效版本，未知 id 为模板（技能；插件按 `variant` 取插件模板） |
| `evolve_submit` | 把目录作为一次改动提交并过门禁；生效后删除工作副本；`next` 说明接下来的情形 |
| `evolve_history` | 一个对象的记录，新的在前；默认 10 条，至多 50 条 |
| `evolve_signals` | 一个对象在生效版本下的信号汇总与最近的强信号 |
| `evolve_rollback` | 提议回到某个历史版本 |

| 工作副本的位置 | 解析 |
|---|---|
| 可写挂载内的路径（`/plugins/<name>`） | 挂载的磁盘路径 |
| 其余 | 会话工作区内的路径；工作区根本身、根之外的路径拒绝（`directory`） |
| 已有文件的目录（`evolve_checkout`） | 拒绝（`occupied`） |

| 拒绝的代码 | 含义 |
|---|---|
| `invalid` | 种类、id、理由或版本不成立 |
| `missing` | 没有这个对象、记录或版本 |
| `paused` | 对象已暂停 |
| `unchanged` | 内容与生效版本相同 |
| `content` | 目录不能作为内容：空、过大、含符号链接 |
| `directory`、`occupied` | 见上表 |
| `state` | 记录或宿主的状态不允许该操作 |

提示词段 `evolve`（order 57）：何时改动托管对象、如何提交、不做什么。

## 配置

条目的 `config`。前三项由设置分区修改，写入 profile patch，立即生效。

| 字段 | 默认 | 含义 |
|---|---|---|
| `skill_approval` | `false` | 智能体对技能的改动等待批准 |
| `plugin_approval` | `true` | 智能体对插件的改动等待批准 |
| `signals` | `true` | 记录使用与工具失败 |
| `home` | 空 | 数据目录；空：profile 数据目录下的 `evolve` |
| `skills_presets` | 空 | 能看到托管技能的 agent 预设；空：全部 |

没有 profile 且未设 `home`：不托管任何对象，不注册工具与路由。

## 路由

前缀 `/api/evolve`；每个路由先过 `pyxis_harness_http.same_origin_loopback`。

| 路由 | 请求 | 响应 |
|---|---|---|
| `GET /state` | | `{objects, pending, settings, adoptable, supervised, restart}` |
| `PUT /settings` | 三项设置的子集 | 保存后的设置 |
| `GET /objects/{kind}/{id}/records` | | `{records}`，新的在前 |
| `GET /objects/{kind}/{id}/signals` | | `{signals}`，新的在前 |
| `POST /objects/{kind}/{id}/rollback` | `{version}` | `{record}` |
| `POST /objects/{kind}/{id}/pause` | `{paused}` | `{objects}` |
| `POST /objects/{kind}/{id}/remove` | `{mode}`：`release`、`delete` | `{objects}` |
| `POST /objects/{kind}/{id}/problem` | `{text}` | `{objects}` |
| `GET /records/{record}/diff` | | `{record, files}`；每个文件：`path`、`change`、文本文件的 `before` / `after` |
| `POST /records/{record}/approve` | | `{record}` |
| `POST /records/{record}/reject` | `{note?}` | `{record}` |
| `GET /sessions/{session}/records` | | `{records}`，旧的在前 |
| `POST /adopt` | `{id, reason?}` | `{record}` |

| 失败 | 状态码 |
|---|---|
| 不是本机上 harness 自己的页面发来的 | 403 |
| `invalid`、`content`、`directory` | 400 |
| `missing` | 404 |
| `state`、`unchanged`、`paused`、`occupied` | 409 |

拒绝的 `detail`：代码，有说明时后接 `: ` 与说明。

`objects` 的每项：对象的摘要，加生效版本的信号汇总（`signals`）；本代在运行的插件另带 `health`：`ok`、`failed`（条目启动失败，`detail` 为原因）、`off`（已安装，条目没有在运行）。

## 浏览器模块

| 位置 | 内容 |
|---|---|
| `rightbar.tabs` 的「演进」 | 概览：三个计数、待批准的记录、托管对象、可纳入的技能；对象页：版本、信号 |
| `conversation.composer.dock` | 有待批准的记录时显示其数量；点击打开「演进」页 |
| `settings.sections` 的「演进」 | 两个批准开关、使用记录的开关；更改即保存 |

| 「演进」页的操作 | 请求 |
|---|---|
| 查看改动 | `GET /records/{record}/diff`；文本文件按行比较，改动处前后各留 2 行 |
| 批准并生效、拒绝（可附意见） | `POST /records/{record}/approve`、`/reject` |
| 回滚到这一版、暂停 / 恢复、移出托管、删除 | 对象的对应路由；回滚、移出、删除先确认 |
| 记一条问题 | `POST /objects/{kind}/{id}/problem` |
| 纳入托管 | `POST /adopt` |

| 项 | 行为 |
|---|---|
| 状态 | 「演进」页打开时每 5 秒读一次，否则每 30 秒；`evolve_*` 工具的结果与轮次结束时立即读 |
| 记录的状态标记 | 生效中、历史版本（已被后来的版本取代）、重启后生效（插件已安装、本代未运行）、已执行（回滚） |
| 插件已安装而本代未运行 | 提示：受管理时自动重启，否则需重启 harness |

`diff.js`：`lineDiff(before, after)` 按最长公共子序列逐行比较，任一侧超过 1500 行时整段视为替换；`hunks(diff, context)` 取改动及其前后文。

## 与 dsh-evolve 的差别

| dsh-evolve | 这里 |
|---|---|
| 插件热替换，改动在提交它的回合结束时生效 | 插件装进 profile，重启后运行 |
| 门禁的 `packageCheck`：包自带的 check 脚本，可关 | `checks`：harness 的源码检查，始终进行 |
| 带安装脚本的改动始终需批准 | 带构建代码或新增第三方依赖的改动始终需批准 |
| 用例检查、定时复盘、提议卡片、「有问题的回答」信号、个性化页面的托管 | 没有 |
| 设置存于数据目录的 `config.json` | 存于 profile patch |
| 回合以编号标识 | 轮次以 run id 标识 |

不变量：`tests/test_evolve.py`、`tests/js/evolve.test.js`。
