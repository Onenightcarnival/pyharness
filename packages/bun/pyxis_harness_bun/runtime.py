from __future__ import annotations

import base64
import contextlib
import hashlib
import io
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

_CONFIG = tomllib.loads(Path(__file__).with_name("config.toml").read_text(encoding="utf-8"))

VERSION: str = _CONFIG["VERSION"]
REGISTRY: str = _CONFIG["REGISTRY"]
TARBALL: str = _CONFIG["TARBALL"]
LIMITS: dict[str, float] = _CONFIG["LIMITS"]
HOME_VARIABLE = "PYH_HOME"  # environment: the harness home
OVERRIDE = "PYH_BUN"  # environment: a bun executable to use as it is
REGISTRY_VARIABLE = "NPM_CONFIG_REGISTRY"  # environment: the registry npm and bun themselves read
CHUNK = 1 << 16


class BunError(RuntimeError):
    """bun is not available: why."""


@dataclass(frozen=True)
class Target:
    """
    The build of bun for one kind of machine.

    | field       | meaning                                                  |
    |-------------|----------------------------------------------------------|
    | `system`    | `sys.platform`: `darwin`, `linux`, `win32`               |
    | `machines`  | `platform.machine()`, lower case                         |
    | `libc`      | Linux: `glibc` or `musl`; empty elsewhere                |
    | `name`      | the npm package is `@oven/bun-<name>`                    |
    | `integrity` | `sha512-<base64>` of the package's archive, as published |
    """

    system: str
    machines: tuple[str, ...]
    libc: str
    name: str
    integrity: str


TARGETS: tuple[Target, ...] = tuple(
    Target(t["system"], tuple(t["machines"]), t.get("libc", ""), t["target"], t["integrity"])
    for t in _CONFIG["TARGETS"]
)


def target() -> Target | None:
    """The build for this machine, or ``None`` when bun has none."""
    system = "linux" if sys.platform.startswith("linux") else sys.platform
    libc = ("musl" if "musl" in (platform.libc_ver()[0] or "").lower() else "glibc") if system == "linux" else ""
    machine = platform.machine().lower()
    return next((t for t in TARGETS if (t.system, t.libc) == (system, libc) and machine in t.machines), None)


def registry() -> str:
    """The npm registry bun comes from: ``NPM_CONFIG_REGISTRY`` of the environment, else npm's own."""
    return (os.environ.get(REGISTRY_VARIABLE) or REGISTRY).rstrip("/")


def bun_home(home: str | os.PathLike[str] | None = None) -> Path:
    """
    ``<harness home>/bun``.

    | entry        | content                                             |
    |--------------|-----------------------------------------------------|
    | ``<version>``| one installed release: ``bin/bun``                  |
    | ``install``  | bun's own state: package cache, global installs     |
    """
    return Path(home or os.environ.get(HOME_VARIABLE) or "~/.pyharness").expanduser().resolve() / "bun"


def install_root(home: str | os.PathLike[str] | None = None) -> Path:
    """``<harness home>/bun/<version>``: the release this package pins."""
    return bun_home(home) / VERSION


def _executable(root: Path) -> Path:
    return root / "bin" / ("bun.exe" if sys.platform == "win32" else "bun")


def find(home: str | os.PathLike[str] | None = None) -> Path | None:
    """
    The bun to run, or ``None`` when none is installed.

    | state                                  | result                |
    |----------------------------------------|-----------------------|
    | ``PYH_BUN`` names an existing file     | that file             |
    | ``<harness home>/bun/<version>`` holds | the executable there  |
    """
    override = os.environ.get(OVERRIDE)
    if override and Path(override).is_file():
        return Path(override)
    exe = _executable(install_root(home))
    return exe if exe.is_file() else None


def environment(home: str | os.PathLike[str] | None = None) -> dict[str, str]:
    """Environment of a bun process: its cache and global installs stay under the harness home."""
    state = bun_home(home) / "install"
    return {"BUN_INSTALL": str(state), "BUN_INSTALL_CACHE_DIR": str(state / "cache"), "NO_UPDATE_NOTIFIER": "1"}


