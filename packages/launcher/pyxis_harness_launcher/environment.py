from __future__ import annotations

import base64
import configparser
import hashlib
import os
import shutil
import subprocess
import sys
import zipfile
from email.parser import Parser
from importlib import metadata
from pathlib import Path

from uv import find_uv_bin

import pyxis_harness_bun

from .layout import ProfileDir
from .project import Project, normalize, parse_project, read_project, write_project
from .protocol import BUNDLE_GROUP, ENV_READY, KERNEL

MIGRATED = "site.migrated"
REPACK_SKIP = ("INSTALLER", "REQUESTED", "RECORD", "direct_url.json", "uv_cache.json")


# ---------------------------------------------------------------------- uv
def run_uv(
    *args: str,
    offline_first: bool = False,
    env: dict[str, str] | None = None,
    echo: bool = False,
    timeout: float = 1800.0,
) -> tuple[int, str]:
    """
    Exit code and plain-text output of the uv shipped with this package.

    | argument        | effect                                                                    |
    |-----------------|---------------------------------------------------------------------------|
    | `offline_first` | from the cache alone; over the network when the cache does not suffice    |
    | `echo`          | the output of a run over the network goes to stderr instead: it is progress |
    """
    environ = {**os.environ, "NO_COLOR": "1", **(env or {})}
    environ.pop("VIRTUAL_ENV", None)
    code, out = 1, ""
    for extra in (["--offline"], []) if offline_first else ([],):
        shown = echo and not extra
        try:
            proc = subprocess.run(
                [find_uv_bin(), *args, *extra],
                stdout=sys.stderr if shown else subprocess.PIPE,
                stderr=None if shown else subprocess.STDOUT,
                env=environ,
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return 124, f"timed out after {timeout:.0f}s"
        code, out = proc.returncode, (proc.stdout or b"").decode("utf-8", "replace")
        if code == 0:
            break
    return code, out or ("" if code == 0 else f"uv {args[0]} exited {code}")


def lock(
    profile: ProfileDir, *, upgrade: str | None = None, cached: bool = False, echo: bool = False
) -> tuple[int, str]:
    """
    ``uv lock`` of the profile's project → ``uv.lock``.

    | call                           | resolution                                                         |
    |--------------------------------|--------------------------------------------------------------------|
    | `upgrade=None`                 | locked versions stay; cache first, network when it lacks a file    |
    | `upgrade=<name>`               | that package at the newest version its requirement allows; network |
    | `upgrade=<name>, cached=True`  | the same, cache first: for a requirement that names one version    |
    """
    args = ["lock", "--project", str(profile.dir), "--python", sys.executable]
    if upgrade is not None:
        return run_uv(*args, "--upgrade-package", upgrade, offline_first=cached, echo=echo)
    return run_uv(*args, offline_first=True, echo=echo)


def build(profile: ProfileDir, *, echo: bool = False) -> tuple[int, str]:
    """
    ``uv sync --frozen`` → the environment of ``uv.lock`` (``envs/<env_key>``); an existing one is kept.

    | option                 | reason                                                                        |
    |------------------------|-------------------------------------------------------------------------------|
    | `--compile-bytecode`   | a generation does not compile the harness on its first start                  |
    | `--link-mode hardlink` | files are shared with the uv cache; environments are never modified. Measured |
    |                        | on macOS: the first start takes 1.5 s, 10 s with the default (clone)          |
    | `--refresh-package`    | for each package of a wheel the lock names by path alone: uv keeps such a     |
    |                        | wheel by name and version, and it may have been built again at that version   |
    | `--no-offline`         | with a refresh, which uv refuses offline; the wheels refreshed are local files |
    """
    key = profile.env_key()
    if key is None or profile.env() is not None:
        return 0, ""
    env = profile.envs / key
    refresh = [arg for package in profile.path_wheel_packages() for arg in ("--refresh-package", package)]
    code, out = run_uv(
        "sync",
        "--project",
        str(profile.dir),
        "--frozen",
        "--compile-bytecode",
        "--link-mode",
        "hardlink",
        "--python",
        sys.executable,
        *refresh,
        *(["--no-offline"] if refresh else []),
        offline_first=not refresh,
        echo=echo,
        env={"UV_PROJECT_ENVIRONMENT": str(env)},
    )
    if code == 0:
        (env / ENV_READY).write_text("", encoding="utf-8")
    return code, out


# ---------------------------------------------------------------------- wheels
def store_wheel(profile: ProfileDir, wheel: Path) -> str:
    """Copy ``wheel`` to ``wheels/<sha256 prefix>/``; returns its path relative to the profile directory."""
    digest = hashlib.sha256(wheel.read_bytes()).hexdigest()[:16]
    target = profile.wheels / digest / wheel.name
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(wheel, target)
    return target.relative_to(profile.dir).as_posix()


def build_wheel(profile: ProfileDir, source: Path) -> tuple[str | None, str]:
    """A wheel of ``source`` (a project directory, a source archive or a wheel) in the profile's ``wheels/``."""
    if source.suffix == ".whl":
        return store_wheel(profile, source), ""
    out_dir = profile.wheels / f".build-{os.getpid()}"
    shutil.rmtree(out_dir, ignore_errors=True)
    try:
        code, out = run_uv(
            "build", "--wheel", str(source), "--out-dir", str(out_dir), "--python", sys.executable, offline_first=True
        )
        built = sorted(out_dir.glob("*.whl")) if code == 0 else []
        return (store_wheel(profile, built[0]), out) if built else (None, out)
    finally:
        shutil.rmtree(out_dir, ignore_errors=True)


def wheel_info(wheel: Path) -> tuple[str, str, list[str]]:
    """Name, version and bundle names (``BUNDLE_GROUP`` entry points) of a wheel."""
    with zipfile.ZipFile(wheel) as archive:
        info = next(name for name in archive.namelist() if name.endswith(".dist-info/METADATA"))
        meta = Parser().parsestr(archive.read(info).decode("utf-8"))
        entry_points = info.replace("METADATA", "entry_points.txt")
        parser = configparser.ConfigParser(delimiters=("=",))
        parser.optionxform = lambda optionstr: optionstr  # names keep their case
        if entry_points in archive.namelist():
            parser.read_string(archive.read(entry_points).decode("utf-8"))
    bundles = list(parser[BUNDLE_GROUP]) if parser.has_section(BUNDLE_GROUP) else []
    return meta["Name"], meta["Version"], bundles


def repack(dist: metadata.Distribution, out_dir: Path) -> Path:
    """A wheel of an installed distribution: its recorded files, with a new ``RECORD``."""
    info = Path(getattr(dist, "_path"))  # noqa: B009  (no public accessor of the dist-info directory)
    root = info.parent.resolve()
    tag = next(
        (line.split(":", 1)[1].strip() for line in (dist.read_text("WHEEL") or "").splitlines() if line[:4] == "Tag:"),
        "py3-none-any",
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    wheel = out_dir / f"{normalize(dist.metadata['Name']).replace('-', '_')}-{dist.version}-{tag}.whl"
    record: list[str] = []
    with zipfile.ZipFile(wheel, "w", zipfile.ZIP_DEFLATED) as archive:
        for file in sorted(dist.files or [], key=str):
            path = Path(str(dist.locate_file(file))).resolve()
            if root not in path.parents or not path.is_file() or path.suffix == ".pyc":
                continue
            name = path.relative_to(root).as_posix()
            if name.startswith("bin/") or (path.parent == info.resolve() and path.name in REPACK_SKIP):
                continue
            data = path.read_bytes()
            digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
            archive.writestr(name, data)
            record.append(f"{name},sha256={digest},{len(data)}")
        archive.writestr(f"{info.name}/RECORD", "\n".join([*record, f"{info.name}/RECORD,,"]) + "\n")
    return wheel


# ---------------------------------------------------------------------- upkeep
def migrate(profile: ProfileDir, *, echo: bool = False) -> list[str]:
    """
    A ``site/`` written by earlier versions (``uv pip install --target``) → project, lock and environment.

    | step | effect                                                                    |
    |------|---------------------------------------------------------------------------|
    | 1    | each distribution with a bundle: repacked into ``wheels/``, declared      |
    | 2    | lock, build                                                               |
    | 3    | ``site/`` → ``site.migrated/``; the project joins the last-known-good     |

    Returns what failed; ``site/`` then stays in use.
    """
    if profile.project_path.exists() or not profile.site.is_dir():
        return []
    owners = [
        dist
        for dist in metadata.distributions(path=[str(profile.site)])
        if any(ep.group == BUNDLE_GROUP for ep in dist.entry_points)
    ]
    if not owners:
        return []
    saved = profile.read_state()
    scratch = profile.wheels / f".repack-{os.getpid()}"
    try:
        project = Project()
        for dist in owners:
            project.add(dist.metadata["Name"], path=store_wheel(profile, repack(dist, scratch)))
        write_project(profile, project)
        for step in (lock, build):
            code, out = step(profile, echo=echo)
            if code != 0:
                profile.write_state(saved)
                return [f"site/ is not migrated: {out.strip()[-2000:]}"]
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    profile.site.rename(profile.dir / MIGRATED)
    if profile.lkg.exists():
        state = profile.read_state()
        profile.save_last_known_good({str(p): state[str(p)] for p in (profile.project_path, profile.lock_path)})
    return []


def prune(profile: ProfileDir) -> None:
    """Delete the environments and wheels that neither the profile's files nor its last-known-good name."""
    states = [profile.read_state(), profile.last_known_good() or {}]
    envs = {profile.env_key(lock) for state in states if (lock := state.get(str(profile.lock_path)))}
    wheels: set[str] = set()
    for state in states:
        sources = parse_project(state.get(str(profile.project_path))).sources.values()
        wheels |= {Path(source["path"]).parent.name for source in sources if "path" in source}
    for directory, keep in ((profile.envs, envs), (profile.wheels, wheels)):
        for child in directory.iterdir() if directory.is_dir() else []:
            if child.name not in keep:
                shutil.rmtree(child, ignore_errors=True)


def checkout(project: Project) -> bool:
    """Whether the harness of ``project`` is installed from a checkout: its requirements change with the sources."""
    return bool(project.sources.get(KERNEL, {}).get("editable"))


def bun(profile: ProfileDir, *, echo: bool = False) -> list[str]:
    """
    The pinned bun is under the harness home: installed when it is not there. Returns what does not hold.

    `echo`: a download is announced on stderr.
    """
    if echo and pyxis_harness_bun.find(profile.home) is None:
        sys.stderr.write(f"bun {pyxis_harness_bun.VERSION}: downloading from {pyxis_harness_bun.registry()}\n")
    try:
        pyxis_harness_bun.ensure(profile.home)
    except pyxis_harness_bun.BunError as exc:
        return [f"bun is not installed: {exc}"]
    return []


def prepare(profile: ProfileDir, *, bootstrap: bool = False, echo: bool = False) -> list[str]:
    """
    Before a generation starts: bun is installed and the profile's environment exists.

    | state                                               | action                                        |
    |-----------------------------------------------------|-----------------------------------------------|
    | no bun under the harness home                       | :func:`bun`                                   |
    | a ``site/`` of earlier versions                     | :func:`migrate`                               |
    | no ``pyproject.toml``                               | `bootstrap`: declare the harness; else none   |
    | a project without the harness                       | declare it, lock, build                       |
    | the harness from a checkout                         | lock, build                                   |
    | no ``uv.lock``                                      | lock, build                                   |
    | no environment for ``uv.lock``                      | build                                         |

    Returns what does not hold; the generation starts regardless.
    """
    missing = bun(profile, echo=echo)
    with profile.lock():
        problems = [*missing, *migrate(profile, echo=echo)]
        if not profile.project_path.exists() and not bootstrap:
            return problems
        project = read_project(profile)
        relock = not profile.lock_path.exists() or checkout(project)
        if not profile.project_path.exists() or project.kernel() is None:
            write_project(profile, project)
            relock = True
        for step in (lock, build) if relock else (build,):
            code, out = step(profile, echo=echo)
            if code != 0:
                return [*problems, f"environment is not built: {out.strip()[-2000:]}"]
        return problems
