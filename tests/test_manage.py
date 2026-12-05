"""Bundle installation: the profile as a uv project of the harness and its packages, preflight, rollback, the tool."""

from __future__ import annotations

import json
import shutil
import sys
from importlib import metadata
from pathlib import Path
from textwrap import dedent

import pytest

from pyxis_harness import Harness, Profile, manage
from pyxis_harness.checks import check
from pyxis_harness.preflight import run_preflight
from pyxis_harness_launcher import environment, read_project
from pyxis_harness_plugin_manager import harness_line
from testkit import tools as testtools

HARNESS_LINE = "pyxis-harness-core>=0.1.0,<0.2.0"  # as examples/pyxis-harness-audit declares it


@pytest.fixture
def profile(home):
    return Profile.init("web", home=str(home))


def patch_for(replies):
    return [
        {"id": "scripted", "name": "testkit.scripted", "after": "llm", "config": {"replies": replies}},
        {"id": "llm", "config": {"default": "scripted:test"}},
        {"id": "testtools", "name": "testkit.tools", "after": "tools"},
        {"id": "http", "config": {"serve": False}},
    ]


async def test_install_preflight_boot_and_uninstall(profile, example_bundle, tmp_path):
    result = await manage.install_bundle(profile, example_bundle)
    assert result["application"] == "saved", result
    assert result["bundles"] == ["audit"]
    assert profile.bundles() == ["base", "audit"]
    assert result["preflight"]["ok"] is True

    testtools.RESULTS.clear()
    replies = [{"content": "", "tool_calls": [{"name": "shout", "args": {"text": "a"}, "id": "c1"}]}, {"content": "ok"}]
    async with Harness(profile, patch=patch_for(replies)) as h:
        states = {e["id"]: e["state"] for e in h.loader.snapshot()}
        assert states["audit"] == "active"
        agents = h.get("agents")
        session = await agents.create_session(preset="creator")
        await agents.start_run(session["id"], "go").wait()
        routes = {r["path"] for r in h.get("http").routes()}
        assert "/audit" in routes
    lines = (profile.data / "audit.jsonl").read_text().splitlines()
    assert json.loads(lines[-1])["tool"] == "shout"

    removed = await manage.uninstall_bundle(profile, "audit")
    assert removed["application"] == "saved"
    assert profile.bundles() == ["base"]
    assert not any(d.name == "pyxis-harness-audit" for d in profile.package_distributions())


async def test_sources_with_findings_are_not_installed(profile, example_bundle, tmp_path, monkeypatch):
    monkeypatch.setenv("FORCE_COLOR", "1")  # the findings are plain text whatever the process is told
    flawed = tmp_path / "flawed-audit"
    shutil.copytree(example_bundle, flawed)
    (flawed / "pyxis_harness_audit" / "size.py").write_text(
        "import os\n\n\ndef size(text: str) -> int:\n    return text.missing()\n", encoding="utf-8"
    )
    before = profile.read_state()
    result = await manage.install_bundle(profile, flawed)
    assert (result["application"], result["stage"]) == ("rejected", "checks"), result
    assert [e["stage"] for e in result["errors"]] == ["lint", "types"]  # the format is fine
    assert "F401" in result["errors"][0]["error"] and "size.py:5" in result["errors"][1]["error"]
    assert manage.rejection(result).startswith("rejected at checks\nlint: ") and "\x1b" not in manage.rejection(result)
    assert profile.read_state() == before


async def test_a_plugin_inside_another_project_is_checked_by_itself(example_bundle, tmp_path):
    outer = tmp_path / "outer"
    shutil.copytree(example_bundle, outer / "plugins" / "audit")
    (outer / "pyproject.toml").write_text(
        '[project]\nname = "outer"\nversion = "0"\n\n[tool.ty]\n\n[tool.ruff]\nline-length = 20\n\n'
        '[tool.ruff.lint]\nselect = ["ALL"]\n',
        encoding="utf-8",
    )
    (outer / "outer.py").write_text("import os\n\nx: int = ''\n", encoding="utf-8")
    # Neither the outer project's settings nor its sources take part.
    assert await check(outer / "plugins" / "audit") == {
        "ok": True,
        "format": {"ok": True},
        "lint": {"ok": True},
        "types": {"ok": True},
    }
    assert not (await check(outer))["ok"]


