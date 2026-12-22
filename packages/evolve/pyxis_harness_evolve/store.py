from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from packaging.utils import canonicalize_name
from packaging.version import Version as PackageVersion

from .apply import Applied, LiveSkills, PluginHost
from .files import changed_paths, read_directory, write_directory
from .gate import Gate, format_check, needs_approval, package_version
from .model import LIMITS, Actor, Check, EvolveError, File, Files, Kind, Managed, Record, Version, key, valid_id
from .repo import Repo, head_ref, record_ref, version_ref

LEDGER = "ledger.jsonl"
SourceChecks = Callable[[Files], Awaitable[Check]]


def _text(file: File | None) -> str | None:
    """A file's text for a difference: UTF-8, at most ``TEXT_BYTES``."""
    if file is None or len(file.content) > LIMITS["TEXT_BYTES"]:
        return None
    try:
        return file.content.decode("utf-8")
    except UnicodeDecodeError:
        return None


def session_of(source: str) -> str | None:
    return source.removeprefix("session:") if source.startswith("session:") else None


class Evolve:
    """
    The change ledger and its state machine: submit, gate, take effect, approve, reject, roll back.

    | under ``home``  | content                                                                  |
    |-----------------|--------------------------------------------------------------------------|
    | `repo/`         | bare git repository holding every content (:class:`Repo`)                |
    | `ledger.jsonl`  | append-only record and object lines; the latest line per id wins         |
    | `live/skills/`  | the effective skills (:class:`LiveSkills`)                               |

    State transitions run one at a time.
    """

    def __init__(
        self,
        home: Path,
        gate: Gate,
        *,
        host: PluginHost | None = None,
        skills_changed: Callable[[], None] = lambda: None,
        user_skills: Callable[[], Path | None] = lambda: None,
        checks: SourceChecks | None = None,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        home.mkdir(parents=True, exist_ok=True)
        self.home = home
        self.gate = gate
        self.host = host
        self.user_skills = user_skills
        self.checks = checks
        self.now = now
        self.repo = Repo(home / "repo")
        self.skills = LiveSkills(home / "live" / "skills", skills_changed)
        self.objects: dict[str, Managed] = {}
        self.records: dict[str, Record] = {}
        self.awaiting_restart: set[str] = set()  # plugins this generation does not run yet
        self._lock = asyncio.Lock()
        self._replay()

    def close(self) -> None:
        self.repo.close()

    # ------------------------------------------------------------------ ledger
    def _replay(self) -> None:
        path = self.home / LEDGER
        for raw in path.read_text("utf-8").splitlines() if path.exists() else []:
            try:
                line = json.loads(raw)
                if "record" in line:
                    record = Record.model_validate(line["record"])
                    self.records[record.id] = record
                else:
                    managed = Managed.model_validate(line["object"])
                    self.objects[key(managed.kind, managed.id)] = managed
            except (ValueError, KeyError, TypeError):
                continue  # a damaged line is skipped
        for record in self.records.values():
            managed = self.objects.get(key(record.kind, record.object))
            if record.type == "change" and record.version is not None and managed is not None:
                managed.versions.append(self._version(record, record.version))
        for managed in self.objects.values():
            managed.versions.sort(key=lambda v: v.version)

    @staticmethod
    def _version(record: Record, version: int) -> Version:
        return Version(
            version=version,
            commit=record.commit,
            record=record.id,
            time=record.time,
            package_version=record.package_version,
        )

    def _append(self, line: dict[str, Any]) -> None:
        with (self.home / LEDGER).open("a", encoding="utf-8") as ledger:
            ledger.write(json.dumps(line, ensure_ascii=False) + "\n")

    def _save_record(self, record: Record) -> Record:
        self.records[record.id] = record
        self._append({"record": record.model_dump(exclude_none=True)})
        return record

    def _save_object(self, managed: Managed) -> Managed:
        self.objects[key(managed.kind, managed.id)] = managed
        self._append({"object": managed.model_dump(exclude_none=True)})
        return managed

    def _object(self, kind: Kind, object_id: str) -> Managed:
        """A managed object; one the user removed counts as missing."""
        managed = self.objects.get(key(kind, object_id))
        if managed is None or managed.removed:
            raise EvolveError("missing", key(kind, object_id))
        return managed

    def _stamp(self) -> str:
        return self.now().isoformat(timespec="milliseconds").replace("+00:00", "Z")

    @staticmethod
    def _floor(managed: Managed | None) -> str | None:
        """Highest ``project.version`` among a plugin's versions."""
        seen = [v.package_version for v in managed.versions if v.package_version] if managed else []
        return max(seen, key=PackageVersion) if seen else None

    # ------------------------------------------------------------------ reads
    def listing(self) -> list[dict[str, Any]]:
        """
        Managed objects, sorted by kind and id.

        | field             | meaning                                                              |
        |-------------------|----------------------------------------------------------------------|
        | `effective`       | version in use                                                       |
        | `previous`        | version the effective one was made against                           |
        | `versions`        | number of versions                                                   |
        | `pending`         | records waiting for approval                                         |
        | `package`         | a plugin's distribution name                                         |
        | `package_version` | ``project.version`` of the effective version                         |
        | `restart`         | the profile holds the effective version; this generation does not run it |
        """
        out = []
        for managed in sorted(self.objects.values(), key=lambda m: key(m.kind, m.id)):
            if managed.removed:
                continue
            current = managed.current()
            made = self.records.get(current.record) if current else None
            out.append(
                {
                    "kind": managed.kind,
                    "id": managed.id,
                    "title": managed.title,
                    "effective": managed.effective,
                    "previous": made.base if made else None,
                    "versions": len(managed.versions),
                    "pending": sum(
                        1
                        for r in self.records.values()
                        if r.kind == managed.kind and r.object == managed.id and r.status == "pending"
                    ),
                    "paused": managed.paused,
                    **({"package": managed.dist()} if managed.kind == "plugin" else {}),
                    **({"package_version": current.package_version} if current and current.package_version else {}),
                    **({"restart": True} if key(managed.kind, managed.id) in self.awaiting_restart else {}),
                }
            )
        return out

    def history(self, kind: Kind, object_id: str) -> list[Record]:
        """Records of one object, newest first."""
        self._object(kind, object_id)
        return [r for r in self.records.values() if r.kind == kind and r.object == object_id][::-1]

    def pending(self) -> list[Record]:
        return [r for r in self.records.values() if r.status == "pending"]

    def by_source(self, source: str) -> list[Record]:
        """Records submitted from one origin, oldest first."""
        return [r for r in self.records.values() if r.source == source]

    def record(self, record_id: str) -> Record:
        record = self.records.get(record_id)
        if record is None:
            raise EvolveError("missing", record_id)
        return record

    def skill_revision(self) -> str:
        """Changes whenever the set of effective skills or one of their versions does."""
        return ",".join(
            f"{m.id}@{m.effective}"
            for m in sorted(self.objects.values(), key=lambda m: m.id)
            if m.kind == "skill" and not m.removed and m.effective is not None
        )

    async def checkout(self, kind: Kind, object_id: str) -> tuple[Files, int] | None:
        """Content and number of the effective version; ``None`` while the object has none."""
        if kind == "skill":
            await self.reconcile()
        current = self._object(kind, object_id).current()
        return (await asyncio.to_thread(self.repo.read, current.commit), current.version) if current else None

    async def diff(self, record_id: str) -> list[dict[str, Any]]:
        """
        File-level difference between a record's content and the version it was made against.

        Each file: ``path``, ``change`` (``added``, ``removed``, ``modified``), and ``before`` / ``after`` for
        UTF-8 text of at most ``TEXT_BYTES``.
        """
        record = self.record(record_id)
        managed = self.objects.get(key(record.kind, record.object))
        base = next((v.commit for v in managed.versions if v.version == record.base), None) if managed else None
        before = await asyncio.to_thread(self.repo.read, base) if base else None
        after = await asyncio.to_thread(self.repo.read, record.commit)
        out = []
        for path, change in changed_paths(before, after):
            texts = {"before": _text((before or {}).get(path)), "after": _text(after.get(path))}
            out.append({"path": path, "change": change, **{k: v for k, v in texts.items() if v is not None}})
        return out

    # ------------------------------------------------------------------ transitions
    async def submit(
        self,
        kind: Kind,
        object_id: str,
        files: Files,
        reason: str,
        *,
        actor: Actor,
        source: str,
        title: str | None = None,
        run: str | None = None,
    ) -> Record:
        """
        Record a change and run it through the gate.

        The record comes back ``effective``, ``pending``, ``rejected`` (a check failed) or ``failed`` (applying
        failed). Refusals: ``invalid`` (kind, id, reason), ``paused``, ``unchanged``.
        """
        reason = reason.strip()
        if kind not in ("skill", "plugin") or not valid_id(object_id):
            raise EvolveError("invalid", "kind or id")
        if not reason or len(reason) > LIMITS["REASON_CHARS"]:
            raise EvolveError("invalid", "reason")
        async with self._lock:
            if kind == "skill":
                await self._record_hand_edit(object_id)
            existing = self.objects.get(key(kind, object_id))
            if existing is not None and existing.removed:
                # An object the user removed comes back with its history; its numbering continues.
                existing = self._save_object(
                    existing.model_copy(update={"effective": None, "paused": False, "removed": None})
                )
            if existing is not None and existing.paused:
                raise EvolveError("paused", key(kind, object_id))
            base = existing.current() if existing else None
            previous = await asyncio.to_thread(self.repo.read, base.commit) if base else None
            if previous is not None and not changed_paths(previous, files):
                raise EvolveError("unchanged")
            time = self.now()
            commit = await asyncio.to_thread(
                self.repo.commit, files, parent=base.commit if base else None, message=reason, actor=actor, time=time
            )
            record = Record(
                id=uuid.uuid4().hex,
                type="change",
                kind=kind,
                object=object_id,
                base=base.version if base else None,
                version=None,
                commit=commit,
                actor=actor,
                source=source,
                run=run,
                reason=reason,
                time=self._stamp(),
                status="pending",
                package_version=package_version(files) if kind == "plugin" else None,
            )
            self.repo.set_ref(record_ref(kind, object_id, record.id), commit)
            title = (title or "").strip()
            if existing is None:
                existing = self._save_object(Managed(kind=kind, id=object_id, title=title or object_id))
            elif existing.effective is None and title and title != existing.title:
                # Until a version takes effect, a later submission may still name the object.
                existing = self._save_object(existing.model_copy(update={"title": title}))
            record.gate = await self._checks(record, existing, files, previous)
            if any(check.outcome == "failed" for check in record.gate):
                return self._save_record(record.model_copy(update={"status": "rejected"}))
            self._save_record(record)
            if any(check.outcome == "waiting" for check in record.gate):
                return record
            return await self._take_effect(record.id, within_run=True)

    async def _checks(self, record: Record, managed: Managed, files: Files, previous: Files | None) -> list[Check]:
        fmt = format_check(record.kind, record.object, files, floor=self._floor(managed), name=managed.dist())
        results = [fmt]
        if fmt.outcome == "failed":
            return results
        if record.kind == "plugin":
            checked = (
                await self.checks(files)
                if self.checks is not None
                else Check(check="checks", outcome="skipped", detail="source checks are unavailable in this harness")
            )
            results.append(checked)
            if checked.outcome == "failed":
                return results
        if needs_approval(self.gate, record.kind, record.actor, files, previous):
            results.append(Check(check="approval", outcome="waiting"))
        return results

    async def _apply(self, record: Record, managed: Managed, session: str | None) -> Applied:
        files = await asyncio.to_thread(self.repo.read, record.commit)
        if managed.kind == "skill":
            return self.skills.apply(managed.id, files)
        if self.host is None:
            return Applied(False, "plugin management is unavailable in this harness")
        version = record.package_version or package_version(files) or ""
        result = await self.host.install(managed.dist(), version, files, session=session)
        if result.ok:
            (self.awaiting_restart.add if result.restart else self.awaiting_restart.discard)(key("plugin", managed.id))
        return result

    async def _take_effect(self, record_id: str, *, within_run: bool) -> Record:
        """
        Apply a record's content; a failure leaves the version in effect before it.

        ``within_run``: the record takes effect in the run that submitted it; the restart a plugin needs then
        resumes that run's session.
        """
        record = self.record(record_id)
        managed = self._object(record.kind, record.object)
        previous = managed.current()
        result = await self._apply(record, managed, session_of(record.source) if within_run else None)
        if not result.ok:
            return self._save_record(
                record.model_copy(update={"status": "failed", "error": result.detail or "apply failed"})
            )
        if record.type == "rollback":
            left = self.records.get(previous.record) if previous else None
            if left is not None and left.id != record.id:
                self._save_record(left.model_copy(update={"status": "rolled-back"}))
            restored = next((v for v in managed.versions if v.version == record.version), None)
            if restored is not None and restored.record in self.records:
                self._save_record(self.records[restored.record].model_copy(update={"status": "effective"}))
            managed.effective = record.version
        else:
            version = (managed.versions[-1].version if managed.versions else 0) + 1
            record = record.model_copy(update={"version": version})
            managed.versions.append(self._version(record, version))
            managed.effective = version
            self.repo.set_ref(version_ref(record.kind, record.object, version), record.commit)
        self.repo.set_ref(head_ref(record.kind, record.object), record.commit)
        self._save_object(managed)
        return self._save_record(record.model_copy(update={"status": "effective"}))

    async def approve(self, record_id: str) -> Record:
        """Approve a pending record and apply it; ``state`` when it is not pending."""
        async with self._lock:
            record = self.record(record_id)
            if record.status != "pending":
                raise EvolveError("state", record.status)
            managed = self._object(record.kind, record.object)
            if record.type == "change" and record.kind == "plugin":
                # Versions recorded since the submission may have passed its number.
                files = await asyncio.to_thread(self.repo.read, record.commit)
                fmt = format_check("plugin", record.object, files, floor=self._floor(managed), name=managed.dist())
                if fmt.outcome == "failed":
                    return self._save_record(record.model_copy(update={"gate": [fmt], "status": "rejected"}))
            gate = [Check(check="approval", outcome="passed") if c.check == "approval" else c for c in record.gate]
            self._save_record(record.model_copy(update={"gate": gate}))
            return await self._take_effect(record.id, within_run=False)

    async def reject(self, record_id: str, note: str = "") -> Record:
        """Decline a pending record; ``note`` is the user's reason, kept on the record."""
        async with self._lock:
            record = self.record(record_id)
            if record.status != "pending":
                raise EvolveError("state", record.status)
            note = note.strip()[: LIMITS["REASON_CHARS"]]
            gate = [
                Check(check="approval", outcome="failed", detail=note or None) if c.check == "approval" else c
                for c in record.gate
            ]
            return self._save_record(
                record.model_copy(update={"gate": gate, "status": "rejected", "error": note or None})
            )

    async def rollback(
        self,
        kind: Kind,
        object_id: str,
        version: int,
        *,
        actor: Actor,
        source: str,
        reason: str = "",
        run: str | None = None,
    ) -> Record:
        """
        Make a historical version effective again.

        The user's rollback applies at once; the agent's goes through the approval rule of the gate.
        Refusals: ``missing`` (object or version), ``unchanged`` (that version is the effective one).
        """
        async with self._lock:
            managed = self._object(kind, object_id)
            target = next((v for v in managed.versions if v.version == version), None)
            if target is None:
                raise EvolveError("missing", f"version {version}")
            if managed.effective == target.version:
                raise EvolveError("unchanged")
            record = Record(
                id=uuid.uuid4().hex,
                type="rollback",
                kind=kind,
                object=object_id,
                base=managed.effective,
                version=target.version,
                commit=target.commit,
                actor=actor,
                source=source,
                run=run,
                reason=reason.strip()[: LIMITS["REASON_CHARS"]],
                time=self._stamp(),
                status="pending",
                package_version=target.package_version,
            )
            current = managed.current()
            files = await asyncio.to_thread(self.repo.read, target.commit)
            previous = await asyncio.to_thread(self.repo.read, current.commit) if current else None
            if needs_approval(self.gate, kind, actor, files, previous):
                record.gate = [Check(check="approval", outcome="waiting")]
                return self._save_record(record)
            self._save_record(record)
            return await self._take_effect(record.id, within_run=True)

    def set_paused(self, kind: Kind, object_id: str, paused: bool) -> None:
        """Pause or resume changes to one object."""
        self._save_object(self._object(kind, object_id).model_copy(update={"paused": paused}))

    def _reject_open(self, managed: Managed) -> None:
        for record in list(self.records.values()):
            if record.kind == managed.kind and record.object == managed.id and record.status == "pending":
                self._save_record(record.model_copy(update={"status": "rejected"}))

    async def remove(self, kind: Kind, object_id: str, mode: Literal["release", "delete"]) -> None:
        """
        Take an object out of management, on the user's instruction; its versions stay in the store.

        | mode      | skill                                             | plugin          |
        |-----------|---------------------------------------------------|-----------------|
        | `release` | moves to the user's skill directory               | stays installed |
        | `delete`  | leaves the live directory                         | is uninstalled  |

        Pending changes of the object are rejected. Refusals: ``missing``; ``occupied`` (the user's directory
        already has a skill of that name); ``state`` (no user skill directory, or the uninstall was refused).
        """
        async with self._lock:
            if kind == "skill":
                await self._record_hand_edit(object_id)
            managed = self._object(kind, object_id)
            current = managed.current()
            if kind == "skill":
                if mode == "release" and current is not None:
                    root = self.user_skills()
                    if root is None:
                        raise EvolveError("state", "no user skill directory")
                    if (root / object_id).exists():
                        raise EvolveError("occupied", str(root / object_id))
                    write_directory(root / object_id, await asyncio.to_thread(self.repo.read, current.commit))
                self.skills.remove(object_id)
            elif mode == "delete" and current is not None and self.host is not None:
                result = await self.host.remove(managed.dist(), session=None)
                if not result.ok:
                    raise EvolveError("state", result.detail or "the plugin was not uninstalled")
            self.awaiting_restart.discard(key(kind, object_id))
            self._reject_open(managed)
            self.repo.delete_ref(head_ref(kind, object_id))
            removed = "released" if mode == "release" else "deleted"
            self._save_object(managed.model_copy(update={"effective": None, "removed": removed}))

    # ------------------------------------------------------------------ what happened outside
    async def reconcile(self) -> list[Record]:
        """
        Record what changed outside the store.

        | found                                               | recorded                                          |
        |-----------------------------------------------------|---------------------------------------------------|
        | a live skill edited by hand, passing the format check | a version in effect, by the user, source ``manual`` |
        | a managed plugin no longer installed in the profile | the object leaves management as ``deleted``       |
        """
        async with self._lock:
            written = []
            for managed in list(self.objects.values()):
                if managed.kind == "skill" and not managed.removed:
                    record = await self._record_hand_edit(managed.id)
                    if record is not None:
                        written.append(record)
            installed = self.host.installed() if self.host is not None else None
            for managed in list(self.objects.values()):
                gone = installed is not None and canonicalize_name(managed.dist()) not in installed
                if managed.kind == "plugin" and not managed.removed and managed.effective is not None and gone:
                    self.awaiting_restart.discard(key("plugin", managed.id))
                    self._reject_open(managed)
                    self.repo.delete_ref(head_ref("plugin", managed.id))
                    self._save_object(managed.model_copy(update={"effective": None, "removed": "deleted"}))
            return written

    async def _record_hand_edit(self, object_id: str) -> Record | None:
        """The skill part of :meth:`reconcile` for one skill; runs inside a transition."""
        managed = self.objects.get(key("skill", object_id))
        current = managed.current() if managed is not None and not managed.removed else None
        if managed is None or current is None:
            return None
        try:
            live = await asyncio.to_thread(read_directory, self.skills.root / object_id)
        except (EvolveError, OSError):
            return None
        if not changed_paths(await asyncio.to_thread(self.repo.read, current.commit), live):
            return None
        fmt = format_check("skill", object_id, live)
        if fmt.outcome != "passed":
            return None  # recorded once it passes again
        commit = await asyncio.to_thread(
            self.repo.commit, live, parent=current.commit, message="manual edit", actor="user", time=self.now()
        )
        version = managed.versions[-1].version + 1
        record = Record(
            id=uuid.uuid4().hex,
            type="change",
            kind="skill",
            object=object_id,
            base=current.version,
            version=version,
            commit=commit,
            actor="user",
            source="manual",
            reason="",
            time=self._stamp(),
            status="effective",
            gate=[fmt],
        )
        self.repo.set_ref(record_ref("skill", object_id, record.id), commit)
        self.repo.set_ref(version_ref("skill", object_id, version), commit)
        self.repo.set_ref(head_ref("skill", object_id), commit)
        managed.versions.append(self._version(record, version))
        managed.effective = version
        self._save_object(managed)
        self.skills.changed()
        return self._save_record(record)
