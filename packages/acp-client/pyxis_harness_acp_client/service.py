from __future__ import annotations

import asyncio
import contextlib
import re
import time
from collections.abc import AsyncGenerator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, ClassVar

from acp import PROTOCOL_VERSION, RequestError, connect_to_agent, spawn_agent_process
from acp.schema import (
    AllowedOutcome,
    ClientCapabilities,
    DeniedOutcome,
    ImageContentBlock,
    Implementation,
    RequestPermissionResponse,
    TextContentBlock,
)
from pydantic import BaseModel, Field, ValidationError, model_validator

import pyxis_harness
from pyxis_harness import manage
from pyxis_harness_sessions import (
    NAMESPACE,
    FileRecords,
    Records,
    RunHandle,
    RunInput,
    SessionBusy,
    SessionConfig,
    SessionService,
)

from .transcript import Steps, Transcript, events_of

TRANSCRIPTS = ("pyharness", "transcripts")  # + (session_id,): one record per run, its messages
CANCEL_GRACE = 10.0  # seconds a cancelled prompt has to settle
ALLOW, REJECT = ("allow_once", "allow_always"), ("reject_once", "reject_always")
ENGINE_ID = re.compile(r"^[a-z0-9][a-z0-9_-]*$")  # an engine's id is the name of its data directory
DEFAULT_WORKSPACE = "default-workspace"


class EngineConfig(BaseModel):
    """One ACP agent the harness can give sessions to: a process to spawn, or a service of this harness."""

    title: str | None = Field(None, description="Name shown for the engine; none: its id.")
    command: str | None = Field(None, description="Executable of the ACP agent; it speaks over its standard streams.")
    args: list[str] = Field(default_factory=list, description="Arguments of the command.")
    env: dict[str, str] = Field(default_factory=dict, description="Added to the environment of the agent's process.")
    service: str | None = Field(
        None, description="Service of this harness whose `connect()` gives the link to an agent in this process."
    )
    harness: bool = Field(
        False, description="The agent is `pyh acp`: configuration reaches it as a patch of its profile."
    )

    @model_validator(mode="after")
    def _one_source(self) -> EngineConfig:
        if bool(self.command) == bool(self.service):
            raise ValueError("an engine is either a `command` to spawn or a `service` of this harness")
        return self


class AcpClientConfig(SessionConfig):
    engines: dict[str, EngineConfig] = Field(default_factory=dict, description="The ACP agents, by engine id.")
    default: str | None = Field(None, description="Engine of a new session that names none; none: the first.")
    workspace: str | None = Field(None, description="Working directory of a session that names none.")
    data: str | None = Field(None, description="Directory of the engines' data directories; none: the profile's.")

    @model_validator(mode="after")
    def _ids(self) -> AcpClientConfig:
        for engine in self.engines:
            if not ENGINE_ID.match(engine):
                raise ValueError(f"engine id {engine!r}: lower-case letters, digits, `-` and `_`")
        if self.default is not None and self.default not in self.engines:
            raise ValueError(f"default engine {self.default!r} is not one of the engines")
        return self


class AcpError(RuntimeError):
    """The agent refused a request, or ended a turn in a way the harness reports as a failure."""


@dataclass
class Permission:
    """One ``session/request_permission`` that waits for the user."""

    id: str
    title: str
    args: dict[str, Any]
    options: list[Any]
    answer: asyncio.Future[Any]

    def interrupt(self) -> dict[str, Any]:
        """The request as a pending approval of the session, in the shape the page reads."""
        action = {"name": self.title, "args": self.args, "description": self.title}
        review = {"action_name": self.title, "allowed_decisions": ["approve", "reject"]}
        return {"id": self.id, "value": {"action_requests": [action], "review_configs": [review]}}

    def decide(self, decision: dict[str, Any] | None) -> None:
        """Answer with the option of a decision: ``approve``, ``reject``; ``None`` cancels the request."""
        wanted = () if decision is None else ALLOW if decision.get("type") == "approve" else REJECT
        option = next((o for kind in wanted for o in self.options if o.kind == kind), None)
        outcome = DeniedOutcome() if option is None else AllowedOutcome(option_id=option.option_id)
        if not self.answer.done():
            self.answer.set_result(RequestPermissionResponse(outcome=outcome))


