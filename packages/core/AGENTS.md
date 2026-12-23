# pyxis-harness-core

内核：一切皆插件的 agent harness，基于 FastAPI、deepagents、LangGraph。模型适配器、工具、agent loop、持久化、HTTP API 都是插件。

| 项 | 值 |
|---|---|
| 分发包 | `pyxis-harness-core` |
| 模块 | `pyxis_harness` |
| 命令 | `python -m pyxis_harness.cli`；`pyh` 属于 `pyxis-harness-launcher`，在 profile 的环境内转到这里 |
| 插件 entry point | 无 |
| entry point 组 | `pyxis_harness.plugins`、`pyxis_harness.bundles` |
| 数据根 | `$PYH_HOME`（默认 `~/.pyharness`） |

## 文件

| 文件 | 内容 |
|---|---|
| `__init__.py` | 公开名称 |
| `context.py` | 服务容器、注册、`Service` |
| `events.py` | 类型化事件，分发模式随声明固定 |
| `config.py` | 组合树、分层 patch、插值 |
| `plugin.py` | 插件形式、entry point 发现、bundle 加载 |
| `loader.py` | 按依赖启动、卸载 |
| `harness.py` | 进程内 harness：组合、启动、就绪、停止 |
| `lifecycle.py` | hold、重启、代与代之间的交接 |
| `profile.py` | harness home 中的 profile |
| `credentials.py` | 按名称引用的凭据库 |
| `resources.py` | 模块旁的 TOML 数据与提示词文件 |
| `manage.py` | 事务式 profile 变更 |
| `checks.py` | 插件源码的格式、lint、类型检查：Python（ruff、ty）与 JavaScript（Biome、TypeScript） |
| `ty.toml` | 不带 ty 配置的插件所用的配置：Python 3.12，其余为默认值 |
| `javascript.py` | 插件脚本的检查：哪些文件是脚本、工具的安装、各项检查的命令 |
| `tools/` | `package.json` 与 `bun.lock`：JavaScript 工具及其确切版本 |
| `biome.defaults.json`、`tsconfig.defaults.json` | 不带 Biome、TypeScript 配置的插件所用的配置 |
| `preflight.py` | 预检：独立进程中试启动 |
| `worker.py` | 一代 harness 的进程 |
| `cli.py` | harness 的命令行 |
| `config.toml` | `pyxis_harness` 的数据；每个模块一张表；`package_toml(__file__)` 加载 |

## Context（`context.py`）

每个插件收到一个 `Context`：服务容器。

| 概念 | 契约 |
|---|---|
| 服务 | 稳定 key 下的对象（`ctx.tools`）；消费方按 key 查找 |
| `ctx.<key>` | 可读的 key：插件 `inject` 里的、插件自己提供的、内核提供的（`lifecycle`、`events`、`profile`、`loader`）；其余抛 `AttributeError` |
| `ctx.get(key, default)` | 任意可见服务；用于可选服务 |
| host context | `Harness.ctx`：可读全部服务 |
| 注册 | `provide`、`on`、`effect`、`enter`、`on_dispose`；归属于插件 |
| 卸载 | 插件的注册逆序撤销 |
| 调用方 | `Service` 方法内，`self.caller` 是调用方插件的 context：普通方法、协程、生成器、异步生成器的每一步都成立 |
| `ctx.on(name, fn)` | 返回该监听的 disposer；`@ctx.on(name)` 返回被装饰的函数 |
| 根 | `Root`：全部 context 共享的事件总线、lifecycle、变量、profile、host context |

## 事件（`events.py`）

每个事件一个分发模式，由 `EventBus.define` 固定。

| 分发 | 抛出 |
|---|---|
| 未声明的事件 | `UndeclaredEventError` |
| 与声明模式不符的方法 | `EventModeError` |

| 模式 | 等待 | 顺序 | 结果 | 监听者异常 |
|---|---|---|---|---|
| `emit` | 否 | 注册顺序 | 无；异步监听者作为任务运行 | 记录日志 |
| `parallel` | 是 | 并发 | 无 | 记录日志 |
| `serial` | 是 | 注册顺序 | 第一个非 `None` 结果，随即停止 | 抛出 |
| `series` | 是 | 注册顺序 | 无；全部监听者运行 | 抛出 |
| `bail` | 否 | 注册顺序 | 第一个非 `None` 结果；仅同步监听者 | 抛出 |
| `waterfall` | 是 | 外层优先 | 链的返回值 | 抛出 |

