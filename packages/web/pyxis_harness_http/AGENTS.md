# pyxis-harness-http

FastAPI 应用及其 uvicorn 服务器。

| 项 | 值 |
|---|---|
| 条目 | `http`（`base` bundle） |
| 服务 | `HttpService`，`ctx.http` |

## 文件

| 文件 | 内容 |
|---|---|
| `__init__.py` | 导出 |
| `service.py` | `HttpService`、`HttpConfig` |
| `origin.py` | `same_origin_loopback`：只应答本机上 harness 自己页面的路由依赖 |

## 服务

| 成员 | 契约 |
|---|---|
| `include_router` | 前缀下的 router；归调用方插件所有 |
| `mount` | 路径上的子应用；归调用方插件所有 |
| `routes` | 展平的路由列表 |

## 服务器

| 事件 | 服务器 |
|---|---|
| `app/serve` | 先绑定 socket，再启动 uvicorn；绑定出错则启动失败 |
| `app/stopping` | 停止接收请求；进行中的请求有 `shutdown_timeout` |

## 请求的来源（`origin.py`）

`same_origin_loopback`：FastAPI 路由依赖；不成立时 403。

| 检查 | 拒绝的情形 |
|---|---|
| 对端地址是回环地址 | 其他机器 |
| `Host` 头是回环主机名 | 解析到本机的外部域名 |
| `Sec-Fetch-Site` 不是 `cross-site` | 其他站点的页面 |
| 带 `Origin` 时，它与 `Host` 同主机同端口 | 其他来源的脚本 |

| 使用方 | 路由 |
|---|---|
| `pyxis-harness-voice` | `/api/voice` |
| `pyxis-harness-evolve` | `/api/evolve` |
| `pyxis-harness-livechat` | `/api/livechat` |
