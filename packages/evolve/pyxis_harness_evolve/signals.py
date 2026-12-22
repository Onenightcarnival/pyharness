from __future__ import annotations

import json
import re
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .model import DATA, LIMITS, Kind

LOG = "signals.jsonl"
RECENT_USES: int = DATA["SIGNALS"]["RECENT_USES"]
THRESHOLD: int = DATA["SIGNALS"]["THRESHOLD"]
OBSERVATION_USES: int = DATA["SIGNALS"]["OBSERVATION_USES"]
OPEN_END = "9999"  # sorts after every ISO time
SKILL_READER = "read_file"  # the loop's tool that loads a skill
SKILL_FILE = "SKILL.md"
Used = tuple[Kind, str, int]  # kind, id, version in effect


class SignalLog:
    """
    What happened when managed objects were used: an append-only log under the data directory.

    | line     | meaning                                                             | strength |
    |----------|---------------------------------------------------------------------|----------|
    | `use`    | a run used the object: `kind`, `id`, `version`, `session`, `run`, `time` | a count |
    | `stop`   | the user stopped a run that used a managed object                   | weak     |
    | `signal` | `tool-failure`: a call of the plugin's tool failed; `problem`: the user noted one | strong |
    """

    def __init__(self, home: Path, now: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self.path = home / LOG
        self.now = now
        self._open: dict[tuple[str, str], list[Used]] = {}  # running runs of this process -> what they used

    def _stamp(self) -> str:
        return self.now().isoformat(timespec="milliseconds").replace("+00:00", "Z")

    def _append(self, line: dict[str, Any]) -> None:
        with self.path.open("a", encoding="utf-8") as log:
            log.write(json.dumps(line, ensure_ascii=False) + "\n")

    def _lines(self) -> list[dict[str, Any]]:
        lines = []
        for raw in self.path.read_text("utf-8").splitlines() if self.path.exists() else []:
            try:
                line = json.loads(raw)
            except ValueError:
                continue  # a damaged line is skipped
            if isinstance(line, dict):
                lines.append(line)
        return lines

    def use(self, kind: Kind, object_id: str, version: int, session: str, run: str) -> None:
        """Record that a run used a managed object; once per object and run."""
        used = self._open.setdefault((session, run), [])
        if (kind, object_id, version) in used:
            return
        used.append((kind, object_id, version))
        entry = {"kind": kind, "id": object_id, "version": version, "session": session, "run": run}
        self._append({"use": {**entry, "time": self._stamp()}})

    def run_ended(self, session: str, run: str, stopped: bool) -> None:
        """Close a run; a stop by the user is recorded when the run used a managed object."""
        if self._open.pop((session, run), None) and stopped:
            self._append({"stop": {"session": session, "run": run}})

    def signal(
        self,
        kind: Kind,
        object_id: str,
        version: int,
        signal: str,
        *,
        detail: str = "",
        session: str | None = None,
        run: str | None = None,
    ) -> None:
        """Record a strong signal; ``detail`` is clipped to ``DETAIL_CHARS``."""
        entry = {"kind": kind, "id": object_id, "version": version, "type": signal, "time": self._stamp()}
        optional = {
            "session": session,
            "run": run,
            "detail": re.sub(r"\s+", " ", detail).strip()[: LIMITS["DETAIL_CHARS"]],
        }
        self._append({"signal": {**entry, **{k: v for k, v in optional.items() if v}}})

    def uses(self) -> list[dict[str, Any]]:
        """Every use, oldest first, with ``stopped``."""
        lines = self._lines()
        stopped = {(line["stop"].get("session"), line["stop"].get("run")) for line in lines if "stop" in line}
        return [
            {**line["use"], "stopped": (line["use"].get("session"), line["use"].get("run")) in stopped}
            for line in lines
            if "use" in line
        ]

    def _strong(self, kind: Kind, object_id: str) -> list[dict[str, Any]]:
        return [
            line["signal"]
            for line in self._lines()
            if "signal" in line and line["signal"].get("kind") == kind and line["signal"].get("id") == object_id
        ]

    def signals(self, kind: Kind, object_id: str, limit: int = LIMITS["SIGNALS_LISTED"]) -> list[dict[str, Any]]:
        """Strong signals of one object, newest first."""
        return self._strong(kind, object_id)[::-1][:limit]

    def summary(self, kind: Kind, object_id: str, version: int, previous: int | None = None) -> dict[str, Any]:
        """
        Signals of one object under its effective ``version``.

        | field               | meaning                                                                          |
        |---------------------|----------------------------------------------------------------------------------|
        | `uses`, `stopped`   | uses under the version; those whose run the user stopped                         |
        | `strong`            | strong signals under the version                                                 |
        | `recent_strong`     | strong signals since the ``RECENT_USES``-th latest use                            |
        | `needs_improvement` | ``recent_strong`` reached ``THRESHOLD``                                          |
        | `observation`       | from ``OBSERVATION_USES`` uses on: its first uses against ``previous``'s last   |

        ``observation``: ``previous``, ``uses``, ``signals``, ``previous_signals``, ``worse``; a side's signals
        are its stopped runs plus the strong signals in the span of its uses.
        """
        uses = [u for u in self.uses() if u.get("kind") == kind and u.get("id") == object_id]
        strong = self._strong(kind, object_id)
        current = [u for u in uses if u.get("version") == version]
        current_strong = [s for s in strong if s.get("version") == version]
        recent_from = current[-RECENT_USES]["time"] if len(current) > RECENT_USES else ""
        recent = sum(1 for s in current_strong if s["time"] >= recent_from)
        summary: dict[str, Any] = {
            "version": version,
            "uses": len(current),
            "stopped": sum(1 for u in current if u["stopped"]),
            "strong": len(current_strong),
            "recent_strong": recent,
            "needs_improvement": recent >= THRESHOLD,
        }
        before = [u for u in uses if u.get("version") == previous][-OBSERVATION_USES:] if previous is not None else []
        if len(current) < OBSERVATION_USES or not before:
            return summary
        first = current[:OBSERVATION_USES]
        until = current[OBSERVATION_USES]["time"] if len(current) > OBSERVATION_USES else OPEN_END
        signals = sum(1 for u in first if u["stopped"]) + sum(1 for s in current_strong if s["time"] < until)
        earlier = sum(1 for u in before if u["stopped"]) + sum(
            1 for s in strong if s.get("version") == previous and before[0]["time"] <= s["time"] <= before[-1]["time"]
        )
        summary["observation"] = {
            "previous": previous,
            "uses": len(first),
            "signals": signals,
            "previous_signals": earlier,
            "worse": signals > earlier,
        }
        return summary


class SignalFeed:
    """
    Feeds the harness's events into the :class:`SignalLog`.

    | event              | recorded                                                                          |
    |--------------------|-----------------------------------------------------------------------------------|
    | `agent/turn-start` | the session's running run                                                         |
    | `tools/result`     | a use: a managed skill's ``SKILL.md`` was read, or a managed plugin's tool called |
    | `tools/result`     | a ``tool-failure``: that call of a managed plugin's tool failed                   |
    | `agent/turn-end`   | the run ends; outcome ``cancelled`` is a stop by the user                         |

    Uses and tool failures are recorded while ``enabled()`` holds.
    """

    def __init__(
        self,
        log: SignalLog,
        *,
        enabled: Callable[[], bool],
        effective: Callable[[Kind, str], int | None],
        skills_mount: Callable[[], str | None],
        plugin_of: Callable[[str], str | None],
    ) -> None:
        self.log = log
        self.enabled = enabled
        self.effective = effective  # version in effect of a managed object
        self.skills_mount = skills_mount  # virtual directory of the live skills, with its trailing slash
        self.plugin_of = plugin_of  # managed plugin an entry belongs to
        self._runs: dict[str, str] = {}

    def run_of(self, session: str | None) -> str | None:
        """The session's running run."""
        return self._runs.get(session or "")

    def turn_started(self, turn: Any) -> None:
        self._runs[turn.session_id] = turn.run_id

    def turn_ended(self, turn: Any) -> None:
        self._runs.pop(turn.session_id, None)
        self.log.run_ended(turn.session_id, turn.run_id, turn.outcome == "cancelled")

    def _used(self, call: Any) -> tuple[Kind, str] | None:
        if call.name == SKILL_READER and call.owner is None:
            mount, path = self.skills_mount(), str((call.args or {}).get("file_path") or "")
            if mount and path.startswith(mount) and path.endswith(f"/{SKILL_FILE}"):
                name = path[len(mount) : -len(SKILL_FILE) - 1]
                return ("skill", name) if name and "/" not in name else None
            return None
        plugin = self.plugin_of(call.owner) if call.owner else None
        return ("plugin", plugin) if plugin else None

    def tool_result(self, call: Any, result: Any) -> None:
        run = self._runs.get(call.session_id or "")
        used = self._used(call) if run and self.enabled() else None
        version = self.effective(*used) if used else None
        if used is None or version is None or run is None:
            return
        kind, object_id = used
        self.log.use(kind, object_id, version, call.session_id, run)
        if kind == "plugin" and getattr(result, "status", None) == "error":
            content = getattr(result, "content", "")
            detail = f"{call.name}: {content if isinstance(content, str) else json.dumps(content, default=str)}"
            self.log.signal(kind, object_id, version, "tool-failure", detail=detail, session=call.session_id, run=run)
