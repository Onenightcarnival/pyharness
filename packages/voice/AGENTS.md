# pyxis-harness-voice

语音模式：说出的话成为会话的下一条消息，回复逐句朗读，说话即可打断。

| 项 | 值 |
|---|---|
| 条目 | `voice`（`base` bundle） |
| 服务 | `VoiceService`，`ctx.voice` |
| 注入 | `http`：路由，前缀 `/api/voice` |
| 可选 | `webui`：浏览器模块 |
| 语音服务 | OpenRouter 形态的 `/audio/transcriptions`（JSON，base64 音频）与 `/audio/speech`（PCM 字节流） |
| 对照 | dsh-toolkit 的 `dsh-voice` |

## 文件

| 文件 | 内容 |
|---|---|
| `__init__.py` | 导出 |
| `config.py` | 条目配置及其校验；`LIMITS` |
| `config.toml` | 上限与时限 |
| `speech.py` | 语音服务的三个请求：转写、合成、模型列表 |
| `service.py` | `VoiceService`：设置、密钥、路由；`same_origin_loopback` |
| `client.js` | 浏览器模块的入口：输入框的语音按钮、设置分区「语音」 |
| `audio.js` | ES 模块：语音检测（`Vad`、`Framer`）、WAV 编解码、麦克风（`MicCapture`）、PCM 播放（`PcmPlayer`） |
| `mode.js` | ES 模块：断句（`SentenceChunker`）、朗读队列（`SpeechQueue`）、语音模式（`VoiceController`） |

## 使用

| 操作 | 行为 |
|---|---|
| 开启 | 点击输入框里的语音按钮；浏览器请求麦克风权限；按钮旁显示状态 |
| 说话 | 检测到语音开始录音，停顿达到设定时长后结束；录音送语音服务转写，转写文本作为一条用户消息发到当前会话 |
| 朗读 | 回复的正文按句合成并顺序播放；代码块、链接地址、Markdown 标记、思考内容、工具调用不朗读 |
| 打断 | 朗读或生成期间开口：播放立即停止；转写出文本后取消正在运行的回合，再把该文本发出 |
| 关闭 | 再次点击按钮，或换到另一个会话；麦克风与扬声器随即释放 |

语音模式同一时刻属于一个会话。没有会话时开启的，跟随它的第一条消息所建的会话。

| 状态 | 含义 |
|---|---|
| 请说话 | 等待语音 |
| 正在听… | 正在录音 |
| 正在识别… | 录音已送转写 |
| 正在思考… | 回合运行中，尚无朗读 |
| 正在回答 · 说话即可打断 | 正在朗读 |

| 失败 | 语音模式 |
|---|---|
| 密钥未配置、麦克风不可用 | 关闭，按钮旁显示原因 |
| 转写、朗读、发送失败 | 保持开启，按钮旁显示原因 |

## 数据流向

| 数据 | 去向 |
|---|---|
| 麦克风录音 | 只有检测到语音的片段：浏览器 → 本机 harness → 语音服务的转写接口 |
| 回复正文 | 逐句发到语音服务的合成接口 |
| 密钥 | profile 的凭据库或环境变量；只在 harness 进程内使用，不下发到浏览器 |

录音与合成音频不落盘。

## 配置

条目的 `config`。后五项由设置分区修改，写入 profile patch，立即生效。

| 字段 | 默认 | 含义 |
|---|---|---|
| `api_key_env` | `OPENROUTER_API_KEY` | 语音服务密钥的凭据引用；与模型提供方 OpenRouter 的密钥是同一个 |
| `base_url` | `https://openrouter.ai/api/v1` | 语音服务接口根地址 |
| `transcription_model` | `qwen/qwen3-asr-1.7b` | 转写模型 |
| `speech_model` | `bytedance-seed/seed-tts-3-0` | 合成模型 |
| `voice` | `multi_female_wenrouzhishijieshuonv_v3_uranus_bigtts` | 合成模型的音色 |
| `language` | 空 | 转写的语言提示（ISO 639-1）；空：由模型识别 |
| `end_silence_ms` | `700` | 停顿判定，毫秒，300 – 2000；下次开启语音模式时生效 |