async def test_broken_bundle_is_rejected_and_rolled_back(profile, example_bundle, tmp_path):
    broken = tmp_path / "broken-audit"
    shutil.copytree(example_bundle, broken)
    plugin = broken / "pyxis_harness_audit" / "plugin.py"
    plugin.write_text(
        plugin.read_text().replace('inject = ["tools"]', 'inject = ["tools"]\nraise ImportError("deliberately broken")')
    )
    before = profile.read_state()
    result = await manage.install_bundle(profile, broken)
    assert result["application"] == "rejected", result
    assert result["stage"] == "preflight"
    assert any("deliberately broken" in str(e.get("error")) for e in result["errors"])
    assert profile.read_state() == before
    assert not any(d.name == "pyxis-harness-audit" for d in profile.package_distributions())


async def test_bundle_without_entry_point_is_rejected(profile, tmp_path):
    pkg = tmp_path / "plain"
    (pkg / "plain_pkg").mkdir(parents=True)
    (pkg / "plain_pkg" / "__init__.py").write_text("")
    (pkg / "pyproject.toml").write_text(
        dedent(
            """
            [project]
            name = "plain-pkg"
            version = "0.1.0"
            [build-system]
            requires = ["hatchling"]
            build-backend = "hatchling.build"
            [tool.hatch.build.targets.wheel]
            packages = ["plain_pkg"]
            """
        ).strip()
    )
    result = await manage.install_bundle(profile, pkg)
    assert result["application"] == "rejected"
    assert "pyxis_harness.bundles" in result["error"]
    assert profile.package_distributions() == []


async def test_agent_installs_a_bundle_through_the_tool(profile, example_bundle):
    """plugin_manager on a directory of the profile's plugin sources, through approval."""
    shutil.copytree(example_bundle, profile.documents / "plugins" / "audit")
    replies = [
        {
            "content": "",
            "tool_calls": [
                {
                    "name": "plugin_manager",
                    "args": {"action": "install_bundle", "target": "/plugins/audit"},
                    "id": "pm1",
                }
            ],
        },
        {"content": "installed"},
    ]
    async with Harness(profile, patch=patch_for(replies), supervised=True) as h:
        agents = h.get("agents")
        session = await agents.create_session(preset="creator", mode="workspace-write")
        events = await agents.start_run(session["id"], "install the audit plugin").wait()
        interrupt = next(e for e in events if e["type"] == "interrupt")
        assert interrupt["interrupts"][0]["value"]["action_requests"][0]["name"] == "plugin_manager"
        events = await agents.start_run(session["id"], decisions=[{"type": "approve"}]).wait()
        result = json.loads(next(e for e in events if e["type"] == "tool_result")["content"])
        assert result["application"] == "restart-scheduled", result
        assert events[-1]["restart_pending"] is True
        assert h.lifecycle.exit_code == 75  # turn ended: restart due
        resume = json.loads((profile.runtime / "resume.json").read_text())
        assert resume["resume"] == [session["id"]]
    assert "audit" in profile.bundles()


async def test_install_target_resolves_in_the_session_workspace(profile, example_bundle, tmp_path):
    other = tmp_path / "other"
    shutil.copytree(example_bundle, other / "mine" / "audit")
    install = {"name": "plugin_manager", "args": {"action": "install_bundle", "target": "/mine/audit"}, "id": "pm1"}
    replies = [{"content": "", "tool_calls": [install]}, {"content": "installed"}]
    async with Harness(profile, patch=patch_for(replies), supervised=True) as h:
        agents = h.get("agents")
        session = await agents.create_session(preset="creator", workspace=str(other), mode="workspace-write")
        await agents.start_run(session["id"], "install the audit plugin").wait()
        events = await agents.start_run(session["id"], decisions=[{"type": "approve"}]).wait()
        result = json.loads(next(e for e in events if e["type"] == "tool_result")["content"])
        assert result["application"] == "restart-scheduled", result
    assert "audit" in profile.bundles()


async def test_read_only_actions_need_no_approval(profile):
    replies = [
        {"content": "", "tool_calls": [{"name": "plugin_manager", "args": {"action": "list"}, "id": "l1"}]},
        {"content": "listed"},
    ]
    async with Harness(profile, patch=patch_for(replies)) as h:
        agents = h.get("agents")
        session = await agents.create_session(preset="creator")
        events = await agents.start_run(session["id"], "list plugins").wait()
        assert not any(e["type"] == "interrupt" for e in events)
        preview = next(e for e in events if e["type"] == "tool_result")["content"]  # events carry a 4000-char preview
        assert preview.startswith("{") and '"id": "plugin-manager"' in preview and '"source": "bundle:base"' in preview


