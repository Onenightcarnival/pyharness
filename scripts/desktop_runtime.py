"""
The runtime a desktop build ships, for this platform: Python with the launcher and uv in it, and the wheels.

uv run python scripts/desktop_runtime.py <directory>
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LAUNCHER = "pyxis-harness-launcher"
STAMP = "STAMP"
LEFT_OUT = ("__pycache__", "test", "idlelib", "turtledemo")  # of the standard library: not used at run time


def main(directory: Path) -> None:
    """
    Fill ``directory`` with the runtime.

    | part of ``directory`` | content                                                                        |
    |-----------------------|--------------------------------------------------------------------------------|
    | ``wheels/``           | ``desktop_wheelhouse.py``: the harness and its locked dependencies             |
    | ``python/``           | the Python this script runs on (uv's, relocatable), with the launcher and uv   |
    | ``STAMP``             | what identifies this runtime: the shell installs a runtime whose stamp is new  |
    """
    wheels, python = directory / "wheels", directory / "python"
    subprocess.run([sys.executable, str(Path(__file__).with_name("desktop_wheelhouse.py")), str(wheels)], check=True)
    if python.exists():
        shutil.rmtree(python)
    shutil.copytree(sys.base_prefix, python, symlinks=True, ignore=shutil.ignore_patterns(*LEFT_OUT))
    interpreter = python / ("python.exe" if sys.platform == "win32" else "bin/python3")
    project = tomllib.loads((ROOT / "packages" / "launcher" / "pyproject.toml").read_text(encoding="utf-8"))
    install = ["uv", "pip", "install", "--python", str(interpreter), "--system", "--break-system-packages"]
    # No cache: uv keeps a wheel of a flat index by its file name, and a rebuilt harness keeps its version.
    source = ["--offline", "--no-index", "--no-cache", "--find-links", str(wheels)]
    subprocess.run([*install, *source, f"{LAUNCHER}=={project['project']['version']}", "-q"], cwd=ROOT, check=True)
    for scripts in (python / "bin", python / "Scripts"):  # entry scripts name this directory's path: not relocatable
        for script in ("pyh", "pyh.exe"):
            (scripts / script).unlink(missing_ok=True)
    version = project["project"]["version"]
    digest = hashlib.sha256()
    for wheel in sorted(wheels.glob("*.whl")):  # the contents: a rebuilt harness is another runtime
        digest.update(wheel.name.encode() + wheel.read_bytes())
    stamp = {"launcher": version, "python": sys.version.split()[0], "wheels": digest.hexdigest()}
    (directory / STAMP).write_text(json.dumps(stamp, indent=2) + "\n", encoding="utf-8")
    sizes = {part.name: sum(f.stat().st_size for f in part.rglob("*") if f.is_file()) for part in (python, wheels)}
    print(", ".join(f"{name}: {size / 1048576:.0f} MB" for name, size in sizes.items()))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(Path(sys.argv[1]).resolve())
