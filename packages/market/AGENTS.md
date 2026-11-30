# pyxis-harness-market

插件市场：把包索引当作市场源，列出其中的插件，与 profile 比较，从它安装与更新。

| 项 | 值 |
|---|---|
| 条目 | `market`（`base` bundle） |
| 服务 | `MarketService`，`ctx.market` |
| 注入 | 无 |
| 可选 | `http`：路由，前缀 `/api/market`；`webui`：「插件市场」页 |

## 文件

| 文件 | 内容 |
|---|---|
| `__init__.py` | 导出 |
| `config.py` | 插件配置：市场源 |
| `index.py` | 简单索引（PEP 503）的读取：项目、文件、wheel 的自述 |
| `service.py` | `MarketService`：目录、与 profile 的比较、安装 |
| `routes.py` | HTTP 路由 |
| `client.js` | 浏览器模块：左侧栏「插件市场」 |
| `config.toml` | 上限：超时、项目数、wheel 大小、并发、列表保留时间 |

## 市场的两层

| 层 | 内容 | 实现 |
|---|---|---|
| 包源 | wheel：一个简单索引（PEP 503），如 pypiserver | uv：解析、哈希、锁定、构建环境 |
| 目录 | 有哪些插件、版本、简介 | 本插件：读索引页与 wheel；没有独立的目录服务 |

## 市场源

`sources`：`{name, url}` 的列表，保存在 profile patch 的 `market` 条目；页面与 `PUT /api/market/sources` 修改，即时生效。

| 字段 | 契约 |
|---|---|
| `name` | 字母、数字、`_`、`-`；也是 profile 项目里该索引的名称 |
| `url` | `http://` 或 `https://` 的简单索引地址；末尾补 `/` |

凭据：与 uv 读同一处，环境变量 `UV_INDEX_<NAME>_USERNAME`、`UV_INDEX_<NAME>_PASSWORD`（`<NAME>`：大写，其余字符换成 `_`）。本插件不保存凭据。

## 读索引（`index.py`）

| 请求 | 读作 |
|---|---|
| `<url>/` | 该索引托管的项目 |
| `<url>/<项目>/` | 200：项目的文件；重定向或 404：该索引不托管它 |
| wheel | 字节；与链接里的 SHA-256 比对 |

不跟随重定向：把未知项目转给 PyPI 的索引（pypiserver 的默认行为），只托管它自己列出的项目。

| 上限（`config.toml`） | 值 |
|---|---|
| 索引列出的项目数 | 500：市场源是插件的索引，不是公有源的镜像 |
| 读取的 wheel | 50 MB |
| 列表保留 | 300 秒；`refresh` 重读 |

## 目录

| 索引中的项目 | 列出 |
|---|---|
| harness 自身的分发包 | 否 |
| 没有 wheel | 否 |
| 最新版本的 wheel 没有 `pyxis_harness.bundles` 入口点 | 否 |
| 有 | 是 |

每个插件：`name`、`version`（最新）、`versions`、`summary`、`homepage`、`author`、`bundles`、`requires`、`source`，以及与 profile 比较的结果：

| 键 | 值 |
|---|---|
| `installed` | 装进 profile 的版本；未安装为 `null` |
| `installed_from` | profile 把它钉在哪个索引；本地 bundle 为 `directory` |
| `update` | 市场源有比已安装更新的版本 |
| `incompatible` | 它对 harness 分发包的要求里，当前版本不满足的各项；为空即可安装。插件按约定声明所面向的版本线（`pyxis-harness-core>=X.Y.0,<X.(Y+1).0`）；未声明的插件此项恒为空 |

## 安装

`install(source, name, version?)` → `manage.install_package`：事务、预检、失败即恢复。

| 项 | 契约 |
|---|---|
| 版本 | 总是一个确切版本：给定的，否则市场源列出的最新版；项目里写作 `name==version` |
| 包的来源 | 钉在该市场源的索引上（`tool.uv.sources` 的 `index`，索引为 `explicit`）：只从它取，其他包不从它取 |
| 依赖的来源 | uv 配置的索引（默认 PyPI）；只存在于市场源的依赖不会被解析到 |
| 解析 | 先用缓存，缺文件时联网 |
| 更新 | 同一操作：写入新版本 |

## 路由

前缀 `/api/market`。

| 方法 | 路径 | 请求体 | 效果 |
|---|---|---|---|
| GET | `` | — | 目录：`{"sources", "plugins"}`；`?refresh=true` 重读索引 |
| PUT | `/sources` | `{"sources": [{"name", "url"}]}` | 替换市场源；返回重读后的目录；非法为 422 |
| POST | `/install` | `{"source", "name", "version"?}` | 安装或更新；被拒绝为 422；成功后 `restart-scheduled`（受管理）或 `saved-restart-required` |

## agent

`plugin_manager`（`pyxis-harness-plugin-manager`）经 `ctx.get("market")` 使用本服务：

| 动作 | 效果 |
|---|---|
| `market [target=<词>]` | 目录中名称、简介、bundle 含这些词的插件；只读，不需批准 |
| `install_bundle target=<包名>` | 市场源列出该包时从该源安装，否则从默认索引；需批准 |
