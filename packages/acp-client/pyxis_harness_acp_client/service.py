from __future__ import annotations

import asyncio
import contextlib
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
from pydantic import Field

import pyxis_harness
from pyxis_harness_agent import AgentConfig, AgentService
from pyxis_harness_sessions import NotContinuable, RunHandle, RunInput

from .transcript import Transcript, events_of

TRANSCRIPTS = ("pyharness", "acp-transcripts")  # + (session_id,): one record per run, its messages
CANCEL_GRACE = 10.0  # seconds a cancelled prompt has to settle
ALLOW, REJECT = ("allow_once", "allow_always"), ("reject_once", "reject_always")


class AcpAgentConfig(AgentConfig):
    command: str | None = Field(None, description="Executable of an ACP agent to spawn; none: the `acpAgent` service.")
    args: list[str] = Field(default_factory=list, description="Arguments of the command.")
    env: dict[str, str] = Field(default_factory=dict, description="Environment of the agent's process.")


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
class Live:
    """One session of the agent as this connection holds it."""

    inbox: asyncio.Queue[tuple[str, Any]] = field(default_factory=asyncio.Queue)
    prompt: asyncio.Task[Any] | None = None
    permission: Permission | None = None
    mode: str | None = None
    loading: bool = False  # updates of a history replay are not run events
    names: dict[str, str] = field(default_factory=dict)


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


