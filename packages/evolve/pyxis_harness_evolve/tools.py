from __future__ import annotations

import json
import shutil
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from string import Template
from typing import Any, Literal

from langchain.tools import ToolRuntime
from langchain_core.tools import StructuredTool

from pyxis_harness import package_prompts
from pyxis_harness_plugin_manager.plugin import render_template

from .files import read_directory, write_directory
from .model import LIMITS, SKILL_TEMPLATE_DESCRIPTION, EvolveError, File, Files, Kind, Record, valid_id
from .signals import SignalLog
from .store import Evolve

PROMPTS = package_prompts(__file__)
GUIDANCE: str = PROMPTS["evolve"]["GUIDANCE"]
MESSAGES: dict[str, str] = PROMPTS["messages"]
OUTCOMES: dict[str, str] = PROMPTS["outcomes"]
HISTORY_DEFAULT, HISTORY_MOST = LIMITS["HISTORY"]
Variant = Literal["basic", "tool-and-route", "ui-panel", "ui-region"]


@dataclass
class Toolbox:
    """
    What the tools act on.

    | member       | contract                                                                             |
    |--------------|--------------------------------------------------------------------------------------|
    | `directory`  | disk path of a working copy named by the agent, for a session; refuses with ``directory`` |
    | `run_of`     | the session's running run                                                            |
    | `supervised` | a restart follows an installed plugin change                                         |
    """

    store: Evolve
    signals: SignalLog
    directory: Callable[[str, str | None], Awaitable[Path]]
    run_of: Callable[[str | None], str | None]
    supervised: Callable[[], bool]


def skill_template(object_id: str, title: str) -> Files:
    text = Template(PROMPTS["evolve"]["SKILL_TEMPLATE"]).substitute(
        id=object_id, title=title, description=SKILL_TEMPLATE_DESCRIPTION
    )
    return {"SKILL.md": File(f"{text}\n".encode())}


def plugin_template(object_id: str, variant: str) -> Files:
    try:
        rendered = render_template(object_id, variant)
    except ValueError as exc:
        raise EvolveError("invalid", str(exc)) from None
    return {path: File(text.encode()) for path, text in rendered.items()}


def brief(record: Record) -> dict[str, Any]:
    """A record as the tools report it."""
    shown = record.model_dump(exclude_none=True, exclude={"id", "kind", "object", "commit", "source", "run"})
    return {"record": record.id, **shown}


def signal_brief(summary: dict[str, Any]) -> dict[str, Any]:
    """What a listing says about an object's signals."""
    observed = summary.get("observation") or {}
    return {
        "uses": summary["uses"],
        "stopped": summary["stopped"],
        "strong": summary["strong"],
        "needs_improvement": summary["needs_improvement"],
        **({"worse_than_version": observed["previous"]} if observed.get("worse") else {}),
    }


