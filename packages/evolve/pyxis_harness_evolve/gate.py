from __future__ import annotations

import re
import tomllib
from typing import Any, Protocol

import yaml
from packaging.requirements import InvalidRequirement, Requirement
from packaging.utils import canonicalize_name
from packaging.version import InvalidVersion, Version as PackageVersion

import pyxis_harness
from pyxis_harness import BUNDLE_GROUP

from .model import LIMITS, SKILL_TEMPLATE_DESCRIPTION, Actor, Check, Files, Kind, dist_name, valid_id

FRONTMATTER = re.compile(r"^\ufeff?---\s*\r?\n([\s\S]*?)\r?\n---\s*(?:\r?\n|$)")
HARNESS = "pyxis-harness-core"
HARNESS_FAMILY = "pyxis-harness"  # distributions that come with the harness
BUILD_BACKEND = "hatchling.build"  # the plugin templates' build backend
BUILD_REQUIRES = {"hatchling"}


class Gate(Protocol):
    """The two switches of the gate; the entry config carries them."""

    skill_approval: bool
    plugin_approval: bool


def _failed(detail: str) -> Check:
    return Check(check="format", outcome="failed", detail=detail)


def _text(files: Files, path: str) -> str | None:
    file = files.get(path)
    if file is None:
        return None
    try:
        return file.content.decode("utf-8")
    except UnicodeDecodeError:
        return None


def frontmatter(text: str) -> dict[str, Any]:
    """The mapping in a skill file's leading ``---`` block; empty without one; ``ValueError`` when it is not YAML."""
    match = FRONTMATTER.match(text)
    if match is None:
        return {}
    try:
        data = yaml.safe_load(match.group(1))
    except yaml.YAMLError:
        raise ValueError("frontmatter is not YAML; quote a value that contains a colon and a space") from None
    return data if isinstance(data, dict) else {}


def skill_format(object_id: str, files: Files) -> Check:
    text = _text(files, "SKILL.md")
    if text is None:
        return _failed("SKILL.md is missing or is not UTF-8 text")
    try:
        fields = frontmatter(text)
    except ValueError as exc:
        return _failed(str(exc))
    description = fields.get("description")
    if fields.get("name") != object_id:
        return _failed(f'frontmatter name must be "{object_id}"')
    if not isinstance(description, str) or not description.strip():
        return _failed("frontmatter description is missing")
    if description.strip() == SKILL_TEMPLATE_DESCRIPTION:
        return _failed("frontmatter description is still the template text")
    if len(description) > LIMITS["DESCRIPTION_CHARS"]:
        return _failed(f"frontmatter description exceeds {LIMITS['DESCRIPTION_CHARS']} characters")
    return Check(check="format", outcome="passed")


def pyproject(files: Files) -> dict[str, Any] | None:
    """Parsed ``pyproject.toml`` of a plugin's content; ``None`` when absent or not TOML."""
    text = _text(files, "pyproject.toml")
    if text is None:
        return None
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return None


