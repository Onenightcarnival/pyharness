from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path
from typing import Any

from pyxis_harness import package_toml

LIMITS: dict[str, Any] = package_toml(__file__)["checks"]

RUFF = (sys.executable, "-m", "ruff")
TY = (sys.executable, "-m", "ty")
# Run in the plugin's directory, whose pyproject.toml configures them; ty resolves imports in the harness environment.
CHECKS: dict[str, tuple[str, ...]] = {
    "format": (*RUFF, "format", "--no-cache", "--check", "--quiet", "."),
    "lint": (*RUFF, "check", "--no-cache", "--quiet", "--output-format", "concise", "."),
    "types": (*TY, "check", "--output-format", "concise", "--python", sys.prefix),
}
FIXES: tuple[tuple[str, ...], ...] = (
    (*RUFF, "check", "--no-cache", "--quiet", "--fix", "--exit-zero", "."),
    (*RUFF, "format", "--no-cache", "--quiet", "."),
)


async def _run(command: tuple[str, ...], directory: Path) -> tuple[bool, str]:
    """``(passed, output)`` of ``command`` in ``directory``."""
    process = await asyncio.create_subprocess_exec(
        *command,
        cwd=directory,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        env={**os.environ, "NO_COLOR": "1"},
    )
    try:
        output, _ = await asyncio.wait_for(process.communicate(), LIMITS["TIMEOUT"])
    except TimeoutError:
        process.kill()
        await process.wait()
        return False, f"no result within {LIMITS['TIMEOUT']:g} s"
    return process.returncode == 0, output.decode("utf-8", "replace").strip()


async def check(directory: Path, *, fix: bool = False) -> dict[str, Any]:
    """
    Format, lint and type findings on a plugin's sources.

    | key                       | value                                                              |
    |---------------------------|--------------------------------------------------------------------|
    | `ok`                      | every check passed                                                 |
    | `format`, `lint`, `types` | `{"ok"}`; with `findings` (up to ``FINDINGS_CHARS``) when it failed |

    ``fix``: the sources are formatted and the lint findings with a safe fix are fixed first.
    """
    if fix:
        for command in FIXES:
            await _run(command, directory)
    report: dict[str, Any] = {}
    for name, command in CHECKS.items():
        passed, output = await _run(command, directory)
        report[name] = {"ok": passed}
        if not passed:
            more = len(output) - LIMITS["FINDINGS_CHARS"]
            report[name]["findings"] = output[: LIMITS["FINDINGS_CHARS"]] + (
                f"\n… ({more} more characters)" if more > 0 else ""
            )
    return {"ok": all(part["ok"] for part in report.values()), **report}
