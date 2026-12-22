# pyxis-harness-livechat

语音助手：在会话旁与实时语音模型通话，口头把任务交给这个会话的智能体，办完后口头得知结果。

| 项 | 值 |
|---|---|
| 条目 | `livechat`（`base` bundle） |
| 服务 | `LivechatService`，`ctx.livechat` |
| 注入 | `http`：路由，前缀 `/api/livechat` |
| 可选 | `webui`：浏览器模块；`agents`：会话接任务 |
| 语音服务 | Gemini Live：浏览器凭短期令牌直连它的 WebSocket |
| 数据 | `<profile data>/livechat/transcripts/<会话 id>.jsonl` |
| 对照 | dsh-toolkit 的 `dsh-livechat`（其中的 Gemini 一路） |

## 文件

| 文件 | 内容 |
|---|---|
| `__init__.py` | 导出 |
| `config.py` | 条目配置及其校验；`LIMITS` |
| `config.toml` | 上限与时限 |
| `prompts.toml` | 模型可见的文本：系统指令、任务函数的说明、页面告诉语音模型的话 |
| `gemini.py` | 短期令牌、WebSocket 地址、通话的 setup 消息、系统指令 |
| `transcripts.py` | `TranscriptStore`：每个会话的语音记录 |
| `service.py` | `LivechatService`：设置、密钥、路由 |
| `client.js` | 浏览器模块的入口：右侧栏「语音助手」页、输入框旁的「通话中」、设置分区「语音助手」 |
| `call.js` | ES 模块：`LiveCall`，一次 Gemini Live 通话的 WebSocket |
| `work.js` | ES 模块：`WorkTracker`，会话里智能体的工作及对它的命令 |
| `notes.js` | ES 模块：把工作的状态与变化写成给语音模型的话；语音记录转成记忆 |
| `controller.js` | ES 模块：`LiveController`，一次通话的全部协调 |

`audio.js`（麦克风采集、PCM 播放）取自 `pyxis-harness-voice`，随本条目的模块一并提供。

## 使用

| 操作 | 行为 |
|---|---|
| 打开 | 右侧栏起始页的「语音助手」，或标签菜单 |
| 开始通话 | 浏览器请求麦克风权限；向 harness 取令牌，连上语音服务；状态显示「通话中」 |
| 说话 | 麦克风音频持续发往语音服务；它的语音回复随到随播；开口即打断回复 |
| 交办 | 说出要办的事：语音模型调用 `start_task`，指令作为一条用户消息发到这个会话，智能体照常工作 |
| 追加 | 工作进行中再提要求：`add_to_task`，排在当前这一轮之后，作为下一条消息发出 |
| 停止 | 口头要求停止（`stop_task`），或点「停止任务」：取消正在运行的轮次，丢弃排队的要求 |
| 结果 | 工作结束后，语音助手等双方都安静下来再口头告知 |
| 静音 | 麦克风不再发送；通话保持 |
| 挂断 | 释放麦克风与扬声器；会话里的工作不受影响 |
| 换到另一个会话 | 通话结束 |

通话同一时刻至多一个，属于一个会话。

## 数据流向

| 数据 | 去向 |
|---|---|
| 麦克风音频 | 通话期间持续：浏览器 → 语音服务 |
| 工作的状态与结果、之前的语音记录 | 以文本发给语音服务 |
| 密钥 | profile 的凭据库或环境变量；只在 harness 进程内使用。浏览器拿到的是一次性的短期令牌；设置分区里填的密钥只发到本机的 harness，写入凭据库，不再读回页面 |
| 语音记录 | 两侧的转写、交办与通知、通话的起止：存于本机，按会话一个文件；会话删除时一并删除 |

音频不落盘。

## 通话（`gemini.py`、`call.js`）

