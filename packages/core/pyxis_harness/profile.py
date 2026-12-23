from __future__ import annotations

import asyncio
import contextlib
import copy
import importlib
import os
import sys
import sysconfig
from collections.abc import AsyncGenerator
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path
from typing import Any

from pyxis_harness_launcher import ProfileDir, harness_home, normalize, read_project

from .config import (
    ConfigError,
    PatchOp,
    Tree,
    compose,
    deep_merge,
    dump_yaml,
    load_yaml,
    parse_ops,
    tree_to_data,
    write_yaml,
)
from .credentials import CredentialStore
from .plugin import BUNDLE_GROUP, BundleInfo, bundle_entry_points, load_bundle
from .resources import package_toml

try:
    import fcntl
except ImportError:  # pragma: no cover - POSIX only
    fcntl = None

PATCH_HEADER = "# Patch operations addressed by entry id. Managed by PyxisHarness; comments are not preserved.\n"

TEMPLATES: dict[str, dict[str, Any]] = package_toml(__file__)["profile"]["TEMPLATES"]  # name -> title, bundles
RETIRED: dict[str, dict[str, list[dict[str, Any]]]] = package_toml(__file__)["profile"]["RETIRED"]

_ACTIVE: dict[str, str] = {}  # profile directory -> its entry on ``sys.path``

__all__ = ["RETIRED", "TEMPLATES", "ComposeResult", "Profile", "harness_home"]


@dataclass
class ComposeResult:
    tree: Tree
    warnings: list[str]
    layers: list[tuple[str, list[PatchOp]]]
    bundles: list[BundleInfo]


def _origin(source: dict[str, Any]) -> str:
    if "index" in source:
        return f"index:{source['index']}"
    return "directory" if "path" in source else "default"