class AcpAgentService(AgentService):
    """
    Sessions and runs carried by an Agent Client Protocol agent.

    The session records, turn records, bus events, holds and the run handle are :class:`AgentService`'s; the
    run events come from the agent's ``session/update`` notifications instead of a graph.

    | of :class:`AgentService`      | here                                                                   |
    |-------------------------------|------------------------------------------------------------------------|
    | a session's id                | the agent's session id (``session/new``)                               |
    | a run from a message          | one ``session/prompt``; text and images                                |
    | a run from approval decisions | the answer to the waiting ``session/request_permission``; its prompt goes on |
    | `pending()`                   | the permission request that waits                                      |
    | `messages()`                  | the transcript recorded from the runs                                  |
    | `cancel()`                    | ``session/cancel``, then the prompt's end                              |
    | a session's permission mode   | the agent's session mode of the same id                                |
    | agent presets, temporary sessions, answers to questions, manual compaction, continuing a failed turn | refused |

    | agent                 | connection                                                       |
    |-----------------------|------------------------------------------------------------------|
    | `config.command`      | a process spawned with it, over its standard streams             |
    | otherwise             | ``ctx.acpAgent.connect()``: an agent in this process             |
    """

    key = "agents"
    name = "pyxis-harness-acp-client"
    inject: ClassVar[list[str]] = ["store"]
    Config = AcpAgentConfig

    def __init__(self, ctx: Any, config: AcpAgentConfig) -> None:
        super().__init__(ctx, config)
        self.conn: Any = None
        self.loads = False  # the agent restores a session it created in an earlier generation
        self.modes: set[str] = set()
        self._live: dict[str, Live] = {}
        self._exit = contextlib.AsyncExitStack()

    # ------------------------------------------------------------------ connection
    async def _build(self) -> None:
        peer: Any = Peer(self._live)  # the methods the agent is told it may call
        config: AcpAgentConfig = self.config
        if config.command:
            spawned = spawn_agent_process(peer, config.command, *config.args, env=config.env or None)
            self.conn, _process = await self._exit.enter_async_context(spawned)
        else:
            self.conn = connect_to_agent(peer, self.ctx.get("acpAgent").connect())
            self._exit.push_async_callback(self.conn.close)
        client = Implementation(name="pyxis-harness", title="PyxisHarness", version=pyxis_harness.__version__)
        answer = await self.conn.initialize(
            protocol_version=PROTOCOL_VERSION, client_capabilities=ClientCapabilities(), client_info=client
        )
        self.loads = bool(answer.agent_capabilities and answer.agent_capabilities.load_session)

    async def stop(self) -> None:
        await super().stop()
        await self._exit.aclose()
        self.conn = None

    def _require_graph(self) -> Any:
        if self.conn is None:
            raise RuntimeError("the ACP agent is not connected before app/ready")
        return self.conn

    def invalidate_graphs(self) -> None:
        return None

    def _cwd(self, workspace: str | None) -> str:
        workspaces = self.ctx.get("workspace", None)
        if workspaces is None or not hasattr(workspaces, "open"):
            return workspace or str(Path.cwd())
        return str(workspaces.open(workspace).root)

    # ------------------------------------------------------------------ sessions
    async def is_temporary(self, session_id: str) -> bool:
        return False

    async def create_session(self, *args: Any, temporary: bool = False, **kwargs: Any) -> dict[str, Any]:
        if temporary:
            raise ValueError("an ACP agent has no temporary sessions")
        return await super().create_session(*args, **kwargs)

    async def set_mode(self, session_id: str, mode: str | None) -> dict[str, Any] | None:
        """Switch the permission mode: one of the agent's session modes; the next run sets it there."""
        loop = self.ctx.get("agentLoop", None)
        if loop is not None and hasattr(loop, "mode"):
            mode = loop.mode(mode)
        elif mode and self.modes and mode not in self.modes:
            raise ValueError(f"unknown mode {mode!r}; the agent has {', '.join(sorted(self.modes))}")
        return await self._set(session_id, "mode", mode)

    async def set_preset(self, session_id: str, preset: str | None) -> dict[str, Any] | None:
        """Refused: an ACP agent has no agent presets."""
        raise ValueError("an ACP agent has no agent presets")

    async def _new_session_id(
        self, workspace: str | None, mode: str | None, preset: str | None, temporary: bool
    ) -> str:
        answer = await self._require_graph().new_session(cwd=self._cwd(workspace), mcp_servers=[])
        state = answer.modes
        self.modes = {m.id for m in state.available_modes} if state else set()
        self._live[answer.session_id] = Live(mode=state.current_mode_id if state else None)
        return answer.session_id

    async def _open(self, record: dict[str, Any]) -> Live:
        """The session as this connection holds it, loaded again after a restart, in the record's mode."""
        session_id = record["id"]
        live = self._live.get(session_id)
        if live is None:
            if not self.loads:
                raise AcpError("the agent does not restore sessions of an earlier generation")
            live = self._live[session_id] = Live(loading=True)
            try:
                answer = await self.conn.load_session(
                    cwd=self._cwd(record.get("workspace")), session_id=session_id, mcp_servers=[]
                )
            except RequestError as exc:
                del self._live[session_id]
                raise AcpError(f"the agent could not load the session: {exc}") from None
            live.loading = False
            state = answer.modes if answer is not None else None
            self.modes = {m.id for m in state.available_modes} if state else self.modes
            live.mode = state.current_mode_id if state else None
        wanted = record.get("mode")
        if wanted and wanted in self.modes and wanted != live.mode:
            await self.conn.set_session_mode(session_id=session_id, mode_id=wanted)
            live.mode = wanted
        return live

    async def _forget(self, record: dict[str, Any]) -> None:
        await super()._forget(record)
        self._live.pop(record["id"], None)
        store = await self.store_for(record["id"])
        for item in await store.asearch((*TRANSCRIPTS, record["id"]), limit=10000):
            await store.adelete((*TRANSCRIPTS, record["id"]), item.key)

    async def messages(self, session_id: str) -> list[dict[str, Any]]:
        items = await self.ctx.store.asearch((*TRANSCRIPTS, session_id), limit=10000)
        runs = sorted((dict(i.value) for i in items), key=lambda r: r.get("at", 0))
        return [message for run in runs for message in run.get("messages", [])]

    async def pending(self, session_id: str) -> list[dict[str, Any]]:
        live = self._live.get(session_id)
        return [live.permission.interrupt()] if live is not None and live.permission is not None else []

    async def failure(self, session_id: str) -> dict[str, Any] | None:
        failed = await super().failure(session_id)
        return {**failed, "continuable": False} if failed else None

    async def retry_run(self, session_id: str, *, model: str | None = None) -> RunHandle:
        raise NotContinuable("a turn of an ACP agent is not continued; send a new message")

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
        started = time.time()
        if run.decisions is not None:
            asked, live.permission = live.permission, None
            if asked is None or live.prompt is None:
                raise AcpError("no permission request is waiting; it does not outlast a restart")
            asked.decide(run.decisions[0] if run.decisions else None)
        else:
            if live.prompt is not None and not live.prompt.done():
                raise AcpError("the agent is still working on the earlier prompt")
            transcript.human(run.content or "", run.images, run.marker)
            blocks: list[Any] = [TextContentBlock(text=run.content or "")]
            for url in run.images or []:
                head, _, data = url.partition(",")
                blocks.append(ImageContentBlock(data=data, mime_type=head.removeprefix("data:").split(";")[0]))
            prompt = live.prompt = asyncio.get_running_loop().create_task(
                self.conn.prompt(prompt=blocks, session_id=session_id)
            )
            prompt.add_done_callback(lambda task, inbox=live.inbox: inbox.put_nowait(("end", task)))
        over = False  # the prompt ended, or it waits for the user: nothing is left to cancel
        try:
            while True:
                kind, item = await live.inbox.get()
                if kind == "update":
                    for event in events_of(item, live.names):
                        transcript.observe(event)
                        yield event
                elif kind == "permission":
                    live.permission = item
                    over = True
                    return
                elif item is live.prompt:
                    live.prompt = None
                    over = True
                    for event in self._tail(live, transcript):
                        yield event
                    self._settle(item)
                    return
        finally:
            if not over:
                await self._abort(session_id, live)
            if transcript.messages:
                record = {"at": started, "messages": transcript.messages}
                await self.ctx.store.aput((*TRANSCRIPTS, session_id), handle.id, record)

    @staticmethod
    def _tail(live: Live, transcript: Transcript) -> list[dict[str, Any]]:
        """Run events of the updates that arrived with the prompt's end."""
        events: list[dict[str, Any]] = []
        kept: list[tuple[str, Any]] = []
        while not live.inbox.empty():
            kind, item = live.inbox.get_nowait()
            if kind == "update":
                events.extend(events_of(item, live.names))
            else:
                kept.append((kind, item))
        for entry in kept:
            live.inbox.put_nowait(entry)
        for event in events:
            transcript.observe(event)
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
            await self.conn.cancel(session_id=session_id)
        if asked is not None:
            asked.decide(None)
        if prompt is not None and not prompt.done():
            _done, waiting = await asyncio.wait({prompt}, timeout=CANCEL_GRACE)
            for task in waiting:
                task.cancel()
        while not live.inbox.empty():
            live.inbox.get_nowait()
