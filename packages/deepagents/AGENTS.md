# pyxis-harness-deepagents

自有引擎：deepagents 循环及其周围绑定 LangChain 的部分。一个发行包，十二个插件。

| 模块 | 条目 | 插件 | 文档 |
|---|---|---|---|
| `pyxis_harness_llm` | `llm` | `pyxis-harness-llm` | [AGENTS.md](pyxis_harness_llm/AGENTS.md) |
| `pyxis_harness_tools` | `tools` | `pyxis-harness-tools` | [AGENTS.md](pyxis_harness_tools/AGENTS.md) |
| `pyxis_harness_prompt` | `prompt` | `pyxis-harness-prompt` | [AGENTS.md](pyxis_harness_prompt/AGENTS.md) |
| `pyxis_harness_workspace` | `workspace` | `pyxis-harness-workspace` | [AGENTS.md](pyxis_harness_workspace/AGENTS.md) |
| `pyxis_harness_agent_loop_deepagents` | `agent-loop` | `pyxis-harness-agent-loop-deepagents` | [AGENTS.md](pyxis_harness_agent_loop_deepagents/AGENTS.md) |
| `pyxis_harness_agent` | `agents` | `pyxis-harness-agent` | [AGENTS.md](pyxis_harness_agent/AGENTS.md) |
| `pyxis_harness_compaction` | `compaction` | `pyxis-harness-compaction` | [AGENTS.md](pyxis_harness_compaction/AGENTS.md) |
| `pyxis_harness_ask_user` | `ask-user` | `pyxis-harness-ask-user` | [AGENTS.md](pyxis_harness_ask_user/AGENTS.md) |
| `pyxis_harness_auto_review` | `auto-review` | `pyxis-harness-auto-review` | [AGENTS.md](pyxis_harness_auto_review/AGENTS.md) |
| `pyxis_harness_checkpoint_sqlite` | `checkpoint` | `pyxis-harness-checkpoint-sqlite` | [AGENTS.md](pyxis_harness_checkpoint_sqlite/AGENTS.md) |
| `pyxis_harness_checkpoint_memory` | `checkpoint-temporary` | `pyxis-harness-checkpoint-memory` | [AGENTS.md](pyxis_harness_checkpoint_memory/AGENTS.md) |
| `pyxis_harness_checkpoint_postgres` | 不在默认组合里 | `pyxis-harness-checkpoint-postgres` | [AGENTS.md](pyxis_harness_checkpoint_postgres/AGENTS.md) |

| 项 | 契约 |
|---|---|
| 合并的范围 | 发行包；模块名、插件名、条目各自不变，各条目照旧可单独关闭或替换 |
| 模块的文档 | 模块目录里的 `AGENTS.md`，随 wheel 安装 |
| 依赖方向 | 依赖内核与 `pyxis-harness-web`（取其中的 `pyxis_harness_sessions`）；`pyxis-harness-web` 不依赖本包 |
