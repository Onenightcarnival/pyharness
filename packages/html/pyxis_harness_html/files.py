from __future__ import annotations

import mimetypes
from pathlib import Path
from typing import Any

from .errors import HtmlError


def virtual_path(workspace: Any, path: str) -> str:
    """Path of a workspace file from the workspace root (``/site/index.html``). Raises ``HtmlError``."""
    try:
        real = workspace.resolve(path)
        relative = real.relative_to(Path(workspace.root).resolve())
    except ValueError:
        raise HtmlError(f"{path} is not a file of the workspace") from None
    if not real.is_file():
        raise HtmlError(f"{path} is not a file of the workspace")
    return "/" + relative.as_posix()


def workspace_file(workspace: Any, virtual: str) -> Path | None:
    """The file a document asks for by its path from the workspace root: inside the root, outside what it protects."""
    root = Path(workspace.root).resolve()
    real = (root / virtual.lstrip("/")).resolve()
    if root not in real.parents or not real.is_file():
        return None
    if any(real == guarded or guarded in real.parents for guarded in getattr(workspace, "protected", [])):
        return None
    return real


def media_type(path: Path) -> str:
    guessed = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    textual = guessed.startswith("text/") or guessed.endswith(("json", "javascript", "xml"))
    return f"{guessed}; charset=utf-8" if textual else guessed