def test_install_targets_are_classified():
    assert manage.requirement_name("pyh-todo==0.1.0") == "pyh-todo"
    assert manage.requirement_name("pyh_todo>=1,<2") == "pyh_todo"
    assert manage.requirement_name("/plugins/todo") is None and manage.requirement_name("a b") is None
    assert manage.looks_like_path("./plugins/todo") and manage.looks_like_path("~/x") and manage.looks_like_path("/tmp")
    assert not manage.looks_like_path("pyh-todo") and not manage.looks_like_path("pyh-todo==0.1.0")


async def test_install_package_rejects_a_bad_requirement(profile):
    result = await manage.install_package(profile, "not a requirement")
    assert result["application"] == "rejected" and result["stage"] == "install"
    assert "not a package requirement" in result["error"]


def test_installer_output_is_plain_text():
    code, out = environment.run_uv("--color", "auto", "--version")
    assert code == 0 and out.startswith("uv ") and "\x1b" not in out


async def test_the_profile_is_a_project_of_the_harness_and_its_packages(profile, example_bundle, tmp_path):
    assert not profile.project_path.exists() and profile.site_packages() is None
    assert profile.python() == sys.executable  # no environment: the running interpreter
    result = await manage.install_bundle(profile, example_bundle, preflight=False)
    assert result["application"] == "saved" and result["dependencies_installed"] == []
    project = read_project(profile)
    assert project.dependencies == ["pyxis-harness", "pyxis-harness-audit"] and project.packages() == [
        "pyxis-harness-audit"
    ]
    assert project.sources["pyxis-harness"]["editable"] is True  # this checkout; an index install pins a version
    wheel = profile.dir / project.sources["pyxis-harness-audit"]["path"]
    assert wheel.parent.parent == profile.wheels and wheel.exists()
    assert (
        f'hash = "sha256:{wheel.parent.name}' in profile.lock_path.read_text()
    )  # the lock names the wheel by its hash
    # One environment per lock; it holds the harness and the package, and has its own interpreter.
    first = profile.env()
    assert first == profile.envs / profile.env_key() and profile.site_packages().is_relative_to(first)
    assert Path(profile.python()).is_relative_to(first)
    assert {"pyxis-harness", "pyxis-harness-core", "pyxis-harness-audit"} <= set(manage._env_dists(profile))
    assert [d.name for d in profile.package_distributions()] == ["pyxis-harness-audit"]
    origins = {bundle["bundle"]: bundle["origin"] for bundle in profile.installed_bundles()}
    assert origins == {"audit": "directory", "base": None}  # where a package of the profile comes from

    v2 = tmp_path / "v2"
    shutil.copytree(example_bundle, v2)
    (v2 / "pyproject.toml").write_text((v2 / "pyproject.toml").read_text().replace('"0.1.0"', '"0.2.0"'))
    result = await manage.install_bundle(profile, v2, preflight=False)
    assert result["version"] == "0.2.0" and result["dependencies_installed"] == []
    assert profile.env() != first and [d.version for d in profile.package_distributions()] == ["0.2.0"]
    # Neither the files nor a last-known-good name the first environment and its wheel: both are gone.
    assert not first.exists() and not wheel.exists()

    assert (await manage.uninstall_bundle(profile, "audit", preflight=False))["application"] == "saved"
    assert read_project(profile).dependencies == ["pyxis-harness"] and profile.package_distributions() == []
    assert len(list(profile.envs.iterdir())) == 1 and list(profile.wheels.iterdir()) == []


async def test_last_known_good_covers_the_packages(profile, example_bundle, tmp_path):
    assert (await manage.install_bundle(profile, example_bundle, preflight=False))["application"] == "saved"
    profile.save_last_known_good()  # what a booted worker does
    v2 = tmp_path / "v2"
    shutil.copytree(example_bundle, v2)
    (v2 / "pyproject.toml").write_text((v2 / "pyproject.toml").read_text().replace('"0.1.0"', '"0.2.0"'))
    assert (await manage.install_bundle(profile, v2, preflight=False))["version"] == "0.2.0"
    assert len(list(profile.envs.iterdir())) == 2  # the last-known-good keeps its environment

    assert profile.restore_last_known_good() is True  # what the supervisor does after a failed boot
    assert environment.prepare(profile) == []
    assert [d.version for d in profile.package_distributions()] == ["0.1.0"]
    assert (await run_preflight(profile))["ok"] is True

    shutil.rmtree(profile.envs)  # an environment is rebuilt from the lock
    assert profile.site_packages() is None
    assert environment.prepare(profile) == []
    assert [d.version for d in profile.package_distributions()] == ["0.1.0"]