@dataclass
class Engine:
    """One configured agent: its records, and its connection once a session needs it."""

    id: str
    config: EngineConfig
    records: FileRecords
    conn: Any = None
    loads: bool = False  # the agent restores a session it created in an earlier generation
    modes: list[dict[str, Any]] = field(default_factory=list)  # session modes, as the agent last named them
    mcp: dict[str, bool] = field(default_factory=dict)  # MCP transports besides stdio the agent declared
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    stack: contextlib.AsyncExitStack = field(default_factory=contextlib.AsyncExitStack)

    def describe(self, default: bool) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.config.title or self.id,
            "kind": "process" if self.config.command else "service",
            "connected": self.conn is not None,
            "default": default,
            "modes": list(self.modes),
            "harness": self.config.harness,
        }

    def learn(self, state: Any) -> str | None:
        """Take the session modes an answer of the agent names; returns the current one."""
        if state is None:
            return None
        self.modes = [{"id": m.id, "title": m.name, "description": m.description or ""} for m in state.available_modes]
        return state.current_mode_id

    def knows(self, mode: str) -> bool:
        return not self.modes or any(m["id"] == mode for m in self.modes)


@dataclass
class Live:
    """One session of an agent as its connection holds it."""

    engine: Engine
    inbox: asyncio.Queue[tuple[str, Any]] = field(default_factory=asyncio.Queue)
    prompt: asyncio.Task[Any] | None = None
    permission: Permission | None = None
    mode: str | None = None
    model: str | None = None  # the value of the agent's `model` option
    models: list[str] = field(default_factory=list)  # the values that option offers
    loading: bool = False  # updates of a history replay are not run events
    names: dict[str, str] = field(default_factory=dict)  # title by id of the calls without a result yet
    edits: set[str] = field(default_factory=set)  # of them, the calls that came with their diff
    rejected: set[str] = field(default_factory=set)  # of them, the calls the user rejected

    def results(self, calls: list[str]) -> list[dict[str, Any]]:
        """Results for calls the agent sends none for: succeeded, or rejected by the user."""
        events = []
        for call in calls:
            name = self.names.pop(call, None)
            refused = call in self.rejected
            self.edits.discard(call)
            self.rejected.discard(call)
            if name is not None:
                status, content = ("error", "rejected") if refused else ("success", "")
                events.append({"type": "tool_result", "id": call, "name": name, "status": status, "content": content})
        return events

    def events(self, update: Any) -> list[dict[str, Any]]:
        """
        The run events of one ``session/update``, with the results an agent leaves out.

        | an agent that sends no result for a call   | the call's result                                   |
        |--------------------------------------------|-----------------------------------------------------|
        | an edit that came with its diff            | when the agent goes on: its next text or thought    |
        | any call                                   | when the prompt ends with ``end_turn`` (``results``) |
        """
        out: list[dict[str, Any]] = []
        for event in events_of(update, self.names):
            kind = event["type"]
            if kind in ("token", "reasoning"):
                out.extend(self.results(sorted(self.edits)))
            elif kind == "tool_call" and "old_string" in event["args"]:
                self.edits.add(event["id"])
            elif kind == "tool_result":
                self.edits.discard(event["id"])
                self.rejected.discard(event["id"])
            out.append(event)
        return out


def _model_option(answer: Any) -> tuple[str | None, list[str]]:
    """The agent's session option `model` in an answer to `session/new` or `session/load`: its value, its choices."""
    for option in getattr(answer, "config_options", None) or []:
        select = getattr(option, "root", option)
        if getattr(select, "id", None) != "model":
            continue
        values = [value for choice in select.options or [] if isinstance(value := getattr(choice, "value", None), str)]
        return getattr(select, "current_value", None), values
    return None, []


