# pyxis-harness-workspace

工作区提供者：工作区注册表、默认的 deepagents backend、工作区及其文件的 HTTP 路由。

| 项 | 值 |
|---|---|
| 条目 | `workspace`（`base` bundle） |
| 插件 | `apply`（函数插件） |
| 提供 | `ctx.workspace`（`Workspaces`）、`ctx.backend` |
| 注入 | `tools`；`http`（可选） |
| 路由 | `/api/workspaces` |
| 数据 | 记住的工作区：`ctx.store` |

## 文件

| 文件 | 内容 |
|---|---|
| `__init__.py` | 导出 |
| `config.py` | `Config` |
| `plugin.py` | `apply`：提供 `ctx.workspace` 与 `ctx.backend`；挂载路由 |
| `workspace.py` | `Workspace`、`WorkspaceError`、`DEFAULT_WORKSPACE` |
| `registry.py` | `Workspaces`：打开、backend、最近使用、选择器、浏览 |
| `picker.py` | 系统文件夹对话框：`Dialog`、`dialogs`、`run` |
| `files.py` | 工作区内的文件：位置的判定、版本、带版本的写入、搜索 |
| `routes.py` | 路由：注册表、目录、搜索、读、写 |
| `config.toml` | 上限与默认值；每个模块一张表 |

## 默认工作区

| 项 | 契约 |
|---|---|
| 根目录 | `profile.documents` 下的 `default-workspace/`：`~/Documents/pyharness/<profile>/default-workspace/`；不存在时创建 |
| 配置、环境变量、启动目录 | 不参与 |
| `<profile>/` 目录的其余内容 | 不在 agent 的文件工具范围内 |
| 没有 profile 的 harness | 进程的当前目录 |

## Backend

| 配置 | backend | agent 的文件工具 |
|---|---|---|
| `shell: false` | `FilesystemBackend` | 工作区根上的 `ls`、`read_file`、`write_file` … |
| `shell: true` | `LocalShellBackend` | 同上，加 `execute`；需审批，`shell_approval: false` 时免审批 |

`virtual_mode`：agent 路径以 `/` 起始，`/` = 根；路径不出根。

## harness home 与根

| 关系 | 结果 |
|---|---|
| home 在根之内 | 文件工具在 home 上被拒绝（读与写） |
| 根在 home 之内 | 拒绝 |

## `Workspaces`（`ctx.workspace`，`registry.py`）

| 成员 | 契约 |
|---|---|
| `default` | 配置的工作区（`config.root`）；`root`、`resolve` … 委托给它 |
| `open(path)` | `path` 的已校验 `Workspace`；`None` 为默认工作区 |
| `backend_for(path, shell)` | 工作区的 backend，带缓存；`shell=False` 给出仅文件系统的 backend |
| `recent()` / `remember` / `forget` | 会话用过的工作区；存于 `ctx.store` |
| `rename(path, name)` | 工作区的显示名；`None` 恢复为目录名 |
| `browse(path)` | 一层目录：仅子目录；供应用内选择器使用 |
| `picker()` | `native`（本机的系统文件夹对话框）或 `browse` |
| `pick(prompt)` | 依次尝试本机的对话框；所选的绝对路径，取消时 `None`；全部失败、无对话框或超时抛出 `WorkspaceError` |

| 平台 | 对话框，按尝试顺序 |
|---|---|
| macOS | `osascript` `choose folder` |
| Windows | PowerShell（`powershell`，否则 `pwsh`）的 `FolderBrowserDialog`；再是解释器自带的 Tk 对话框 |
| Linux | `zenity`、`kdialog`；有显示环境时 |
| `config.picker_command` | 只用这一条命令 |

| 对话框进程 | 结果 |
|---|---|
| 退出码 0，输出路径 | 选中 |
| 退出码 0，输出为空 | 取消 |
| 其他退出码，符合该对话框的取消特征（`osascript` 的 `-128`；`zenity`、`kdialog` 的退出码 1） | 取消 |
| 其他退出码 | 失败：记入日志，尝试下一个对话框 |
| 全部失败 | `WorkspaceError` 带各自的原因；页面显示原因并打开页面内的目录浏览器 |