| 步骤 | 内容 |
|---|---|
| 令牌 | `POST {base_url}/v1beta/auth_tokens`，头 `x-goog-api-key`；`uses: 1`；`TOKEN_START_WINDOW` 秒内可开连接，连接可用 `TOKEN_LIFETIME` 秒 |
| 连接 | `{base_url}/ws/…GenerativeService.BidiGenerateContentConstrained?access_token=<令牌>`，`http` 根地址对应 `ws` |
| setup | 模型 `models/<model>`；音频回复，音色 `voice`；系统指令；两侧转写；滑动上下文窗口；可恢复会话；会话接任务时带四个任务函数 |
| 麦克风 | 16 kHz 单声道 16 位 PCM，每 80 ms 一条 `realtimeInput.audio` |
| 回复 | `serverContent.modelTurn` 的内联音频（默认 24 kHz）；`interrupted`：停止播放 |
| 转写 | `inputTranscription`、`outputTranscription` 的文本，按到达顺序拼成各自的一句 |
| 函数调用 | `toolCall.functionCalls`；以 `toolResponse` 应答；被 `toolCallCancellation` 撤回的不再应答 |

| 连接的状态 | 含义 |
|---|---|
| `connecting` | 首次连接 |
| `live` | 收到 `setupComplete`；音频在流动 |
| `reconnecting` | 换到一条新连接，凭恢复句柄接续同一会话 |
| `closed` | 结束；失败时带原因 |

| 情形 | 行为 |
|---|---|
| 服务端发来 `goAway` | 立即换连接 |
| 连接意外关闭 | 重连，间隔递增，连续至多 3 次；之后通话以该原因结束 |
| 从未接通就被关闭 | 通话以该原因结束 |
| 用户说完一句（有声 700 ms 以上）后 `STALL_MS` 内服务端毫无反应 | 换连接，并把这句话的音频（至多 15 秒）重发；两次这样的恢复至少相隔 `STALL_COOLDOWN_MS` |
| 令牌离到期不足 1 分钟 | 换连接时重新取 |

## 系统指令与任务函数（`prompts.toml`）

| 部分 | 内容 |
|---|---|
| `[instructions]` 的 `BASE` | 身份：某个会话的语音助手；说话自然、简短，用用户的语言 |
| `TASKS` | 会话接任务时：只做调度与播报，不自称做了工作；何时调用哪个函数；如何对待 `[system note]`；结果先说结论；只在用户口头要求时动工作 |
| `NO_TASKS` | 会话不接任务时：说明自己没有工具 |
| 配置的 `instructions` | 接在内置指令之后 |

| 函数 | 参数 | 作用 |
|---|---|---|
| `start_task` | `instruction` | 把工作交给智能体；有工作在进行时排在它之后 |
| `add_to_task` | `instruction` | 给进行中的工作加一条要求或更正 |
| `stop_task` | | 停止进行中的工作，丢弃排队的要求 |
| `task_status` | | 智能体现在在做什么、最近的进展、上一件工作如何结束 |

每个函数立即返回一句说明；结果稍后由页面告知。

## 工作（`work.js`）

`WorkTracker` 从页面的 `run` 事件读出这个会话的智能体在做什么，并经页面的动作对它下命令。

| 页面的能力 | 用途 |
|---|---|
| 事件 `run` | 轮次的开始（第一个事件）、`token`（正文）、`tool_call`（进展）、`error`、`done` 的 `outcome` |
| 动作 `sendMessage`、`cancelRun` | 发出指令；取消轮次 |
| `state.streaming`、`state.pending` | 是否有轮次在运行；是否在等屏幕上的审批或回答 |
| `GET /api/sessions/{id}` | 用户在主区发出的最新一条消息的文本 |

| 阶段 | 含义 |
|---|---|
| `idle` | 没有工作 |
| `running` | 有轮次在运行，或正在发出排队的下一条 |
| `waiting` | 轮次停在屏幕上的审批或提问 |
| `stopping` | 已要求停止，尚未确认 |
| `stuck` | `STOP_GIVE_UP_MS` 内没能确认停止 |

| 事件 | 时机 | 语音助手是否口头告知 |
|---|---|---|
| `started` | 语音助手交办，或主区开始了一轮 | 否 |
| `merged` | 一条要求排到了进行中的工作之后 | 否 |
| `typed` | 用户在主区发了消息 | 否 |
| `progress` | 智能体调用了工具 | 否 |
| `waiting` | 轮次等屏幕上的回应 | 工作出自语音助手时 |
| `resumed` | 用户在屏幕上回应了 | 否 |
| `stopping`、`stuck` | 要求停止；没能停下 | `stuck`：停止由语音助手发起时 |
| `done`、`failed` | 工作结束 | 工作出自语音助手，且不是用户在屏幕上停的 |
| `stopped` | 工作被停止 | 停止由语音助手发起时 |

