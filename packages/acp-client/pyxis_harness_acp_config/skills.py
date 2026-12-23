from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any

import yaml

FRONTMATTER = re.compile(r"^﻿?---\r?\n([\s\S]*?)\r?\n---(?:\r?\n|$)")
MARK = ".pyxis-harness-delivered"  # in a skill directory this module wrote: it may replace or remove it
DOC = "SKILL.md"


def listing(root: Path) -> list[dict[str, Any]]:
    """The skills under ``root``: each a directory with a ``SKILL.md``; ``name``, ``description``."""
    if not root.is_dir():
        return []
    out = []
    for entry in sorted(root.iterdir()):
        if entry.name.startswith(".") or entry.is_symlink() or not (entry / DOC).is_file():
            continue
        out.append({"name": entry.name, "description": _description(entry / DOC)})
    return out


def _description(doc: Path) -> str:
    match = FRONTMATTER.match(doc.read_text("utf-8", "replace"))
    try:
        meta = yaml.safe_load(match.group(1)) if match else None
    except yaml.YAMLError:
        meta = None
    return str(meta.get("description") or "") if isinstance(meta, dict) else ""


def sync(source: Path, names: list[str], target: Path) -> dict[str, list[str]]:
    """
    Make ``target`` hold the skills ``names`` of ``source``.

    | in ``target``                         | result                                         |
    |---------------------------------------|------------------------------------------------|
    | a named skill, absent or written here | written again from ``source``: ``delivered``   |
    | a named skill someone else put there  | left as it is: ``kept``                        |
    | a skill written here, no longer named | removed: ``removed``                           |
    | anything else                         | untouched                                      |
    """
    report: dict[str, list[str]] = {"delivered": [], "kept": [], "removed": []}
    target.mkdir(parents=True, exist_ok=True)
    wanted = [name for name in names if (source / name / DOC).is_file()]
    for entry in sorted(target.iterdir()):
        if entry.is_dir() and not entry.is_symlink() and (entry / MARK).is_file() and entry.name not in wanted:
            shutil.rmtree(entry)
            report["removed"].append(entry.name)
    for name in wanted:
        place = target / name
        if place.exists() and not (place / MARK).is_file():
            report["kept"].append(name)
            continue
        if place.exists():
            shutil.rmtree(place)
        shutil.copytree(source / name, place, symlinks=False, ignore=shutil.ignore_patterns(".*"))
        (place / MARK).write_text("", encoding="utf-8")
        report["delivered"].append(name)
    return report