模型 id 与音色名：1 – 200 个字符，不含空白。

## 路由

前缀 `/api/voice`。

| 路由 | 请求 | 响应 |
|---|---|---|
| `GET /status` | | `{configured, credential: {reference, configured, source}, settings}` |
| `GET /settings` | | 五项设置 |
| `PUT /settings` | 设置字段的子集 | 保存后的设置；省略的字段不变 |
| `GET /models` | | `{transcription: [{id, name}], speech: [{id, name, voices}]}`；缓存 `CATALOG_TTL` 秒 |
| `POST /transcribe` | WAV 文件字节，至多 `AUDIO_BYTES` | `{text}`；没有语音时为空 |
| `POST /speak` | `{text, speech_model?, voice?}`；`text` 1 – `SPEAK_CHARS` 个字符；后两项只作用于本次请求 | 16 位单声道 PCM 流；采样率在响应头 `x-pyh-voice-sample-rate` |

| 失败 | 状态码 |
|---|---|
| 不是本机上 harness 自己的页面发来的 | 403 |
| 字段或请求体不成立 | 400、413、422 |
| 密钥未配置 | 503 |
| 语音服务拒绝，或连不上 | 502 |

`same_origin_loopback`（每个路由先过它）：

| 检查 | 拒绝的情形 |
|---|---|
| 对端地址是回环地址 | 其他机器 |
| `Host` 头是回环主机名 | 解析到本机的外部域名 |
| `Sec-Fetch-Site` 不是 `cross-site` | 其他站点的页面 |
| 带 `Origin` 时，它与 `Host` 同主机同端口 | 其他来源的脚本 |

## 浏览器模块

| 位置 | 内容 |
|---|---|
| `conversation.composer.dock` | 语音按钮与状态 |
| `settings.sections` 的「语音」 | 密钥状态（只读）、识别模型、合成模型、音色与试听、识别语言、停顿判定；更改即保存 |

`client.js` 用 `ctx.module("mode.js")` 取逻辑，`mode.js` 再导入 `audio.js`。

| 页面的能力 | 用途 |
|---|---|
| 事件 `run` | 回合的事件：`token` 的文本送去朗读；`tool_call`、`interrupt` 与 `done` 收尾一段正文；`done` 的 `cancelled` 停止播放 |
| 事件 `session` | 当前会话换了：关闭语音模式 |
| 动作 `sendMessage`、`cancelRun` | 发出转写文本；打断时取消回合 |
| `state.streaming` | 回合是否在运行 |

语音检测（`Vad`）：

| 项 | 契约 |
|---|---|
| 输入 | 16 kHz 单声道，每帧 320 个采样 |
| 噪声基线 | 开启后的前 15 帧取平均；空闲时持续跟踪 |
| 开口 | 音量连续 120 ms 高于阈值（基线的 3 倍，不低于 0.012） |
| 说完 | 音量连续 `end_silence_ms` 低于阈值的 0.6 倍；或满 60 秒 |
| 丢弃 | 有声部分不足 250 ms |
| 朗读期间 | 阈值提高到 2.5 倍；回声消除由浏览器提供 |

断句（`SentenceChunker`）：句末标点处断开；超过 28 个字符后遇逗号断开；满 160 个字符强制断开。

打断：转写文本到达时回合还在运行，先取消，等它结束（至多 5 秒）再发；被取消回合之后到达的文字不朗读。

## 边界

| 项 | 内容 |
|---|---|
| 转写 | 按整段录音，没有流式字幕；单段至多 60 秒 |
| 被打断的回复 | 未朗读的部分不再朗读，文字留在会话里 |
| 麦克风 | 浏览器只在安全上下文（`localhost`、`127.0.0.1`、HTTPS）里提供 |

不变量：`tests/test_voice.py`、`tests/js/voice.test.js`。
