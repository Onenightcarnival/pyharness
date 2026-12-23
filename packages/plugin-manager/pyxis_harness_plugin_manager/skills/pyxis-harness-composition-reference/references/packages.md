# Installed plugin packages and bundles

Generated from the `pyxis_harness.plugins` and `pyxis_harness.bundles` entry points of the environment:
`python scripts/gen_packages.py`.
Plugins installed into a profile after generation: `plugin_manager action=list`.

Columns: `kind` is `service` (provides the service under `provides`) or `function` (`apply(ctx, config)`);
`inject` lists the
services the entry waits for; `config` says whether the entry accepts `config`.

## Plugins

| entry point | kind | provides | inject | config | contract |
|---|---|---|---|---|---|
| `pyxis-harness-acp-client` | service | agents |  | yes | Sessions and runs carried by Agent Client Protocol agents: the engines. |
| `pyxis-harness-acp-config` | service | acpConfig | http, webui | yes | The model routes of the registry, MCP servers and skills, given to each engine in the engine's own way. |
| `pyxis-harness-acp-server` | service | acpAgent | agentLoop | no | The harness's deepagents loop as an Agent Client Protocol agent, through ``deepagents-acp``. |
| `pyxis-harness-agent` | service | agents | agentLoop, store | yes | Sessions, runs, approvals, post-restart continuation, on the graphs of ``ctx.agentLoop``. |
| `pyxis-harness-agent-loop-deepagents` | service | agentLoop | llm, tools, prompt, checkpointer | yes | deepagents graph built from the services of other plugins. |
| `pyxis-harness-api` | function |  | http, agents | yes | REST and SSE API over ``ctx.agents``, under ``/api`` on ``ctx.http``. |
| `pyxis-harness-ask-user` | service | askUser | tools | yes | Plugin that provides one service under ``key``. |
| `pyxis-harness-auto-review` | function |  | agentLoop, llm | yes | Auto review permission mode: a model reviews each gated tool call before it runs; a denied call asks the user. Its settings: ``/api/settings/review`` and a block of the General settings tab. |
| `pyxis-harness-checkpoint-memory` | function |  |  | yes | Persistence provider in process memory, for temporary sessions: ``ctx.temporary``. |
| `pyxis-harness-checkpoint-postgres` | function |  |  | yes | Persistence provider on PostgreSQL: ``ctx.checkpointer`` and ``ctx.store``. |
| `pyxis-harness-checkpoint-sqlite` | function |  |  | yes | Persistence provider on SQLite: ``ctx.checkpointer`` and ``ctx.store``. |
| `pyxis-harness-compaction` | service | compaction | agentLoop, llm | yes | Plugin that provides one service under ``key``. |
| `pyxis-harness-config-center` | service | configCenter | http, webui | yes | MCP page, skills and the state of bun. |
| `pyxis-harness-dev-context` | function |  | prompt | yes | Prompt section ``dev-context``: where this harness runs. |
| `pyxis-harness-evolve` | service | evolve | tools, prompt, agentLoop, agents, http | yes | Skills and plugins the agent maintains: versions behind a gate, with rollback. |
| `pyxis-harness-gateway` | service | gateway | llm, http, webui | yes | Local LLM API gateway over the routes of ``ctx.llm``. |
| `pyxis-harness-html` | service | html |  | yes | HTML documents of the workspace: shown as live pages, edited in place, exported as PDF, image or single file. |
| `pyxis-harness-http` | service | http |  | yes | FastAPI root application and uvicorn server. |
| `pyxis-harness-http-client` | service | httpClient | tools, prompt, http, webui | yes | HTTP API request tool: targets, saved requests, history, the ``http_*`` tools and the HTTP page. |
| `pyxis-harness-inspect` | function |  | tools | yes | ``harness_inspect`` tool: read-only view of the running harness. |
| `pyxis-harness-livechat` | service | livechat | http | yes | The voice assistant's host side: the provider key stays here; the page opens each call with a short-lived token. |
| `pyxis-harness-llm` | service | llm |  | yes | The model registry of the harness's own engine: it resolves ``route:model`` specs to LangChain chat models. |
| `pyxis-harness-market` | service | market |  | yes | Plugin markets: package indexes whose plugins are listed, compared with the profile and installed from. |
| `pyxis-harness-mcp` | service | mcp | tools | yes | MCP servers as tools: the registry of the harness's own engine connects them at start. |
| `pyxis-harness-mcp-servers` | service | mcp |  | yes | MCP servers as data: how each is reached, its credentials by reference, a test of the connection. |
| `pyxis-harness-memory` | service | memory | tools, prompt, http | yes | Career memory: store, tools, prompt section, routes and the Memory page module. |
| `pyxis-harness-models` | service | llm |  | yes | Model routes as data: endpoints, credentials, model catalogs, the default; ``route:model`` specs. |
| `pyxis-harness-otel` | service | otel | http, webui | yes | Turn traces to an OTLP backend; the Observability settings page. |
| `pyxis-harness-plugin-manager` | function |  | tools, prompt, agentLoop | yes | ``plugin_manager`` tool, the plugin-authoring skills, the package and plugin-source mounts, the prompt sections. |
| `pyxis-harness-prompt` | service | prompt |  | no | Ordered system-prompt sections. |
| `pyxis-harness-rdb` | service | rdb | tools, prompt, http | yes | Database workbench: profiles, connections, tools, routes and the Database page module. |
| `pyxis-harness-s3` | service | s3 | tools, prompt, http | yes | S3 browser: profiles, clients, tools, routes and the S3 page module. |
| `pyxis-harness-subscriptions` | service | subscriptions | llm, http, webui | yes | Subscriptions: providers, model routes, the AI subscriptions page. |
| `pyxis-harness-terminal` | service | terminal | tools, http | yes | Plugin that provides one service under ``key``. |
| `pyxis-harness-tools` | service | tools |  | no | Tool registry and the ``tools/execute`` → ``tools/result`` pipeline. |
| `pyxis-harness-voice` | service | voice | http | yes | Voice mode's host side: the speech service's key stays here, the page sends recordings and sentences. |
| `pyxis-harness-web-tools` | service | web | tools | yes | Plugin that provides one service under ``key``. |
| `pyxis-harness-web-ui` | service | webui | http | yes | The Web UI page and the client-module registry. |
| `pyxis-harness-workspace` | function |  | tools | yes | Workspace provider: ``ctx.workspace`` (workspace registry), ``ctx.backend`` (default deepagents backend) and the HTTP routes of workspaces and their files. |
| `pyxis-harness-workspace-changes` | service | workspaceChanges | agents, workspace | yes | Per-turn changed-file summaries and diffs. |
| `pyxis-harness-workspaces` | function |  |  | yes | Workspaces without an engine: ``ctx.workspace`` (workspace registry) and the HTTP routes of workspaces and files. |

## Bundles

| bundle | title | description | entries (patch op ids) |
|---|---|---|---|
| `acp` | ACP | Sessions and runs carried by Agent Client Protocol agents, with the HTTP API and the Web UI. Without the harness's own engine. | `llm`, `agents`, `workspace`, `workspace-changes`, `market`, `http`, `api`, `web-ui`, `mcp`, `config-center`, `acp-config`, `otel`, `voice`, `livechat` |
| `base` | Base | The harness itself. The kernel services, the agent loop, persistence, the HTTP API and Web UI, the toolkit pages and the web tools. | `llm`, `tools`, `prompt`, `mcp`, `web-tools`, `ask-user`, `checkpoint`, `checkpoint-temporary`, `workspace`, `agent-loop`, `agents`, `auto-review`, `compaction`, `workspace-changes`, `inspect`, `plugin-manager`, `market`, `dev-context`, `http`, `api`, `web-ui`, `memory`, `rdb`, `s3`, `config-center`, `otel`, `subscriptions`, `gateway`, `http-client`, `terminal`, `html`, `voice`, `livechat`, `evolve` |
