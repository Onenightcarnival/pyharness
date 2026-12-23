from __future__ import annotations

import asyncio
import hashlib
import os
import subprocess
import time
from pathlib import Path
from typing import Any, Self

from pyxis_harness_sessions import FileRecords

from .config import Config
from .picker import dialogs, run as run_dialog
from .workspace import DEFAULT_WORKSPACE, Workspace, WorkspaceError

NAMESPACE = ("pyharness", "workspaces")


class Remembered:
    """
    The remembered workspaces as files: ``FileRecords`` under a key that is one path segment.

    The key the registry gives is a directory's path; the file is named by the path's digest.
    """

    def __init__(self, root: Path) -> None:
        self.records = FileRecords(root)

    @staticmethod
    def _key(path: str) -> str:
        return hashlib.sha256(path.encode("utf-8")).hexdigest()[:32]

    async def aget(self, namespace: tuple[str, ...], key: str) -> Any:
        return await self.records.aget(namespace, self._key(key))

    async def aput(self, namespace: tuple[str, ...], key: str, value: dict[str, Any]) -> None:
        await self.records.aput(namespace, self._key(key), value)

    async def adelete(self, namespace: tuple[str, ...], key: str) -> None:
        await self.records.adelete(namespace, self._key(key))

    async def asearch(self, namespace_prefix: tuple[str, ...], /, *, limit: int = 10) -> list[Any]:
        return await self.records.asearch(namespace_prefix, limit=limit)