class Profile(ProfileDir):
    def __init__(self, name: str = "web", home: str | os.PathLike[str] | None = None) -> None:
        if not name or "/" in name or name.startswith("."):
            raise ConfigError(f"invalid profile name {name!r}")
        super().__init__(name, home)

    @property
    def credentials(self) -> CredentialStore:
        return CredentialStore(self.credentials_path)

    # ------------------------------------------------------------------ creation
    @classmethod
    def init(
        cls, name: str = "web", template: str | None = None, home: str | None = None, *, force: bool = False
    ) -> Profile:
        profile = cls(name, home)
        if profile.exists() and not force:
            return profile
        tpl = TEMPLATES.get(template or name) or TEMPLATES["web"]
        for path in (profile.data, profile.runtime):
            path.mkdir(parents=True, exist_ok=True)
        write_yaml(profile.manifest_path, {"title": tpl["title"], "bundles": list(tpl["bundles"])})
        if not profile.patch_path.exists() or force:
            profile.save_patch(copy.deepcopy(tpl.get("patch", [])))
        return profile

    def require(self) -> Profile:
        if not self.exists():
            raise ConfigError(
                f"profile {self.name!r} does not exist under {self.home}; create: `pyh init --profile {self.name}`"
            )
        return self

    # ------------------------------------------------------------------ manifest
    def manifest(self) -> dict[str, Any]:
        data = load_yaml(self.manifest_path, default={}) or {}
        if not isinstance(data, dict):
            raise ConfigError(f"{self.manifest_path} must be a mapping")
        data.setdefault("bundles", [])
        return data

    def save_manifest(self, data: dict[str, Any]) -> None:
        write_yaml(self.manifest_path, data)

    def bundles(self) -> list[str]:
        """Enabled bundles in composition order: the manifest's ``bundles`` without the retired names."""
        return [str(b) for b in self.manifest().get("bundles", []) if str(b) not in RETIRED]

    def retired_ops(self) -> list[dict[str, Any]]:
        """Patch that stands for the retired bundle names of the manifest (``RETIRED``)."""
        data = self.manifest()
        ops: list[dict[str, Any]] = []
        for key in ("bundles", "disabled"):
            state = "enabled" if key == "bundles" else "disabled"
            for name in data.get(key, []):
                ops.extend(copy.deepcopy(RETIRED.get(str(name), {}).get(state, [])))
        return ops

    def shipped_bundles(self) -> list[str]:
        """Bundles of the environment the harness is installed in: not uninstalled, not switched off."""
        self.activate_site()
        own = {ep.name for dist in self.package_distributions() for ep in dist.entry_points if ep.group == BUNDLE_GROUP}
        return sorted(name for name in bundle_entry_points() if name not in own and name not in RETIRED)

    def bundle_meta(self, name: str) -> dict[str, Any]:
        try:
            info = load_bundle(name)
        except Exception as exc:  # noqa: BLE001
            return {"title": name, "description": "", "error": f"{type(exc).__name__}: {exc}"}
        return {"title": info.title, "description": info.description}

    def patch_ops_raw(self) -> list[dict[str, Any]]:
        data = load_yaml(self.patch_path, default=[]) or []
        if not isinstance(data, list):
            raise ConfigError(f"{self.patch_path} must be a YAML list")
        return data

    def save_patch(self, ops: list[dict[str, Any]]) -> None:
        write_yaml(self.patch_path, ops, header=PATCH_HEADER)

    # ------------------------------------------------------------------ environment
    def activate_site(self) -> None:
        """
        Make the profile's packages importable in this process.

        | this interpreter                              | effect                                                       |
        |-----------------------------------------------|--------------------------------------------------------------|
        | the one of the profile's environment          | none: they are its own packages                              |
        | another (a pending change, a test, embedding) | :meth:`site_packages` last on ``sys.path``, in place of the  |
        |                                               | directory this profile put there before; the modules         |
        |                                               | imported from that directory are forgotten                   |
        """
        target = self.site_packages()
        if target is not None and target.resolve() == Path(sysconfig.get_path("purelib")).resolve():
            target = None
        current = str(target) if target is not None else None
        previous = _ACTIVE.get(str(self.dir))
        if previous != current:
            if previous in sys.path:
                sys.path.remove(previous)
            if previous is not None:  # modules imported from the directory left behind: it may be deleted
                stale = previous + os.sep
                for name, module in list(sys.modules.items()):
                    if (getattr(module, "__file__", None) or "").startswith(stale):
                        del sys.modules[name]
            if current is None:
                _ACTIVE.pop(str(self.dir), None)
            else:
                _ACTIVE[str(self.dir)] = current
        if current is not None and current not in sys.path:
            sys.path.append(current)
        importlib.invalidate_caches()

    def variables(self, cwd: str | None = None) -> dict[str, str]:
        return {
            "profile": self.name,
            "profile_dir": str(self.dir),
            "home": str(self.home),
            "data_dir": str(self.data),
            "runtime_dir": str(self.runtime),
            "cwd": cwd or os.environ.get("PYH_CWD") or str(Path.cwd()),
        }

    # ------------------------------------------------------------------ composition
    def layers(
        self, extra_patches: list[Path] | None = None
    ) -> tuple[list[tuple[str, list[PatchOp]]], list[BundleInfo]]:
        layers: list[tuple[str, list[PatchOp]]] = []
        infos: list[BundleInfo] = []
        for bundle in self.bundles():
            info = load_bundle(bundle)
            infos.append(info)
            layers.append((f"bundle:{bundle}", info.ops))
        retired = self.retired_ops()
        if retired:
            layers.append(("retired-bundles", parse_ops(retired, str(self.manifest_path))))
        layers.append(("profile-patch", parse_ops(self.patch_ops_raw(), str(self.patch_path))))
        layers.append(("home-patch", parse_ops(load_yaml(self.home_patch_path, default=[]), str(self.home_patch_path))))
        layers.extend(
            (f"patch:{path}", parse_ops(load_yaml(Path(path), default=[]), str(path))) for path in extra_patches or []
        )
        return layers, infos

    def compose(self, extra_patches: list[Path] | None = None) -> ComposeResult:
        self.activate_site()
        layers, infos = self.layers(extra_patches)
        tree, warnings = compose(layers)
        return ComposeResult(tree=tree, warnings=warnings, layers=layers, bundles=infos)

    # ------------------------------------------------------------------ mutations
    def set_entry_disabled(self, entry_id: str, disabled: bool) -> None:
        ops = self.patch_ops_raw()
        for op in reversed(ops):
            if isinstance(op, dict) and op.get("id") == entry_id and not op.get("remove"):
                op["disabled"] = disabled
                break
        else:
            ops.append({"id": entry_id, "disabled": disabled})
        self.save_patch(ops)

    def set_entry_config(self, entry_id: str, config: dict[str, Any], *, merge: bool = True) -> None:
        """
        Patch an entry's ``config`` in the profile patch.

        The entry's last op is reused: with ``merge`` the new keys are deep-merged into its
        ``config``; otherwise its ``config`` is replaced. Without an op, ``{id, config, merge}`` is appended.
        """
        ops = self.patch_ops_raw()
        for op in reversed(ops):
            if isinstance(op, dict) and op.get("id") == entry_id and not op.get("remove"):
                existing = op.get("config")
                if merge and isinstance(existing, dict):
                    op["config"] = deep_merge(existing, config)
                else:
                    op["config"] = copy.deepcopy(config)
                    op["merge"] = merge
                break
        else:
            ops.append({"id": entry_id, "config": copy.deepcopy(config), "merge": merge})
        self.save_patch(ops)

    def set_bundle_enabled(self, bundle: str, enabled: bool) -> bool:
        """
        Add ``bundle`` to the manifest's ``bundles`` or take it out; returns whether the manifest changed.

        A bundle shipped with the harness is one of its applications. It stays on: disabling it raises
        :class:`ConfigError`. A profile runs one of them: enabling a second raises too.
        """
        shipped = self.shipped_bundles()
        if not enabled and bundle in shipped:
            raise ConfigError(f"bundle {bundle!r} ships with the harness and cannot be disabled")
        data = self.manifest()
        bundles = [str(b) for b in data.get("bundles", [])]
        if enabled == (bundle in bundles):
            return False
        running = [b for b in bundles if b in shipped]
        if enabled and bundle in shipped and running:
            raise ConfigError(
                f"bundle {bundle!r} is another application of the harness; this profile runs {running[0]!r}. "
                f"A profile of its own: pyh init -p <name> --template {bundle}"
            )
        if enabled:
            bundles.append(bundle)
        else:
            bundles.remove(bundle)
        data["bundles"] = bundles
        self.save_manifest(data)
        return True

    def package_distributions(self) -> list[metadata.Distribution]:
        """
        Distributions of the packages installed into the profile.

        | profile                 | distributions                                              |
        |-------------------------|------------------------------------------------------------|
        | a project               | of its dependencies other than the harness                 |
        | a ``site/``, no project | every one in ``site/``                                     |
        """
        site = self.site_packages()
        if site is None:
            return []
        dists = list(metadata.distributions(path=[str(site)]))
        if not self.project_path.exists():
            return dists
        declared = set(read_project(self).packages())
        return [dist for dist in dists if normalize(dist.metadata["Name"]) in declared]

    def installed_bundles(self) -> list[dict[str, Any]]:
        """
        Bundles of the profile's packages and of the harness: ``enabled``, ``installed`` (``profile`` /
        ``environment``), ``origin``, ``title``, ``description``. Retired names are left out, and so are the
        harness's other applications once the profile runs one of them.

        | ``origin`` of a profile's package | the project declares it with          |
        |-----------------------------------|---------------------------------------|
        | ``index:<name>``                  | that index: a market source           |
        | ``directory``                     | a wheel built from a local directory  |
        | ``default``                       | neither: the indexes uv is configured with |
        """
        enabled = set(self.bundles())
        sources = read_project(self).sources if self.project_path.exists() else {}
        out = []
        seen: set[str] = set()
        for dist in self.package_distributions():
            for ep in dist.entry_points:
                if ep.group == BUNDLE_GROUP and ep.name not in seen:
                    seen.add(ep.name)
                    out.append(
                        {
                            "bundle": ep.name,
                            "dist": dist.name,
                            "version": dist.version,
                            "enabled": ep.name in enabled,
                            "installed": "profile",
                            "origin": _origin(sources.get(normalize(dist.metadata["Name"]), {})),
                            **self.bundle_meta(ep.name),
                        }
                    )
        running = bool(enabled & set(self.shipped_bundles()))
        for ep in metadata.entry_points(group=BUNDLE_GROUP):
            if ep.name in seen or ep.name in RETIRED or (running and ep.name not in enabled):
                continue
            seen.add(ep.name)
            dist = ep.dist
            out.append(
                {
                    "bundle": ep.name,
                    "dist": dist.name if dist else None,
                    "version": dist.version if dist else None,
                    "enabled": ep.name in enabled,
                    "installed": "environment",
                    "origin": None,
                    **self.bundle_meta(ep.name),
                }
            )
        return out

    @contextlib.asynccontextmanager
    async def alock(self, poll: float = 0.1) -> AsyncGenerator[None, None]:
        """:meth:`lock` for async code; waits by polling."""
        self.runtime.mkdir(parents=True, exist_ok=True)
        lock_path = self.runtime / "profile.lock"
        with lock_path.open("w") as fh:
            if fcntl is None:  # pragma: no cover
                yield
                return
            while True:
                try:
                    fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    await asyncio.sleep(poll)
            yield

    def describe(self) -> dict[str, Any]:
        return {"name": self.name, "dir": str(self.dir), "bundles": self.bundles(), "home": str(self.home)}

    def dump(self, extra_patches: list[Path] | None = None) -> str:
        result = self.compose(extra_patches)
        return dump_yaml(tree_to_data(result.tree, with_source=True))
