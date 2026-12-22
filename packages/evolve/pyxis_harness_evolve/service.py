from __future__ import annotations

import shutil
import time
from pathlib import Path
from typing import Any, ClassVar, Literal

from fastapi import APIRouter, Depends, HTTPException
from packaging.utils import canonicalize_name
from pydantic import BaseModel, Field

from pyxis_harness import Service, manage
from pyxis_harness.checks import check, failures
from pyxis_harness_http import same_origin_loopback

from .adopt import adoptable, read_adoptable
from .apply import ProfileHost
from .config import SETTINGS, Config
from .files import write_directory
from .model import LIMITS, Check, EvolveError, Files, Kind, Record, key
from .signals import SignalFeed, SignalLog
from .skills import LABEL, SkillRefresh
from .store import Evolve
from .tools import GUIDANCE, Toolbox, build

ENTRY = "evolve"
PREFIX = "/api/evolve"
MODULES = ("diff.js",)  # ES modules beside client.js
STATUS = {"missing": 404, "state": 409, "unchanged": 409, "paused": 409, "occupied": 409}
ADOPT_REASON = "Adopted from the user's skill directory."


class Settings(BaseModel):
    """Settings of evolve; a field left out keeps its value."""

    skill_approval: bool | None = None
    plugin_approval: bool | None = None
    signals: bool | None = None


class Note(BaseModel):
    note: str = Field("", max_length=LIMITS["REASON_CHARS"])


class Rollback(BaseModel):
    version: int


class Pause(BaseModel):
    paused: bool


class Removal(BaseModel):
    mode: Literal["release", "delete"]


class Problem(BaseModel):
    text: str = Field(min_length=1, max_length=LIMITS["REASON_CHARS"])


class Adoption(BaseModel):
    id: str
    reason: str = Field(ADOPT_REASON, max_length=LIMITS["REASON_CHARS"])


