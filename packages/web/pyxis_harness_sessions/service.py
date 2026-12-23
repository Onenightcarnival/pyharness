from __future__ import annotations

import asyncio
import contextlib
import time
import uuid
from collections.abc import AsyncGenerator
from string import Template
from typing import Any, ClassVar

from pydantic import BaseModel, Field

from pyxis_harness import Service, package_prompts

from .records import Records
from .runs import TURNS, NotContinuable, RestartPending, RunHandle, RunInput, SessionBusy, Turn, TurnRecorder, jsonable

NAMESPACE = ("pyharness", "sessions")
APPROVALS = ("pyharness", "approvals")  # session id -> {"deadline"}: tool approvals that wait under a time limit
PROMPTS = package_prompts(__file__)

DEFAULT_RESUME: str = PROMPTS["service"]["DEFAULT_RESUME"]


class SessionConfig(BaseModel):
    resume_on_restart: bool = Field(True, description="Send a continuation message to listed sessions after a restart.")
    resume_message: str = Field(
        DEFAULT_RESUME, description="Continuation message; placeholders ${generation}, ${reasons}, ${rollback}."
    )
    title_chars: int = 60
    approval_timeout: float | None = Field(
        None, gt=0, description="Seconds a tool approval waits for a decision before it is rejected; None: no limit."
    )


