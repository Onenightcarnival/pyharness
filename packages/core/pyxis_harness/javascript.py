from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import shutil
import tempfile
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path
from typing import Any

import pyxis_harness_bun

from .resources import package_toml

LIMITS: dict[str, Any] = package_toml(__file__)["javascript"]["LIMITS"]

SUFFIXES = (".js", ".mjs", ".cjs")
SKIPPED = ("node_modules", "vendor", "dist", "build")  # directories of a plugin whose scripts are not its sources
MANIFEST = Path(__file__).with_name("tools")  # package.json and bun.lock: the tools and their exact versions
BIOME = Path(__file__).with_name("biome.defaults.json")
TSCONFIG = Path(__file__).with_name("tsconfig.defaults.json")
TOOLS = {"biome": "node_modules/@biomejs/biome/bin/biome", "tsc": "node_modules/typescript/bin/tsc"}
SETTINGS: dict[str, tuple[str, ...]] = {
    "biome": ("biome.json", "biome.jsonc"),
    "tsc": ("tsconfig.json", "jsconfig.json"),
}
TYPES_GROUP = "pyxis_harness.types"  # entry points: directories of declarations (`*.d.ts`) for plugin scripts
OVERRIDE = "PYH_JS_TOOLS"  # environment: a directory whose `node_modules` holds the tools, used as it is
READY = ".ready"
SUMMARY = re.compile(r"^Checked \d+ files? in ", re.MULTILINE)  # where Biome's findings end and its summary starts


class ToolsError(RuntimeError):
    """The JavaScript tools are not available: why."""


@dataclass(frozen=True)
class Toolchain:
    """bun and a directory whose ``node_modules`` holds the tools."""

    bun: Path
    root: Path

    def command(self, tool: str, *arguments: str) -> tuple[str, ...]:
        return (str(self.bun), str(self.root / TOOLS[tool]), *arguments)

    def complete(self) -> bool:
        return all((self.root / path).is_file() for path in TOOLS.values())


def scripts(directory: Path) -> list[Path]:
    """
    The scripts among a plugin's sources, sorted.

    | left out                                                        |
    |-----------------------------------------------------------------|
    | directories of ``SKIPPED``, at any depth                        |
    | files and directories whose name starts with a dot              |
    """
    found: list[Path] = []
    for base, directories, files in os.walk(directory):
        directories[:] = [name for name in directories if name not in SKIPPED and not name.startswith(".")]
        found += [Path(base, name) for name in files if name.endswith(SUFFIXES) and not name.startswith(".")]
    return sorted(found)


def declarations() -> list[Path]:
    """The declaration files the installed distributions offer for plugin scripts: entry points ``TYPES_GROUP``."""
    found: list[Path] = []
    for entry in sorted(metadata.entry_points(group=TYPES_GROUP), key=lambda entry: entry.name):
        found += sorted(Path(entry.load()).glob("*.d.ts"))
    return found


def own(directory: Path) -> set[str]:
    """The tools the plugin brings settings for: a settings file in the directory."""
    return {tool for tool, files in SETTINGS.items() if any((directory / name).is_file() for name in files)}


def tools_root(home: str | os.PathLike[str] | None = None) -> Path:
    """``<harness home>/bun/tools/<key>``; the key names the content of ``MANIFEST``."""
    digest = hashlib.sha256()
    for name in ("package.json", "bun.lock"):
        digest.update((MANIFEST / name).read_bytes())
    return pyxis_harness_bun.bun_home(home) / "tools" / digest.hexdigest()[:16]


