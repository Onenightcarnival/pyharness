"""Release invariants: one shared version, exact pins between the distributions; complete metadata."""

from __future__ import annotations

import ast
import importlib.util
import json
import subprocess
import tomllib
from pathlib import Path

import yaml

import pyxis_harness
import pyxis_harness_bun
from pyxis_harness.plugin import PLUGIN_GROUP, load_bundle

ROOT = Path(__file__).resolve().parents[1]
PROJECTS = {
    path.parent.name: tomllib.loads(path.read_text())["project"]
    for path in sorted((ROOT / "packages").glob("*/pyproject.toml"))
}
NAMES = {project["name"] for project in PROJECTS.values()}
HATCH = {
    directory: tomllib.loads((ROOT / "packages" / directory / "pyproject.toml").read_text())["tool"]["hatch"]
    for directory in PROJECTS
}
MODULES = {directory: HATCH[directory]["build"]["targets"]["wheel"].get("packages") or [] for directory in PROJECTS}
PLUGIN_OWNER = {
    plugin: project["name"]
    for project in PROJECTS.values()
    for plugin in project.get("entry-points", {}).get("pyxis_harness.plugins", {})
}
MODULE_OWNER = {module: PROJECTS[directory]["name"] for directory, modules in MODULES.items() for module in modules}
DIRECTORY = {project["name"]: directory for directory, project in PROJECTS.items()}


def declared(directory: str) -> set[str]:
    """Distributions of the workspace that ``directory`` names as dependencies."""
    return {r.split("==")[0].split("[")[0] for r in PROJECTS[directory]["dependencies"]} & NAMES


def installed_with(directory: str) -> set[str]:
    """Distributions of the workspace that installing ``directory`` brings: itself and its dependency closure."""
    seen = {PROJECTS[directory]["name"]}
    queue = [directory]
    while queue:
        for name in declared(queue.pop()) - seen:
            seen.add(name)
            queue.append(DIRECTORY[name])
    return seen


def imports(path: Path) -> set[str]:
    """Top-level names of the imports of ``path``; one inside ``try`` counts like any other."""
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module.split(".")[0])
    return names