| 项 | 契约 |
|---|---|
| 工作的归属 | 语音助手给过指令的算它的（`voice`），否则算屏幕上的（`screen`） |
| 排队的要求 | 当前轮次以 `completed` 结束后，合成一条消息发出；轮次失败、被取消或被停止时丢弃 |
| 结果的文本 | 智能体最后一次工具调用之后的正文 |
| 停止的确认 | 页面不再有运行中的轮次；其间每 `STOP_RETRY_MS` 重发一次取消 |
| 记录条目 | 交办、追加、要求停止各一条 `action`；`typed`、`waiting`、`done`、`failed`、`stopped`、`stuck` 各一条 `notice` |

## 给语音模型的话（`notes.js`、`controller.js`）

文本取自 `prompts.toml` 的 `[notes]`，随 `GET /status` 的 `texts` 下发，由页面填入 `${…}`。

| 途径 | 内容 |
|---|---|
| 函数的应答 | 命令的结果：已开始、已排在后面、正在停止、没有可停的、没能开始及其原因 |
| 背景便签 | `[system note] …`：进展、主区的消息、不由它播报的结果；不要求回复 |
| 播报便签 | `[system note] (tell the user) …`：要它现在告诉用户的事；要求回复 |
| 记忆 | 通话接通时：这个会话语音记录的最近部分（至多 60 条、8000 个字符），不要求回复 |

| 便签的交付 | 规则 |
|---|---|
| 时机 | 语音模型安静时：没有进行中的一问一答、回复已播完、没有未应答的函数调用 |
| 播报便签 | 另需用户已安静 `USER_QUIET_MS` |
| 一问一答久未结束 | 双方 `EXCHANGE_IDLE_MS` 没有声音后不再等待 |
| 进展便签 | 相隔至少 `PROGRESS_NOTE_MS` |
| 顺序 | 同一批里背景在前、播报在后，各合成一条 |
| 命令执行期间产生的事件 | 不另发便签：由函数的应答告知 |
| 接通时已有工作在进行 | 一条背景便签说明它 |

## 语音记录（`transcripts.py`）

| 条目 | 字段 |
|---|---|
| 话语 | `role`（`user`、`model`）、`text`、`time`、`interrupted`？ |
| 命令 | `kind: "action"`、`id`、`action`（`start`、`add`、`stop`）、`text`、`time` |
| 通知 | `kind: "notice"`、`id`、`event`（`typed`、`waiting`、`done`、`failed`、`stopped`、`stuck`）、`text`、`time` |
| 通话 | `kind: "call"`、`event`（`start`、`end`）、`time`、`restored`？ |

| 项 | 契约 |
|---|---|
| `time` | Unix 毫秒 |
| 话语的写入 | 一句说完时；因此读出后按 `time` 排序 |
| 被打断的回复 | `interrupted: true` |
| `restored` | 接通时作为记忆带上的条目数 |
| 一次追加 | 1 – `TRANSCRIPT_BATCH` 条；其中一条不成立则整批拒绝 |
| 一次读取 | 最近 `TRANSCRIPT_READ` 条 |
| 会话删除（`agent/session-delete`） | 记录文件一并删除 |

## 配置

条目的 `config`。后四项由设置分区修改，写入 profile patch，下次通话生效。

| 字段 | 默认 | 含义 |
|---|---|---|
| `credentials` | `GOOGLE_API_KEY`、`GEMINI_API_KEY` | Gemini 密钥的凭据引用，按顺序取第一个有值的；设置分区填的密钥存到第一个引用下 |
| `base_url` | `https://generativelanguage.googleapis.com` | Gemini API 的根地址 |
| `model` | `gemini-4-live` | Gemini Live 模型代码；`models/` 前缀会去掉 |
| `voice` | `Kore` | 预置音色名称 |
| `instructions` | 空 | 接在内置系统指令之后；至多 `INSTRUCTIONS_CHARS` 个字符 |
| `restore_memory` | `true` | 接通时带上之前的语音记录 |

模型代码与音色名：1 – 200 个字符，不含空白。

## 路由