class Peer:
    """What the agent may ask of the harness: to take a session's updates, and to ask the user for a permission."""

    def __init__(self, sessions: dict[str, Live]) -> None:
        self.sessions = sessions

    def on_connect(self, conn: Any) -> None:
        return None

    async def session_update(self, session_id: str, update: Any, **kwargs: Any) -> None:
        live = self.sessions.get(session_id)
        if live is not None and not live.loading:
            live.inbox.put_nowait(("update", update))

    async def request_permission(self, session_id: str, tool_call: Any, options: list[Any], **kwargs: Any) -> Any:
        live = self.sessions.get(session_id)
        if live is None:
            return RequestPermissionResponse(outcome=DeniedOutcome())
        args = tool_call.raw_input if isinstance(tool_call.raw_input, dict) else {}
        title = tool_call.title or tool_call.tool_call_id
        asked = Permission(tool_call.tool_call_id, title, args, options, asyncio.get_running_loop().create_future())
        live.inbox.put_nowait(("permission", asked))
        return await asked.answer


class AcpAgentService(SessionService):
    """
    Sessions and runs carried by Agent Client Protocol agents: the engines.

    | of :class:`SessionService`    | here                                                                   |
    |-------------------------------|------------------------------------------------------------------------|
    | ``records``                   | files under the engine's data directory: ``<data>/<engine>/``          |
    | a session's engine            | ``engine`` of its record; a new session names one, else the default    |
    | a session's id                | the agent's session id (``session/new``)                               |
    | a run from a message          | one ``session/prompt``; text and images                                |
    | a run from approval decisions | the answer to the waiting ``session/request_permission``; its prompt goes on |
    | ``pending()``                 | the permission request that waits                                      |
    | ``messages()``                | the transcript recorded from the runs                                  |
    | ``cancel()``                  | ``session/cancel``, then the prompt's end                              |
    | a session's permission mode   | the agent's session mode of the same id                                |
    | agent presets, temporary sessions, answers to questions, manual compaction, continuing a failed turn | refused |

    | engine                | connection, made when a session first needs it                   |
    |-----------------------|------------------------------------------------------------------|
    | ``command``           | a process spawned with it, over its standard streams             |
    | ``service``           | that service's ``connect()``: an agent in this process           |
    """

    name = "pyxis-harness-acp-client"
    inject: ClassVar[list[str]] = []
    Config = AcpClientConfig

    def __init__(self, ctx: Any, config: AcpClientConfig) -> None:
        super().__init__(ctx, config)
        self.engines: dict[str, Engine] = {}
        self._live: dict[str, Live] = {}
        self._owner: dict[str, str] = {}  # session id -> engine id

    # ------------------------------------------------------------------ engines
    async def _build(self) -> None:
        root = self._data()
        self.engines = {
            engine: Engine(engine, config, FileRecords(root / engine)) for engine, config in self.config.engines.items()
        }

    def _data(self) -> Path:
        if self.config.data:
            return Path(self.config.data).expanduser()
        profile = self.ctx.get("profile", None)
        return Path(profile.data) if profile is not None and hasattr(profile, "data") else Path.cwd() / "data"

    def _require_ready(self) -> None:
        if not self.engines:
            raise RuntimeError("no ACP engine: none is configured, or the harness is not ready yet")

    def default_engine(self) -> str | None:
        return self.config.default or next(iter(self.engines), None)

    def list_engines(self) -> list[dict[str, Any]]:
        """The engines: ``id``, ``title``, ``kind``, ``connected``, ``default``, ``modes`` (once it has named them)."""
        default = self.default_engine()
        return [engine.describe(engine.id == default) for engine in self.engines.values()]

    async def _connect(self, engine: Engine) -> Any:
        """The connection to the engine's agent; made, and the agent initialized, on first use."""
        async with engine.lock:
            if engine.conn is not None:
                return engine.conn
            peer: Any = Peer(self._live)  # the methods the agent is told it may call
            config = engine.config
            try:
                if config.command:
                    given = self._given(engine)
                    env = {**config.env, **given["env"]}
                    spawned = spawn_agent_process(peer, config.command, *config.args, *given["args"], env=env or None)
                    conn, _process = await engine.stack.enter_async_context(spawned)
                else:
                    conn = connect_to_agent(peer, self.ctx.get(config.service or "").connect())
                    engine.stack.push_async_callback(conn.close)
                client = Implementation(name="pyxis-harness", title="PyxisHarness", version=pyxis_harness.__version__)
                answer = await conn.initialize(
                    protocol_version=PROTOCOL_VERSION, client_capabilities=ClientCapabilities(), client_info=client
                )
            except Exception as exc:
                await engine.stack.aclose()
                engine.stack = contextlib.AsyncExitStack()
                raise AcpError(f"engine {engine.id}: could not start its agent: {exc}") from exc
            capabilities = answer.agent_capabilities
            engine.loads = bool(capabilities and capabilities.load_session)
            transports = capabilities.mcp_capabilities if capabilities else None
            engine.mcp = {"http": bool(transports and transports.http), "sse": bool(transports and transports.sse)}
            engine.conn = conn
            return conn

    def _given(self, engine: Engine) -> dict[str, Any]:
        """What the configuration service gives the engine's process: more arguments, more environment."""
        service = self.ctx.get("acpConfig", None)
        if service is None:
            return {"args": [], "env": {}}
        config = engine.config
        return service.launch(engine.id, harness=config.harness, args=list(config.args), home=engine.records.root)

    def _servers(self, engine: Engine) -> list[Any]:
        """The MCP servers a session of the engine is opened with."""
        service = self.ctx.get("acpConfig", None)
        if service is None:
            return []
        return service.session_servers(engine.id, harness=engine.config.harness, **engine.mcp)

    async def stop(self) -> None:
        await super().stop()
        for engine in self.engines.values():
            await engine.stack.aclose()
            engine.conn = None

    # ------------------------------------------------------------------ the engines, changed while running
    def _saved(self) -> dict[str, Any]:
        """The engines of the profile patch: those a user set, apart from what a bundle or a later layer gives."""
        profile = self.ctx.get("profile", None)
        ops = profile.patch_ops_raw() if profile is not None else []
        config = next((op.get("config") or {} for op in reversed(ops) if op.get("id") == self.ctx.entry_id), {})
        return dict(config.get("engines") or {})

    async def _save(self, engines: dict[str, Any]) -> None:
        profile = self.ctx.get("profile", None)
        if profile is not None:
            await manage.set_entry_config(profile, self.ctx.entry_id, {"engines": engines}, merge=True, preflight=False)

    def describe_engines(self) -> list[dict[str, Any]]:
        """``list_engines()`` with how each is started; ``provided``: not the profile's own, so not its to change."""
        saved = self._saved()
        out = []
        for row in self.list_engines():
            config = self.engines[row["id"]].config
            started = config.model_dump(include={"command", "args", "env", "service"})
            out.append({**row, **started, "provided": row["id"] not in saved})
        return out

    async def set_engine(self, engine_id: str, config: dict[str, Any]) -> None:
        """Add an engine, or change how one is started; a running one is started over. Kept in the profile patch."""
        if not ENGINE_ID.match(engine_id):
            raise ValueError(f"engine id {engine_id!r}: lower-case letters, digits, `-` and `_`")
        try:
            parsed = EngineConfig.model_validate(config)
        except ValidationError as exc:
            raise ValueError("; ".join(error["msg"] for error in exc.errors())) from None
        known = self.engines.get(engine_id)
        if known is not None:
            await self.restart_engine(engine_id)
            known.config = parsed
        else:
            self.engines[engine_id] = Engine(engine_id, parsed, FileRecords(self._data() / engine_id))
        self.config.engines[engine_id] = parsed
        await self._save({**self._saved(), engine_id: parsed.model_dump(mode="json", exclude_defaults=True)})

    async def remove_engine(self, engine_id: str) -> None:
        """Take an engine of the profile patch away; its data directory stays."""
        if engine_id not in self._saved():
            raise ValueError(f"engine {engine_id!r} is not this profile's to remove")
        await self.restart_engine(engine_id)
        self.engines.pop(engine_id, None)
        self.config.engines.pop(engine_id, None)
        if self.config.default == engine_id:
            self.config.default = None
        profile = self.ctx.get("profile", None)
        if profile is not None:
            kept = {key: value for key, value in self._saved().items() if key != engine_id}
            entry = {**self._entry_config(), "engines": kept}
            await manage.set_entry_config(profile, self.ctx.entry_id, entry, merge=False, preflight=False)

    def _entry_config(self) -> dict[str, Any]:
        profile = self.ctx.get("profile", None)
        ops = profile.patch_ops_raw() if profile is not None else []
        return dict(next((op.get("config") or {} for op in reversed(ops) if op.get("id") == self.ctx.entry_id), {}))

    async def restart_engine(self, engine_id: str) -> None:
        """
        End the engine's process; the next session that needs it starts it again, with the configuration then
        current. Refused while one of its sessions runs a turn; a waiting permission request is cancelled.
        """
        engine = self.engines.get(engine_id)
        if engine is None:
            raise ValueError(f"unknown engine {engine_id!r}")
        held = [sid for sid, live in self._live.items() if live.engine is engine]
        if any(self.busy(sid) for sid in held):
            raise SessionBusy(f"engine {engine_id} has a session with a running turn")
        async with engine.lock:
            for sid in held:
                live = self._live.pop(sid)
                if engine.conn is not None and (live.prompt is not None or live.permission is not None):
                    await self._abort(sid, live)
            await engine.stack.aclose()
            engine.stack = contextlib.AsyncExitStack()
            engine.conn = None

    async def connect_engine(self, engine_id: str) -> None:
        """Start the engine now, so that what it was given shows; a failure is raised as :class:`ValueError`."""
        engine = self.engines.get(engine_id)
        if engine is None:
            raise ValueError(f"unknown engine {engine_id!r}")
        try:
            await self._connect(engine)
        except AcpError as exc:
            raise ValueError(str(exc)) from None

    async def _engine_of(self, session_id: str) -> Engine | None:
        known = self._owner.get(session_id)
        if known in self.engines:
            return self.engines[known]
        for engine in self.engines.values():
            if await engine.records.aget(NAMESPACE, session_id) is not None:
                self._owner[session_id] = engine.id
                return engine
        return None

    # ------------------------------------------------------------------ records
    @property
    def records(self) -> Records:
        engine = self.default_engine()
        if engine is None:
            raise RuntimeError("no ACP engine is configured")
        return self.engines[engine].records

    def _stores(self) -> list[Records]:
        return [engine.records for engine in self.engines.values()]

    def _store(self, record: dict[str, Any]) -> Records:
        return self.engines[record["engine"]].records

    async def store_for(self, session_id: str) -> Records:
        engine = await self._engine_of(session_id)
        return engine.records if engine is not None else self.records

    # ------------------------------------------------------------------ sessions
    def _cwd(self, workspace: str | None) -> str:
        workspaces = self.ctx.get("workspace", None)
        if workspaces is not None and hasattr(workspaces, "open"):
            return str(workspaces.open(workspace).root)
        if workspace:
            return workspace
        if self.config.workspace:
            return str(Path(self.config.workspace).expanduser())
        profile = self.ctx.get("profile", None)
        documents = getattr(profile, "documents", None)
        root = Path(documents) / DEFAULT_WORKSPACE if documents is not None else Path.cwd()
        root.mkdir(parents=True, exist_ok=True)
        return str(root)

    async def _admit(self, settings: dict[str, Any]) -> dict[str, Any]:
        if settings.get("temporary"):
            raise ValueError("an ACP engine has no temporary sessions")
        if settings.get("preset"):
            raise ValueError("an ACP engine has no agent presets")
        engine = settings.get("engine") or self.default_engine()
        if engine not in self.engines:
            raise ValueError(f"unknown engine {engine!r}; configured: {', '.join(self.engines) or 'none'}")
        workspace = settings.get("workspace")
        workspaces = self.ctx.get("workspace", None)
        if workspaces is not None and hasattr(workspaces, "open"):
            opened = workspaces.open(workspace)
            workspace = None if opened is workspaces.default else str(opened.root)
            await workspaces.remember(workspace)
        elif workspace:
            root = Path(workspace).expanduser()
            if not root.is_absolute() or not root.is_dir():
                raise ValueError(f"workspace {workspace!r} is not an absolute path of a directory")
            workspace = str(root.resolve())
        return {**settings, "engine": engine, "workspace": workspace or None}

    async def _renew(self, engine: Engine) -> None:
        """
        Start the engine over when what it was given is no longer current: a model added in Settings, an MCP
        server, a skill. Only an engine that loads its sessions again, and only while none of its other
        sessions runs a turn; otherwise it goes on as it is until it is applied by hand.
        """
        service = self.ctx.get("acpConfig", None)
        if service is None or engine.conn is None or not engine.loads or service.is_current(engine.id):
            return
        held = {sid: live for sid, live in self._live.items() if live.engine is engine}
        if any(live.prompt is not None and not live.prompt.done() for live in held.values()):
            return
        async with engine.lock:
            for sid in held:
                self._live.pop(sid)
            await engine.stack.aclose()
            engine.stack = contextlib.AsyncExitStack()
            engine.conn = None

    async def _new_session_id(self, settings: dict[str, Any]) -> str:
        engine = self.engines[settings["engine"]]
        await self._renew(engine)
        conn = await self._connect(engine)
        try:
            answer = await conn.new_session(cwd=self._cwd(settings["workspace"]), mcp_servers=self._servers(engine))
        except RequestError as exc:
            raise ValueError(f"engine {engine.id} did not open a session: {exc}") from None
        current = engine.learn(answer.modes)
        wanted = settings.get("mode")
        if wanted and not engine.knows(wanted):
            raise ValueError(f"unknown mode {wanted!r}; engine {engine.id} has {self._mode_names(engine)}")
        settings["mode"] = wanted or current
        live = self._live[answer.session_id] = Live(engine, mode=current)
        live.model, live.models = _model_option(answer)
        self._owner[answer.session_id] = engine.id
        return answer.session_id

    @staticmethod
    def _mode_names(engine: Engine) -> str:
        return ", ".join(m["id"] for m in engine.modes) or "none"

    async def set_mode(self, session_id: str, mode: str | None) -> dict[str, Any] | None:
        """Switch the permission mode: one of the engine's session modes; the next run sets it there."""
        engine = await self._engine_of(session_id)
        if mode and engine is not None and not engine.knows(mode):
            raise ValueError(f"unknown mode {mode!r}; engine {engine.id} has {self._mode_names(engine)}")
        return await self._set(session_id, "mode", mode)

    async def set_preset(self, session_id: str, preset: str | None) -> dict[str, Any] | None:
        """Refused: an ACP engine has no agent presets."""
        raise ValueError("an ACP engine has no agent presets")

    async def _open(self, record: dict[str, Any]) -> Live:
        """The session as its engine's connection holds it, loaded again after a restart, in the record's mode."""
        session_id = record["id"]
        engine = self.engines.get(record.get("engine") or "")
        if engine is None:
            raise AcpError(f"the session's engine {record.get('engine')!r} is not configured")
        await self._renew(engine)
        conn = await self._connect(engine)
        live = self._live.get(session_id)
        if live is None:
            if not engine.loads:
                raise AcpError("the agent does not restore sessions of an earlier generation")
            live = self._live[session_id] = Live(engine, loading=True)
            try:
                answer = await conn.load_session(
                    cwd=self._cwd(record.get("workspace")), session_id=session_id, mcp_servers=self._servers(engine)
                )
            except RequestError as exc:
                del self._live[session_id]
                raise AcpError(f"the agent could not load the session: {exc}") from None
            live.loading = False
            live.mode = engine.learn(answer.modes if answer is not None else None)
            live.model, live.models = _model_option(answer)
        wanted = record.get("mode")
        if wanted and engine.modes and engine.knows(wanted) and wanted != live.mode:
            await conn.set_session_mode(session_id=session_id, mode_id=wanted)
            live.mode = wanted
        await self._select_model(live, session_id, record.get("model"))
        return live

    async def _select_model(self, live: Live, session_id: str, spec: str | None) -> None:
        """
        Make the agent's `model` option the session's model.

        | the session's model                       | result                                              |
        |-------------------------------------------|-----------------------------------------------------|
        | none chosen                               | the registry's default, where there is one          |
        | a value the agent offers, as `route:model`| set, unless it is the current one                   |
        | or as the model's own id                  |                                                     |
        | not offered, by the harness's own engine  | :class:`AcpError`: it was started before the model  |
        |                                           | was configured                                      |
        | not offered by another agent; no option   | the agent keeps its own model                       |
        """
        registry = self.ctx.get("llm", None)
        spec = spec or getattr(registry, "default", None)
        if not spec or not live.models:
            return
        value = next((v for v in (spec, spec.partition(":")[2]) if v in live.models), None)
        if value is None:
            if live.engine.config.harness:
                raise AcpError(
                    f"engine {live.engine.id} does not have the model {spec}; apply the configuration to start "
                    "it over with the current models"
                )
            return
        if value != live.model:
            await live.engine.conn.set_config_option(config_id="model", session_id=session_id, value=value)
            live.model = value

    async def _forget(self, record: dict[str, Any]) -> None:
        self._live.pop(record["id"], None)
        self._owner.pop(record["id"], None)
        store = self._store(record)
        for item in await store.asearch((*TRANSCRIPTS, record["id"]), limit=10000):
            await store.adelete((*TRANSCRIPTS, record["id"]), item.key)

    async def messages(self, session_id: str) -> list[dict[str, Any]]:
        items = await (await self.store_for(session_id)).asearch((*TRANSCRIPTS, session_id), limit=10000)
        runs = sorted((dict(i.value) for i in items), key=lambda r: r.get("at", 0))
        return [message for run in runs for message in run.get("messages", [])]

    async def pending(self, session_id: str) -> list[dict[str, Any]]:
        live = self._live.get(session_id)
        return [live.permission.interrupt()] if live is not None and live.permission is not None else []

    # ------------------------------------------------------------------ runs
    async def _events(
        self, handle: RunHandle, run: RunInput, record: dict[str, Any] | None, model: str | None
    ) -> AsyncGenerator[dict[str, Any]]:
        if record is None:
            raise AcpError(f"no session {handle.session_id}")
        if run.kind in ("answer", "compact", "retry") or run.resume is not None:
            raise AcpError(f"a run of kind {run.kind} is not available with an ACP agent")
        session_id = record["id"]
        live = await self._open(record)
        transcript = Transcript()
        steps = Steps(handle.recorder)
        started = time.time()
        if run.decisions is not None:
            asked, live.permission = live.permission, None
            if asked is None or live.prompt is None:
                raise AcpError("no permission request is waiting; it does not outlast a restart")
            decision = run.decisions[0] if run.decisions else None
            if decision is not None and decision.get("type") != "approve":
                live.rejected.add(asked.id)
            asked.decide(decision)
        else:
            if live.prompt is not None and not live.prompt.done():
                raise AcpError("the agent is still working on the earlier prompt")
            transcript.human(run.content or "", run.images, run.marker)
            live.names.clear()  # calls an earlier prompt left without a result are not this prompt's
            live.edits.clear()
            live.rejected.clear()
            blocks: list[Any] = [TextContentBlock(text=run.content or "")]
            for url in run.images or []:
                head, _, data = url.partition(",")
                blocks.append(ImageContentBlock(data=data, mime_type=head.removeprefix("data:").split(";")[0]))
            prompt = live.prompt = asyncio.get_running_loop().create_task(
                live.engine.conn.prompt(prompt=blocks, session_id=session_id)
            )
            prompt.add_done_callback(lambda task, inbox=live.inbox: inbox.put_nowait(("end", task)))
        over = False  # the prompt ended, or it waits for the user: nothing is left to cancel
        try:
            while True:
                kind, item = await live.inbox.get()
                if kind == "update":
                    for event in live.events(item):
                        steps.observe(event)
                        transcript.observe(event)
                        yield event
                elif kind == "permission":
                    live.permission = item
                    over = True
                    steps.end()
                    return
                elif item is live.prompt:
                    live.prompt = None
                    over = True
                    ended = (
                        not item.cancelled() and item.exception() is None and item.result().stop_reason == "end_turn"
                    )
                    for event in [*self._tail(live), *(live.results(list(live.names)) if ended else [])]:
                        steps.observe(event)
                        transcript.observe(event)
                        yield event
                    steps.end()
                    self._settle(item)
                    return
        finally:
            if not over:
                await self._abort(session_id, live)
            if transcript.messages:
                record = {"at": started, "messages": transcript.messages}
                await live.engine.records.aput((*TRANSCRIPTS, session_id), handle.id, record)

    @staticmethod
    def _tail(live: Live) -> list[dict[str, Any]]:
        """Run events of the updates that arrived with the prompt's end."""
        events: list[dict[str, Any]] = []
        kept: list[tuple[str, Any]] = []
        while not live.inbox.empty():
            kind, item = live.inbox.get_nowait()
            if kind == "update":
                events.extend(live.events(item))
            else:
                kept.append((kind, item))
        for entry in kept:
            live.inbox.put_nowait(entry)
        return events

    @staticmethod
    def _settle(prompt: asyncio.Task[Any]) -> None:
        """
        How a prompt ended, as the run's outcome.

        | prompt                                   | run                         |
        |------------------------------------------|-----------------------------|
        | `end_turn`                               | completed                   |
        | `cancelled`                              | cancelled                   |
        | `max_tokens`, `max_turn_requests`, `refusal` | error naming the reason |
        | the agent answered with an error         | error with its message      |
        """
        if prompt.cancelled():
            raise asyncio.CancelledError
        error = prompt.exception()
        if error is not None:
            raise AcpError(str(error)) from error
        reason = prompt.result().stop_reason
        if reason == "cancelled":
            raise asyncio.CancelledError
        if reason != "end_turn":
            raise AcpError(f"the agent stopped the turn: {reason}")

    async def _abort(self, session_id: str, live: Live) -> None:
        """Cancel the session's prompt: tell the agent, drop a waiting permission, wait for the prompt's end."""
        prompt, live.prompt = live.prompt, None
        asked, live.permission = live.permission, None
        with contextlib.suppress(Exception):
            await live.engine.conn.cancel(session_id=session_id)
        if asked is not None:
            asked.decide(None)
        if prompt is not None and not prompt.done():
            _done, waiting = await asyncio.wait({prompt}, timeout=CANCEL_GRACE)
            for task in waiting:
                task.cancel()
        while not live.inbox.empty():
            live.inbox.get_nowait()