def command(name: str, home: str | os.PathLike[str] | None = None) -> list[str] | None:
    """
    ``bun`` or ``bunx`` as the argument list that runs the installed bun, or ``None`` when ``name`` is neither or
    bun is not installed.
    """
    kind = Path(name).stem.lower() if name == Path(name).name else ""
    exe = find(home) if kind in ("bun", "bunx") else None
    if exe is None:
        return None
    return [str(exe), "x"] if kind == "bunx" else [str(exe)]


def _download(url: str, progress: Callable[[int, int], None] | None) -> bytes:
    buffer = io.BytesIO()
    try:
        with urllib.request.urlopen(url, timeout=LIMITS["DOWNLOAD_TIMEOUT"]) as response:
            total = int(response.headers.get("Content-Length") or 0)
            while chunk := response.read(CHUNK):
                buffer.write(chunk)
                if buffer.tell() > LIMITS["DOWNLOAD_BYTES"]:
                    raise BunError(f"{url}: larger than {LIMITS['DOWNLOAD_BYTES']:.0f} bytes")
                if progress is not None:
                    progress(buffer.tell(), total)
    except (urllib.error.URLError, OSError) as exc:
        raise BunError(f"{url}: {exc}") from None
    return buffer.getvalue()


def _verified(archive: bytes, integrity: str) -> bool:
    algorithm, _, digest = integrity.partition("-")
    return base64.b64encode(hashlib.new(algorithm, archive).digest()).decode() == digest


def reported(exe: str | os.PathLike[str]) -> str:
    """What ``exe --version`` prints; empty when it exits with an error. ``BunError`` when it does not run."""
    try:
        out = subprocess.run(
            [str(exe), "--version"],
            capture_output=True,
            text=True,
            check=False,
            timeout=LIMITS["VERSION_TIMEOUT"],
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise BunError(f"{exe} does not run: {exc}") from None
    return out.stdout.strip() if out.returncode == 0 else ""


def ensure(home: str | os.PathLike[str] | None = None, progress: Callable[[int, int], None] | None = None) -> Path:
    """
    The bun to run, installed first when it is not there.

    | step     | failure (``BunError``)                                      |
    |----------|-------------------------------------------------------------|
    | target   | bun has no build for this machine                           |
    | download | the registry does not answer, or the archive is too large   |
    | verify   | the archive's sha512 is not the one this package pins       |
    | extract  | the archive holds no ``bun`` executable                     |
    | run      | the executable does not print ``VERSION``                   |

    ``progress(received, total)`` follows the download. The directory appears whole or not at all.
    """
    found = find(home)
    if found is not None:
        return found
    build = target()
    if build is None:
        raise BunError(f"bun has no build for {sys.platform} {platform.machine()}")
    root = install_root(home)
    url = TARBALL.format(registry=registry(), target=build.name, version=VERSION)
    archive = _download(url, progress)
    if not _verified(archive, build.integrity):
        raise BunError(f"{url}: its checksum is not the one pinned for bun {VERSION}")
    root.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{VERSION}-", dir=root.parent))
    try:
        exe = _executable(staging)
        exe.parent.mkdir()
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
            member = next((m for m in tar.getmembers() if m.isfile() and Path(m.name).name == exe.name), None)
            source = tar.extractfile(member) if member is not None else None
            if source is None:
                raise BunError(f"{url}: no {exe.name} in the archive")
            with source, exe.open("wb") as out:
                shutil.copyfileobj(source, out)
        exe.chmod(0o755)
        if (seen := reported(exe)) != VERSION:
            raise BunError(f"{url}: the executable reports {seen or 'nothing'}, not {VERSION}")
        with contextlib.suppress(OSError):  # another process installed it meanwhile
            staging.rename(root)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    installed = find(home)
    if installed is None:
        raise BunError(f"bun {VERSION} could not be placed at {root}")
    return installed