class EvolveService(Service):
    """
    Skills and plugins the agent maintains: versions behind a gate, with rollback.

    | member         | contract                                                                        |
    |----------------|---------------------------------------------------------------------------------|
    | `store`        | the change ledger (:class:`Evolve`); ``None`` without a data directory          |
    | `signals`      | the signal log (:class:`SignalLog`)                                             |
    | `state()`      | what the page shows: objects with signals and health, pending records, settings |
    | `save(fields)` | persist settings in the profile patch; effective at once                        |
    """

    key = "evolve"
    name = "pyxis-harness-evolve"
    inject: ClassVar[list[str]] = ["tools", "prompt", "agentLoop", "agents", "http"]
    Config = Config

    def __init__(self, ctx: Any, config: Config) -> None:
        super().__init__(ctx, config)
        self.store: Evolve | None = None
        self.signals: SignalLog | None = None
        self._synced = 0.0

    # ------------------------------------------------------------------ wiring
    def _home(self) -> Path | None:
        if self.config.home:
            return Path(self.config.home).expanduser()
        profile = self.ctx.get("profile", None)
        return Path(profile.data) / "evolve" if profile is not None and hasattr(profile, "data") else None

    def _user_skills(self) -> Path | None:
        """The user's own skill directory: the config center's."""
        center = self.ctx.get("configCenter", None)
        store = getattr(center, "skills", None)
        return Path(store.enabled_dir) if store is not None else None

    async def _source_checks(self, files: Files) -> Check:
        """The harness's format, lint and type checks over a plugin's content, in a temporary copy."""
        home = self._home()
        profile = self.ctx.get("profile", None)
        assert home is not None
        source = home / "work" / f"check-{time.time_ns()}"
        write_directory(source, files)
        try:
            report = await check(source, home=profile.home if profile is not None else None)
        finally:
            shutil.rmtree(source, ignore_errors=True)
        if report["ok"]:
            return Check(check="checks", outcome="passed")
        detail = "\n".join(f"{f['stage']}: {f['error']}" for f in failures(report))
        return Check(check="checks", outcome="failed", detail=detail[: LIMITS["FINDINGS_CHARS"]])

    def _plugin_of(self, entry: str) -> str | None:
        """Managed plugin an entry of this generation belongs to."""
        assert self.store is not None
        runtime = next((e for e in self.ctx.loader.snapshot() if e.get("id") == entry), None)
        dist = canonicalize_name(str((runtime or {}).get("dist") or ""))
        return next(
            (
                m.id
                for m in self.store.objects.values()
                if m.kind == "plugin" and not m.removed and canonicalize_name(m.dist()) == dist
            ),
            None,
        )

    def _effective(self, kind: Kind, object_id: str) -> int | None:
        assert self.store is not None
        managed = self.store.objects.get(key(kind, object_id))
        return managed.effective if managed is not None and not managed.removed else None

    async def _directory(self, raw: str, session: str | None) -> Path:
        """Disk path of a working copy: inside a writable mount, else strictly inside the session's workspace."""
        if not isinstance(raw, str) or not raw.strip():
            raise EvolveError("directory")
        mounted = self.ctx.agentLoop.mount_target(raw)
        if mounted is not None:
            return Path(str(mounted))
        workspaces = self.ctx.get("workspace", None)
        if workspaces is None:
            raise EvolveError("directory", "no workspace")
        record = await self.ctx.agents.get_session(session) if session else None
        try:
            workspace = workspaces.open((record or {}).get("workspace"))
            path = workspace.resolve(raw)
        except ValueError as exc:
            raise EvolveError("directory", str(exc)) from None
        root = Path(workspace.root).resolve()
        if root not in path.parents:
            raise EvolveError("directory", raw)
        return path

    async def start(self) -> None:
        home = self._home()
        if home is None:
            self.ctx.logger.warning("evolve: no profile and no home; nothing is managed")
            return
        self.signals = SignalLog(home)
        self.store = store = Evolve(
            home,
            self.config,
            host=ProfileHost(self.ctx, home / "work"),
            user_skills=self._user_skills,
            checks=self._source_checks,
        )
        self.ctx.on_dispose(store.close)
        loop = self.ctx.agentLoop
        loop.add_skills(store.skills.root, LABEL, presets=self.config.skills_presets)
        loop.add_middleware(SkillRefresh(store.skill_revision))
        self.ctx.prompt.add("evolve", GUIDANCE, order=57)

        feed = SignalFeed(
            self.signals,
            enabled=lambda: self.config.signals,
            effective=self._effective,
            skills_mount=lambda: next((s["mount"] for s in loop.skills() if s["label"] == LABEL), None),
            plugin_of=self._plugin_of,
        )
        self.ctx.on("agent/turn-start", feed.turn_started)
        self.ctx.on("agent/turn-end", feed.turn_ended)
        self.ctx.on("tools/result", feed.tool_result)
        box = Toolbox(
            store=store,
            signals=self.signals,
            directory=self._directory,
            run_of=feed.run_of,
            supervised=lambda: bool(self.ctx.lifecycle.supervised),
        )
        for tool in build(box):
            self.ctx.tools.register(tool)
        self.ctx.http.include_router(self._router(), prefix=PREFIX, tags=[self.name])
        webui = self.ctx.get("webui", None)
        if webui is not None and hasattr(webui, "register_client"):
            webui.register_client(Path(__file__).with_name("client.js"), modules=MODULES)

    # ------------------------------------------------------------------ state
    def settings(self) -> dict[str, Any]:
        return {name: getattr(self.config, name) for name in SETTINGS}

    async def save(self, fields: dict[str, Any]) -> dict[str, Any]:
        changed = {k: v for k, v in fields.items() if v is not None and getattr(self.config, k) != v}
        profile = self.ctx.get("profile", None)
        if changed and profile is not None:
            await manage.set_entry_config(profile, ENTRY, changed, merge=True, preflight=False)
        for name, value in changed.items():
            setattr(self.config, name, value)
        return self.settings()

    async def _sync(self) -> None:
        """Read hand edits and outside removals, at most every ``SYNC_SECONDS``."""
        assert self.store is not None
        if time.monotonic() - self._synced < LIMITS["SYNC_SECONDS"]:
            return
        self._synced = time.monotonic()
        try:
            await self.store.reconcile()
        except OSError:
            self.ctx.logger.exception("evolve: what changed outside was not recorded")

    def objects(self) -> list[dict[str, Any]]:
        """Managed objects with the signals of their effective version and, for a plugin, its health."""
        assert self.store is not None and self.signals is not None
        out = []
        for item in self.store.listing():
            effective = item["effective"]
            running = effective is not None and item["kind"] == "plugin" and not item.get("restart")
            health = self.store.host.health(item["package"]) if running and self.store.host else None
            out.append(
                {
                    **item,
                    **(
                        {"signals": self.signals.summary(item["kind"], item["id"], effective, item["previous"])}
                        if effective is not None
                        else {}
                    ),
                    **({"health": health} if health else {}),
                }
            )
        return out

    async def state(self) -> dict[str, Any]:
        """
        What the page shows.

        | field        | content                                                              |
        |--------------|----------------------------------------------------------------------|
        | `objects`    | :meth:`objects`                                                      |
        | `pending`    | records waiting for approval, oldest first                           |
        | `settings`   | the three settings                                                   |
        | `adoptable`  | skills of the user's directory that can come under management        |
        | `supervised` | a restart follows an installed plugin change                         |
        | `restart`    | a restart is pending                                                 |
        """
        assert self.store is not None
        await self._sync()
        managed = {m.id for m in self.store.objects.values() if m.kind == "skill" and not m.removed}
        lifecycle = self.ctx.lifecycle
        return {
            "objects": self.objects(),
            "pending": [dump(r) for r in self.store.pending()],
            "settings": self.settings(),
            "adoptable": adoptable(self._user_skills(), managed),
            "supervised": bool(lifecycle.supervised),
            "restart": lifecycle.restart_pending is not None,
        }

    # ------------------------------------------------------------------ routes
    def _router(self) -> APIRouter:
        """
        The routes under ``PREFIX``; every one passes ``same_origin_loopback`` first.

        | route                                   | request            | answer                               |
        |-----------------------------------------|--------------------|--------------------------------------|
        | `GET /state`                            |                    | :meth:`state`                        |
        | `PUT /settings`                         | settings fields    | the stored settings                  |
        | `GET /objects/{kind}/{id}/records`      |                    | `{"records"}`, newest first          |
        | `GET /objects/{kind}/{id}/signals`      |                    | `{"signals"}`, newest first          |
        | `POST /objects/{kind}/{id}/rollback`    | `{"version"}`      | `{"record"}`                         |
        | `POST /objects/{kind}/{id}/pause`       | `{"paused"}`       | `{"objects"}`                        |
        | `POST /objects/{kind}/{id}/remove`      | `{"mode"}`         | `{"objects"}`                        |
        | `POST /objects/{kind}/{id}/problem`     | `{"text"}`         | `{"objects"}`                        |
        | `GET /records/{record}/diff`            |                    | `{"record", "files"}`                |
        | `POST /records/{record}/approve`        |                    | `{"record"}`                         |
        | `POST /records/{record}/reject`         | `{"note"?}`        | `{"record"}`                         |
        | `GET /sessions/{session}/records`       |                    | `{"records"}`, oldest first          |
        | `POST /adopt`                           | `{"id", "reason"?}` | `{"record"}`                        |

        A refusal's ``detail``: the code, then ``: `` and the detail when there is one.

        | failure                                  | status |
        |------------------------------------------|--------|
        | not from the harness's own page          | 403    |
        | `invalid`, `content`, `directory`        | 400    |
        | `missing`                                | 404    |
        | `state`, `unchanged`, `paused`, `occupied` | 409  |
        """
        router = APIRouter(dependencies=[Depends(same_origin_loopback)])
        service = self
        store = self.store
        signals = self.signals
        assert store is not None and signals is not None

        def refused(exc: EvolveError) -> HTTPException:
            return HTTPException(STATUS.get(exc.code, 400), str(exc))

        @router.get("/state")
        async def state() -> dict[str, Any]:
            return await service.state()

        @router.put("/settings")
        async def put_settings(body: Settings) -> dict[str, Any]:
            return await service.save(body.model_dump(exclude_unset=True))

        @router.get("/objects/{kind}/{object_id}/records")
        async def records(kind: Kind, object_id: str) -> dict[str, Any]:
            try:
                return {"records": [dump(r) for r in store.history(kind, object_id)]}
            except EvolveError as exc:
                raise refused(exc) from None

        @router.get("/objects/{kind}/{object_id}/signals")
        async def object_signals(kind: Kind, object_id: str) -> dict[str, Any]:
            return {"signals": signals.signals(kind, object_id)}

        @router.post("/objects/{kind}/{object_id}/rollback")
        async def rollback(kind: Kind, object_id: str, body: Rollback) -> dict[str, Any]:
            try:
                return {"record": dump(await store.rollback(kind, object_id, body.version, actor="user", source="ui"))}
            except EvolveError as exc:
                raise refused(exc) from None

        @router.post("/objects/{kind}/{object_id}/pause")
        async def pause(kind: Kind, object_id: str, body: Pause) -> dict[str, Any]:
            try:
                store.set_paused(kind, object_id, body.paused)
            except EvolveError as exc:
                raise refused(exc) from None
            return {"objects": service.objects()}

        @router.post("/objects/{kind}/{object_id}/remove")
        async def remove(kind: Kind, object_id: str, body: Removal) -> dict[str, Any]:
            try:
                await store.remove(kind, object_id, body.mode)
            except EvolveError as exc:
                raise refused(exc) from None
            return {"objects": service.objects()}

        @router.post("/objects/{kind}/{object_id}/problem")
        async def problem(kind: Kind, object_id: str, body: Problem) -> dict[str, Any]:
            version = service._effective(kind, object_id)
            if version is None or not body.text.strip():
                raise refused(EvolveError("invalid", "no effective version, or no text"))
            signals.signal(kind, object_id, version, "problem", detail=body.text)
            return {"objects": service.objects()}

        @router.get("/records/{record_id}/diff")
        async def diff(record_id: str) -> dict[str, Any]:
            try:
                return {"record": dump(store.record(record_id)), "files": await store.diff(record_id)}
            except EvolveError as exc:
                raise refused(exc) from None

        @router.post("/records/{record_id}/approve")
        async def approve(record_id: str) -> dict[str, Any]:
            try:
                return {"record": dump(await store.approve(record_id))}
            except EvolveError as exc:
                raise refused(exc) from None

        @router.post("/records/{record_id}/reject")
        async def reject(record_id: str, body: Note | None = None) -> dict[str, Any]:
            try:
                return {"record": dump(await store.reject(record_id, body.note if body else ""))}
            except EvolveError as exc:
                raise refused(exc) from None

        @router.get("/sessions/{session}/records")
        async def session_records(session: str) -> dict[str, Any]:
            return {"records": [dump(r) for r in store.by_source(f"session:{session}")]}

        @router.post("/adopt")
        async def adopt(body: Adoption) -> dict[str, Any]:
            # The user's own skill moves under management: its content becomes a version, the original goes.
            found = read_adoptable(service._user_skills(), body.id)
            listed = any(m.kind == "skill" and m.id == body.id and not m.removed for m in store.objects.values())
            if found is None or listed:
                raise refused(EvolveError("invalid", "not an adoptable skill"))
            files, remove_original = found
            try:
                record = await store.submit("skill", body.id, files, body.reason, actor="user", source="ui")
            except EvolveError as exc:
                raise refused(exc) from None
            if record.status == "effective":
                remove_original()
            return {"record": dump(record)}

        return router


def dump(record: Record) -> dict[str, Any]:
    return record.model_dump(exclude_none=True)
