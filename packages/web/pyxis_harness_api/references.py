from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from pyxis_harness_agent import attachments
from pyxis_harness_workspace.files import SKIP_DIRS

TOKEN = re.compile(r'(?:(?<=\s)|(?<=[(\[{,，、])|^)@(?:"(?P<quoted>[^"\n]+)"|(?P<bare>[^\s"@,;:!?)\]}]+))')
FILE_CHARS = 60_000
TOTAL_CHARS = 240_000
DIR_ENTRIES = 200


def tokens(text: str) -> list[tuple[str, str]]:
    """``(token, path)`` pairs in order of appearance, deduplicated by path."""
    seen: set[str] = set()
    out = []
    for m in TOKEN.finditer(text):
        path = (m.group("quoted") or m.group("bare") or "").rstrip(".")
        if not path or path in seen:
            continue
        seen.add(path)
        out.append((m.group(0), path))
    return out


def _read_text(real: Path, limit: int) -> tuple[str, bool, bool]:
    """``(text, truncated, binary)``."""
    data = real.read_bytes()[: limit * 4]
    if b"\0" in data[:8192]:
        return "", False, True
    text = data.decode("utf-8", errors="replace")
    return text[:limit], len(text) > limit or real.stat().st_size > limit * 4, False


def expand(text: str, workspace: Any) -> str:
    """
    The text with an attachment after it for every ``@path`` that resolves.

    | path                 | attachment                                                              |
    |----------------------|-------------------------------------------------------------------------|
    | a text file          | `file` (`path`, `truncated`?): its text, up to ``FILE_CHARS``           |
    | a binary file        | `file` (`path`, `binary`, `bytes`): no body                             |
    | a directory          | `directory` (`path`): its entries, up to ``DIR_ENTRIES``                |
    """
    blocks: list[str] = []
    budget = TOTAL_CHARS
    for _, path in tokens(text):
        try:
            real = workspace.resolve(path)
        except ValueError:
            continue
        if not real.exists():
            continue
        virtual = "/" + real.relative_to(workspace.root).as_posix() if real != workspace.root else "/"
        if real.is_dir():
            names = []
            try:
                for item in sorted(real.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
                    if item.name in SKIP_DIRS:
                        continue
                    names.append(item.name + ("/" if item.is_dir() else ""))
            except OSError:
                continue
            listing = "\n".join(names[:DIR_ENTRIES]) + (
                f"\n… ({len(names) - DIR_ENTRIES} more)" if len(names) > DIR_ENTRIES else ""
            )
            blocks.append(attachments.block("directory", {"path": virtual}, listing))
            continue
        if not real.is_file():
            continue
        try:
            body, truncated, binary = _read_text(real, min(FILE_CHARS, max(budget, 0)))
        except OSError:
            continue
        if binary:
            blocks.append(attachments.block("file", {"path": virtual, "binary": True, "bytes": real.stat().st_size}))
            continue
        budget -= len(body)
        blocks.append(attachments.block("file", {"path": virtual, "truncated": bool(truncated or budget < 0)}, body))
        if budget <= 0:
            break
    return attachments.append(text, blocks)


def point(text: str, selections: Iterable[Mapping[str, Any]], workspace: Any) -> str:
    """
    The text with a `selection` attachment after it for every selection whose file resolves.

    | selection | attachment                                                    |
    |-----------|---------------------------------------------------------------|
    | `element` | `path`, `element` (a CSS selector): the element's HTML        |
    | `lines`   | `path`, `lines` (`<first>-<last>`): the selected text         |
    """
    blocks: list[str] = []
    for selection in selections:
        try:
            real = workspace.resolve(selection["path"])
        except ValueError:
            continue
        if not real.is_file():
            continue
        lines = selection.get("lines")
        attributes = {
            "path": "/" + real.relative_to(workspace.root).as_posix(),
            "element": " ".join(str(selection.get("element") or "").split()) or None,
            "lines": f"{int(lines[0])}-{int(lines[1])}" if lines else None,
        }
        blocks.append(attachments.block("selection", attributes, str(selection.get("excerpt") or "")))
    return attachments.append(text, blocks)


def note_edits(text: str, edits: Iterable[Mapping[str, Any]], workspace: Any) -> str:
    """
    The text with an `edit` attachment after it for every file the user changed by hand.

    | edit           | attachment                                              |
    |----------------|---------------------------------------------------------|
    | with `changes` | `path`: one `"old" → "new"` line per change             |
    | without        | `path`, no body: the source was rewritten               |
    """
    blocks: list[str] = []
    for edit in edits:
        try:
            real = workspace.resolve(edit["path"])
        except ValueError:
            continue
        if not real.is_file():
            continue
        lines = [
            f"{json.dumps(' '.join(str(change['old']).split()), ensure_ascii=False)} → "
            f"{json.dumps(' '.join(str(change['new']).split()), ensure_ascii=False)}"
            for change in edit.get("changes") or []
        ]
        blocks.append(
            attachments.block("edit", {"path": "/" + real.relative_to(workspace.root).as_posix()}, "\n".join(lines))
        )
    return attachments.append(text, blocks)


__all__ = ["expand", "note_edits", "point", "tokens"]
