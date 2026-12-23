from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol


class Records(Protocol):
    """
    Where a session service keeps its records: values by namespace and key.

    The four methods a LangGraph store has under these names; such a store is one.
    """

    async def aget(self, namespace: tuple[str, ...], key: str) -> Any: ...

    async def aput(self, namespace: tuple[str, ...], key: str, value: dict[str, Any]) -> None: ...

    async def adelete(self, namespace: tuple[str, ...], key: str) -> None: ...

    async def asearch(self, namespace_prefix: tuple[str, ...], /, *, limit: int = 10) -> list[Any]: ...


@dataclass(frozen=True)
class Record:
    """One stored value, as ``aget`` and ``asearch`` give it."""

    namespace: tuple[str, ...]
    key: str
    value: dict[str, Any]


class FileRecords:
    """
    Records as files under one directory: ``<root>/<namespace…>/<key>.json``.

    | item                     | rule                                                              |
    |--------------------------|-------------------------------------------------------------------|
    | directory of a namespace | its parts joined; a leading ``pyharness`` is left out             |
    | a write                  | a temporary file beside the target, then renamed over it          |
    | ``asearch``              | the records of exactly that namespace, newest file first          |
    | a namespace part, a key  | one path segment: no separator, not ``.`` or ``..``               |
    """

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)

    def _dir(self, namespace: tuple[str, ...]) -> Path:
        parts = namespace[1:] if namespace[:1] == ("pyharness",) else namespace
        return self.root.joinpath(*(self._segment(part) for part in parts))

    @staticmethod
    def _segment(name: str) -> str:
        if not name or name in (".", "..") or "/" in name or "\\" in name or "\x00" in name:
            raise ValueError(f"not a record name: {name!r}")
        return name

    def _path(self, namespace: tuple[str, ...], key: str) -> Path:
        return self._dir(namespace) / f"{self._segment(key)}.json"

    async def aget(self, namespace: tuple[str, ...], key: str) -> Record | None:
        path = self._path(namespace, key)
        if not path.is_file():
            return None
        return Record(namespace, key, json.loads(path.read_text(encoding="utf-8")))

    async def aput(self, namespace: tuple[str, ...], key: str, value: dict[str, Any]) -> None:
        path = self._path(namespace, key)
        path.parent.mkdir(parents=True, exist_ok=True)
        draft = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        draft.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        draft.replace(path)

    async def adelete(self, namespace: tuple[str, ...], key: str) -> None:
        path = self._path(namespace, key)
        path.unlink(missing_ok=True)
        directory = path.parent
        while directory != self.root and directory.is_dir() and not any(directory.iterdir()):
            directory.rmdir()
            directory = directory.parent

    async def asearch(self, namespace_prefix: tuple[str, ...], /, *, limit: int = 10) -> list[Record]:
        directory = self._dir(namespace_prefix)
        if not directory.is_dir():
            return []
        files = sorted(
            (p for p in directory.glob("*.json") if not p.name.startswith(".")),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        return [Record(namespace_prefix, p.stem, json.loads(p.read_text(encoding="utf-8"))) for p in files[:limit]]
