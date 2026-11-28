from __future__ import annotations

import base64
import configparser
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tomllib
import zipfile
from dataclasses import dataclass, field
from email.parser import Parser
from importlib import metadata
from pathlib import Path

from packaging.requirements import Requirement
from uv import find_uv_bin

from .plugin import BUNDLE_GROUP
from .profile import ENV_READY, Profile

PROJECT_NAME = "pyxis-harness-profile"
PROJECT_HEADER = "# Packages installed into this profile. Managed by PyxisHarness; comments are not preserved.\n"
MIGRATED = "site.migrated"
REPACK_SKIP = ("INSTALLER", "REQUESTED", "RECORD", "direct_url.json", "uv_cache.json")


def normalize(name: str) -> str:
    return name.lower().replace("_", "-").replace(".", "-")


# ---------------------------------------------------------------------- project
@dataclass
class Project:
    """
    Declared packages of a profile: the profile's ``pyproject.toml``.

    | field          | content                                                            |
    |----------------|--------------------------------------------------------------------|
    | `dependencies` | PEP 508 requirements, one per installed package                    |
    | `sources`      | name → `{"path": <wheel under the profile>}` or `{"index": <name>}` |
    | `indexes`      | index name → URL                                                   |
    """

    dependencies: list[str] = field(default_factory=list)
    sources: dict[str, dict[str, str]] = field(default_factory=dict)
    indexes: dict[str, str] = field(default_factory=dict)

    def names(self) -> list[str]:
        return [normalize(Requirement(dep).name) for dep in self.dependencies]

    def add(self, requirement: str, *, path: str | None = None, index_url: str | None = None) -> None:
        """Declare ``requirement`` in place of the package's earlier declaration."""
        name = normalize(Requirement(requirement).name)
        self.remove(name)
        self.dependencies.append(requirement)
        if path is not None:
            self.sources[name] = {"path": path}
        elif index_url is not None:
            self.sources[name] = {"index": name}
            self.indexes[name] = index_url

    def remove(self, name: str) -> bool:
        name = normalize(name)
        kept = [dep for dep in self.dependencies if normalize(Requirement(dep).name) != name]
        removed = len(kept) != len(self.dependencies)
        self.dependencies = kept
        self.sources.pop(name, None)
        self.indexes.pop(name, None)
        return removed


def parse_project(text: str | None) -> Project:
    data = tomllib.loads(text) if text else {}
    tool = data.get("tool", {}).get("uv", {})
    return Project(
        dependencies=[str(dep) for dep in data.get("project", {}).get("dependencies", [])],
        sources={normalize(name): dict(source) for name, source in tool.get("sources", {}).items()},
        indexes={str(index["name"]): str(index["url"]) for index in tool.get("index", [])},
    )


def read_project(profile: Profile) -> Project:
    path = profile.project_path
    return parse_project(path.read_text(encoding="utf-8") if path.exists() else None)


def _array(key: str, items: list[str]) -> list[str]:
    return [f"{key} = [", *(f"    {json.dumps(item, ensure_ascii=False)}," for item in items), "]"]


def render_project(project: Project, excluded: list[str]) -> str:
    quote = json.dumps
    lines = [
        "[project]",
        f"name = {quote(PROJECT_NAME)}",
        'version = "0"',
        f'requires-python = "=={sys.version_info.major}.{sys.version_info.minor}.*"',
        *_array("dependencies", project.dependencies),
        "",
        "[tool.uv]",
        "package = false",
        *_array("exclude-dependencies", excluded),
    ]
    for name, url in sorted(project.indexes.items()):
        lines += ["", "[[tool.uv.index]]", f"name = {quote(name)}", f"url = {quote(url)}", "explicit = true"]
    if project.sources:
        lines += ["", "[tool.uv.sources]"]
        for name, source in sorted(project.sources.items()):
            pairs = ", ".join(f"{key} = {quote(value)}" for key, value in sorted(source.items()))
            lines.append(f"{quote(name)} = {{ {pairs} }}")
    return PROJECT_HEADER + "\n".join(lines) + "\n"


def write_project(profile: Profile, project: Project) -> None:
    """
    Write the profile's ``pyproject.toml``; without dependencies, delete it and ``uv.lock``.

    ``exclude-dependencies`` lists :func:`provided`: uv resolves and installs only what the harness lacks.
    """
    if not project.dependencies:
        profile.project_path.unlink(missing_ok=True)
        profile.lock_path.unlink(missing_ok=True)
        return
    profile.project_path.write_text(render_project(project, sorted(provided(profile))), encoding="utf-8")


# ---------------------------------------------------------------------- the harness side
def provided(profile: Profile) -> dict[str, metadata.Distribution]:
    """Distributions the harness process imports ahead of the profile's packages, by normalized name."""
    own = profile.dir.resolve()
    out: dict[str, metadata.Distribution] = {}
    for dist in metadata.distributions():
        name, location = dist.metadata["Name"], getattr(dist, "_path", None)
        if not name or normalize(name) in out:
            continue
        if location is not None and own in Path(location).resolve().parents:
            continue
        out[normalize(name)] = dist
    return out


