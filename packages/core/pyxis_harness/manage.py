from __future__ import annotations

import asyncio
import contextlib
import os
import re
import sys
from collections.abc import AsyncGenerator
from importlib import metadata
from pathlib import Path
from typing import Any

from packaging.version import InvalidVersion, Version

from pyxis_harness_launcher import Project, environment, normalize, read_project, write_project

from .checks import check, failures
from .config import ConfigError, find
from .plugin import BUNDLE_GROUP
from .preflight import run_preflight
from .profile import Profile

_process_lock = asyncio.Lock()


class ManageError(RuntimeError):
    pass


def _env_dists(profile: Profile) -> dict[str, metadata.Distribution]:
    """Every distribution of the profile's environment, the harness included, by normalized name."""
    site = profile.site_packages()
    return {normalize(d.metadata["Name"]): d for d in metadata.distributions(path=[str(site)])} if site else {}


def _bundles_of(dist: metadata.Distribution) -> list[str]:
    return [ep.name for ep in dist.entry_points if ep.group == BUNDLE_GROUP]


def _compact(report: dict[str, Any]) -> dict[str, Any]:
    return {
        "ok": report.get("ok"),
        "errors": report.get("errors", []),
        "pending": report.get("pending", []),
        "warnings": report.get("warnings", []),
    }


