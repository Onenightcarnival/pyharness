from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncGenerator
from typing import Any, ClassVar

from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage, ToolMessage
from langgraph.types import Command
from pydantic import Field

from pyxis_harness_llm import CONTINUABLE_CODES, failure_code
from pyxis_harness_sessions import NAMESPACE, Records, RunHandle, RunInput, SessionConfig, SessionService, TurnRecorder

from .messages import (
    _checkpoint,
    _images,
    _iter_messages,
    _jsonable,
    _reasoning,
    _summary,
    _text,
    serialize_message,
    user_content,
)


class AgentConfig(SessionConfig):
    max_steps: int | None = Field(
        None, gt=0, description="Model calls of the main agent in one turn; the turn pauses there. None: no limit."
    )
    temporary_ttl: float | None = Field(
        86_400.0,
        gt=0,
        description="Seconds a temporary session stays after its last turn; None: until it is deleted or a restart.",
    )


SWEEP_SECONDS = 300.0  # longest wait between two sweeps of expired temporary sessions
STEP_LIMIT = "STEP_LIMIT"
CONTINUABLE = (*CONTINUABLE_CODES, STEP_LIMIT)  # failure codes a turn can be continued from


class StepLimit(RuntimeError):
    """The turn reached ``max_steps``: it stops before the next model call and can be continued."""

    code = STEP_LIMIT


def observe_update(recorder: TurnRecorder, chunk: Any) -> None:
    """The model steps of one graph update, given to the turn's recorder."""
    for node, update in (chunk or {}).items():
        if node != "model":
            continue
        for message in _iter_messages(update):
            if not isinstance(message, AIMessage):
                continue
            usage = getattr(message, "usage_metadata", None)
            recorder.observe_step(
                chars=len(_text(message.content)),
                tool_calls=len(message.tool_calls or []),
                usage=usage if isinstance(usage, dict) else None,
            )


