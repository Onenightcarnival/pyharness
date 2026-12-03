from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Any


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