waterfall 监听者 `listener(*args, next)`：

| 写法 | 效果 |
|---|---|
| `await next()` | 运行链的其余部分，返回其结果 |
| `await next(*new_args)` | 以新参数运行链的其余部分 |
| 不调用 `next` 直接返回 | 链在此结束 |

## 组合（`config.py`）

组合树在启动时从空列表起，依次应用各层：

| 顺序 | 层 |
|---|---|
| 1 | profile 的 bundle：`profile.yaml` 的 `bundles`，按其顺序 |
| 1a | 旧 manifest 中已并入 `base` 的 bundle 名所对应的 patch（见「Profile」） |
| 2 | profile patch |
| 3 | home patch |
| 4 | `--patch` 覆盖层 |

每层是一组按条目 `id` 寻址的 patch 操作：

| `id` | 操作 |
|---|---|
| 已存在 | 替换操作给出的字段（`name`、`config`、`disabled`、`required`、`isolate`、`children`）；`config` 整体替换，`merge: true` 时深合并 |
| 已存在 | `remove: true` 删除条目 |
| 不存在 | 插入条目（带 `name` 或 `children`）：末尾，或 `parent` / `before` / `after` 指定的位置 |

## 插件（`plugin.py`）

| 插件形式 | 契约 |
|---|---|
| 模块，或带 `apply` 的对象 | `apply(ctx[, config])`；可选 `name`、`inject`、`Config`、`doc` |
| `pyxis_harness.Service` 子类 | 在 `key` 下提供一个服务 |
| `define_plugin` 的返回值 | 属性同模块形式 |

| 属性 | 含义 |
|---|---|
| `inject` | 插件启动前必须存在的服务 key；`ctx.<key>` 只对这些 key 开放 |
| `Config` | pydantic 模型；校验条目的 `config` |
| `doc` | 一行描述；`Service` 子类取类的文档字符串 |

| `PluginSpec` 的位置信息 | 值 |
|---|---|
| `package_dir` | 插件模块所在目录 |
| `docs` | 包的 `AGENTS.md`：模块目录内（已安装的 wheel），否则上一级 `pyproject.toml` 旁（源码检出）；没有时为 `None` |
| `package_root(package_dir)` | 包的文件所在目录：`AGENTS.md` 所在的目录，没有时为模块目录 |

| entry point 组 | 内容 | 引用方式 |
|---|---|---|
| `pyxis_harness.plugins` | 插件 | 条目的 `name`：entry point 名，或 `module[:attr]` |
| `pyxis_harness.bundles` | bundle（组合层） | `profile.yaml` 中的 bundle 名 |

## Loader（`loader.py`）

组合树 → 运行中的插件。

| 阶段 | 行为 |
|---|---|
| resolve | 导入每个启用的插件，校验其 config；出错 → `FAILED` |
| start | 条目的 `inject` key 全部在其 scope 可见时启动 |
| order | 就绪条目之间：配置顺序 |
| pending | 所需服务始终不出现的条目停在 `PENDING`；启动继续 |
| failure | `apply` / `start` 出错：撤销已做的注册 → `FAILED` |
| required | `required: true` 的条目缺席 → `Harness.start` 抛 `BootError`；预检把它列入 `errors` |
| teardown | 启动顺序的逆序；每个插件的注册逆序撤销 |

`required` 条目缺席（`Loader.down`）：状态为 `FAILED`，或因所需服务始终不出现而停在 `PENDING`。

| 运行 | `required` 条目缺席 |
|---|---|
| 启动（worker、`async with Harness`） | `BootError` |
| 预检 | 列入 `errors`；变更被拒绝 |
| `Harness(partial=True)`：有意关闭部分条目的运行（`pyh exec` 关闭 `http`） | 不检查 |

## Harness（`harness.py`）

| 使用方 | 运行的阶段 |
|---|---|
| worker | start → ready → serve → started → stop |
| 预检 | start → ready → stop |
| `pyh exec`、测试 | `async with`：start → ready → serve → started → stop |

```python
async with Harness(Profile("web")) as h:
    agents = h.get("agents")
```

## Profile（`profile.py`）

profile：harness home 中具名、持久的装配。harness home：`$PYH_HOME`，默认 `~/.pyharness`。

