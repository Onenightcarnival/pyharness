from __future__ import annotations

import json
import os
import re
import sys
import tomllib
from dataclasses import dataclass, field
from importlib import metadata
from pathlib import Path
from typing import Any

from .layout import ProfileDir
from .protocol import KERNEL, KERNEL_SOURCE_ENV

DISTRIBUTION = "pyxis-harness-launcher"
PROJECT_NAME = "pyxis-harness-profile"
PROJECT_HEADER = "# Packages of this profile. Managed by PyxisHarness; comments are not preserved.\n"
REQUIREMENT_NAME = re.compile(r"^\s*([A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?)")


def normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def requirement_name(requirement: str) -> str:
    """Normalized project name of a PEP 508 requirement (``Pyh_Todo>=1`` → ``pyh-todo``)."""
    match = REQUIREMENT_NAME.match(requirement)
    if not match:
        raise ValueError(f"{requirement!r} is not a package requirement")
    return normalize(match.group(1))


@dataclass
class Project:
    """
    Packages of a profile: the profile's ``pyproject.toml``.

    | field          | content                                                                       |
    |----------------|-------------------------------------------------------------------------------|
    | `dependencies` | PEP 508 requirements: the harness (``KERNEL``) and one per installed package  |
    | `sources`      | name → `{"path": …}` (a wheel under the profile, or a checkout: `editable`)   |
    |                | or `{"index": <name>}`: the package comes from that index and from no other   |
    | `indexes`      | index name → URL; used for the packages pinned to it only (`explicit`)        |
    """

    dependencies: list[str] = field(default_factory=list)
    sources: dict[str, dict[str, Any]] = field(default_factory=dict)
    indexes: dict[str, str] = field(default_factory=dict)

    def names(self) -> list[str]:
        return [requirement_name(dep) for dep in self.dependencies]

    def packages(self) -> list[str]:
        """Names of the installed packages: the dependencies other than the harness."""
        return [name for name in self.names() if name != KERNEL]

    def kernel(self) -> str | None:
        """Requirement on the harness; ``None`` when the project does not declare it."""
        return next((dep for dep in self.dependencies if requirement_name(dep) == KERNEL), None)

    def add(
        self,
        requirement: str,
        *,
        path: str | None = None,
        editable: bool = False,
        index_url: str | None = None,
        index_name: str | None = None,
    ) -> None:
        """
        Declare ``requirement`` in place of the package's earlier declaration; the harness stays first.

        ``index_url``: the package is pinned to that index, named ``index_name`` (default: the package's name).
        """
        name = requirement_name(requirement)
        self.remove(name)
        self.dependencies.insert(0, requirement) if name == KERNEL else self.dependencies.append(requirement)
        if path is not None:
            self.sources[name] = {"path": path, "editable": True} if editable else {"path": path}
        elif index_url is not None:
            self.sources[name] = {"index": index_name or name}
            self.indexes[index_name or name] = index_url

    def remove(self, name: str) -> bool:
        name = normalize(name)
        kept = [dep for dep in self.dependencies if requirement_name(dep) != name]
        removed = len(kept) != len(self.dependencies)
        self.dependencies = kept
        self.sources.pop(name, None)
        pinned = {source.get("index") for source in self.sources.values()}
        self.indexes = {index: url for index, url in self.indexes.items() if index in pinned}
        return removed


def parse_project(text: str | None) -> Project:
    data = tomllib.loads(text) if text else {}
    tool = data.get("tool", {}).get("uv", {})
    return Project(
        dependencies=[str(dep) for dep in data.get("project", {}).get("dependencies", [])],
        sources={normalize(name): dict(source) for name, source in tool.get("sources", {}).items()},
        indexes={str(index["name"]): str(index["url"]) for index in tool.get("index", [])},
    )


def read_project(profile: ProfileDir) -> Project:
    path = profile.project_path
    return parse_project(path.read_text(encoding="utf-8") if path.exists() else None)


def render_project(project: Project) -> str:
    quote = json.dumps
    lines = [
        "[project]",
        f"name = {quote(PROJECT_NAME)}",
        'version = "0"',
        f'requires-python = "=={sys.version_info.major}.{sys.version_info.minor}.*"',
        "dependencies = [",
        *(f"    {quote(dep, ensure_ascii=False)}," for dep in project.dependencies),
        "]",
        "",
        "[tool.uv]",
        "package = false",
    ]
    for name, url in sorted(project.indexes.items()):
        lines += ["", "[[tool.uv.index]]", f"name = {quote(name)}", f"url = {quote(url)}", "explicit = true"]
    if project.sources:
        lines += ["", "[tool.uv.sources]"]
        for name, source in sorted(project.sources.items()):
            pairs = ", ".join(f"{key} = {quote(value, ensure_ascii=False)}" for key, value in sorted(source.items()))
            lines.append(f"{quote(name)} = {{ {pairs} }}")
    return PROJECT_HEADER + "\n".join(lines) + "\n"


def write_project(profile: ProfileDir, project: Project) -> None:
    """Write the profile's ``pyproject.toml``; a project without the harness gets :func:`declare_kernel` first."""
    declare_kernel(project)
    profile.dir.mkdir(parents=True, exist_ok=True)
    profile.project_path.write_text(render_project(project), encoding="utf-8")


# ---------------------------------------------------------------------- the harness as a dependency
def launcher_version() -> str:
    return metadata.version(DISTRIBUTION)


def kernel_source() -> Path | None:
    """
    Checkout the harness is installed from, in place of the index.

    | order | source                                                                                   |
    |-------|------------------------------------------------------------------------------------------|
    | 1     | ``PYH_KERNEL_SOURCE``: the checkout's root                                               |
    | 2     | the checkout this package runs from: an editable install with ``packages/meta`` beside it |
    | 3     | none: the index                                                                          |
    """
    raw = os.environ.get(KERNEL_SOURCE_ENV)
    if raw:
        return Path(raw).expanduser().resolve() / "packages" / "meta"
    try:
        direct = json.loads(metadata.distribution(DISTRIBUTION).read_text("direct_url.json") or "{}")
    except (metadata.PackageNotFoundError, json.JSONDecodeError):
        return None
    if not direct.get("dir_info", {}).get("editable"):
        return None
    meta = Path(__file__).resolve().parents[2] / "meta"
    return meta if (meta / "pyproject.toml").exists() else None


def declare_kernel(project: Project, *, version: str | None = None, force: bool = False) -> bool:
    """
    Declare the harness in ``project``; returns whether the project changed.

    | :func:`kernel_source` | requirement                                             |
    |-----------------------|---------------------------------------------------------|
    | a checkout            | ``pyxis-harness``, editable from the checkout           |
    | none                  | ``pyxis-harness==<version>``; default: this package's   |
    """
    if project.kernel() is not None and not force:
        return False
    before = (project.kernel(), project.sources.get(KERNEL))
    source = kernel_source()
    if source is not None and version is None:
        project.add(KERNEL, path=str(source), editable=True)
    else:
        project.add(f"{KERNEL}=={version or launcher_version()}")
    return before != (project.kernel(), project.sources.get(KERNEL))
