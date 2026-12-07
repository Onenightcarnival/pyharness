"""
Set the one version the distributions share: `version`, the `==` pins between the distributions, the kernel's
`__version__`, the desktop shell's version, then the lock file. A distribution of `OWN` keeps its version, and
the pins on it stay.

uv run python scripts/set_version.py 0.1.0rc1
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

from packaging.version import Version

ROOT = Path(__file__).resolve().parents[1]
PREFIX = "pyxis-harness"
OWN = {"pyxis-harness-bun": "bun"}  # distribution -> directory: its version is the version of what it ships
VERSION = re.compile(r'^version = "[^"]+"$', re.MULTILINE)
PIN = re.compile(rf'("{PREFIX}(?:-[a-z0-9-]+)?==)[^"]+(")')
DUNDER = re.compile(r'^__version__ = "[^"]+"$', re.MULTILINE)
DESKTOP = ROOT / "desktop" / "package.json"
DESKTOP_VERSION = re.compile(r'^  "version": "[^"]+",$', re.MULTILINE)
PRE = {"a": "alpha", "b": "beta", "rc": "rc"}


def pyprojects() -> list[Path]:
    packages = sorted(
        path for path in (ROOT / "packages").glob("*/pyproject.toml") if path.parent.name not in OWN.values()
    )
    return [ROOT / "pyproject.toml", *packages]


def versioned(text: str, version: str) -> str:
    """``text`` of a pyproject with the project version and the pins on the distributions set to ``version``."""
    text, count = VERSION.subn(f'version = "{version}"', text, count=1)
    if count != 1:
        raise SystemExit("a pyproject.toml without a `version = ...` line")
    return PIN.sub(lambda pin: pin[0] if pin[1][1:-2] in OWN else f"{pin[1]}{version}{pin[2]}", text)


def semver(version: str) -> str:
    """
    ``version`` as the desktop shell states it: Electron takes semantic versions.

    | version       | semantic version |
    |---------------|------------------|
    | `0.1.1`       | `0.1.1`          |
    | `0.1.1rc1`    | `0.1.1-rc.1`     |
    | `0.1.1.dev11` | `0.1.1-dev.11`   |
    """
    parsed = Version(version)
    base = ".".join(str(part) for part in (*parsed.release, 0, 0)[:3])
    if parsed.pre is not None:
        return f"{base}-{PRE[parsed.pre[0]]}.{parsed.pre[1]}"
    return base if parsed.dev is None else f"{base}-dev.{parsed.dev}"


def main(argv: list[str]) -> None:
    if len(argv) != 1:
        raise SystemExit(__doc__)
    version = str(Version(argv[0]))  # normalized; an invalid version raises
    for path in pyprojects():
        path.write_text(versioned(path.read_text(encoding="utf-8"), version), encoding="utf-8")
    kernel = ROOT / "packages" / "core" / "pyxis_harness" / "__init__.py"
    kernel.write_text(DUNDER.sub(f'__version__ = "{version}"', kernel.read_text(encoding="utf-8")), encoding="utf-8")
    desktop, count = DESKTOP_VERSION.subn(
        f'  "version": "{semver(version)}",', DESKTOP.read_text(encoding="utf-8"), count=1
    )
    if count != 1:
        raise SystemExit(f"{DESKTOP} without a top-level `version`")
    DESKTOP.write_text(desktop, encoding="utf-8")
    subprocess.run(["uv", "lock"], cwd=ROOT, check=True)
    print(f"{len(pyprojects())} pyproject.toml files at {version}")


if __name__ == "__main__":
    main(sys.argv[1:])