class AgentService(SessionService):
    """Sessions, runs, approvals, post-restart continuation, on the graphs of ``ctx.agentLoop``."""

    name = "pyxis-harness-agent"
    inject: ClassVar[list[str]] = ["agentLoop", "store"]
    Config = AgentConfig
    continuable: ClassVar[tuple[str, ...]] = CONTINUABLE

    def __init__(self, ctx: Any, config: AgentConfig) -> None:
        super().__init__(ctx, config)
        self.graph: Any = None
        self._chat_graph: Any = None  # the graph of temporary sessions
        self._graphs: dict[tuple[str | None, str, str], Any] = {}

    async def start(self) -> None:
        await super().start()
        self.ctx.on("tools/changed", self.invalidate_graphs)
        self.ctx.on("agent/model-retry", self._on_model_retry)
        self.ctx.on("agent/model-request", self._limit_steps)
        self.ctx.on("app/started", self._sweep_temporary)

    async def _build(self) -> None:
        self.graph = await self.ctx.agentLoop.build()

    async def graph_for(self, record: dict[str, Any] | None) -> Any:
        """
        Graph for the session's workspace, mode and preset; the default graph when the loop has no variants.
        A temporary session: the chat graph.
        """
        loop = self.ctx.agentLoop
        if record is not None and record.get("temporary"):
            return await self._chat()
        if record is None or not hasattr(loop, "preset"):
            return self._require_graph()
        workspace = record.get("workspace") or None
        mode = loop.mode(record.get("mode"))
        preset = loop.preset(record.get("preset"))[0]
        key = (workspace, mode, preset)
        if key not in self._graphs:
            self._graphs[key] = await loop.build(workspace=workspace, mode=mode, preset=preset)
        return self._graphs[key]

    async def _chat(self) -> Any:
        if self._chat_graph is None:
            self._chat_graph = await self.ctx.agentLoop.build_chat()
        return self._chat_graph

    def invalidate_graphs(self) -> None:
        """Drop the graphs built so far: the next turn of every session builds on the current tool set."""
        self._graphs.clear()
        self._chat_graph = None

    def _require_graph(self) -> Any:
        if self.graph is None:
            raise RuntimeError("agent graph unavailable before app/ready")
        return self.graph

    def _require_ready(self) -> None:
        self._require_graph()

    # ------------------------------------------------------------------ persistence of a session
    async def is_temporary(self, session_id: str) -> bool:
        """Whether the session is a temporary one: its record lives in ``ctx.temporary``."""
        temporary = self.ctx.get("temporary", None)
        return temporary is not None and await temporary.store.aget(NAMESPACE, session_id) is not None

    @property
    def records(self) -> Records:
        return self.ctx.store

    def _stores(self) -> list[Records]:
        temporary = self.ctx.get("temporary", None)
        return [self.ctx.store, *([temporary.store] if temporary is not None else [])]

    def _store(self, record: dict[str, Any]) -> Records:
        return self.ctx.get("temporary").store if record.get("temporary") else self.ctx.store

    async def store_for(self, session_id: str) -> Records:
        """Store of the session's records: ``ctx.temporary.store`` for a temporary session, else ``ctx.store``."""
        return self.ctx.get("temporary").store if await self.is_temporary(session_id) else self.ctx.store

    async def _state(self, session_id: str) -> Any:
        """State of the session's thread, read from the checkpointer that holds it."""
        graph = await self._chat() if await self.is_temporary(session_id) else self._require_graph()
        return await graph.aget_state(self._config(session_id))

    def config_for(self, session_id: str, model: str | None = None) -> dict[str, Any]:
        """LangGraph config of the session's thread (``model`` selects the model spec of the call)."""
        return self._config(session_id, model)

    def _config(self, session_id: str, model: str | None = None) -> dict[str, Any]:
        limit = getattr(self.ctx.get("agentLoop"), "recursion_limit", 200)
        configurable: dict[str, Any] = {"thread_id": session_id}
        if model:
            configurable["model_spec"] = model
        return {"configurable": configurable, "recursion_limit": limit}

    # ------------------------------------------------------------------ sessions
    async def _admit(self, settings: dict[str, Any]) -> dict[str, Any]:
        """
        ``workspace`` (root directory), ``mode`` and ``preset`` validated and defaulted by their services.

        ``temporary``: a chat without workspace, permission mode or preset. Its thread and records live in
        ``ctx.temporary``; it is deleted on request, ``temporary_ttl`` after its last turn, and with the process.
        """
        workspace, mode, preset = settings["workspace"], settings["mode"], settings["preset"]
        temporary = bool(settings["temporary"])
        if settings.get("engine"):
            raise ValueError("this harness has one engine; a session does not choose it")
        if temporary and self.ctx.get("temporary", None) is None:
            raise ValueError("temporary sessions need the `temporary` service (entry checkpoint-temporary)")
        if temporary and (workspace or mode or preset):
            raise ValueError("a temporary session has no workspace, permission mode or preset")
        loop = self.ctx.get("agentLoop", None)
        workspaces = self.ctx.get("workspace", None)
        if not temporary and workspaces is not None and hasattr(workspaces, "open"):
            ws = workspaces.open(workspace)
            workspace = None if ws is workspaces.default else str(ws.root)
            await workspaces.remember(workspace)
        if not temporary and loop is not None and hasattr(loop, "mode"):
            mode = loop.mode(mode)
            preset = loop.preset(preset)[0]
        return {**settings, "workspace": workspace, "mode": mode, "preset": preset}

    async def set_mode(self, session_id: str, mode: str | None) -> dict[str, Any] | None:
        """Switch the permission mode; takes effect on the next run. A temporary session has none."""
        await self._with_workspace(session_id)
        return await self._set(session_id, "mode", self.ctx.agentLoop.mode(mode))

    async def set_preset(self, session_id: str, preset: str | None) -> dict[str, Any] | None:
        """Switch the agent preset; takes effect on the next run. A temporary session has none."""
        await self._with_workspace(session_id)
        return await self._set(session_id, "preset", self.ctx.agentLoop.preset(preset)[0])

    async def _with_workspace(self, session_id: str) -> None:
        if await self.is_temporary(session_id):
            raise ValueError("a temporary session has no workspace, permission mode or preset")

    async def messages(self, session_id: str) -> list[dict[str, Any]]:
        state = await self._state(session_id)
        return [serialize_message(m) for m in (state.values or {}).get("messages", [])]

    async def pending(self, session_id: str) -> list[dict[str, Any]]:
        state = await self._state(session_id)
        return [{"id": i.id, "value": _jsonable(i.value)} for i in (state.interrupts or ())]

    async def _resumable(self, session_id: str) -> bool:
        """The graph stopped inside a step, not at an interrupt."""
        state = await self._state(session_id)
        return bool(state.next) and not state.interrupts

    def _failure_code(self, exc: BaseException) -> str:
        return failure_code(exc)

    async def _limit_steps(self, call: Any, next: Any) -> Any:
        """Before a model call of the main agent: stop the turn that has made ``max_steps`` of them."""
        handle = self._runs.get(call.session_id) if call.session_id else None
        limit = self.config.max_steps
        counted = handle is not None and handle.recorder is not None and not call.meta.get("subagent")
        if limit and counted and handle.recorder.stats["steps"] >= limit:
            raise StepLimit(f"the turn reached its limit of {limit} steps")
        return await next()

    def set_max_steps(self, steps: int | None) -> int | None:
        """Change the step limit of turns (live; a running turn follows it); the settings API persists it."""
        if steps is not None and steps <= 0:
            raise ValueError("max_steps is a positive number of model calls, or null for no limit")
        self.config.max_steps = steps
        return steps

    async def _on_model_retry(self, retry: Any) -> None:
        await self.publish(
            retry.session_id,
            {
                "type": "retry",
                "attempt": retry.attempt,
                "max_retries": retry.max_retries,
                "code": retry.code,
                "message": retry.message,
                "delay_ms": retry.delay_ms,
            },
        )

    async def _forget(self, record: dict[str, Any]) -> None:
        """The checkpointed thread of a deleted session."""
        checkpointer = (
            self.ctx.get("temporary").checkpointer if record.get("temporary") else self.ctx.get("checkpointer", None)
        )
        if checkpointer is not None and hasattr(checkpointer, "adelete_thread"):
            await checkpointer.adelete_thread(record["id"])

    # ------------------------------------------------------------------ runs
    @staticmethod
    def _payload(run: RunInput) -> Any:
        """A run's input to the graph."""
        if run.kind == "retry":
            return None
        if run.decisions is not None:
            return Command(resume={"decisions": run.decisions})
        if run.resume is not None:
            return Command(resume=run.resume)
        if run.marker is not None:
            return {"messages": [HumanMessage(content=run.content or "", additional_kwargs={"pyharness": run.marker})]}
        return {"messages": [HumanMessage(content=user_content(run.content or "", run.images))]}

    async def _events(
        self, handle: RunHandle, run: RunInput, record: dict[str, Any] | None, model: str | None
    ) -> AsyncGenerator[dict[str, Any]]:
        """
        The session's graph, streamed and translated.

        | ``run.kind``                 | input to the graph                                                    |
        |------------------------------|-----------------------------------------------------------------------|
        | ``retry``                    | none: the graph resumes at the step its last run failed in            |
        | ``approval``, ``answer``     | ``Command(resume=...)``; an answer is to ``ask_user_question``        |
        | a message with ``marker``    | a user-role message tagged ``additional_kwargs["pyharness"]``         |
        | ``compact``                  | such a message, marker ``command``/``compact``: the compaction        |
        |                              | middleware replaces the history and ends the run without a model call |
        """
        graph = await self.graph_for(record)
        async for mode, chunk in graph.astream(
            self._payload(run), self._config(handle.session_id, model), stream_mode=["messages", "updates"]
        ):
            if mode == "updates" and handle.recorder is not None:
                observe_update(handle.recorder, chunk)
            for event in self._translate(mode, chunk):
                yield event

    # ------------------------------------------------------------------ temporary sessions
    async def expire_temporary(self, now: float | None = None) -> list[str]:
        """Delete the temporary sessions whose last turn is ``temporary_ttl`` old; returns their ids."""
        temporary = self.ctx.get("temporary", None)
        ttl = self.config.temporary_ttl
        if temporary is None or ttl is None:
            return []
        before = (time.time() if now is None else now) - ttl
        expired = []
        for item in await temporary.store.asearch(NAMESPACE, limit=10000):
            if (item.value.get("updated_at") or 0) < before and not self.busy(item.key):
                await self.delete_session(item.key)
                expired.append(item.key)
        return expired

    async def _sweep_temporary(self) -> None:
        if self.ctx.get("temporary", None) is None:
            return
        task = asyncio.get_running_loop().create_task(self._sweep())
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _sweep(self) -> None:
        while True:
            await asyncio.sleep(min((self.config.temporary_ttl or SWEEP_SECONDS) / 4, SWEEP_SECONDS))
            try:
                expired = await self.expire_temporary()
            except Exception:  # pragma: no cover
                self.ctx.logger.exception("temporary sessions: sweep failed")
                continue
            if expired:
                self.ctx.logger.info("temporary sessions: %d expired", len(expired))

    @staticmethod
    def _translate(mode: str, chunk: Any) -> list[dict[str, Any]]:
        if mode == "messages":
            message, meta = chunk
            if (meta or {}).get("langgraph_node") != "model":
                return []
            if isinstance(message, (AIMessageChunk, AIMessage)):
                out = []
                if reasoning := _reasoning(message):
                    out.append({"type": "reasoning", "text": reasoning})
                if text := _text(message.content):
                    out.append({"type": "token", "text": text})
                return out
            return []
        out: list[dict[str, Any]] = []
        for node, update in (chunk or {}).items():
            if node == "__interrupt__":
                continue
            for message in _iter_messages(update):
                if isinstance(message, HumanMessage) and (marker := _checkpoint(message)):
                    out.append({"type": "compact", **marker, "summary": _summary(message.content)})
                    continue
                if isinstance(message, AIMessage):
                    for url in _images(message.content):
                        out.append({"type": "image", "url": url})
                if isinstance(message, AIMessage) and message.tool_calls:
                    for tc in message.tool_calls:
                        out.append(
                            {
                                "type": "tool_call",
                                "id": tc.get("id"),
                                "name": tc["name"],
                                "args": _jsonable(tc.get("args", {})),
                            }
                        )
                elif isinstance(message, ToolMessage):
                    out.append(
                        {
                            "type": "tool_result",
                            "id": message.tool_call_id,
                            "name": message.name,
                            "status": message.status,
                            "content": _text(message.content)[:4000],
                        }
                    )
        return out
