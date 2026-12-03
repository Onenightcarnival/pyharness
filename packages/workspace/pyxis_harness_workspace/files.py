from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Any

from pyxis_harness import package_toml

SKIP_DIRS: set[str] = set(package_toml(__file__)["files"]["SKIP_DIRS"])  # left out of listings and search


class StaleFile(ValueError):
    """A file that was written again since its reader read it."""


def inside(workspace: Any, path: str) -> Path:
    """Real path of a workspace path that lies inside the workspace root. Raises ``ValueError`` for any other."""
    real = workspace.resolve(path)
    real.relative_to(Path(workspace.root).resolve())
    return real


def version(real: Path) -> str:
    """Changes when the file is written: its modification time and size."""
    stat = real.stat()
    return f"{stat.st_mtime_ns:x}-{stat.st_size:x}"


def write_text(real: Path, text: str, expected: str | None = None) -> str:
    """
    Replace the text of an existing file; returns its new ``version``.

    | case                                           | outcome                                                     |
    |------------------------------------------------|-------------------------------------------------------------|
    | ``expected`` given, the file's version differs | ``StaleFile``                                               |
    | otherwise                                      | written through a temporary file beside it; its mode is kept |
    """
    if expected is not None and version(real) != expected:
        raise StaleFile(f"{real.name} was written again since it was read; read it again")
    mode = real.stat().st_mode
    handle, temporary = tempfile.mkstemp(prefix=f".{real.name}.", dir=real.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="") as out:
            out.write(text)
        Path(temporary).chmod(mode & 0o7777)
        Path(temporary).replace(real)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
    return version(real)


def search(
    root: Path, query: str, limit: int = 50, max_visited: int = 30_000, *, hidden: bool = False, fuzzy: bool = True
) -> list[dict[str, Any]]:
    """
    Files and directories under ``root`` whose virtual path matches ``query`` (substring, then subsequence),
    ranked.

    | argument   | effect                                                                         |
    |------------|--------------------------------------------------------------------------------|
    | ``hidden`` | dot-files and dot-directories take part; ``SKIP_DIRS`` stay out in either case |
    | ``fuzzy``  | ``False`` drops the subsequence matches                                        |
    """
    q = query.strip().lower().lstrip("/")
    results: list[tuple[int, str, dict[str, Any]]] = []
    visited = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and (hidden or not d.startswith(".")))
        rel = Path(dirpath).relative_to(root).as_posix()
        prefix = "" if rel == "." else rel + "/"
        files = [(f, False) for f in filenames if hidden or not f.startswith(".")]
        for name, is_dir in [(d, True) for d in dirnames] + files:
            visited += 1
            virtual = prefix + name + ("/" if is_dir else "")
            score = _score(virtual.lower(), name.lower(), q, fuzzy)
            if score is not None:
                results.append((score, virtual, {"path": "/" + virtual, "name": name, "dir": is_dir}))
            if visited >= max_visited:
                break
        if visited >= max_visited:
            break
    results.sort(key=lambda r: (r[0], len(r[1]), r[1]))
    return [r[2] for r in results[:limit]]


def _score(path: str, name: str, q: str, fuzzy: bool = True) -> int | None:
    if not q:
        return 2 if "/" in path.rstrip("/") else 0
    if name.startswith(q):
        return 0
    if q in name:
        return 1
    if q in path:
        return 2
    if not fuzzy:
        return None
    i = 0
    for ch in path:
        if ch == q[i]:
            i += 1
            if i == len(q):
                return 3
    return None