def _new_failures(report: dict[str, Any], baseline: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    errors = list(report.get("errors", []))
    if baseline is None:
        return errors
    already = {e["id"] for e in baseline if e.get("state") == "failed"}
    return [e for e in errors if e.get("entry") not in already]


class _Transaction:
    """Snapshot of the profile files: manifest, patch, ``pyproject.toml``, ``uv.lock``."""

    def __init__(self, profile: Profile) -> None:
        self.profile = profile
        self.state = profile.read_state()

    def rollback(self) -> None:
        self.profile.write_state(self.state)
        self.profile.activate_site()
        environment.prune(self.profile)

    def commit(self) -> None:
        environment.prune(self.profile)


@contextlib.asynccontextmanager
async def _locked(profile: Profile) -> AsyncGenerator[None, None]:
    async with _process_lock, profile.alock():
        yield


async def _preflight(
    profile: Profile, baseline: list[dict[str, Any]] | None, preflight: bool
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    if not preflight:
        return None, []
    report = await run_preflight(profile)
    return report, _new_failures(report, baseline)


def _rejected(stage: str, txn: _Transaction, **data: Any) -> dict[str, Any]:
    txn.rollback()
    return {"application": "rejected", "stage": stage, **data}


def rejection(result: dict[str, Any]) -> str:
    """Why a change was rejected, in one text: its ``error``, or the failures of the preflight, one per line."""
    if result.get("error"):
        return str(result["error"])
    failures = [f"{e.get('entry') or e.get('stage')}: {e.get('error')}" for e in result.get("errors") or []]
    return "\n".join([f"rejected at {result.get('stage')}", *failures])


def _saved(txn: _Transaction, report: dict[str, Any] | None, **data: Any) -> dict[str, Any]:
    txn.commit()
    out: dict[str, Any] = {"application": "saved", **data}
    if report is not None:
        out["preflight"] = _compact(report)
    return out


# ---------------------------------------------------------------------- operations
REJECTED_INSTALL = {"application": "rejected", "stage": "install"}


async def install_bundle(
    profile: Profile,
    path: str | os.PathLike[str],
    *,
    baseline: list[dict[str, Any]] | None = None,
    preflight: bool = True,
) -> dict[str, Any]:
    """
    Install a bundle from a project directory, a source archive or a wheel.

    A directory is installed when its sources pass :func:`pyxis_harness.checks.check`; otherwise the result is
    rejected at the stage ``checks``, with one error per failed check.
    """
    source = Path(path).expanduser().resolve()
    if not source.exists():
        return {**REJECTED_INSTALL, "error": f"{source} does not exist"}
    if source.is_dir() and not (source / "pyproject.toml").exists() and not (source / "setup.py").exists():
        return {**REJECTED_INSTALL, "error": f"{source} has no pyproject.toml"}
    if source.is_dir() and (
        found := failures(await check(source, home=profile.home))
    ):  # sources with findings are not installed
        return {"application": "rejected", "stage": "checks", "errors": found}
    async with _locked(profile):
        problems = await asyncio.to_thread(environment.migrate, profile)
        if problems:
            return {**REJECTED_INSTALL, "error": "\n".join(problems)}
        txn = _Transaction(profile)
        try:
            wheel, out = await asyncio.to_thread(environment.build_wheel, profile, source)
            if wheel is None:
                return _rejected("install", txn, error=out[-4000:])
            name, _, bundles = environment.wheel_info(profile.dir / wheel)
            if not bundles:
                return _rejected("install", txn, error=NO_BUNDLE.format(dist=name))
            project = read_project(profile)
            project.add(name, path=wheel)
            return await _install(
                profile, txn, project, name, baseline=baseline, preflight=preflight, source=str(source)
            )
        except BaseException:
            txn.rollback()
            raise


LAUNCHER_CLI = "pyxis_harness_launcher.cli"  # `python -m`: the launcher's commands, in the profile's environment
UPGRADE_ERROR_CHARS = 4000


async def upgrade(profile: Profile, version: str | None = None) -> dict[str, Any]:
    """
    Move the profile to another version of the harness: the launcher's ``pyh upgrade``, in a process of its own.

    | step of the launcher                                   | failure                                  |
    |--------------------------------------------------------|------------------------------------------|
    | declare the harness at ``version`` (default: its own)  |                                          |
    | lock, build the new environment                        | rejected; the profile stays as it is     |
    | preflight in the new environment                       | rejected; the profile stays as it is     |
    | signal the running supervisor                          |                                          |

    | ``application`` | meaning                                                              |
    |-----------------|----------------------------------------------------------------------|
    | ``saved``       | the next generation runs the version; ``change``: from → to          |
    | ``rejected``    | ``stage`` is ``upgrade``; ``error``: what the launcher printed       |
    """
    if version is not None:
        try:
            version = str(Version(version))
        except InvalidVersion:
            return {"application": "rejected", "stage": "upgrade", "error": f"{version!r} is not a version"}
    command = [sys.executable, "-m", LAUNCHER_CLI, "--home", str(profile.home), "upgrade", "--profile", profile.name]
    async with _process_lock:
        process = await asyncio.create_subprocess_exec(
            *command,
            *(["--to", version] if version else []),
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        out, err = await process.communicate()
    if process.returncode != 0:
        error = err.decode("utf-8", "replace").strip()[-UPGRADE_ERROR_CHARS:]
        return {
            "application": "rejected",
            "stage": "upgrade",
            "error": error or f"pyh upgrade exited {process.returncode}",
        }
    lines = out.decode("utf-8", "replace").strip().splitlines()
    return {"application": "saved", "change": lines[-1] if lines else ""}


NO_BUNDLE = f"{{dist}} declares no `{BUNDLE_GROUP}` entry point; a bundle must say how it is mounted"
REQUIREMENT_NAME = re.compile(r"^\s*([A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?)")


def requirement_name(requirement: str) -> str | None:
    """Project name of a PEP 508 requirement (``pyh-todo==0.1.0`` → ``pyh-todo``); ``None`` when it is not one."""
    match = REQUIREMENT_NAME.match(requirement)
    if not match or any(ch in requirement for ch in " /\\"):
        return None
    return match.group(1)


def looks_like_path(target: str) -> bool:
    """
    Whether an install target names a directory rather than a package: a separator, ``~``, ``.`` or an existing
    path.
    """
    return target.startswith(("/", ".", "~")) or "/" in target or "\\" in target or Path(target).expanduser().exists()


async def install_package(
    profile: Profile,
    requirement: str,
    *,
    index_url: str | None = None,
    index_name: str | None = None,
    baseline: list[dict[str, Any]] | None = None,
    preflight: bool = True,
) -> dict[str, Any]:
    """
    Install a bundle from a package index, dependencies included.

    | `index_url` | the package comes from                  | its dependencies come from        |
    |-------------|-----------------------------------------|-----------------------------------|
    | absent      | the indexes uv is configured with: PyPI | the same                          |
    | given       | that index alone, named ``index_name``  | the indexes uv is configured with |
    """
    name = requirement_name(requirement)
    if name is None:
        return {
            **REJECTED_INSTALL,
            "error": f"{requirement!r} is not a package requirement (name, optionally with a version)",
        }
    async with _locked(profile):
        problems = await asyncio.to_thread(environment.migrate, profile)
        if problems:
            return {**REJECTED_INSTALL, "error": "\n".join(problems)}
        txn = _Transaction(profile)
        try:
            project = read_project(profile)
            project.add(requirement, index_url=index_url, index_name=index_name)
            return await _install(
                profile,
                txn,
                project,
                name,
                upgrade=name,
                cached="==" in requirement,  # one version: nothing newer to look for
                baseline=baseline,
                preflight=preflight,
                source=f"package:{requirement}",
            )
        except BaseException:
            txn.rollback()
            raise


async def _install(
    profile: Profile,
    txn: _Transaction,
    project: Project,
    name: str,
    *,
    upgrade: str | None = None,
    cached: bool = False,
    baseline: list[dict[str, Any]] | None,
    preflight: bool,
    source: str,
) -> dict[str, Any]:
    """
    Apply ``project`` and enable the bundles of the distribution ``name``.

    | step                         | failure                             | `stage`        |
    |------------------------------|-------------------------------------|----------------|
    | ``name``                     | it is a distribution of the harness | `install`      |
    | lock                         | no resolution with the harness      | `dependencies` |
    | build the environment        | a package does not install          | `install`      |
    | bundles of ``name``          | none                                | `install`      |
    | preflight in the environment | new failures                        | `preflight`    |
    """
    before = _env_dists(profile)
    if normalize(name) in before and normalize(name) not in read_project(profile).packages():
        return _rejected("install", txn, error=f"{name} is part of the harness; it is not installed into a profile")
    write_project(profile, project)
    code, out = await asyncio.to_thread(environment.lock, profile, upgrade=upgrade, cached=cached)
    if code != 0:
        return _rejected("dependencies", txn, error=out[-4000:])
    code, out = await asyncio.to_thread(environment.build, profile)
    if code != 0:
        return _rejected("install", txn, error=out[-4000:])
    profile.activate_site()
    after = _env_dists(profile)
    dist = after.get(normalize(name))
    if dist is None:
        return _rejected("install", txn, error=f"{name} was not installed into the profile")
    bundles = _bundles_of(dist)
    if not bundles:
        return _rejected("install", txn, error=NO_BUNDLE.format(dist=dist.name))
    for bundle in bundles:
        profile.set_bundle_enabled(bundle, True)
    outcome = {
        "dist": dist.name,
        "version": dist.version,
        "bundles": bundles,
        "dependencies_installed": sorted(
            f"{other.name}=={other.version}"
            for key, other in after.items()
            if before and key != normalize(name) and (key not in before or before[key].version != other.version)
        ),
        "source": source,
    }
    report, failures = await _preflight(profile, baseline, preflight)
    if failures:
        return _rejected("preflight", txn, errors=failures, preflight=_compact(report or {}), **outcome)
    return _saved(txn, report, **outcome)


async def uninstall_bundle(
    profile: Profile,
    bundle: str,
    *,
    baseline: list[dict[str, Any]] | None = None,
    preflight: bool = True,
) -> dict[str, Any]:
    async with _locked(profile):
        problems = await asyncio.to_thread(environment.migrate, profile)
        if problems:
            return {"application": "rejected", "error": "\n".join(problems)}
        owner = next((d for d in profile.package_distributions() if bundle in _bundles_of(d)), None)
        if owner is None:
            return {
                "application": "rejected",
                "error": (
                    f"bundle {bundle!r} is not installed in profile {profile.name!r}; "
                    "a bundle shipped with the harness is neither uninstalled nor switched off"
                ),
            }
        project = read_project(profile)
        if not project.remove(owner.name):
            return {
                "application": "rejected",
                "error": f"bundle {bundle!r} comes with {owner.name}, a dependency of another installed package",
            }
        txn = _Transaction(profile)
        try:
            owner_name, owner_version = owner.name, owner.version
            for name in _bundles_of(owner):
                profile.set_bundle_enabled(name, False)
            write_project(profile, project)
            for step in (environment.lock, environment.build):
                code, out = await asyncio.to_thread(step, profile)
                if code != 0:
                    return _rejected("install", txn, error=out[-4000:])
            profile.activate_site()
            report, failures = await _preflight(profile, baseline, preflight)
            if failures:
                return _rejected("preflight", txn, errors=failures, preflight=_compact(report or {}))
            return _saved(txn, report, dist=owner_name, version=owner_version)
        except BaseException:
            txn.rollback()
            raise


async def set_bundle_enabled(
    profile: Profile,
    bundle: str,
    enabled: bool,
    *,
    baseline: list[dict[str, Any]] | None = None,
    preflight: bool = True,
) -> dict[str, Any]:
    async with _locked(profile):
        known = {b["bundle"] for b in profile.installed_bundles()}
        if enabled and bundle not in known:
            return {"application": "rejected", "error": f"bundle {bundle!r} is not installed"}
        txn = _Transaction(profile)
        try:
            changed = profile.set_bundle_enabled(bundle, enabled)
        except ConfigError as exc:
            return {"application": "rejected", "error": str(exc)}
        if not changed:
            return {"application": "unchanged", "bundle": bundle, "enabled": enabled}
        report, failures = await _preflight(profile, baseline, preflight)
        if failures:
            return _rejected("preflight", txn, errors=failures, preflight=_compact(report or {}), bundle=bundle)
        return _saved(txn, report, bundle=bundle, enabled=enabled)


async def set_entry_enabled(
    profile: Profile,
    entry_id: str,
    enabled: bool,
    *,
    baseline: list[dict[str, Any]] | None = None,
    preflight: bool = True,
) -> dict[str, Any]:
    async with _locked(profile):
        if find(profile.compose().tree, entry_id) is None:
            return {"application": "rejected", "error": f"no entry {entry_id!r} in profile {profile.name!r}"}
        txn = _Transaction(profile)
        profile.set_entry_disabled(entry_id, not enabled)
        report, failures = await _preflight(profile, baseline, preflight)
        if failures:
            return _rejected("preflight", txn, errors=failures, preflight=_compact(report or {}), entry=entry_id)
        return _saved(txn, report, entry=entry_id, enabled=enabled)


async def set_entry_config(
    profile: Profile,
    entry_id: str,
    config: dict[str, Any],
    *,
    merge: bool = True,
    baseline: list[dict[str, Any]] | None = None,
    preflight: bool = True,
) -> dict[str, Any]:
    """Patch an entry's ``config`` in the profile patch (see :meth:`Profile.set_entry_config`)."""
    async with _locked(profile):
        if find(profile.compose().tree, entry_id) is None:
            return {"application": "rejected", "error": f"no entry {entry_id!r} in profile {profile.name!r}"}
        txn = _Transaction(profile)
        profile.set_entry_config(entry_id, config, merge=merge)
        report, failures = await _preflight(profile, baseline, preflight)
        if failures:
            return _rejected("preflight", txn, errors=failures, preflight=_compact(report or {}), entry=entry_id)
        return _saved(txn, report, entry=entry_id)
