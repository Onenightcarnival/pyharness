from __future__ import annotations

import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .files import read_directory
from .gate import frontmatter
from .model import EvolveError, Files, valid_id


def _describe(root: Path, name: str) -> dict[str, Any] | None:
    """A skill of the user's directory that qualifies: ``<name>/SKILL.md`` whose frontmatter names it."""
    skill = root / name / "SKILL.md"
    if not valid_id(name) or (root / name).is_symlink() or not skill.is_file():
        return None
    try:
        fields = frontmatter(skill.read_text("utf-8", "replace"))
    except (OSError, ValueError):
        return None
    description = fields.get("description")
    if fields.get("name") != name or not isinstance(description, str) or not description.strip():
        return None
    return {"id": name, "description": description.strip()}


def adoptable(root: Path | None, managed: set[str]) -> list[dict[str, Any]]:
    """Skills of the user's directory that are not managed yet: ``id``, ``description``; sorted by id."""
    if root is None or not root.is_dir():
        return []
    names = sorted(p.name for p in root.iterdir() if not p.name.startswith(".") and p.name not in managed)
    return [found for name in names if (found := _describe(root, name)) is not None]


def read_adoptable(root: Path | None, name: str) -> tuple[Files, Callable[[], None]] | None:
    """One adoptable skill: its content and the function removing the original; ``None``: it does not qualify."""
    if root is None or _describe(root, name) is None:
        return None
    try:
        files = read_directory(root / name)
    except EvolveError:
        return None
    return files, lambda: shutil.rmtree(root / name, ignore_errors=True)