class Workspaces:
    """
    Workspace registry; ``ctx.workspace``. Attribute access of the default workspace stays available.

    | remembered workspaces  | kept in                                                              |
    |------------------------|----------------------------------------------------------------------|
    | a harness with a store | ``ctx.store``, by the directory's path                               |
    | a harness without one  | ``remembered``: files under the profile's data, ``workspaces/``      |
    """

    def __init__(self, ctx: Any, config: Config, default: Workspace, home: Path | None, remembered: Any = None) -> None:
        self.ctx = ctx
        self.config = config
        self.default = default
        self.home = home
        self.remembered = remembered
        self._open: dict[Path, Workspace] = {default.root: default}

    @staticmethod
    def directory(root: Path, virtual_mode: bool, protected: list[Path]) -> Workspace:
        """A workspace of this registry's kind."""
        return Workspace(root, virtual_mode, protected)

    @classmethod
    def of(cls, ctx: Any, config: Config) -> Self:
        """
        The registry of a harness: its default workspace is ``<documents>/default-workspace`` of the profile.

        | default workspace              | outcome                                            |
        |--------------------------------|----------------------------------------------------|
        | inside the harness home        | ``RuntimeError``                                   |
        | holds the harness home         | the home is protected: no path of it resolves      |
        | no profile                     | the current directory; nothing is remembered       |
        """
        profile = ctx.get("profile", None)
        root = (profile.documents / DEFAULT_WORKSPACE if profile is not None else Path.cwd()).resolve()
        root.mkdir(parents=True, exist_ok=True)
        protected: list[Path] = []
        home: Path | None = None
        remembered: Any = None
        if profile is not None:
            home = Path(profile.home).resolve()
            if root == home or home in root.parents:
                raise RuntimeError(
                    f"default workspace {root} is inside the harness home {home}; move the harness home (PYH_HOME)"
                )
            if root in home.parents:
                protected.append(home)
                ctx.logger.warning("harness home %s inside the workspace: file tools denied on it", home)
            remembered = Remembered(Path(profile.data))
        return cls(ctx, config, cls.directory(root, config.virtual_mode, protected), home, remembered)

    # ------------------------------------------------------------------ default delegation
    @property
    def root(self) -> Path:
        return self.default.root

    @property
    def virtual_mode(self) -> bool:
        return self.default.virtual_mode

    @property
    def protected(self) -> list[Path]:
        return self.default.protected

    def resolve(self, path: str) -> Path:
        return self.default.resolve(path)

    def describe(self) -> dict[str, Any]:
        return self.default.describe()

    # ------------------------------------------------------------------ registry
    def open(self, path: str | os.PathLike[str] | None) -> Workspace:
        """Validated workspace for ``path``; ``None`` or the default root → the default workspace."""
        if path is None or str(path) == "":
            return self.default
        raw = Path(path).expanduser()
        if not raw.is_absolute():
            raise WorkspaceError(f"workspace path {str(path)!r} must be absolute")
        root = raw.resolve()
        if root in self._open:
            return self._open[root]
        if not root.is_dir():
            raise WorkspaceError(f"{root} is not a directory")
        protected: list[Path] = []
        if self.home is not None:
            if root == self.home or self.home in root.parents:
                raise WorkspaceError(f"{root} is inside the harness home {self.home}")
            if root in self.home.parents:
                protected.append(self.home)
        workspace = self.directory(root, self.config.virtual_mode, protected)
        self._open[root] = workspace
        return workspace

    def _store(self) -> Any:
        return self.ctx.get("store", None) or self.remembered

    async def recent(self) -> list[dict[str, Any]]:
        """Remembered workspaces, most recently used first; the default workspace is always first."""
        rows: list[dict[str, Any]] = []
        store = self._store()
        if store is not None:
            items = await store.asearch(NAMESPACE, limit=self.config.recent_limit * 2)
            rows = sorted((dict(i.value) for i in items), key=lambda r: r.get("last_used") or 0, reverse=True)
        default_row = next((r for r in rows if r.get("root") == str(self.default.root)), {})
        default = self.default.describe() | {
            "default": True,
            "exists": True,
            "name": default_row.get("name") or self.default.name,
        }
        out = [default]
        for row in rows:
            if row.get("root") == str(self.default.root):
                continue
            out.append(
                {
                    **row,
                    "name": row.get("name") or Path(row["root"]).name or row["root"],
                    "default": False,
                    "exists": Path(row["root"]).is_dir(),
                }
            )
        return out[: self.config.recent_limit]

    async def remember(self, path: str | os.PathLike[str] | None) -> dict[str, Any]:
        workspace = self.open(path)
        store = self._store()
        previous = await store.aget(NAMESPACE, str(workspace.root)) if store is not None else None
        record = workspace.describe() | {"last_used": time.time()}
        if previous is not None and previous.value.get("name"):
            record["name"] = previous.value["name"]
        if store is not None and workspace is not self.default:
            await store.aput(NAMESPACE, str(workspace.root), record)
        return record

    async def rename(self, path: str | os.PathLike[str] | None, name: str | None) -> dict[str, Any]:
        """Set the display name shown for a workspace; empty or ``None`` restores the directory name."""
        workspace = self.open(path)
        store = self._store()
        if store is None:
            raise WorkspaceError("no store: workspace names are not persisted")
        item = await store.aget(NAMESPACE, str(workspace.root))
        record = dict(item.value) if item is not None else workspace.describe() | {"last_used": time.time()}
        name = (name or "").strip()
        if name:
            record["name"] = name[:80]
        else:
            record.pop("name", None)
            record["name"] = workspace.name
        await store.aput(NAMESPACE, str(workspace.root), record)
        return record

    async def forget(self, path: str) -> bool:
        store = self._store()
        if store is None:
            return False
        key = str(Path(path).expanduser().resolve())
        if await store.aget(NAMESPACE, key) is None:
            return False
        await store.adelete(NAMESPACE, key)
        return True

    # ------------------------------------------------------------------ OS picker
    def picker(self) -> str:
        """``native`` when an OS folder dialog can open on this machine, else ``browse``."""
        if self.config.picker == "browse":
            return "browse"
        if self.config.picker == "native" or dialogs("x", self.config.picker_command):
            return "native"
        return "browse"

    async def pick(self, prompt: str = "Choose a workspace directory") -> str | None:
        """
        Open the OS folder dialog; the chosen absolute path, ``None`` when cancelled.

        The dialogs of this machine are tried in order: one that fails is logged and the next one opens.
        Raises ``WorkspaceError`` without a dialog, when every dialog failed, and when nobody answers in
        ``config.picker_timeout``.
        """
        candidates = dialogs(prompt, self.config.picker_command) if self.picker() == "native" else []
        if not candidates:
            raise WorkspaceError("no native directory picker on this host")
        failures: list[str] = []
        for dialog in candidates:
            try:
                kind, value = await asyncio.get_running_loop().run_in_executor(
                    None, run_dialog, dialog, self.config.picker_timeout
                )
            except subprocess.TimeoutExpired:
                raise WorkspaceError("the directory dialog timed out") from None
            except OSError as exc:
                kind, value = "failed", f"{type(exc).__name__}: {exc}"
            if kind == "chosen":
                return str(Path(value).expanduser().resolve())
            if kind == "cancelled":
                return None
            self.ctx.logger.warning("folder dialog %s failed: %s", dialog.name, value)
            failures.append(f"{dialog.name}: {value}")
        raise WorkspaceError("the folder dialog failed (" + "; ".join(failures) + ")")

    def browse(self, path: str | None = None) -> dict[str, Any]:
        """One directory level for a picker: ``path``, ``parent``, ``dirs`` (name-sorted, hidden flagged), ``home``."""
        base = Path(path).expanduser() if path else Path.home()
        if not base.is_absolute():
            raise WorkspaceError(f"path {path!r} must be absolute")
        base = base.resolve()
        if not base.is_dir():
            raise WorkspaceError(f"{base} is not a directory")
        dirs = []
        try:
            for entry in sorted(os.scandir(base), key=lambda e: e.name.lower()):
                try:
                    if entry.is_dir(follow_symlinks=True):
                        dirs.append(
                            {"name": entry.name, "path": str(base / entry.name), "hidden": entry.name.startswith(".")}
                        )
                except OSError:
                    continue
        except PermissionError as exc:
            raise WorkspaceError(f"{base} is not readable") from exc
        selectable = True
        try:
            self.open(base)
        except WorkspaceError:
            selectable = False
        return {
            "path": str(base),
            "parent": str(base.parent) if base.parent != base else None,
            "dirs": dirs,
            "home": str(Path.home()),
            "selectable": selectable,
        }