| 路径 | 内容 |
|---|---|
| `$PYH_HOME/harness.patch.yaml` | home patch；作用于每个 profile |
| `$PYH_HOME/profiles/<name>/profile.yaml` | 有序的 bundle 列表 |
| `$PYH_HOME/profiles/<name>/harness.patch.yaml` | profile patch；`plugin_manager` 与 settings API 写入 |
| `$PYH_HOME/profiles/<name>/credentials.yaml` | 凭据库（0600）；patch 按名称引用其中的值 |
| `$PYH_HOME/profiles/<name>/pyproject.toml` | profile 的 uv 项目：harness 与装进该 profile 的包 |
| `$PYH_HOME/profiles/<name>/uv.lock` | 该声明解析出的版本与哈希 |
| `$PYH_HOME/profiles/<name>/wheels/<哈希>/` | 从本地目录安装的包：构建出的 wheel |
| `$PYH_HOME/profiles/<name>/envs/<键>/` | 按 `uv.lock` 构建的环境；键由锁文件内容与解释器版本算出 |
| `$PYH_HOME/profiles/<name>/data/` | SQLite 的默认位置 |
| `$PYH_HOME/profiles/<name>/runtime/` | 当前代的 ready 标记、交接文件、last-known-good、锁 |
| `~/Documents/pyharness/<name>/` | `Profile.documents`：用户可见的文件，在 home 之外；插件各占一个子目录 |

bundle 的两种来源：

| 来源 | `installed` | 启用、停用、卸载 |
|---|---|---|
| harness 自身的应用（`base`、`acp`） | `environment` | 一个 profile 运行其中一个，由模板在创建时定下；它始终启用：`set_bundle_enabled(name, False)` 抛 `ConfigError`；再启用另一个同样抛出；不可卸载。`installed_bundles()` 在 profile 已运行其一时不列另一个 |
| 装进 profile 的包：项目里 harness 之外的依赖 | `profile` | `profile.yaml` 的 `bundles` 列表；可卸载 |

`installed_bundles()` 的 `origin`：装进 profile 的包在项目里的声明方式。

| `origin` | 声明 |
|---|---|
| `index:<名称>` | 钉在该索引上：一个市场源 |
| `directory` | 本地目录构建出的 wheel |
| `default` | 两者都不是：uv 配置的索引 |
| `None` | harness 自身的 bundle |

`activate_site()` 在环境切换时丢弃从旧环境导入的模块：旧环境会被清理，留下的模块指向不存在的文件。

profile 模板（`pyh init --template`，`config.toml` 的 `profile.TEMPLATES`）：

| 模板 | `bundles` | profile patch |
|---|---|---|
| `web` | `base` | 空 |
| `creator` | `base` | `agent-loop` 的 `default_preset: creator` |
| `acp` | `acp` | 空 |
| `empty` | 无 | 空 |

已并入 `base` 的 bundle 名（`config.toml` 的 `profile.RETIRED`）：manifest 中出现时不作为 bundle 加载，各自换成一段 patch。

| 名称 | 列在 `bundles` | 列在 `disabled` |
|---|---|---|
| `toolkit` | 无 | 无 |
| `web` | 无 | `web-tools` 的 `agent_tools: false` |
| `creator` | `agent-loop` 的 `default_preset: creator` | 无 |

## 凭据（`credentials.py`）

| 项 | 契约 |
|---|---|
| 配置 | 只写凭据的名称（`api_key_env: OPENAI_API_KEY`）；密钥值不写入配置 |
| 值 | 在环境变量或凭据库中 |

| 引用的解析顺序 | 来源 |
|---|---|
| 1 | 同名环境变量 |
| 2 | profile 目录下的 `credentials.yaml`（0600） |

## 包内数据文件（`resources.py`）

随包分发的数据文件：模块旁的 TOML 表。

| 函数 | 文件 | 用途 |
|---|---|---|
| `package_toml(file, name)` | `config.toml` | 数据表：端点、目录、类型映射 |
| `package_prompts(file, name)` | `prompts.toml` | 模型可见的文本；字符串叶子去除首尾空白 |

| 提示词文本 | 写法 |
|---|---|
| 占位符 | `string.Template` 语法：`${name}` |
| 字面 `$` | `$$` |

## 生命周期（`lifecycle.py`）

| 退出码 | 含义 |
|---|---|
| `0` | 停止 |
| `RESTART_EXIT_CODE`（75） | 启动下一代 |
| `BOOT_FAILURE_EXIT_CODE`（3） | 启动失败 |

重启：