async def _install(bun: Path, root: Path, home: str | os.PathLike[str] | None) -> None:
    root.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{root.name}-", dir=root.parent))
    try:
        for name in ("package.json", "bun.lock"):
            shutil.copy2(MANIFEST / name, staging / name)
        process = await asyncio.create_subprocess_exec(
            str(bun),
            "install",
            "--frozen-lockfile",
            "--ignore-scripts",
            "--no-progress",
            "--no-summary",
            cwd=staging,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            env={**os.environ, **pyxis_harness_bun.environment(home), "NO_COLOR": "1"},
        )
        try:
            output, _ = await asyncio.wait_for(process.communicate(), LIMITS["INSTALL_TIMEOUT"])
        except TimeoutError:
            process.kill()
            await process.wait()
            raise ToolsError(f"`bun install` gave no result within {LIMITS['INSTALL_TIMEOUT']:g} s") from None
        if process.returncode != 0 or not Toolchain(bun, staging).complete():
            said = output.decode("utf-8", "replace").strip()[-LIMITS["OUTPUT_CHARS"] :]
            raise ToolsError(f"`bun install` did not install them: {said or f'exit {process.returncode}'}")
        (staging / READY).write_text("")
        try:
            staging.rename(root)
        except OSError:  # another process installed them meanwhile
            if not (root / READY).is_file():
                raise ToolsError(f"the tools could not be placed at {root}") from None
    finally:
        shutil.rmtree(staging, ignore_errors=True)


async def tools(home: str | os.PathLike[str] | None = None) -> Toolchain:
    """
    bun and the tools, installed first when they are not there. ``ToolsError`` when they cannot be had.

    | state                                                  | result                                         |
    |--------------------------------------------------------|------------------------------------------------|
    | ``PYH_JS_TOOLS`` names a directory holding the tools   | that directory                                 |
    | :func:`tools_root` is complete                         | it                                             |
    | otherwise                                              | ``bun install --frozen-lockfile`` of ``MANIFEST`` |

    The directory appears whole or not at all.
    """
    try:
        bun = await asyncio.to_thread(pyxis_harness_bun.ensure, home)
    except pyxis_harness_bun.BunError as exc:
        raise ToolsError(f"bun is not installed: {exc}") from None
    override = os.environ.get(OVERRIDE)
    if override and Toolchain(bun, Path(override)).complete():
        return Toolchain(bun, Path(override))
    root = tools_root(home)
    if not (root / READY).is_file():
        await _install(bun, root, home)
    return Toolchain(bun, root)


def project(directory: Path, found: list[Path], into: Path) -> Path:
    """
    Write the TypeScript project of one check into ``into``; returns the file.

    | the plugin brings                    | project                                                         |
    |--------------------------------------|-----------------------------------------------------------------|
    | no ``tsconfig.json``/``jsconfig.json`` | ``TSCONFIG``; files: the declarations and ``found``             |
    | one of them                          | that file, with its own selection of files; plus the declarations |
    """
    brought = next((directory / name for name in SETTINGS["tsc"] if (directory / name).is_file()), None)
    files = [*declarations(), *(() if brought else found)]
    path = into / "tsconfig.json"
    path.write_text(
        json.dumps({"extends": (brought or TSCONFIG).as_posix(), "files": [file.as_posix() for file in files]}),
        encoding="utf-8",
    )
    return path


def checks(chain: Toolchain, directory: Path, found: list[Path], into: Path) -> dict[str, tuple[str, ...]]:
    """
    The command of each check on the scripts of ``directory``.

    | check    | command                                                        |
    |----------|----------------------------------------------------------------|
    | `format` | ``biome format``                                               |
    | `lint`   | ``biome check`` without the formatter: lint, import order      |
    | `types`  | ``tsc`` on :func:`project`                                     |
    """
    biome = _biome(directory)
    return {
        "format": chain.command("biome", "format", *biome),
        "lint": chain.command("biome", "check", "--formatter-enabled=false", *biome),
        "types": chain.command("tsc", "--pretty", "false", "--project", str(project(directory, found, into))),
    }


def findings(output: str) -> str:
    """The findings in a tool's output: Biome's summary of the run is left out."""
    found = SUMMARY.search(output)
    return output[: found.start()].strip() if found else output


def fixes(chain: Toolchain, directory: Path) -> tuple[tuple[str, ...], ...]:
    """Format the scripts and apply the safe fixes."""
    return (chain.command("biome", "check", "--write", *_biome(directory)),)


def _biome(directory: Path) -> tuple[str, ...]:
    settings = () if "biome" in own(directory) else ("--config-path", str(BIOME))
    return ("--colors=off", "--reporter=concise", "--no-errors-on-unmatched", *settings, ".")