def unmet(profile: Profile) -> list[str]:
    """
    Requirements of the profile's packages that the harness does not meet.

    | requirement names a distribution of | checked                                               |
    |-------------------------------------|-------------------------------------------------------|
    | the harness                         | its version; the packages of each requested extra     |
    | the profile's environment           | by uv, in the lock                                    |
    | neither                             | reported                                              |
    """
    own = {normalize(dist.metadata["Name"]): dist for dist in profile.site_distributions()}
    harness = provided(profile)
    out: list[str] = []
    for _, dist in sorted(own.items()):
        for raw in dist.requires or []:
            req = Requirement(raw)
            if req.marker is not None and not req.marker.evaluate({"extra": ""}):
                continue
            have = harness.get(normalize(req.name))
            if have is None:
                if normalize(req.name) not in own:
                    out.append(f"{dist.name} requires {raw}: not installed")
                continue
            if req.specifier and not req.specifier.contains(have.version, prereleases=True):
                out.append(f"{dist.name} requires {raw}: the harness has {have.name}=={have.version}")
            for extra in sorted(req.extras):
                for sub in map(Requirement, have.requires or []):
                    if sub.marker is None or sub.marker.evaluate({"extra": ""}):
                        continue
                    if sub.marker.evaluate({"extra": extra}) and normalize(sub.name) not in {*harness, *own}:
                        out.append(f"{dist.name} requires {raw}: the harness has {have.name} without {sub.name}")
    return out


# ---------------------------------------------------------------------- uv
def run_uv(
    *args: str, offline_first: bool = False, env: dict[str, str] | None = None, timeout: float = 600.0
) -> tuple[int, str]:
    """
    Exit code and plain-text output of the uv shipped with the harness.

    ``offline_first``: from the cache alone; over the network when the cache does not suffice.
    """
    environ = {**os.environ, "NO_COLOR": "1", **(env or {})}
    environ.pop("VIRTUAL_ENV", None)
    code, out = 1, ""
    for extra in (["--offline"], []) if offline_first else ([],):
        try:
            proc = subprocess.run(
                [find_uv_bin(), *args, *extra],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                env=environ,
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return 124, f"timed out after {timeout:.0f}s"
        code, out = proc.returncode, proc.stdout.decode("utf-8", "replace")
        if code == 0:
            break
    return code, out


def lock(profile: Profile, *, upgrade: str | None = None) -> tuple[int, str]:
    """
    ``uv lock`` of the profile's project → ``uv.lock``.

    | call               | resolution                                                      |
    |--------------------|-----------------------------------------------------------------|
    | `upgrade=None`     | locked versions stay; cache first, network when it lacks a file |
    | `upgrade=<name>`   | that package at the newest version its requirement allows       |
    """
    args = ["lock", "--project", str(profile.dir), "--python", sys.executable]
    if upgrade is not None:
        return run_uv(*args, "--upgrade-package", upgrade)
    return run_uv(*args, offline_first=True)


def build(profile: Profile) -> tuple[int, str]:
    """``uv sync --frozen`` → the environment of ``uv.lock`` (``envs/<env_key>``); an existing one is kept."""
    key = profile.env_key()
    if key is None:
        return 0, ""
    env = profile.envs / key
    if (env / ENV_READY).exists():
        return 0, ""
    code, out = run_uv(
        "sync",
        "--project",
        str(profile.dir),
        "--frozen",
        "--python",
        sys.executable,
        offline_first=True,
        env={"UV_PROJECT_ENVIRONMENT": str(env)},
    )
    if code == 0:
        (env / ENV_READY).write_text("", encoding="utf-8")
    return code, out


# ---------------------------------------------------------------------- wheels
def store_wheel(profile: Profile, wheel: Path) -> str:
    """Copy ``wheel`` to ``wheels/<sha256 prefix>/``; returns its path relative to the profile directory."""
    digest = hashlib.sha256(wheel.read_bytes()).hexdigest()[:16]
    target = profile.wheels / digest / wheel.name
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(wheel, target)
    return target.relative_to(profile.dir).as_posix()


def build_wheel(profile: Profile, source: Path) -> tuple[str | None, str]:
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
    """Name, version and bundle names (``pyxis_harness.bundles`` entry points) of a wheel."""
    with zipfile.ZipFile(wheel) as archive:
        info = next(name for name in archive.namelist() if name.endswith(".dist-info/METADATA"))
        meta = Parser().parsestr(archive.read(info).decode("utf-8"))
        entry_points = info.replace("METADATA", "entry_points.txt")
        parser = configparser.ConfigParser(delimiters=("=",))
        parser.optionxform = str  # type: ignore[assignment,method-assign]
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
            path = Path(dist.locate_file(file)).resolve()  # type: ignore[arg-type]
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
def migrate(profile: Profile) -> list[str]:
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
            code, out = step(profile)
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


def prune(profile: Profile) -> None:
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


def prepare(profile: Profile) -> list[str]:
    """
    Before a generation starts: the profile's environment exists and agrees with the harness.

    | state                                             | action                                         |
    |---------------------------------------------------|------------------------------------------------|
    | a ``site/`` of earlier versions                   | :func:`migrate`                                |
    | no ``pyproject.toml``                             | none                                           |
    | no ``uv.lock``, or no environment for it          | lock, build                                    |
    | :func:`unmet` requirements (the harness changed)  | lock against the harness as it is now, build   |

    Returns what still does not hold; the generation starts regardless.
    """
    with profile.lock():
        problems = migrate(profile)
        if not profile.project_path.exists():
            return problems
        for step in (lock, build) if not profile.lock_path.exists() else (build,):
            code, out = step(profile)
            if code != 0:
                return [*problems, f"environment is not built: {out.strip()[-2000:]}"]
        found = unmet(profile)
        if not found:
            return problems
        saved = profile.read_state()
        write_project(profile, read_project(profile))
        for step in (lock, build):
            code, out = step(profile)
            if code != 0:
                profile.write_state(saved)
                return [*problems, *found]
        still = unmet(profile)
        if still:
            profile.write_state(saved)
        return [*problems, *still]