1. `Lifecycle.request_restart` 记录原因与待续跑会话。
2. 每个 `Lifecycle.hold` 都释放后，进程退出 75。
3. 重启挂起期间 `Lifecycle.accepting_work` 为 `False`。

交接文件（runtime 目录）：

| 文件 | 写入方 | 内容 |
|---|---|---|
| `resume.json` | `request_restart` | 原因、待续跑会话 |
| `rollback.json` | supervisor，启动失败之后 | 失败的代、错误 |

| 步骤 | 方法 | 效果 |
|---|---|---|
| 读取 | `handoff` | 两个文件各读一次；文件保留 |
| 提交 | `commit_handoff` | 本代启动成功之后，worker 删除两个文件 |
| 放弃 | `discard_pending_restart` | 非重启退出：删除本代的 `resume.json` |

## Worker（`worker.py`）

worker 进程：一代 harness。`<profile 环境的解释器> -m pyxis_harness.worker --profile web`

1. 组合 profile；启动全部插件
2. `app/ready`、`app/serve`
3. 保存 last-known-good，写 ready 标记，提交交接（受 supervisor 管理时）
4. `app/started`；运行至停止

| 信号 | 效果 |
|---|---|
| SIGINT、SIGTERM | 停止，退出 0 |
| SIGHUP | hold 全部释放后重启，退出 75 |

退出码：见「生命周期」。

## Supervisor、环境、`pyh`

在 [`pyxis-harness-launcher`](../launcher/AGENTS.md)：supervisor、profile 的 uv 项目与环境、`pyh` 命令。本包依赖它；`Profile` 继承 `ProfileDir`，`manage` 用它的函数改声明、锁定、构建。

## 预检（`preflight.py`）

在独立进程中启动候选配置；解释器取 `Profile.python()`：候选 `uv.lock` 所对应环境的解释器。

| 步骤 | 运行 |
|---|---|
| 导入插件、校验 config | 是 |
| 启动全部插件 | 是 |
| `app/ready` | 是 |
| `app/serve`（端口、续跑的工作） | 否 |
| 卸载 | 是 |

报告：`ok`、`errors`（stage、entry、error）、`pending`、`warnings`、`entries`。

## Profile 变更（`manage.py`）

CLI 与 `plugin_manager` 工具共用。每次变更是一个事务：

1. 快照：profile 文件（`profile.yaml`、profile patch、`pyproject.toml`、`uv.lock`）
2. 变更：改声明、锁定、构建新环境（安装、卸载），改 `profile.yaml` 或 profile patch
3. 在新环境的解释器中预检结果配置
4. 结果：

| 预检 | 效果 | `application` |
|---|---|---|
| 出现新的失败 | 恢复快照 | `rejected` |
| 无新的失败 | 保留变更 | `saved` |

两种结果之后都执行 `prune`。`saved` 的变更随下一代生效。

安装被拒绝的阶段（`stage`）：

| 步骤 | 失败 | `stage` |
|---|---|---|
| 源码检查（来源是目录时） | 格式、lint 或类型有发现；`errors` 每项一条：`{"stage": 检查名, "error": 发现}` | `checks` |
| 构建 wheel | 构建出错 | `install` |
| 包名 | 属于 harness 自身 | `install` |
| 锁定 | 与 harness 的依赖一起无解 | `dependencies` |
| 构建环境 | 某个包装不上 | `install` |
| bundle | 分发包没有 `pyxis_harness.bundles` 入口点 | `install` |
| 预检 | 出现新的失败 | `preflight` |

## 源码检查（`checks.py`）

`check(directory, fix=False, home=None)`：在插件目录里依次运行三项检查；每项先查 Python，插件带脚本时再查 JavaScript，两者的发现合在该项之下。

| 检查 | Python | 配置 | JavaScript | 配置 |
|---|---|---|---|---|
| `format` | `ruff format --check` | 插件 `pyproject.toml` 的 `[tool.ruff]`，或目录里的 `ruff.toml` | `biome format` | 目录里的 `biome.json` / `biome.jsonc` |
| `lint` | `ruff check` | `[tool.ruff.lint]`，同上 | `biome check --formatter-enabled=false`：lint 与导入顺序 | 同上 |
| `types` | `ty check --python <harness 环境>` | `[tool.ty]`，或目录里的 `ty.toml` | `tsc`，带页面接口的类型声明 | 目录里的 `tsconfig.json` / `jsconfig.json` |

