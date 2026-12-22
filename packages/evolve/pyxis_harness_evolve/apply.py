from __future__ import annotations

import asyncio
import shutil
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from packaging.utils import canonicalize_name

from pyxis_harness import manage

from .files import write_directory
from .model import LIMITS, Files


@dataclass(frozen=True)
class Applied:
    """
    Outcome of making a content the one in use.

    ``restart``: the profile holds the content; the harness runs it from its next generation.
    """

    ok: bool
    detail: str | None = None
    restart: bool = False


class PluginHost(Protocol):
    """The profile's package management, reduced to what a plugin version needs."""

    async def install(self, name: str, version: str, files: Files, *, session: str | None) -> Applied:
        """Install the content over any installed version of ``name``; a refusal leaves the profile as it was."""
        ...

    async def remove(self, name: str, *, session: str | None) -> Applied:
        """Uninstall ``name``; an absent distribution is already removed."""
        ...

    def installed(self) -> dict[str, str] | None:
        """Version of each distribution installed into the profile, by normalized name; ``None``: unknown."""
        ...

    def health(self, name: str) -> dict[str, Any] | None:
        """How this generation carries ``name``: ``{"state": "ok" | "failed" | "off", "detail"?}``."""
        ...


class LiveSkills:
    """The directory of effective skills: one ``<id>/SKILL.md`` per skill."""

    def __init__(self, root: Path, changed: Callable[[], None]) -> None:
        self.root = root
        self.changed = changed
        root.mkdir(parents=True, exist_ok=True)

    def apply(self, object_id: str, files: Files) -> Applied:
        target = self.root / object_id
        staged = self.root / f".{object_id}.next"
        try:
            write_directory(staged, files)
            shutil.rmtree(target, ignore_errors=True)
            staged.rename(target)
        except OSError as exc:
            shutil.rmtree(staged, ignore_errors=True)
            return Applied(False, str(exc))
        self.changed()
        return Applied(True)

    def remove(self, object_id: str) -> None:
        shutil.rmtree(self.root / object_id, ignore_errors=True)
        self.changed()


class ProfileHost:
    """
    :class:`PluginHost` over the harness's profile: ``pyxis_harness.manage`` transactions, then a restart.

    | step               | effect                                                                          |
    |--------------------|---------------------------------------------------------------------------------|
    | install            | source checks, wheel, lock, environment, preflight; a rejection restores the profile |
    | saved, supervised  | a restart is requested; it happens once running turns end, ``session`` resumes  |
    | saved, otherwise   | the next start runs the content                                                 |
    """

    def __init__(self, ctx: Any, work: Path) -> None:
        self.ctx = ctx
        self.work = work

    def _profile(self) -> Any:
        return self.ctx.get("profile", None)

    def _restart(self, reason: str, session: str | None) -> None:
        lifecycle = self.ctx.lifecycle
        if lifecycle.supervised:
            lifecycle.request_restart(reason, resume=[session] if session else [])

    def _outcome(self, result: dict[str, Any], reason: str, session: str | None) -> Applied:
        if result.get("application") != "saved":
            return Applied(False, manage.rejection(result)[: LIMITS["FINDINGS_CHARS"]])
        self._restart(reason, session)
        return Applied(True, restart=True)

    async def install(self, name: str, version: str, files: Files, *, session: str | None) -> Applied:
        profile = self._profile()
        if profile is None:
            return Applied(False, "no profile: plugin management is unavailable")
        source = self.work / f"{name}-{uuid.uuid4().hex[:8]}"
        await asyncio.to_thread(write_directory, source, files)
        try:
            result = await manage.install_bundle(profile, source, baseline=self.ctx.loader.snapshot())
        finally:
            shutil.rmtree(source, ignore_errors=True)
        return self._outcome(result, f"evolve: {name} {version}", session)

    async def remove(self, name: str, *, session: str | None) -> Applied:
        profile = self._profile()
        if profile is None:
            return Applied(False, "no profile: plugin management is unavailable")
        wanted = canonicalize_name(name)
        bundle = next(
            (
                b["bundle"]
                for b in profile.installed_bundles()
                if b.get("installed") == "profile" and canonicalize_name(str(b.get("dist"))) == wanted
            ),
            None,
        )
        if bundle is None:
            return Applied(True)
        result = await manage.uninstall_bundle(profile, bundle, baseline=self.ctx.loader.snapshot())
        return self._outcome(result, f"evolve: remove {name}", session)

    def installed(self) -> dict[str, str] | None:
        profile = self._profile()
        if profile is None:
            return None
        return {canonicalize_name(d.metadata["Name"]): d.version for d in profile.package_distributions()}

    def health(self, name: str) -> dict[str, Any] | None:
        wanted = canonicalize_name(name)
        entries = [e for e in self.ctx.loader.snapshot() if canonicalize_name(str(e.get("dist") or "")) == wanted]
        failed = next((e for e in entries if e.get("state") == "failed"), None)
        if failed is not None:
            return {"state": "failed", "detail": str(failed.get("error") or "")[: LIMITS["DETAIL_CHARS"]]}
        return {"state": "ok" if any(e.get("state") == "active" for e in entries) else "off"}