def _table(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def package_version(files: Files) -> str | None:
    """``project.version`` of a plugin's content when it is a PEP 440 version."""
    version = _table(_table(pyproject(files)).get("project")).get("version")
    try:
        return str(PackageVersion(version)) if isinstance(version, str) else None
    except InvalidVersion:
        return None


def requirements(files: Files) -> list[Requirement | str]:
    """``project.dependencies`` of a plugin's content; a line that is no requirement stays text."""
    listed = _table(_table(pyproject(files)).get("project")).get("dependencies")
    out: list[Requirement | str] = []
    for line in listed if isinstance(listed, list) else []:
        try:
            out.append(Requirement(str(line)))
        except InvalidRequirement:
            out.append(str(line))
    return out


def plugin_format(name: str, files: Files, floor: str | None) -> Check:
    """
    Structural check of a plugin's content.

    | part                    | holds when                                                         |
    |-------------------------|--------------------------------------------------------------------|
    | `pyproject.toml`        | present, TOML                                                      |
    | `project.name`          | ``name``                                                           |
    | `project.version`       | static, PEP 440, greater than ``floor``                            |
    | bundle entry point      | ``[project.entry-points."pyxis_harness.bundles"]`` has an entry    |
    | `project.dependencies`  | names ``pyxis-harness-core`` with a range admitting this harness   |
    """
    data = pyproject(files)
    if data is None:
        return _failed("pyproject.toml is missing or is not TOML")
    project = _table(data.get("project"))
    if canonicalize_name(str(project.get("name") or "")) != canonicalize_name(name):
        return _failed(f'project.name must be "{name}"')
    version = package_version(files)
    if version is None:
        return _failed("project.version is not a static PEP 440 version")
    if floor is not None and PackageVersion(version) <= PackageVersion(floor):
        return _failed(f"project.version must be greater than {floor}")
    if not _table(_table(project.get("entry-points")).get(BUNDLE_GROUP)):
        return _failed(f'[project.entry-points."{BUNDLE_GROUP}"] has no entry')
    harness = next((r for r in requirements(files) if isinstance(r, Requirement) and r.name == HARNESS), None)
    if harness is None:
        return _failed(f"project.dependencies must name {HARNESS}")
    if not harness.specifier.contains(pyxis_harness.__version__, prereleases=True):
        return _failed(f"the {HARNESS} requirement does not admit this harness ({pyxis_harness.__version__})")
    return Check(check="format", outcome="passed")


def format_check(
    kind: Kind, object_id: str, files: Files, *, floor: str | None = None, name: str | None = None
) -> Check:
    """
    Structural check of a submitted content.

    ``floor``: highest ``project.version`` among the plugin's versions. ``name``: distribution name the plugin
    carries; by default the one that follows from its id.
    """
    if not valid_id(object_id):
        return _failed("id must be lowercase letters and digits, in groups joined by single hyphens")
    if kind == "skill":
        return skill_format(object_id, files)
    return plugin_format(name or dist_name(object_id), files, floor)


def _has_key(value: object, name: str) -> bool:
    return isinstance(value, dict) and (name in value or any(_has_key(child, name) for child in value.values()))


def runs_build_code(files: Files) -> bool:
    """Installing the content runs code beyond the template's build: another backend, a build script or a hook."""
    data = _table(pyproject(files))
    build = _table(data.get("build-system"))
    listed = build.get("requires")
    requires = set()
    for line in listed if isinstance(listed, list) else [""]:
        try:
            requires.add(canonicalize_name(Requirement(str(line)).name))
        except InvalidRequirement:
            requires.add(str(line))
    return (
        "setup.py" in files
        or "hatch_build.py" in files
        or build.get("build-backend") != BUILD_BACKEND
        or "backend-path" in build
        or requires != BUILD_REQUIRES
        or _has_key(_table(data.get("tool")).get("hatch"), "hooks")
    )


def third_party(files: Files | None) -> set[str]:
    """Names of the distributions a plugin's content depends on, the harness's own aside."""
    names = {
        canonicalize_name(r.name) if isinstance(r, Requirement) else r.strip().lower()
        for r in requirements(files or {})
    }
    return {name for name in names if not name.startswith(HARNESS_FAMILY)}


def needs_approval(gate: Gate, kind: Kind, actor: Actor, files: Files, previous: Files | None) -> bool:
    """
    Whether a change waits for the user.

    | case                                                                      | waits            |
    |---------------------------------------------------------------------------|------------------|
    | the user's own action                                                     | no               |
    | a plugin whose installation runs build code (:func:`runs_build_code`)     | yes              |
    | a plugin that depends on a distribution ``previous`` did not              | yes              |
    | otherwise                                                                 | the kind's switch |
    """
    if actor == "user":
        return False
    if kind == "plugin" and (runs_build_code(files) or third_party(files) - third_party(previous)):
        return True
    return gate.skill_approval if kind == "skill" else gate.plugin_approval