前缀 `/api/livechat`；每个路由先过 `pyxis_harness_http.same_origin_loopback`。

| 路由 | 请求 | 响应 |
|---|---|---|
| `GET /status` | | `{configured, credentials, credential, tasks, settings, texts}`；`credential`：密钥取自的引用（都没有值时为第一个）、`configured`、`source`（`env`、`store`） |
| `GET /settings` | | 四项设置 |
| `PUT /settings` | 设置字段的子集；`api_key`？ | 保存后的设置；省略的字段不变。`api_key`：非空则存到第一个凭据引用下，空字符串则删除那里存的；任一字段不成立时什么都不改 |
| `POST /token` | | `{url, setup, expires_at}`：一次通话的 WebSocket 地址、setup 消息、令牌到期的 Unix 毫秒 |
| `GET /transcript?session=` | | `{entries}` |
| `POST /transcript` | `{session, entries}` | `{written}` |
| `DELETE /transcript?session=` | | `{ok: true}` |

| 失败 | 状态码 |
|---|---|
| 不是本机上 harness 自己的页面发来的 | 403 |
| 字段、密钥、会话 id 或条目不成立 | 422 |
| 密钥未配置 | 503 |
| 语音服务拒绝，或连不上 | 502 |

## 浏览器模块

| 位置 | 内容 |
|---|---|
| `rightbar.tabs` 的「语音助手」 | 语音记录；通话中显示工作及「停止任务」；状态、静音、清空记录、开始通话 / 挂断 |
| `conversation.composer.dock` | 通话期间显示「通话中」；点击打开「语音助手」页 |
| `settings.sections` 的「语音助手」 | 服务密钥（状态、输入框、清除）、模型、音色、附加指令、是否带上之前的记录；点「保存」写入 |

| 服务密钥 | 行为 |
|---|---|
| 状态 | 已配置（来自环境变量或凭据文件，及其引用名），或未配置 |
| 输入框 | 留空保存：密钥不变；填了再保存：写入凭据库，输入框清空 |
| 清除 | 凭据库里存有密钥时出现；删除它 |
| 环境变量里有密钥 | 它优先于凭据库里的 |
| 密钥的格式 | 可打印的 ASCII，不含空白 |

| 状态 | 含义 |
|---|---|
| 未通话 | 没有通话；有记录时可清空 |
| 正在连接… | 取令牌、连接语音服务 |
| 通话中 · 说话即可打断 | 接通，语音模型安静 |
| 正在回答 · 说话即可打断 | 回复正在播放 |
| 通话中 · 已静音 | 麦克风不发送 |
| 正在重新连接… | 换连接接续 |

| 失败 | 显示 |
|---|---|
| 密钥未配置、麦克风不可用 | 通话不开始，状态处显示原因 |
| 连接断开且未能接续 | 通话结束，状态处显示原因 |
| 语音记录读写失败 | 状态处显示原因；通话不受影响 |

## 与 dsh-livechat 的差别

| dsh-livechat | 这里 |
|---|---|
| Gemini Live、Qwen-Omni-Realtime、OpenAI Realtime 三家 | Gemini Live |
| 工作由宿主按会话跟踪，页面长轮询 | 由页面跟踪，只在通话期间 |
| 追加的要求并入正在运行的回合 | 排在当前轮次之后，作为下一条消息 |
| 停止时一并终止会话的后台任务 | 只取消轮次 |
| 语音助手发出的消息在对话里带标记，可与语音记录互相跳转 | 没有标记 |
| 通话外也显示会话的工作 | 只在通话中显示 |
| 没有播报出去的结果留到下次通话 | 不保留 |

## 边界

| 项 | 内容 |
|---|---|
| 与语音模式（`pyxis-harness-voice`）同时开启 | 两者都会收音，语音模式还会朗读智能体的回复；同一时刻用其一 |
| 页面刷新或关闭 | 通话结束；排队中尚未发出的要求丢失 |
| 屏幕上的审批 | 语音助手不能代为批准；停在审批处的工作被要求停止后，审批仍留在屏幕上 |
| 麦克风 | 浏览器只在安全上下文（`localhost`、`127.0.0.1`、HTTPS）里提供 |

不变量：`tests/test_livechat.py`、`tests/js/livechat.test.js`。