def rejectable(interrupts: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
    """
    Action requests of the pending tool approval; ``None`` unless that approval is the only pending interrupt and
    each of its calls can be rejected.
    """
    if len(interrupts) != 1 or not isinstance(interrupts[0].get("value"), dict):
        return None
    value = interrupts[0]["value"]
    requests, configs = value.get("action_requests") or [], value.get("review_configs") or []
    if not requests or any("reject" not in (c.get("allowed_decisions") or []) for c in configs):
        return None
    return requests


class SessionService(Service):
    """
    Sessions, runs, approvals, post-restart continuation: what the page works with, whatever engine runs the turns.

    | the engine's part (a subclass gives it)   | meaning                                                        |
    |-------------------------------------------|----------------------------------------------------------------|
    | ``records``                               | where session, turn and approval records are kept              |
    | ``_build()``, ``_require_ready()``        | the engine is brought up at ``app/ready``; a run needs it up   |
    | ``_events(handle, run, record, model)``   | the run events of one run                                      |
    | ``messages(id)``, ``pending(id)``         | a session's history and its pending interrupts                 |
    | ``_admit(settings)``, ``_new_session_id(settings)`` | validation of a new session's settings; its id       |
    | ``_forget(record)``                       | what the engine keeps of a deleted session                     |
    | ``continuable``, ``_resumable(id)``       | failure codes a turn can be continued from; whether it can now |
    | ``_failure_code(exc)``                    | the code of a run's failure                                    |
    """

    key = "agents"
    Config = SessionConfig
    continuable: ClassVar[tuple[str, ...]] = ()

    def __init__(self, ctx: Any, config: Any) -> None:
        super().__init__(ctx, config)
        self._runs: dict[str, RunHandle] = {}
        self._turn_seq: dict[str, int] = {}
        self._tasks: set[asyncio.Task[Any]] = set()
        self._deadlines: dict[str, float] = {}  # session id -> when its pending tool approval is rejected
        self._timers: dict[str, asyncio.Task[Any]] = {}

    async def start(self) -> None:
        self.ctx.define_event("agent/turn-start", "parallel", "listener(turn: Turn) at the start of a run.")
        self.ctx.define_event(
            "agent/turn-end", "parallel", "listener(turn: Turn) after a run settles; turn.outcome is set."
        )
        self.ctx.define_event(
            "agent/session-delete", "parallel", "listener(session: dict) before a session's records are removed."
        )
        self.ctx.on("app/ready", self._build)
        self.ctx.on("app/started", self._resume_after_restart)
        self.ctx.on("app/started", self._restore_deadlines)
        self.ctx.on("app/stopping", self.stop)

    async def stop(self) -> None:
        tasks = list(self._tasks)
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    # ------------------------------------------------------------------ the engine's part
    async def _build(self) -> None:
        raise NotImplementedError

    def _require_ready(self) -> None:
        raise NotImplementedError

    def _events(
        self, handle: RunHandle, run: RunInput, record: dict[str, Any] | None, model: str | None
    ) -> AsyncGenerator[dict[str, Any]]:
        """The run events of one run, as the engine produces them; closed when the run ends, however it ends."""
        raise NotImplementedError

    async def messages(self, session_id: str) -> list[dict[str, Any]]:
        raise NotImplementedError

    async def pending(self, session_id: str) -> list[dict[str, Any]]:
        raise NotImplementedError

    async def _admit(self, settings: dict[str, Any]) -> dict[str, Any]:
        """
        The settings of a session about to be created, validated and defaulted: ``workspace``, ``mode``,
        ``preset``, ``temporary``, ``engine``.
        """
        if settings.get("temporary"):
            raise ValueError("this engine has no temporary sessions")
        if settings.get("engine"):
            raise ValueError("this session service has one engine; a session does not choose it")
        return settings

    async def _new_session_id(self, settings: dict[str, Any]) -> str:
        """
        Id of a session about to be created; an engine that names its own sessions gives theirs, and may
        complete ``settings`` with what it learns in doing so.
        """
        return uuid.uuid4().hex

    async def _forget(self, record: dict[str, Any]) -> None:
        """Remove what the engine keeps of a deleted session."""

    async def _resumable(self, session_id: str) -> bool:
        """Whether the engine stopped the session inside a step it can resume."""
        return False

    def _failure_code(self, exc: BaseException) -> str:
        code = getattr(exc, "code", None)
        return code if isinstance(code, str) and code else "UNKNOWN"

    # ------------------------------------------------------------------ records
    @property
    def records(self) -> Records:
        """Where the records of sessions are kept."""
        raise NotImplementedError

    def _stores(self) -> list[Records]:
        """Every place sessions are listed from."""
        return [self.records]

    def _store(self, record: dict[str, Any]) -> Records:
        """Where ``record``'s session keeps its records."""
        return self.records

    async def store_for(self, session_id: str) -> Records:
        """Where the session keeps its records."""
        return self.records

    async def is_temporary(self, session_id: str) -> bool:
        return False

    # ------------------------------------------------------------------ sessions
    async def create_session(
        self,
        title: str | None = None,
        meta: dict[str, Any] | None = None,
        model: str | None = None,
        workspace: str | None = None,
        mode: str | None = None,
        preset: str | None = None,
        temporary: bool = False,
        engine: str | None = None,
    ) -> dict[str, Any]:
        """
        New session; ``workspace`` (root directory), ``mode`` and ``preset`` are validated and defaulted by the
        engine, which also says whether it has ``temporary`` sessions and, where there are several, which
        ``engine`` carries the session (kept in the record as ``engine``).
        """
        settings = await self._admit(
            {"workspace": workspace, "mode": mode, "preset": preset, "temporary": temporary, "engine": engine}
        )
        now = time.time()
        record = {
            "id": await self._new_session_id(settings),
            "title": (title or "")[: self.config.title_chars] or None,
            "created_at": now,
            "updated_at": now,
            "meta": meta or {},
            "model": model or None,
            "workspace": settings["workspace"],
            "mode": settings["mode"],
            "preset": settings["preset"],
            "temporary": bool(settings["temporary"]),
            **({"engine": settings["engine"]} if settings.get("engine") else {}),
        }
        await self._store(record).aput(NAMESPACE, record["id"], record)
        return record

    async def get_session(self, session_id: str) -> dict[str, Any] | None:
        item = await (await self.store_for(session_id)).aget(NAMESPACE, session_id)
        return dict(item.value) if item is not None else None

    async def list_sessions(self, limit: int = 100) -> list[dict[str, Any]]:
        """Sessions of every store, most recently updated first."""
        items = [item for store in self._stores() for item in await store.asearch(NAMESPACE, limit=limit)]
        rows = [dict(item.value) | {"busy": self.busy(item.key)} for item in items]
        return sorted(rows, key=lambda r: r.get("updated_at") or 0, reverse=True)

    async def set_model(self, session_id: str, model: str | None) -> dict[str, Any] | None:
        """Select ``model`` (``route:model``; ``None`` = the default) for the session's next requests."""
        return await self._set(session_id, "model", model or None)

    async def set_title(self, session_id: str, title: str | None) -> dict[str, Any] | None:
        """Rename the session; empty keeps automatic titling from the next message."""
        return await self._set(session_id, "title", (title or "").strip()[: self.config.title_chars] or None)

    async def set_mode(self, session_id: str, mode: str | None) -> dict[str, Any] | None:
        """Switch the permission mode; takes effect on the next run."""
        return await self._set(session_id, "mode", mode)

    async def set_preset(self, session_id: str, preset: str | None) -> dict[str, Any] | None:
        """Switch the agent preset; takes effect on the next run."""
        return await self._set(session_id, "preset", preset)

    async def _set(self, session_id: str, field: str, value: Any) -> dict[str, Any] | None:
        record = await self.get_session(session_id)
        if record is None:
            return None
        record[field] = value
        await self._store(record).aput(NAMESPACE, session_id, record)
        return record

    async def _touch(self, session_id: str, title_hint: str | None = None) -> None:
        record = await self.get_session(session_id)
        if record is None:
            return
        record["updated_at"] = time.time()
        if not record.get("title") and title_hint:
            record["title"] = (
                title_hint.strip().splitlines()[0][: self.config.title_chars] if title_hint.strip() else None
            )
        await self._store(record).aput(NAMESPACE, session_id, record)

    async def turns(self, session_id: str) -> list[dict[str, Any]]:
        """Per-turn records (stats and trajectory), oldest first."""
        items = await (await self.store_for(session_id)).asearch((*TURNS, session_id), limit=10000)
        return sorted((dict(i.value) for i in items), key=lambda t: t.get("seq", 0))

    async def _next_turn_seq(self, session_id: str) -> int:
        if session_id not in self._turn_seq:
            self._turn_seq[session_id] = len(await self.turns(session_id))
        self._turn_seq[session_id] += 1
        return self._turn_seq[session_id]

    async def failure(self, session_id: str) -> dict[str, Any] | None:
        """
        The failure the session stopped on: ``{"run_id", "code", "message", "continuable"}`` when its last turn
        ended with outcome ``error``; ``None`` otherwise and while a turn runs.

        ``continuable``: the failure code is one of ``continuable`` and the engine stopped inside a step it can
        resume, so ``retry_run`` continues it.
        """
        if self.busy(session_id):
            return None
        turns = await self.turns(session_id)
        last = turns[-1] if turns else None
        if last is None or last.get("outcome") != "error":
            return None
        error = last.get("error") or {}
        code = error.get("code") or "UNKNOWN"
        continuable = code in self.continuable and await self._resumable(session_id)
        return {"run_id": last.get("run_id"), "code": code, "message": error.get("message"), "continuable": continuable}

    async def retry_run(self, session_id: str, *, model: str | None = None) -> RunHandle:
        """
        Continue the session's failed turn: a run of kind ``retry`` that resumes the engine at the step that
        failed, with no new message. Raises :class:`NotContinuable` unless ``failure()`` is continuable.
        """
        failure = await self.failure(session_id)
        if failure is None:
            raise NotContinuable(f"the last turn of session {session_id} did not fail")
        if not failure["continuable"]:
            raise NotContinuable(f"a turn that failed with {failure['code']} cannot be continued; send a new message")
        return self.start_run(session_id, kind="retry", model=model)

    async def publish(self, session_id: str | None, event: dict[str, Any]) -> bool:
        """Publish ``event`` on the session's running turn; returns whether one is running."""
        handle = self._runs.get(session_id) if session_id else None
        if handle is None or handle.done:
            return False
        if handle.recorder is not None:
            handle.recorder.observe_event(event)
        await handle.publish(event)
        return True

    def busy(self, session_id: str) -> bool:
        handle = self._runs.get(session_id)
        return handle is not None and not handle.done

    def current_run(self, session_id: str) -> RunHandle | None:
        return self._runs.get(session_id)

    async def cancel(self, session_id: str) -> bool:
        """Cancel the session's running turn (outcome ``cancelled``); returns whether one was running."""
        handle = self._runs.get(session_id)
        if handle is None or handle.done or handle.task is None:
            return False
        handle.task.cancel()
        await asyncio.gather(handle.task, return_exceptions=True)
        return True

    async def delete_session(self, session_id: str) -> bool:
        """
        Delete the session's metadata and checkpointed history; returns whether it existed.

        ``agent/session-delete`` runs first: listeners remove what they keep of the session.
        """
        if self.busy(session_id):
            raise SessionBusy(f"session {session_id} has a running turn")
        record = await self.get_session(session_id)
        if record is None:
            return False
        store = self._store(record)
        await self.ctx.parallel("agent/session-delete", record)
        await self._disarm(session_id)
        await store.adelete(NAMESPACE, session_id)
        for item in await store.asearch((*TURNS, session_id), limit=10000):
            await store.adelete((*TURNS, session_id), item.key)
        self._turn_seq.pop(session_id, None)
        await self._forget(record)
        self._runs.pop(session_id, None)
        return True

    # ------------------------------------------------------------------ runs
    def start_run(
        self,
        session_id: str,
        content: str | None = None,
        *,
        decisions: list[dict[str, Any]] | None = None,
        resume: dict[str, Any] | None = None,
        kind: str | None = None,
        marker: dict[str, Any] | None = None,
        model: str | None = None,
        images: list[str] | None = None,
    ) -> RunHandle:
        """
        Start a run and return its handle. ``model`` overrides the session's selection for this run;
        ``images`` are data URLs attached to the user message.

        | arguments                | the run's input (``RunInput``)                                     |
        |--------------------------|--------------------------------------------------------------------|
        | ``content``              | user message                                                       |
        | ``decisions``            | answers to the pending approvals                                   |
        | ``resume``               | ``{interrupt_id: value}`` resuming other interrupts                |
        | ``content`` + ``marker`` | a message written by the harness, tagged with ``marker``           |

        ``kind`` defaults to ``approval`` with ``decisions``, ``answer`` with ``resume``, else ``message``;
        ``retry`` sends no input (see ``retry_run``). What an engine does with a kind is its own.
        """
        self._require_ready()
        if self.busy(session_id):
            raise SessionBusy(f"session {session_id} already has a running turn")
        if not self.ctx.lifecycle.accepting_work:
            raise RestartPending("restart pending: configuration change; retry later")
        if kind is None:
            kind = "approval" if decisions is not None else "answer" if resume is not None else "message"
        run = RunInput(kind=kind, content=content, images=images, decisions=decisions, resume=resume, marker=marker)
        handle = RunHandle(session_id, kind, content)
        self._runs[session_id] = handle
        task = asyncio.get_running_loop().create_task(self._drive(handle, run, model))
        handle.task = task
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return handle

    async def _drive(self, handle: RunHandle, run: RunInput, model: str | None = None) -> None:
        session_id = handle.session_id
        lifecycle = self.ctx.lifecycle
        turn = Turn(session_id=session_id, run_id=handle.id, kind=handle.kind, input=handle.input)
        recorder = handle.recorder = TurnRecorder(turn)
        outcome = "completed"
        error: dict[str, Any] | None = None
        async with lifecycle.hold(f"run:{session_id}", session=session_id):
            try:
                record = await self.get_session(session_id)
                if model is None:
                    model = (record or {}).get("model") or None
                turn.model = model
                await self._disarm(session_id)
                await self.ctx.parallel("agent/turn-start", turn)
                # Closed here, also when the run is cancelled: an engine ends its own work in its `finally`.
                async with contextlib.aclosing(self._events(handle, run, record, model)) as events:
                    async for event in events:
                        recorder.observe_event(event)
                        await handle.publish(event)
                interrupts = await self.pending(session_id)
                if interrupts:
                    outcome = "interrupted"
                    deadline = await self._deadline(session_id, interrupts)
                    await handle.publish(
                        {"type": "interrupt", "interrupts": interrupts, **({"deadline": deadline} if deadline else {})}
                    )
            except asyncio.CancelledError:
                outcome = "cancelled"
            except Exception as exc:
                outcome = "error"
                self.ctx.logger.exception("run %s of session %s failed", handle.id, session_id)
                error = {"code": self._failure_code(exc), "message": f"{type(exc).__name__}: {exc}"}
                await handle.publish({"type": "error", **error, "continuable": error["code"] in self.continuable})
            finally:
                turn.outcome = outcome
                try:
                    record = recorder.finish(outcome, len(await self.messages(session_id)), error)
                    record["seq"] = await self._next_turn_seq(session_id)
                    await (await self.store_for(session_id)).aput((*TURNS, session_id), handle.id, record)
                    turn.extras["turn"] = record
                except Exception:  # pragma: no cover
                    self.ctx.logger.exception("turn record failed")
                try:
                    await self._touch(session_id, handle.input if handle.kind == "message" else None)
                    await self.ctx.parallel("agent/turn-end", turn)
                except Exception:  # pragma: no cover
                    self.ctx.logger.exception("turn-end bookkeeping failed")
                await handle.publish(
                    {
                        "type": "done",
                        "outcome": outcome,
                        "restart_pending": lifecycle.restart_pending is not None,
                        "extras": jsonable(turn.extras),
                    }
                )
                await handle.finish()
                self._arm(session_id)

    # ------------------------------------------------------------------ approval time limit
    def approval_deadline(self, session_id: str) -> float | None:
        """Time (epoch seconds) at which the session's pending tool approval is rejected; ``None`` without one."""
        return self._deadlines.get(session_id)

    def set_approval_timeout(self, seconds: float | None) -> float | None:
        """Change the time limit of tool approvals raised from now on (live); the settings API persists it."""
        if seconds is not None and seconds <= 0:
            raise ValueError("approval_timeout is a positive number of seconds, or null for no limit")
        self.config.approval_timeout = seconds
        return seconds

    async def _deadline(self, session_id: str, interrupts: list[dict[str, Any]]) -> float | None:
        if self.config.approval_timeout is None or rejectable(interrupts) is None:
            return None
        deadline = time.time() + self.config.approval_timeout
        self._deadlines[session_id] = deadline
        await (await self.store_for(session_id)).aput(APPROVALS, session_id, {"deadline": deadline})
        return deadline

    def _arm(self, session_id: str) -> None:
        if session_id not in self._deadlines or session_id in self._timers:
            return
        task = asyncio.get_running_loop().create_task(self._expire(session_id, self._deadlines[session_id]))
        self._timers[session_id] = task
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _disarm(self, session_id: str) -> None:
        timer = self._timers.pop(session_id, None)
        if timer is not None and timer is not asyncio.current_task():
            timer.cancel()
        if self._deadlines.pop(session_id, None) is not None:
            await (await self.store_for(session_id)).adelete(APPROVALS, session_id)

    async def _expire(self, session_id: str, deadline: float) -> None:
        await asyncio.sleep(max(0.0, deadline - time.time()))
        requests = rejectable(await self.pending(session_id))
        if requests is None or self.busy(session_id):
            await self._disarm(session_id)
            return
        limit = f"{self.config.approval_timeout or 0:g} s"
        message = Template(PROMPTS["service"]["approval_timeout"]).substitute(limit=limit)
        try:
            self.start_run(session_id, decisions=[{"type": "reject", "message": message}] * len(requests))
        except RestartPending:  # the next generation restores the deadline and rejects
            self._timers.pop(session_id, None)
            return
        self.ctx.logger.info("session %s: approval of %d call(s) timed out; rejected", session_id, len(requests))

    async def _restore_deadlines(self) -> None:
        for store in self._stores():
            for item in await store.asearch(APPROVALS, limit=10000):
                if self.config.approval_timeout is None:
                    await store.adelete(APPROVALS, item.key)
                    continue
                self._deadlines[item.key] = float(item.value["deadline"])
                self._arm(item.key)

    # ------------------------------------------------------------------ restart hand-off
    async def _resume_after_restart(self) -> None:
        lifecycle = self.ctx.lifecycle
        if not self.config.resume_on_restart or not lifecycle.supervised:
            return  # the hand-off belongs to supervised generations
        state = lifecycle.handoff()
        if not state:
            return
        rollback = state.get("rollback")
        rollback_note = ""
        if rollback:
            note = Template(PROMPTS["service"]["rollback_note"])
            rollback_note = "\n" + note.substitute(gen=rollback.get("failed_generation"), err=rollback.get("error"))
        fields = _SafeFields(
            generation=lifecycle.generation,
            reasons="; ".join(state.get("reasons") or ["unspecified"]),
            rollback=rollback_note,
        )
        try:
            message = Template(self.config.resume_message).substitute(fields)
        except (ValueError, KeyError):
            self.ctx.logger.warning("resume_message: invalid template; default in use")
            message = Template(DEFAULT_RESUME).substitute(fields)
        for session_id in state.get("resume") or []:
            try:
                if await self.get_session(session_id) is None:
                    continue
                if await self.pending(session_id):
                    self.ctx.logger.info("session %s: pending approvals; no continuation", session_id)
                    continue
                self.ctx.logger.info("continuing session %s after restart", session_id)
                self.start_run(
                    session_id,
                    message,
                    kind="continuation",
                    marker={
                        "kind": "continuation",
                        "generation": lifecycle.generation,
                        "reasons": list(state.get("reasons") or []),
                        "rollback": rollback is not None,
                        "rollback_error": (rollback or {}).get("error"),
                    },
                )
            except Exception:
                self.ctx.logger.exception("could not continue session %s after restart", session_id)


class _SafeFields(dict):
    def __missing__(self, key: str) -> str:
        return "${" + key + "}"
