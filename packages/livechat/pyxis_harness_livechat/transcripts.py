from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .config import LIMITS

SESSION_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
TOKEN = re.compile(r"[!-~]{1,200}")
ACTIONS = ("start", "add", "stop")
NOTICES = ("typed", "waiting", "done", "failed", "stopped", "stuck")


class TranscriptError(ValueError):
    """A transcript request that does not hold."""


def parse_entry(value: Any) -> dict[str, Any] | None:
    """
    One record entry with only its known fields; ``None`` when it is malformed.

    | entry     | fields                                                                          |
    |-----------|---------------------------------------------------------------------------------|
    | utterance | `role` (`user`, `model`), `text`, `time`, `interrupted`?                        |
    | command   | `kind: "action"`, `id`, `action` (`start`, `add`, `stop`), `text`, `time`       |
    | notice    | `kind: "notice"`, `id`, `event` (one of ``NOTICES``), `text`, `time`            |
    | call      | `kind: "call"`, `event` (`start`, `end`), `time`, `restored`?                   |

    ``time``: Unix milliseconds.
    """
    if not isinstance(value, dict):
        return None
    time, kind, text = value.get("time"), value.get("kind"), value.get("text")
    if isinstance(time, bool) or not isinstance(time, int | float) or time < 0:
        return None
    if kind == "call":
        if value.get("event") not in ("start", "end"):
            return None
        restored = value.get("restored")
        counted = isinstance(restored, int) and not isinstance(restored, bool) and restored > 0
        return {"kind": kind, "event": value["event"], "time": time, **({"restored": restored} if counted else {})}
    if not isinstance(text, str) or len(text) > LIMITS["TRANSCRIPT_TEXT"]:
        return None
    if kind is None:
        if value.get("role") not in ("user", "model") or not text:
            return None
        cut = {"interrupted": True} if value.get("interrupted") is True else {}
        return {"role": value["role"], "text": text, "time": time, **cut}
    entry_id = value.get("id")
    if not isinstance(entry_id, str) or not TOKEN.fullmatch(entry_id):
        return None
    if kind == "action" and value.get("action") in ACTIONS:
        return {"kind": kind, "id": entry_id, "action": value["action"], "text": text, "time": time}
    if kind == "notice" and value.get("event") in NOTICES:
        return {"kind": kind, "id": entry_id, "event": value["event"], "text": text, "time": time}
    return None


class TranscriptStore:
    """Per-session voice records: one JSON Lines file per session id."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory

    def _file(self, session: Any) -> Path:
        if not isinstance(session, str) or not SESSION_ID.fullmatch(session):
            raise TranscriptError("session must be a session id")
        return self.directory / f"{session}.jsonl"

    def read(self, session: Any) -> list[dict[str, Any]]:
        """The latest ``TRANSCRIPT_READ`` entries of one session, in order."""
        file = self._file(session)
        entries = []
        for line in file.read_text("utf-8").splitlines() if file.is_file() else []:
            try:
                entry = parse_entry(json.loads(line))
            except ValueError:
                entry = None
            if entry is not None:
                entries.append(entry)
        return entries[-LIMITS["TRANSCRIPT_READ"] :]

    def append(self, session: Any, entries: Any) -> int:
        """Append 1 to ``TRANSCRIPT_BATCH`` entries; returns how many were written."""
        file = self._file(session)
        if not isinstance(entries, list) or not 1 <= len(entries) <= LIMITS["TRANSCRIPT_BATCH"]:
            raise TranscriptError(f"entries must hold 1 to {LIMITS['TRANSCRIPT_BATCH']} items")
        parsed = [parse_entry(entry) for entry in entries]
        if None in parsed:
            raise TranscriptError("entries holds a malformed item")
        self.directory.mkdir(parents=True, exist_ok=True)
        with file.open("a", encoding="utf-8") as record:
            record.writelines(json.dumps(entry, ensure_ascii=False) + "\n" for entry in parsed)
        file.chmod(0o600)
        return len(parsed)

    def clear(self, session: Any) -> None:
        self._file(session).unlink(missing_ok=True)
