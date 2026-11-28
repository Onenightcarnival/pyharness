from __future__ import annotations

import asyncio
import contextlib
import copy
import hashlib
import importlib
import os
import sys
import sysconfig
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path
from typing import Any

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

ENV_READY = ".pyxis-harness-ready"  # marker of a completely built environment
_ACTIVE: dict[str, str] = {}  # profile directory -> its entry on ``sys.path``


def harness_home(home: str | os.PathLike[str] | None = None) -> Path:
    raw = home or os.environ.get("PYH_HOME") or "~/.pyharness"
    return Path(raw).expanduser().resolve()


@dataclass
class ComposeResult:
    tree: Tree
    warnings: list[str]
    layers: list[tuple[str, list[PatchOp]]]
    bundles: list[BundleInfo]


class Profile:
    def __init__(self, name: str = "web", home: str | os.PathLike[str] | None = None) -> None:
        if not name or "/" in name or name.startswith("."):
            raise ConfigError(f"invalid profile name {name!r}")
        self.name = name
        self.home = harness_home(home)
        self.dir = self.home / "profiles" / name
        self.manifest_path = self.dir / "profile.yaml"
        self.patch_path = self.dir / "harness.patch.yaml"
        self.home_patch_path = self.home / "harness.patch.yaml"
        self.project_path = self.dir / "pyproject.toml"
        self.lock_path = self.dir / "uv.lock"
        self.wheels = self.dir / "wheels"
        self.envs = self.dir / "envs"
        self.site = self.dir / "site"  # written by earlier versions; read until it is migrated
        self.data = self.dir / "data"
        self.runtime = self.dir / "runtime"
        self.lkg = self.runtime / "last-known-good"
        self.credentials_path = self.dir / "credentials.yaml"
        self.documents = Path.home() / "Documents" / "pyharness" / name

    @property
    def credentials(self) -> CredentialStore:
        return CredentialStore(self.credentials_path)

    # ------------------------------------------------------------------ creation
    def exists(self) -> bool:
        return self.manifest_path.exists()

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
        site = {ep.name for dist in self.site_distributions() for ep in dist.entry_points if ep.group == BUNDLE_GROUP}
        return sorted(name for name in bundle_entry_points() if name not in site and name not in RETIRED)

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
    def env_key(self, lock: str | None = None) -> str | None:
        """Name of the environment of a lock (default: ``uv.lock``) under this interpreter; ``None`` without a lock."""
        if lock is None:
            if not self.lock_path.exists():
                return None
            lock = self.lock_path.read_text(encoding="utf-8")
        tag = f"{sys.version_info.major}.{sys.version_info.minor}"
        return hashlib.sha256(f"{tag}\n{lock}".encode()).hexdigest()[:16]

    def site_packages(self) -> Path | None:
        """
        Directory of the packages installed into the profile.

        | profile                                   | directory                                    |
        |-------------------------------------------|----------------------------------------------|
        | ``uv.lock`` with a built environment      | ``envs/<env_key>/…/site-packages``           |
        | ``uv.lock`` without a built environment   | ``None``                                     |
        | no ``pyproject.toml``, a ``site/``        | ``site/``                                    |
        | neither                                   | ``None``                                     |
        """
        key = self.env_key()
        if key is not None:
            env = self.envs / key
            if not (env / ENV_READY).exists():
                return None
            return Path(sysconfig.get_path("purelib", vars={"base": str(env), "platbase": str(env)}))
        if not self.project_path.exists() and self.site.is_dir():
            return self.site
        return None

    def activate_site(self) -> None:
        """Put :meth:`site_packages` last on ``sys.path``, in place of the directory this profile put there before."""
        target = self.site_packages()
        current = str(target) if target is not None else None
        previous = _ACTIVE.get(str(self.dir))
        if previous != current:
            if previous in sys.path:
                sys.path.remove(previous)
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
        A bundle shipped with the harness stays on: disabling it raises :class:`ConfigError`.
        """
        if not enabled and bundle in self.shipped_bundles():
            raise ConfigError(f"bundle {bundle!r} ships with the harness and cannot be disabled")
        data = self.manifest()
        bundles = [str(b) for b in data.get("bundles", [])]
        if enabled == (bundle in bundles):
            return False
        if enabled:
            bundles.append(bundle)
        else:
            bundles.remove(bundle)
        data["bundles"] = bundles
        self.save_manifest(data)
        return True

    def site_distributions(self) -> list[metadata.Distribution]:
        """Distributions of :meth:`site_packages`."""
        site = self.site_packages()
        return list(metadata.distributions(path=[str(site)])) if site is not None else []

    def installed_bundles(self) -> list[dict[str, Any]]:
        """
        Bundles of the profile's packages and of the harness environment: ``enabled``, ``installed`` (``profile`` /
        ``environment``), ``title``, ``description``. Retired names are left out.
        """
        enabled = set(self.bundles())
        out = []
        seen: set[str] = set()
        for dist in self.site_distributions():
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
                            **self.bundle_meta(ep.name),
                        }
                    )
        for ep in metadata.entry_points(group=BUNDLE_GROUP):
            if ep.name in seen or ep.name in RETIRED:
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
                    **self.bundle_meta(ep.name),
                }
            )
        return out

    # ------------------------------------------------------------------ snapshots
    def _state_files(self) -> list[Path]:
        return [self.manifest_path, self.patch_path, self.project_path, self.lock_path]

    def read_state(self) -> dict[str, str | None]:
        return {str(p): (p.read_text(encoding="utf-8") if p.exists() else None) for p in self._state_files()}

    def write_state(self, state: dict[str, str | None]) -> None:
        for raw_path, text in state.items():
            path = Path(raw_path)
            if text is None:
                with contextlib.suppress(FileNotFoundError):
                    path.unlink()
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")

    def save_last_known_good(self, state: dict[str, str | None] | None = None) -> None:
        """
        Save ``state`` as last-known-good; default: the current files. Files outside ``state`` keep their saved copy.

        The worker passes the state it read before composing.
        """
        state = state if state is not None else self.read_state()
        self.lkg.mkdir(parents=True, exist_ok=True)
        for raw_path, text in state.items():
            target = self.lkg / Path(raw_path).name
            if text is None:
                target.unlink(missing_ok=True)
            else:
                target.write_text(text, encoding="utf-8")

    def last_known_good(self) -> dict[str, str | None] | None:
        if not self.lkg.exists():
            return None
        out: dict[str, str | None] = {}
        for path in self._state_files():
            saved = self.lkg / path.name
            out[str(path)] = saved.read_text(encoding="utf-8") if saved.exists() else None
        return out

    def restore_last_known_good(self) -> bool:
        """Restore last-known-good; returns ``False`` when the files already match."""
        saved = self.last_known_good()
        if saved is None or saved == self.read_state():
            return False
        self.write_state(saved)
        return True

    @contextlib.contextmanager
    def lock(self) -> Iterator[None]:
        """Exclusive cross-process lock on the profile (``flock``; no-op without ``fcntl``)."""
        self.runtime.mkdir(parents=True, exist_ok=True)
        lock_path = self.runtime / "profile.lock"
        with lock_path.open("w") as fh:
            if fcntl is not None:
                fcntl.flock(fh, fcntl.LOCK_EX)
            yield

    @contextlib.asynccontextmanager
    async def alock(self, poll: float = 0.1) -> AsyncIterator[None]:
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
