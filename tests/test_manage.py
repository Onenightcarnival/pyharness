"""Bundle installation: the profile as a uv project, its lock and environments, preflight, rollback, the tool."""

from __future__ import annotations

import json
import shutil
import sys
from importlib import metadata
from textwrap import dedent

import pytest

from pyxis_harness import Harness, Profile, environment, manage
from pyxis_harness.preflight import run_preflight
from testkit import tools as testtools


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
    assert not any(d.name == "pyxis-harness-audit" for d in profile.site_distributions())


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
    assert not any(d.name == "pyxis-harness-audit" for d in profile.site_distributions())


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
    assert profile.site_distributions() == []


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


def test_provided_is_what_the_harness_imports_ahead_of_the_profile(profile, example_bundle):
    harness = environment.provided(profile)
    assert harness["pydantic"].version == metadata.version("pydantic")
    assert harness["pyxis-harness-core"].version == metadata.version("pyxis-harness-core")
    assert "pyxis-harness-audit" not in harness


async def test_the_profile_is_a_project_with_a_lock_and_one_environment_per_lock(profile, example_bundle, tmp_path):
    assert not profile.project_path.exists() and profile.site_packages() is None
    assert (await manage.install_bundle(profile, example_bundle, preflight=False))["application"] == "saved"
    project = environment.read_project(profile)
    assert project.dependencies == ["pyxis-harness-audit"]
    wheel = profile.dir / project.sources["pyxis-harness-audit"]["path"]
    assert wheel.parent.parent == profile.wheels and wheel.exists()
    # The harness's own packages stay out of the resolution; the lock names the wheel by its hash.
    assert '"pydantic"' in profile.project_path.read_text()
    lock = profile.lock_path.read_text()
    assert f'hash = "sha256:{wheel.parent.name}' in lock
    first = profile.site_packages()
    assert first is not None and first.is_relative_to(profile.envs / profile.env_key())

    v2 = tmp_path / "v2"
    shutil.copytree(example_bundle, v2)
    (v2 / "pyproject.toml").write_text((v2 / "pyproject.toml").read_text().replace('"0.1.0"', '"0.2.0"'))
    assert (await manage.install_bundle(profile, v2, preflight=False))["version"] == "0.2.0"
    second = profile.site_packages()
    assert second != first and [d.version for d in profile.site_distributions()] == ["0.2.0"]
    # Neither the files nor a last-known-good name the first environment and its wheel: both are gone.
    assert not first.exists() and not wheel.exists()

    assert (await manage.uninstall_bundle(profile, "audit", preflight=False))["application"] == "saved"
    assert not profile.project_path.exists() and not profile.lock_path.exists()
    assert list(profile.envs.iterdir()) == [] and list(profile.wheels.iterdir()) == []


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
    assert [d.version for d in profile.site_distributions()] == ["0.1.0"]
    assert (await run_preflight(profile))["ok"] is True

    shutil.rmtree(profile.envs)  # an environment is rebuilt from the lock
    assert profile.site_packages() is None
    assert environment.prepare(profile) == []
    assert [d.version for d in profile.site_distributions()] == ["0.1.0"]


async def test_a_requirement_against_the_harness_is_rejected(profile, example_bundle, tmp_path):
    bundle = tmp_path / "old-packaging-audit"
    shutil.copytree(example_bundle, bundle)
    project = bundle / "pyproject.toml"
    project.write_text(project.read_text().replace("dependencies = []", 'dependencies = ["packaging<20"]'))
    before = profile.read_state()
    result = await manage.install_bundle(profile, bundle)
    assert result["application"] == "rejected" and result["stage"] == "dependencies", result
    have = f"packaging=={metadata.version('packaging')}"
    assert result["unmet"] == [f"pyxis-harness-audit requires packaging<20: the harness has {have}"]
    assert profile.read_state() == before and profile.site_distributions() == []
    assert list(profile.envs.iterdir()) == []


def _dist(root, name, version, requires=()):
    info = root / f"{name}-{version}.dist-info"
    info.mkdir(parents=True)
    lines = [
        "Metadata-Version: 2.1",
        f"Name: {name}",
        f"Version: {version}",
        *(f"Requires-Dist: {r}" for r in requires),
    ]
    (info / "METADATA").write_text("\n".join(lines) + "\n")
    return metadata.Distribution.at(info)


def test_unmet_checks_versions_extras_and_absent_packages(profile, tmp_path, monkeypatch):
    harness = {"bar": _dist(tmp_path / "h", "bar", "1.0", ['baz; extra == "x"', "qux"]), "qux": None}
    own = [_dist(tmp_path / "p", "foo", "1.0", ["bar[x]>=2", "own>=1", "gone", 'win; sys_platform == "nope"'])]
    own.append(_dist(tmp_path / "p", "own", "1.0"))
    monkeypatch.setattr(environment, "provided", lambda profile: harness)
    monkeypatch.setattr(profile, "site_distributions", lambda: own)
    assert environment.unmet(profile) == [
        "foo requires bar[x]>=2: the harness has bar==1.0",
        "foo requires bar[x]>=2: the harness has bar without baz",
        "foo requires gone: not installed",
    ]


async def test_prepare_reports_what_a_changed_harness_no_longer_meets(profile, example_bundle, tmp_path, monkeypatch):
    bundle = tmp_path / "needs-packaging"
    shutil.copytree(example_bundle, bundle)
    project = bundle / "pyproject.toml"
    project.write_text(project.read_text().replace("dependencies = []", 'dependencies = ["packaging>=20"]'))
    assert (await manage.install_bundle(profile, bundle, preflight=False))["application"] == "saved"
    assert environment.prepare(profile) == []
    state = profile.read_state()

    real = environment.provided(profile)
    older = {**real, "packaging": _dist(tmp_path / "h", "packaging", "19.0")}
    monkeypatch.setattr(environment, "provided", lambda profile: older)
    assert environment.prepare(profile) == [
        "pyxis-harness-audit requires packaging>=20: the harness has packaging==19.0"
    ]
    assert profile.read_state() == state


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
    assert environment.read_project(profile).dependencies == ["pyxis-harness-audit"]
    assert [d.name for d in profile.site_distributions()] == ["pyxis-harness-audit"]
    assert profile.site_packages().is_relative_to(profile.envs)
    assert profile.bundles() == ["base", "audit"] and (await run_preflight(profile))["ok"] is True
    assert profile.restore_last_known_good() is False  # the last-known-good holds the project as well