def script(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def set_version():
    return script("set_version")


def test_dependency_lists_are_written_one_requirement_per_line():
    formatter = script("format_pyproject")
    listing = ["git", "ls-files", "*pyproject.toml"]
    tracked = subprocess.run(listing, cwd=ROOT, capture_output=True, text=True, check=False)
    assert {path.relative_to(ROOT).as_posix() for path in formatter.pyprojects()} >= set(tracked.stdout.split())
    for path in formatter.pyprojects():
        text = path.read_text(encoding="utf-8")
        assert formatter.formatted(text) == text, f"{path}: run uv run python scripts/format_pyproject.py"
    one_line = 'dependencies = ["a>=1", "b"]\n'
    assert formatter.formatted(f"[project]\n{one_line}") == '[project]\ndependencies = [\n    "a>=1",\n    "b",\n]\n'
    assert formatter.formatted(f"[dependency-groups]\ndev = []\n[tool.x]\n{one_line}") == (
        f"[dependency-groups]\ndev = []\n[tool.x]\n{one_line}"
    )


def test_the_distributions_share_the_kernel_version_except_those_with_their_own():
    root = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    own = set_version().OWN
    assert own == {"pyxis-harness-bun": "bun"} and all(PROJECTS[d]["name"] == name for name, d in own.items())
    shared = {project["version"] for directory, project in PROJECTS.items() if directory not in own.values()}
    assert shared == {root["version"]} == {pyxis_harness.__version__}
    assert PROJECTS["bun"]["version"] == pyxis_harness_bun.VERSION
    assert set_version().pyprojects() == [
        ROOT / "pyproject.toml",
        *(ROOT / "packages" / directory / "pyproject.toml" for directory in PROJECTS if directory not in own.values()),
    ]


def test_distributions_pin_each_other_exactly():
    for directory, project in PROJECTS.items():
        for requirement in project["dependencies"]:
            name = requirement.split("==")[0].split("[")[0]
            if name in NAMES:
                version = PROJECTS[DIRECTORY[name]]["version"]
                assert requirement == f"{name}=={version}", f"{directory}: {requirement}"


def test_the_entry_distribution_installs_every_plugin_and_mounts_them():
    entry = PROJECTS["meta"]
    others = {project["name"] for directory, project in PROJECTS.items() if directory != "meta"}
    assert entry["name"] == "pyxis-harness"
    assert {requirement.split("==")[0] for requirement in entry["dependencies"]} == others
    assert entry["entry-points"]["pyxis_harness.bundles"] == {"base": "pyxis_harness_bundle_base:BUNDLE"}
    # Every plugin of the workspace is mounted by the base bundle.
    plugins = {name for project in PROJECTS.values() for name in project.get("entry-points", {}).get(PLUGIN_GROUP, {})}
    mounted = {op.name for op in load_bundle("base").ops}
    assert plugins - mounted == {
        "pyxis-harness-checkpoint-postgres",  # the alternative to checkpoint-sqlite
        "pyxis-harness-acp-client",  # the alternative to agent: sessions and runs by an ACP agent
        "pyxis-harness-acp-config",  # with it in the acp bundle: configuration given to the engines
        "pyxis-harness-models",  # the model registry without an engine: the acp bundle's `llm`
        "pyxis-harness-mcp-servers",  # MCP servers as data, without the tools: the acp bundle's `mcp`
        "pyxis-harness-workspaces",  # workspaces and their files, without the backends: the acp bundle's `workspace`
        "pyxis-harness-acp-server",  # the harness's own loop as that ACP agent
    }


def test_distributions_carry_their_metadata():
    for directory, project in PROJECTS.items():
        assert project["readme"] == "AGENTS.md" and project["license"] == "MIT", directory
        assert project["authors"] and project["classifiers"] and project["keywords"], directory
        assert {"Homepage", "Repository", "Issues", "Documentation"} <= set(project["urls"]), directory
        assert HATCH[directory]["build"]["targets"]["sdist"]["force-include"] == {"../../LICENSE": "LICENSE"}, directory


def test_set_version_rewrites_the_version_and_the_pins():
    text = (ROOT / "packages" / "deepagents" / "pyproject.toml").read_text()
    out = set_version().versioned(text, "0.2.0rc1")
    project = tomllib.loads(out)["project"]
    assert project["version"] == "0.2.0rc1" and "pyxis-harness-core==0.2.0rc1" in project["dependencies"]
    # A distribution with a version of its own: the pins on it stay.
    entry = (ROOT / "packages" / "meta" / "pyproject.toml").read_text()
    pinned = tomllib.loads(set_version().versioned(entry, "0.2.0rc1"))["project"]
    assert (
        pinned["version"] == "0.2.0rc1" and f"pyxis-harness-bun=={pyxis_harness_bun.VERSION}" in pinned["dependencies"]
    )
    assert [d for d in project["dependencies"] if not d.startswith("pyxis-harness")] == [
        d for d in tomllib.loads(text)["project"]["dependencies"] if not d.startswith("pyxis-harness")
    ]


def test_the_desktop_shell_states_the_same_version():
    semver = set_version().semver
    assert [semver(v) for v in ("0.1.1", "0.2", "0.1.1rc1", "0.1.1a2", "0.1.1.dev11")] == [
        "0.1.1",
        "0.2.0",
        "0.1.1-rc.1",
        "0.1.1-alpha.2",
        "0.1.1-dev.11",
    ]
    shell = json.loads((ROOT / "desktop" / "package.json").read_text(encoding="utf-8"))
    assert shell["version"] == semver(PROJECTS["core"]["version"])
    assert set_version().DESKTOP_VERSION.search((ROOT / "desktop" / "package.json").read_text(encoding="utf-8"))


def test_a_bundle_installs_every_plugin_it_names():
    for directory in PROJECTS:
        for bundle in (ROOT / "packages" / directory).glob("*/bundle.yaml"):
            named = [op["name"] for op in yaml.safe_load(bundle.read_text()).get("patch") or [] if "name" in op]
            missing = sorted({PLUGIN_OWNER[name] for name in named} - installed_with(directory))
            assert not missing, f"{directory}: bundle.yaml names plugins of {missing}, which it does not depend on"


def test_a_distribution_declares_the_distributions_it_imports():
    for directory, modules in MODULES.items():
        imported: set[str] = set()
        for module in modules:
            for path in (ROOT / "packages" / directory / module).rglob("*.py"):
                imported |= imports(path)
        needed = {MODULE_OWNER[name] for name in imported if name in MODULE_OWNER} - {PROJECTS[directory]["name"]}
        assert needed <= declared(directory), f"{directory}: imports {sorted(needed - declared(directory))} undeclared"


def test_the_entry_distribution_installs_every_distribution():
    assert installed_with("meta") == NAMES