async def test_a_requirement_against_the_harness_is_rejected(profile, example_bundle, tmp_path):
    bundle = tmp_path / "old-packaging-audit"
    shutil.copytree(example_bundle, bundle)
    project = bundle / "pyproject.toml"
    text = project.read_text()
    assert f'dependencies = [\n    "{HARNESS_LINE}",\n]' in text
    project.write_text(text.replace(f'"{HARNESS_LINE}"', f'"{HARNESS_LINE}", "packaging<20"'))
    before = profile.read_state()
    result = await manage.install_bundle(profile, bundle)
    assert result["application"] == "rejected" and result["stage"] == "dependencies", result
    assert "packaging<20" in result["error"] and "pyxis-harness-core" in result["error"]  # uv's resolution
    assert profile.read_state() == before and profile.package_distributions() == []
    assert not profile.envs.exists()  # nothing was built


async def test_a_bundle_written_for_another_harness_line_is_rejected(profile, example_bundle, tmp_path):
    assert harness_line() == HARNESS_LINE  # the example declares the line of this harness
    assert harness_line("0.1.1.dev9") == "pyxis-harness-core>=0.1.0,<0.2.0"
    assert harness_line("1.4.2") == "pyxis-harness-core>=1.4.0,<1.5.0"
    later = tmp_path / "later-audit"
    shutil.copytree(example_bundle, later)
    project = later / "pyproject.toml"
    major, minor = (int(part) for part in metadata.version("pyxis-harness-core").split(".")[:2])
    project.write_text(project.read_text().replace(HARNESS_LINE, harness_line(f"{major}.{minor + 1}.0")))
    before = profile.read_state()
    result = await manage.install_bundle(profile, later)
    assert result["application"] == "rejected" and result["stage"] == "dependencies", result
    assert f"pyxis-harness-core>={major}.{minor + 1}.0" in result["error"]
    assert profile.read_state() == before


async def test_a_distribution_of_the_harness_is_not_installed_as_a_package(profile, example_bundle):
    assert (await manage.install_bundle(profile, example_bundle, preflight=False))["application"] == "saved"
    result = await manage.install_package(profile, "pydantic")
    assert result["application"] == "rejected" and "part of the harness" in result["error"]


async def test_prepare_declares_the_harness_in_a_project_written_without_it(profile, example_bundle):
    assert (await manage.install_bundle(profile, example_bundle, preflight=False))["application"] == "saved"
    text = profile.project_path.read_text()
    profile.project_path.write_text(text.replace('    "pyxis-harness",\n', ""))  # as the previous layout wrote it
    assert read_project(profile).kernel() is None
    assert environment.prepare(profile) == []
    assert read_project(profile).dependencies == ["pyxis-harness", "pyxis-harness-audit"]
    assert "pyxis-harness-core" in manage._env_dists(profile)


def test_prepare_bootstraps_a_profile_without_a_project(profile):
    assert environment.prepare(profile) == [] and not profile.project_path.exists()
    assert environment.prepare(profile, bootstrap=True) == []
    assert read_project(profile).dependencies == ["pyxis-harness"]
    assert Path(profile.python()).is_relative_to(profile.envs) and profile.package_distributions() == []


async def test_a_site_of_earlier_versions_is_migrated(profile, example_bundle):
    code, out = environment.run_uv(
        "pip", "install", "--python", sys.executable, "--target", str(profile.site), "--no-deps", str(example_bundle)
    )
    assert code == 0, out
    profile.set_bundle_enabled("audit", True)
    profile.save_last_known_good()  # written by the earlier version: manifest and patch
    assert profile.site_packages() == profile.site and (await run_preflight(profile))["ok"] is True

    assert environment.prepare(profile) == []
    assert not profile.site.exists() and (profile.dir / environment.MIGRATED).is_dir()
    assert read_project(profile).dependencies == ["pyxis-harness", "pyxis-harness-audit"]
    assert [d.name for d in profile.package_distributions()] == ["pyxis-harness-audit"]
    assert profile.site_packages().is_relative_to(profile.envs)
    assert profile.bundles() == ["base", "audit"] and (await run_preflight(profile))["ok"] is True
    assert profile.restore_last_known_good() is False  # the last-known-good holds the project as well
