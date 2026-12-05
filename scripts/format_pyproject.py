"""
Write the dependency lists of every `pyproject.toml` one requirement per line.

uv run python scripts/format_pyproject.py

| table                             | lists          |
|-----------------------------------|----------------|
| `[project]`                       | `dependencies` |
| `[project.optional-dependencies]` | every key      |
| `[dependency-groups]`             | every key      |
"""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOMES = (
    "pyproject.toml",
    "packages/*/pyproject.toml",
    "examples/*/pyproject.toml",
    "packages/plugin-manager/pyxis_harness_plugin_manager/skills/*/templates/*/pyproject.toml",
)
LISTS: dict[str, set[str] | None] = {  # table -> its dependency lists; None: every key
    "project": {"dependencies"},
    "project.optional-dependencies": None,
    "dependency-groups": None,
}
TABLE = re.compile(r"^\[([^\[\]]+)\]$")
LIST = re.compile(r"^([A-Za-z0-9_-]+) = \[.+\]$")
INDENT = "    "


def pyprojects() -> list[Path]:
    return sorted(path for home in HOMES for path in ROOT.glob(home))


def formatted(text: str) -> str:
    """``text`` of a pyproject with each dependency list that sits on one line written one requirement per line."""
    table, lines = "", []
    for line in text.split("\n"):
        header, entry = TABLE.match(line), LIST.match(line)
        table = header.group(1) if header else table
        keys = LISTS.get(table, set())
        if entry and (keys is None or entry.group(1) in keys):
            items = tomllib.loads(line)[entry.group(1)]
            if all(isinstance(item, str) for item in items):
                requirements = [f"{INDENT}{json.dumps(item, ensure_ascii=False)}," for item in items]
                lines += [f"{entry.group(1)} = [", *requirements, "]"]
                continue
        lines.append(line)
    return "\n".join(lines)


def main() -> None:
    changed = 0
    for path in pyprojects():
        text = path.read_text(encoding="utf-8")
        if (new := formatted(text)) != text:
            path.write_text(new, encoding="utf-8")
            changed += 1
    print(f"{len(pyprojects())} pyproject.toml files, {changed} rewritten")


if __name__ == "__main__":
    main()
