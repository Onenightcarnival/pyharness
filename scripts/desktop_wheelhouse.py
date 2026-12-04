"""
The wheels a desktop build ships: every package of the harness, for this platform, in one directory.

uv run python scripts/desktop_wheelhouse.py <directory>
"""

from __future__ import annotations

import hashlib
import re
import subprocess
import sys
import tomllib
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from packaging.tags import sys_tags
from packaging.utils import canonicalize_name, parse_wheel_filename

ROOT = Path(__file__).resolve().parent.parent
PINNED = re.compile(r"^([A-Za-z0-9._-]+)==([^\s;]+)")
THIS_PYTHON = f"cp{sys.version_info.major}{sys.version_info.minor}"
WORKERS = 16
TIMEOUT = 120.0


def filename(wheel: dict[str, Any]) -> str:
    return wheel["url"].rsplit("/", 1)[1]


def locked() -> dict[str, str]:
    """Name → version of the third-party packages the harness installs, from ``uv.lock``."""
    export = subprocess.run(
        ["uv", "export", "--frozen", "--no-dev", "--no-emit-workspace", "--no-hashes"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    pins = (PINNED.match(line) for line in export.splitlines())
    return {canonicalize_name(pin.group(1)): pin.group(2) for pin in pins if pin}


def choose(package: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """
    ``(wheel, native)`` of a locked package.

    | the package has                 | wheel                                                              |
    |---------------------------------|--------------------------------------------------------------------|
    | a wheel this platform installs  | the best of them                                                   |
    | wheels of other platforms only  | the smallest for this Python: locking reads its metadata, no more  |
    """
    rank = {tag: position for position, tag in enumerate(sys_tags())}
    scored = [
        (min((rank[tag] for tag in parse_wheel_filename(filename(wheel))[3] if tag in rank), default=None), wheel)
        for wheel in package["wheels"]
    ]
    native = [(score, wheel) for score, wheel in scored if score is not None]
    if native:
        return min(native, key=lambda item: item[0])[1], True
    fitting = [
        wheel
        for wheel in package["wheels"]
        if any(tag.interpreter in (THIS_PYTHON, "py3") for tag in parse_wheel_filename(filename(wheel))[3])
    ]
    return min(fitting or package["wheels"], key=lambda wheel: wheel.get("size", 0)), False


def fetch(wheel: dict[str, Any], directory: Path) -> int:
    """Download ``wheel`` unless it is there; the bytes match the hash of the lock. Returns its size."""
    target = directory / filename(wheel)
    if not target.exists():
        with urllib.request.urlopen(wheel["url"], timeout=TIMEOUT) as response:
            data = response.read()
        if "sha256:" + hashlib.sha256(data).hexdigest() != wheel["hash"]:
            raise RuntimeError(f"{target.name}: the download does not match the hash in uv.lock")
        target.write_bytes(data)
    return target.stat().st_size


def build(directory: Path) -> None:
    """
    Build the wheel of every distribution of the workspace into ``directory``.

    One distribution at a time: built together (``--all-packages``), the builds fetch the same build
    requirements at once and, on Windows, time out waiting on each other's locks of the uv cache.
    """
    for project in sorted((ROOT / "packages").glob("*/pyproject.toml")):
        name = tomllib.loads(project.read_text(encoding="utf-8"))["project"]["name"]
        subprocess.run(["uv", "build", "--package", name, "--wheel", "-o", str(directory), "-q"], cwd=ROOT, check=True)


def main(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    wanted = locked()
    packages = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))["package"]
    chosen = [
        (package["name"], *choose(package))
        for package in packages
        if wanted.get(canonicalize_name(package["name"])) == package.get("version") and package.get("wheels")
    ]
    missing = sorted(set(wanted) - {canonicalize_name(name) for name, _, _ in chosen})
    kept = {filename(wheel) for _, wheel, _ in chosen}
    for wheel in directory.glob("*.whl"):  # of an earlier run: the harness, another version of a dependency
        if wheel.name not in kept:
            wheel.unlink()
    build(directory)
    with ThreadPoolExecutor(WORKERS) as pool:
        sizes = list(pool.map(lambda item: fetch(item[1], directory), chosen))
    foreign = sorted(name for name, _, native in chosen if not native)
    print(f"{directory}: {len(list(directory.glob('*.whl')))} wheels; third-party: {sum(sizes) / 1048576:.1f} MB")
    print(f"of another platform (metadata for locking): {', '.join(foreign) or 'none'}")
    if missing:
        raise SystemExit(f"no wheel in uv.lock: {', '.join(missing)}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(Path(sys.argv[1]).resolve())
