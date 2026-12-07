from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import tomllib
from pathlib import Path
from typing import Any

from . import javascript
from .resources import package_toml

LIMITS: dict[str, Any] = package_toml(__file__)["checks"]["LIMITS"]

RUFF = (sys.executable, "-m", "ruff")
TY = (sys.executable, "-m", "ty")
CHECKS: dict[str, tuple[str, ...]] = {
    "format": (*RUFF, "format", "--no-cache", "--check", "--quiet", "."),
    "lint": (*RUFF, "check", "--no-cache", "--quiet", "--output-format", "concise", "."),
    "types": (*TY, "check", "--output-format", "concise", "--python", sys.prefix),
}
FIXES: tuple[tuple[str, ...], ...] = (
    (*RUFF, "check", "--no-cache", "--quiet", "--fix", "--exit-zero", "."),
    (*RUFF, "format", "--no-cache", "--quiet", "."),
)
COLOR = ("FORCE_COLOR", "CLICOLOR_FORCE")  # variables that make a tool print terminal colors into its findings
# Settings files a plugin brings, and what a tool is told when the plugin brings none: without it the tool takes
# the settings, and ty the sources, of a project the directory lies in.
SETTINGS: dict[str, tuple[str, ...]] = {"ruff": ("ruff.toml", ".ruff.toml"), "ty": ("ty.toml",)}
DEFAULTS: dict[str, tuple[str, ...]] = {
    "ruff": ("--isolated",),
    "ty": ("--config-file", str(Path(__file__).with_name("ty.toml"))),
}


def _own(directory: Path) -> set[str]:
    """The tools the plugin brings settings for: a settings file, or its table in ``pyproject.toml``."""
    try:
        tables = tomllib.loads((directory / "pyproject.toml").read_text(encoding="utf-8")).get("tool") or {}
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        tables = {}
    return {tool for tool, files in SETTINGS.items() if tool in tables or any((directory / f).exists() for f in files)}


def _command(command: tuple[str, ...], own: set[str]) -> tuple[str, ...]:
    tool = command[2]
    return command if tool in own else (*command, *DEFAULTS[tool])


async def _run(command: tuple[str, ...], directory: Path) -> tuple[bool, str]:
    """``(passed, output)`` of ``command`` in ``directory``."""
    process = await asyncio.create_subprocess_exec(
        *command,
        cwd=directory,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        env={**{k: v for k, v in os.environ.items() if k not in COLOR}, "NO_COLOR": "1"},
    )
    try:
        output, _ = await asyncio.wait_for(process.communicate(), LIMITS["TIMEOUT"])
    except TimeoutError:
        process.kill()
        await process.wait()
        return False, f"no result within {LIMITS['TIMEOUT']:g} s"
    return process.returncode == 0, output.decode("utf-8", "replace").strip()


async def check(directory: Path, *, fix: bool = False, home: str | os.PathLike[str] | None = None) -> dict[str, Any]:
    """
    Format, lint and type findings on a plugin's sources: Python, and JavaScript when the plugin has scripts.

    | key                       | value                                                              |
    |---------------------------|--------------------------------------------------------------------|
    | `ok`                      | every check passed                                                 |
    | `format`, `lint`, `types` | `{"ok"}`; with `findings` (up to ``FINDINGS_CHARS``) when it failed |

    | check    | Python            | JavaScript (:mod:`pyxis_harness.javascript`)       |
    |----------|-------------------|----------------------------------------------------|
    | `format` | ``ruff format``   | ``biome format``                                   |
    | `lint`   | ``ruff check``    | ``biome check`` without the formatter              |
    | `types`  | ``ty check``      | ``tsc`` with the declarations of the page's interface |

    ``fix``: the sources are formatted and the lint findings with a safe fix are fixed first.

    | settings of a tool                                              | used                    |
    |-----------------------------------------------------------------|-------------------------|
    | in the directory: its table in ``pyproject.toml``, or its file  | those                   |
    | none in the directory                                           | the harness's defaults  |

    The sources checked are those of the directory, whatever project it lies in. The JavaScript tools run on
    the bun of the harness home ``home``; a plugin with scripts fails every check while they cannot be had.
    """
    own = _own(directory)
    found = javascript.scripts(directory)
    with tempfile.TemporaryDirectory(prefix="pyh-check-") as scratch:
        scripted: dict[str, tuple[str, ...]] = {}
        repairs: tuple[tuple[str, ...], ...] = ()
        missing: str | None = None
        if found:
            try:
                chain = await javascript.tools(home)
                scripted = javascript.checks(chain, directory, found, Path(scratch))
                repairs = javascript.fixes(chain, directory)
            except javascript.ToolsError as exc:
                missing = f"the JavaScript tools are not available: {exc}"
        if fix:
            for command in (*(_command(command, own) for command in FIXES), *repairs):
                await _run(command, directory)
        report: dict[str, Any] = {}
        for name, command in CHECKS.items():
            results = [await _run(_command(command, own), directory)]
            if name in scripted:
                passed, said = await _run(scripted[name], directory)
                results.append((passed, javascript.findings(said)))
            if missing is not None:
                results.append((False, missing))
            output = "\n".join(said for passed, said in results if not passed)
            report[name] = {"ok": all(passed for passed, _ in results)}
            if not report[name]["ok"]:
                more = len(output) - LIMITS["FINDINGS_CHARS"]
                report[name]["findings"] = output[: LIMITS["FINDINGS_CHARS"]] + (
                    f"\n… ({more} more characters)" if more > 0 else ""
                )
    return {"ok": all(part["ok"] for part in report.values()), **report}


def failures(report: dict[str, Any]) -> list[dict[str, str]]:
    """The checks of a report that did not pass: ``{"stage": <check>, "error": <findings>}`` each."""
    return [{"stage": name, "error": report[name]["findings"]} for name in CHECKS if not report[name]["ok"]]
