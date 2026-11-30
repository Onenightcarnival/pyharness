from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

FORMAT = 1


class WheelCache:
    """
    What wheels say about themselves, by the SHA-256 of the wheel; kept in one file.

    | property   | contract                                                                    |
    |------------|-----------------------------------------------------------------------------|
    | entry      | the result of ``describe_wheel``: a few fields and the readme, no wheel bytes |
    | validity   | for good: a file with one SHA-256 has one content                            |
    | usable     | an entry with every key of ``keys``; another one is read from its wheel again |
    | size       | the ``limit`` entries used last                                              |
    | no ``path``| kept in memory alone                                                         |
    """

    def __init__(self, path: Path | None, keys: tuple[str, ...], limit: int) -> None:
        self.path = path
        self.keys = set(keys)
        self.limit = limit
        self._entries: dict[str, dict[str, Any]] = {}
        self._dirty = False
        if path is not None and path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                data = {}
            if isinstance(data, dict) and data.get("format") == FORMAT and isinstance(data.get("wheels"), dict):
                self._entries = {sha: entry for sha, entry in data["wheels"].items() if isinstance(entry, dict)}

    def get(self, sha256: str) -> dict[str, Any] | None:
        entry = self._entries.get(sha256)
        if entry is None or not self.keys <= entry.keys():
            return None
        self._entries[sha256] = self._entries.pop(sha256)  # used last
        return entry

    def put(self, sha256: str, entry: dict[str, Any]) -> None:
        self._entries.pop(sha256, None)
        self._entries[sha256] = entry
        for stale in list(self._entries)[: max(0, len(self._entries) - self.limit)]:
            del self._entries[stale]
        self._dirty = True

    def flush(self) -> None:
        """Write the entries added since the last write; the file is replaced in one step."""
        if not self._dirty or self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        scratch = self.path.with_suffix(f".{os.getpid()}.tmp")
        scratch.write_text(
            json.dumps({"format": FORMAT, "wheels": self._entries}, ensure_ascii=False), encoding="utf-8"
        )
        scratch.replace(self.path)
        self._dirty = False