| Windows | 契约 |
|---|---|
| PowerShell | `-STA`；`$ErrorActionPreference = 'Stop'`，出错即以非零退出码结束 |
| Tk | 解释器自带；不依赖 PowerShell 与其执行策略 |
| 对话框的 owner | 一个已显示的窗口：置顶、全透明、1×1、屏幕中央；任务栏按钮以提示语为标题 |
| 置顶 | 对话框打开后的第一秒内，owner 每 250 ms 重新置顶一次，共 4 次；它拥有的对话框随之置顶 |
| 未取得前台时 | 对话框仍在浏览器之前；点任务栏按钮转到对话框 |
| 输出 | 无 BOM 的 UTF-8；不另开控制台窗口 |

## `Workspace`（`workspace.py`）

一个工作区：根目录、agent 路径解析、受保护路径。

| 成员 | 契约 |
|---|---|
| `resolve(path)` | agent 路径的真实路径；在根之外或在 home 之内 → `ValueError` |
| `permissions()` | deepagents 的 `FilesystemPermission` 规则：拒绝受保护路径 |
| `describe()` | `{root, name, virtual_mode, protected}` |

## 文件（`files.py`）

| 函数 | 契约 |
|---|---|
| `inside(workspace, path)` | 工作区路径的真实路径；不在工作区根之内时 `ValueError` |
| `version(real)` | 修改时间与大小；文件被写入后变化 |
| `write_text(real, text, expected)` | 经同目录的临时文件替换已存在文件的文本；保留权限位；`expected` 与当前版本不同时 `StaleFile` |
| `search(root, query, limit, hidden=, fuzzy=)` | 路径匹配 `query` 的文件与目录：子串优先，其次子序列；跳过 `SKIP_DIRS` |
| `SKIP_DIRS` | 列目录与搜索时跳过的目录名（`config.toml` 的 `[files]`） |

## 路由（`routes.py`）

有 HTTP 服务时挂在 `/api` 下。

| 方法 | 路径 | 请求 | 应答 | 处理函数 |
|---|---|---|---|---|
| GET | `/workspaces` | | 默认与最近的工作区、选择器种类 | `list_workspaces` |
| POST | `/workspaces/pick` | `{"path"?: prompt}` | 本机的系统文件夹对话框；null = 已取消 | `pick_workspace` |
| POST | `/workspaces` | `{"path"}` | 校验并记住一个工作区 | `add_workspace` |
| PUT | `/workspaces` | `{"path", "name"}` | 工作区的显示名 | `rename_workspace` |
| DELETE | `/workspaces` | `?path=` | 忘记一个工作区 | `forget_workspace` |
| POST | `/workspaces/browse` | `{"path"?}` | 一层目录；供选择器使用 | `browse_workspaces` |
| GET | `/workspaces/files` | `?path=&root=` | 工作区内的目录条目 | `list_files` |
| GET | `/workspaces/search` | `q`、`root`?、`limit`?、`hidden`?、`fuzzy`? | 匹配 `q` 的路径 | `search_files` |
| GET | `/workspaces/file` | `?path=&root=&limit=` | 工作区内一个文件的文本与 `version` | `read_file` |
| PUT | `/workspaces/file` | `{"path", "root"?, "text", "version"?}` | 写入整个文本；`{"path", "size", "version"}` | `write_file` |
| GET | `/workspaces/file/raw` | `?path=&root=` | 工作区内一个文件的字节（图片） | `read_file_raw` |

`PUT /workspaces/file`：用户在界面上改写工作区根之内已存在的文件（`files.inside`、`files.write_text`）。

| 结果 | 条件 |
|---|---|
| 409 | `version` 与文件当前的不同；缺省 `version` 时直接写入 |
| 422、404 | 不在工作区根之内；不是已存在的文件 |

| 上限（`config.toml` 的 `[routes]`） | 值 |
|---|---|
| `SEARCH_ENTRIES` | 一次搜索至多 500 项 |
| `READ_BYTES` | 读取文本默认至多 512 KB |
| `RAW_BYTES` | 按字节给出的文件至多 20 MB |
| `WRITE_CHARS` | 写入的文本至多 2 097 152 个字符 |