def build(box: Toolbox) -> list[StructuredTool]:
    """The six tools; each returns a JSON text with ``ok``."""
    store = box.store
    titles: dict[tuple[str, str], str] = {}  # display names given at the checkout of new objects

    def session_of(runtime: Any) -> str | None:
        try:
            return (runtime.config.get("configurable") or {}).get("thread_id")
        except AttributeError:
            return None

    async def answer(action: Callable[[], Awaitable[dict[str, Any]]]) -> str:
        try:
            result = {"ok": True, **await action()}
        except EvolveError as exc:
            error = {"code": exc.code, "message": MESSAGES.get(exc.code, MESSAGES["storage"])}
            result = {"ok": False, "error": {**error, **({"detail": exc.detail} if exc.detail else {})}}
        except OSError as exc:
            result = {"ok": False, "error": {"code": "storage", "message": MESSAGES["storage"], "detail": str(exc)}}
        return json.dumps(result, ensure_ascii=False, indent=1, default=str)

    def target(kind: str, object_id: str) -> None:
        if kind not in ("skill", "plugin") or not valid_id(object_id):
            raise EvolveError("invalid", "kind or id")

    def outcome(record: Record) -> str:
        if record.status == "effective" and record.kind == "plugin":
            return OUTCOMES["installed" if box.supervised() else "installed_unsupervised"]
        return OUTCOMES[record.status]

    async def evolve_list() -> str:
        async def run() -> dict[str, Any]:
            await store.reconcile()
            objects = []
            for item in store.listing():
                effective, running = item["effective"], not item.get("restart")
                health = store.host.health(item["package"]) if store.host and item["kind"] == "plugin" else None
                objects.append(
                    {
                        **item,
                        **(
                            {"host": health}
                            if effective is not None and running and health and health["state"] != "ok"
                            else {}
                        ),
                        **(
                            {
                                "signals": signal_brief(
                                    box.signals.summary(item["kind"], item["id"], effective, item["previous"])
                                )
                            }
                            if effective is not None
                            else {}
                        ),
                    }
                )
            gate = {"skill_approval": store.gate.skill_approval, "plugin_approval": store.gate.plugin_approval}
            return {"objects": objects, "gate": gate}

        return await answer(run)

    async def evolve_checkout(
        runtime: ToolRuntime,
        kind: Kind,
        id: str,
        directory: str,
        title: str | None = None,
        variant: Variant | None = None,
    ) -> str:
        async def run() -> dict[str, Any]:
            target(kind, id)
            path = await box.directory(directory, session_of(runtime))
            if path.exists() and (not path.is_dir() or any(path.iterdir())):
                raise EvolveError("occupied", directory)
            known = any(item["kind"] == kind and item["id"] == id for item in store.listing())
            current = await store.checkout(kind, id) if known else None
            if current is not None:
                files, version = current
            else:
                files = (
                    skill_template(id, (title or "").strip() or id)
                    if kind == "skill"
                    else plugin_template(id, variant or "basic")
                )
                version = None
            if current is None and (title or "").strip():
                titles[kind, id] = (title or "").strip()
            write_directory(path, files)
            return {"directory": directory, "created": current is None, "version": version, "files": sorted(files)}

        return await answer(run)

    async def evolve_submit(
        runtime: ToolRuntime, kind: Kind, id: str, directory: str, reason: str, title: str | None = None
    ) -> str:
        async def run() -> dict[str, Any]:
            target(kind, id)
            session = session_of(runtime)
            path = await box.directory(directory, session)
            record = await store.submit(
                kind,
                id,
                read_directory(path),
                reason,
                actor="agent",
                source=f"session:{session or 'unknown'}",
                title=title or titles.get((kind, id)),
                run=box.run_of(session),
            )
            # A change in effect no longer needs its working copy; one that waits or was rejected may still be edited.
            removed = record.status == "effective"
            if removed:
                shutil.rmtree(path, ignore_errors=True)
            return {**brief(record), **({"working_copy": "removed"} if removed else {}), "next": outcome(record)}

        return await answer(run)

    async def evolve_history(kind: Kind, id: str, limit: int | None = None) -> str:
        async def run() -> dict[str, Any]:
            target(kind, id)
            shown = HISTORY_DEFAULT if limit is None else limit
            if not 1 <= shown <= HISTORY_MOST:
                raise EvolveError("invalid", "limit")
            records = store.history(kind, id)
            return {"total": len(records), "records": [brief(r) for r in records[:shown]]}

        return await answer(run)

    async def evolve_signals(kind: Kind, id: str) -> str:
        async def run() -> dict[str, Any]:
            target(kind, id)
            item = next((i for i in store.listing() if i["kind"] == kind and i["id"] == id), None)
            if item is None:
                raise EvolveError("missing", f"{kind}/{id}")
            if item["effective"] is None:
                return {"version": None, "uses": 0, "signals": []}
            summary = box.signals.summary(kind, id, item["effective"], item["previous"])
            return {**summary, "signals": box.signals.signals(kind, id)}

        return await answer(run)

    async def evolve_rollback(runtime: ToolRuntime, kind: Kind, id: str, version: int, reason: str) -> str:
        async def run() -> dict[str, Any]:
            target(kind, id)
            if not reason.strip():
                raise EvolveError("invalid", "reason")
            session = session_of(runtime)
            record = await store.rollback(
                kind,
                id,
                version,
                actor="agent",
                source=f"session:{session or 'unknown'}",
                reason=reason,
                run=box.run_of(session),
            )
            return {**brief(record), "next": outcome(record)}

        return await answer(run)

    described = {**PROMPTS["tools"]}
    described["evolve_history"] = Template(described["evolve_history"]).substitute(
        default=HISTORY_DEFAULT, most=HISTORY_MOST
    )
    functions = (evolve_list, evolve_checkout, evolve_submit, evolve_history, evolve_signals, evolve_rollback)
    return [
        StructuredTool.from_function(
            coroutine=function, name=function.__name__, description=described[function.__name__]
        )
        for function in functions
    ]