| 工具 | 来源 |
|---|---|
| `ruff`、`ty` | 本包的依赖，随 harness 装进 profile 的环境 |
| bun | `pyxis-harness-bun`：harness home 下固定的版本 |
| Biome、TypeScript | 见「JavaScript 工具」；只在插件带脚本时取用 |

| 范围 | 契约 |
|---|---|
| 被检查的源码 | 插件目录之内；目录位于另一个项目里时也一样 |
| 插件自带某工具的配置 | 用它 |
| 插件不带 | ruff 的默认值（`--isolated`）；ty 用本包的 `ty.toml`（`--config-file`）；Biome 用 `biome.defaults.json`（`--config-path`）；TypeScript 用 `tsconfig.defaults.json`；上级目录的配置不参与 |
| 输出 | 纯文本：进程环境里的 `FORCE_COLOR`、`CLICOLOR_FORCE` 不传给工具 |

| 项 | 契约 |
|---|---|
| 结果 | `{"ok", "format": {"ok", "findings"?}, "lint": …, "types": …}` |
| `fix=True` | 先 `ruff check --fix`、`ruff format`，带脚本时再 `biome check --write`，然后检查 |
| `findings` | 该项未通过的工具的输出（Biome 的运行摘要不计），至多 `FINDINGS_CHARS` 个字符 |
| 时限 | 每项 `TIMEOUT` 秒；超时记为未通过 |
| `failures(report)` | 未通过的各项：`{"stage", "error"}` |
| 从目录安装 | `install_bundle` 先检查；有未通过的项即拒绝，不进入事务。CLI（另把发现按原样打印到 stderr）、`POST /api/plugins/install`、`plugin_manager` 工具都经过它 |

### JavaScript 工具（`javascript.py`）

| 项 | 契约 |
|---|---|
| 脚本 | 插件目录里的 `*.js`、`*.mjs`、`*.cjs`；`node_modules`、`vendor`、`dist`、`build` 目录与以点开头的文件、目录不计（`scripts`） |
| 没有脚本 | 不取用 bun 与工具，只查 Python |
| 工具与版本 | `tools/package.json` 与 `tools/bun.lock`：Biome、TypeScript；与仓库根 `package.json` 的开发依赖一致 |
| 位置 | `<harness home>/bun/tools/<键>/`，键由这两个文件的内容算出；同一个 home 下的全部 profile 共用 |
| 安装 | 第一次检查带脚本的插件时：`bun install --frozen-lockfile --ignore-scripts`，在同目录下的临时目录里完成后改名；至多 `INSTALL_TIMEOUT` 秒 |
| `PYH_JS_TOOLS` | 一个 `node_modules` 里已有这些工具的目录；存在时直接用它，不安装 |
| 运行 | `<bun> <工具目录>/node_modules/…/bin/<工具>`；机器上不需要 Node |
| 取不到工具 | bun 未安装、安装失败或超时：带脚本的插件三项检查都记为未通过，`findings` 写明原因 |

| 类型检查的输入 | 来源 |
|---|---|
| 类型声明 | 已安装的分发包经入口点组 `pyxis_harness.types` 给出的目录里的 `*.d.ts`（`declarations`）；`pyxis-harness-web-ui` 给出页面接口的声明 |
| 项目文件 | 每次检查在临时目录里生成（`project`）：`extends` 默认配置，`files` 为类型声明与插件的脚本 |
| 插件自带 `tsconfig.json` / `jsconfig.json` | 生成的项目文件 `extends` 它：选项与文件范围取它的，类型声明照样加入 |
| 不检查的安装 | 源码包、wheel；按包名安装（市场、PyPI） |

`upgrade(profile, version=None)`：把 profile 移到 harness 的另一个版本。在独立进程里运行启动器的 `pyh upgrade`（声明、锁定、构建新环境、预检、通知 supervisor）。

| `application` | 含义 |
|---|---|
| `saved` | 下一代运行该版本；`change`：从哪个版本到哪个版本 |
| `rejected` | `stage` 为 `upgrade`；`error`：启动器给出的原因；profile 不变 |

`rejection(result)`：被拒绝的原因合成一段文字，`error`，或预检中各条失败（每行一条）；API 把它作为 422 的 `detail`。

last-known-good 与快照是同一组文件：启动失败时 supervisor 恢复的包括 harness 的版本与装进 profile 的包。

| 锁 | 范围 |
|---|---|
| `asyncio.Lock` | 同一进程内的变更 |
| profile 文件锁 | 跨进程的变更；轮询，不阻塞事件循环 |
