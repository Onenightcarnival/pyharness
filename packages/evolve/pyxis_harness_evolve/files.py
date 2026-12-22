from __future__ import annotations

import shutil
from pathlib import Path
from typing import Literal

from .model import LIMITS, EvolveError, File, Files

SKIPPED = {".git", ".DS_Store", ".venv", ".ruff_cache", "__pycache__", "node_modules"}  # never part of a content
SKIPPED_SUFFIXES = (".egg-info", ".pyc")
Change = Literal["added", "removed", "modified"]


def read_directory(root: Path) -> Files:
    """
    One directory as a content.

    | refusal   | when                                                              |
    |-----------|-------------------------------------------------------------------|
    | `missing` | ``root`` is not a directory                                       |
    | `content` | a symbolic link, no file at all, or a limit of ``LIMITS`` exceeded |
    """
    if root.is_symlink() or not root.is_dir():
        raise EvolveError("missing", str(root))
    files: Files = {}
    total = 0

    def walk(directory: Path, prefix: str) -> None:
        nonlocal total
        for entry in sorted(directory.iterdir(), key=lambda p: p.name):
            if entry.name in SKIPPED or entry.name.endswith(SKIPPED_SUFFIXES):
                continue
            rel = f"{prefix}/{entry.name}" if prefix else entry.name
            if entry.is_symlink():
                raise EvolveError("content", f"symbolic link: {rel}")
            if entry.is_dir():
                walk(entry, rel)
                continue
            if not entry.is_file():
                continue
            stat = entry.stat()
            if stat.st_size > LIMITS["FILE_BYTES"]:
                raise EvolveError("content", f"file too large: {rel}")
            total += stat.st_size
            if len(files) >= LIMITS["FILES"] or total > LIMITS["TOTAL_BYTES"]:
                raise EvolveError("content", "too many files or bytes")
            files[rel] = File(entry.read_bytes(), bool(stat.st_mode & 0o111))

    walk(root, "")
    if not files:
        raise EvolveError("content", "empty directory")
    return files


def write_directory(root: Path, files: Files) -> None:
    """Replace ``root`` with exactly these files."""
    shutil.rmtree(root, ignore_errors=True)
    root.mkdir(parents=True)
    for path, file in files.items():
        target = root.joinpath(*path.split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(file.content)
        if file.executable:
            target.chmod(0o755)


def changed_paths(before: Files | None, after: Files) -> list[tuple[str, Change]]:
    """Paths whose bytes or executable bit differ between two contents, sorted."""
    old = before or {}
    changes: list[tuple[str, Change]] = [
        (path, "added" if path not in old else "modified") for path, file in after.items() if old.get(path) != file
    ]
    changes += [(path, "removed") for path in old if path not in after]
    return sorted(changes)
