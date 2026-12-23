# pyxis-harness-workspace

自有引擎的工作区：`pyxis_harness_workspaces.Workspaces` 之上，加每个工作区的 deepagents backend 与权限规则。

| 项 | 值 |
|---|---|
| 条目 | `workspace`（`base` bundle） |
| 插件 | `apply`（函数插件） |
| 提供 | `ctx.workspace`（`Workspaces`）、`ctx.backend`（默认工作区的 backend） |
| 注入 | `tools`；`http`（可选） |
| 注册表、文件、选择器、路由 | 见 `pyxis_harness_workspaces`（`pyxis-harness-web`）的文档；本包照原名再导出它的名称 |

## 文件

| 文件 | 内容 |
|---|---|
| `__init__.py` | 导出：本包的，加 `pyxis_harness_workspaces` 的 |
| `config.py` | `Config`：基类的配置，加 shell 的三项 |
| `plugin.py` | `apply`：提供 `ctx.workspace` 与 `ctx.backend`；`execute` 的审批 |
| `registry.py` | `Workspaces`：`backend_for`、`permissions` |
| `workspace.py` | `Workspace`：`permissions` |

## Backend

| 配置 | backend | agent 的文件工具 |
|---|---|---|
| `shell: false`（默认） | `FilesystemBackend` | 工作区根上的 `ls`、`read_file`、`write_file` … |
| `shell: true` | `LocalShellBackend` | 同上，加 `execute`；需审批，`shell_approval: false` 时免审批 |
| `shell_timeout` | | `execute` 一次调用的秒数上限；默认 120 |

| 成员 | 契约 |
|---|---|
| `Workspaces.backend_for(path, shell)` | 工作区的 backend，带缓存；`shell=False` 给出仅文件系统的 backend |
| `Workspaces.permissions()` | 默认工作区的权限规则 |
| `Workspace.permissions()` | deepagents 的 `FilesystemPermission` 规则：拒绝受保护路径（工作区之内的 harness home）的读与写 |

`virtual_mode`：agent 路径以 `/` 起始，`/` = 根；backend 与页面的路由按同一规则解析。

不变量：`tests/test_sessions.py`。
