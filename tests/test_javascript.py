"""JavaScript among a plugin's sources: which files are scripts, the tools and their settings, the three checks."""

from __future__ import annotations

import json
import shutil
import sys
import tomllib
from pathlib import Path

import pytest

import pyxis_harness_bun
from pyxis_harness import javascript
from pyxis_harness.checks import check

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "pyxis-harness-plain-sidebar"
PASSED = {"ok": True, "format": {"ok": True}, "lint": {"ok": True}, "types": {"ok": True}}
POSIX = pytest.mark.skipif(sys.platform == "win32", reason="the stand-in for bun is a shell script")
INSTALLING = """#!/bin/sh
if [ "$1" = install ]; then
  mkdir -p node_modules/@biomejs/biome/bin node_modules/typescript/bin
  echo > node_modules/@biomejs/biome/bin/biome
  echo > node_modules/typescript/bin/tsc
  echo "$@" > arguments
fi
echo {version}
"""


@pytest.fixture
def plugin(tmp_path: Path) -> Path:
    """A copy of an example plugin with one script: it passes every check."""
    return Path(shutil.copytree(EXAMPLE, tmp_path / "plugin", ignore=shutil.ignore_patterns("__pycache__", ".*")))


def test_the_scripts_of_a_plugin_are_its_own_sources(tmp_path):
    kept = ["a.js", "pkg/b.mjs", "pkg/deep/c.cjs"]
    left = ["node_modules/x/i.js", "pkg/vendor/v.js", "dist/d.js", "pkg/build/b.js", ".venv/lib/e.js", ".hidden.js"]
    for name in (*kept, *left, "pkg/style.css", "pkg/data.json", "pkg/module.py"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("")
    assert javascript.scripts(tmp_path) == [tmp_path / name for name in kept]
    assert javascript.scripts(tmp_path / "pkg" / "vendor") == [tmp_path / "pkg" / "vendor" / "v.js"]


def test_the_tools_shipped_are_the_tools_of_the_checkout():
    shipped = json.loads((javascript.MANIFEST / "package.json").read_text())
    checkout = json.loads((ROOT / "package.json").read_text())
    assert shipped["dependencies"] == checkout["devDependencies"]
    lock = (javascript.MANIFEST / "bun.lock").read_text()
    assert all(f'"{name}@{version}"' in lock for name, version in shipped["dependencies"].items())
    assert set(javascript.TOOLS) == {"biome", "tsc"}
    # The checkout holds its own scripts to the settings a plugin gets.
    defaults, own = json.loads(javascript.BIOME.read_text()), json.loads((ROOT / "biome.json").read_text())
    assert {key: own[key] for key in ("formatter", "javascript", "linter")} == {
        key: defaults[key] for key in ("formatter", "javascript", "linter")
    }
    assert set(defaults) == {"files", "formatter", "javascript", "linter"}
    project = json.loads((ROOT / "jsconfig.json").read_text())
    assert (ROOT / project["extends"]).resolve() == javascript.TSCONFIG and "compilerOptions" not in project
    core = tomllib.loads((ROOT / "packages" / "core" / "pyproject.toml").read_text())["project"]
    assert f"pyxis-harness-bun=={pyxis_harness_bun.VERSION}" in core["dependencies"]


def test_the_declarations_come_from_the_installed_distributions():
    names = [path.name for path in javascript.declarations()]
    assert names == ["dom.d.ts", "page.d.ts"]
    web_ui = tomllib.loads((ROOT / "packages" / "web-ui" / "pyproject.toml").read_text())["project"]
    assert web_ui["entry-points"][javascript.TYPES_GROUP] == {"page": "pyxis_harness_web_ui:TYPES"}


def test_the_project_of_a_check_adds_the_declarations(tmp_path, plugin):
    found = javascript.scripts(plugin)
    declared = [path.as_posix() for path in javascript.declarations()]
    written = json.loads(javascript.project(plugin, found, tmp_path).read_text())
    assert written == {
        "extends": javascript.TSCONFIG.as_posix(),
        "files": [*declared, (plugin / "pyxis_harness_plain_sidebar" / "client.js").as_posix()],
    }
    # A project file the plugin brings selects the files itself.
    (plugin / "jsconfig.json").write_text("{}")
    written = json.loads(javascript.project(plugin, found, tmp_path).read_text())
    assert written == {"extends": (plugin / "jsconfig.json").as_posix(), "files": declared}
    assert javascript.own(plugin) == {"tsc"}
    (plugin / "biome.jsonc").write_text("{}")
    assert javascript.own(plugin) == {"biome", "tsc"}


async def test_a_plugin_without_scripts_takes_no_tools(example_bundle, monkeypatch):
    async def never(home=None):
        raise AssertionError("no scripts: the tools are not asked for")

    monkeypatch.setattr(javascript, "tools", never)
    assert javascript.scripts(example_bundle) == []
    assert await check(example_bundle) == PASSED


@POSIX
async def test_a_plugin_with_scripts_fails_every_check_while_the_tools_cannot_be_had(home, plugin):
    # The stand-in for bun installs nothing.
    report = await check(plugin, home=home)
    assert report["ok"] is False
    for name in ("format", "lint", "types"):
        assert report[name]["ok"] is False
        assert report[name]["findings"].startswith("the JavaScript tools are not available: `bun install` did not")
    assert not javascript.tools_root(home).exists() and list(javascript.tools_root(home).parent.iterdir()) == []


@POSIX
async def test_the_tools_are_installed_once_from_the_lockfile(home, tmp_path, monkeypatch):
    bun = tmp_path / "bun"
    bun.write_text(INSTALLING.format(version=pyxis_harness_bun.VERSION))
    bun.chmod(0o755)
    monkeypatch.setenv("PYH_BUN", str(bun))
    monkeypatch.delenv("PYH_JS_TOOLS", raising=False)
    chain = await javascript.tools(home)
    root = home.resolve() / "bun" / "tools" / javascript.tools_root(home).name
    assert chain == javascript.Toolchain(bun, root) and chain.complete()
    assert (root / "arguments").read_text().split() == [
        "install",
        "--frozen-lockfile",
        "--ignore-scripts",
        "--no-progress",
        "--no-summary",
    ]
    for name in ("package.json", "bun.lock"):
        assert (root / name).read_bytes() == (javascript.MANIFEST / name).read_bytes()
    assert sorted(path.name for path in root.parent.iterdir()) == [root.name]
    assert chain.command("tsc", "--version") == (str(bun), str(root / "node_modules/typescript/bin/tsc"), "--version")
    # Installed: bun is not asked again.
    (root / "arguments").unlink()
    assert await javascript.tools(home) == chain and not (root / "arguments").exists()
    # A directory named by the environment is used as it is.
    monkeypatch.setenv("PYH_JS_TOOLS", str(root))
    assert (await javascript.tools(tmp_path / "another-home")).root == root


async def test_findings_on_scripts_join_the_three_checks(javascript, plugin):
    assert await check(plugin) == PASSED
    bad = plugin / "pyxis_harness_plain_sidebar" / "bad.js"
    bad.write_text('import { on } from "pyxis-harness/events.js";\non("nope", 1)\nexport const  n = undefinedThing;\n')
    report = await check(plugin)
    assert report["ok"] is False and {name: report[name]["ok"] for name in PASSED if name != "ok"} == {
        "format": False,
        "lint": False,
        "types": False,
    }
    assert report["format"]["findings"] == (
        "× pyxis_harness_plain_sidebar/bad.js: format: Formatter would have printed the following content:"
    )
    assert "bad.js:3:19: lint/correctness/noUndeclaredVariables" in report["lint"]["findings"]
    assert "assist/source/organizeImports" in report["lint"]["findings"] and "Checked" not in report["lint"]["findings"]
    assert (
        "bad.js(2,4): error TS2345" in report["types"]["findings"] and "keyof PageEvents" in report["types"]["findings"]
    )
    # Fixing formats the scripts and applies the safe fixes; what takes a decision stays.
    report = await check(plugin, fix=True)
    assert bad.read_text() == (
        'import { on } from "pyxis-harness/events.js";\n\non("nope", 1);\nexport const n = undefinedThing;\n'
    )
    assert report["format"] == {"ok": True} and "organizeImports" not in report["lint"]["findings"]
    assert "noUndeclaredVariables" in report["lint"]["findings"] and report["types"]["ok"] is False
    # Scripts of other origin among the sources are not checked.
    bad.rename(plugin / "pyxis_harness_plain_sidebar" / "vendor.js")
    (plugin / "pyxis_harness_plain_sidebar" / "vendor").mkdir()
    (plugin / "pyxis_harness_plain_sidebar" / "vendor.js").rename(plugin / "pyxis_harness_plain_sidebar/vendor/lib.js")
    assert await check(plugin) == PASSED


async def test_settings_a_plugin_brings_for_its_scripts_are_used(javascript, plugin):
    script = plugin / "pyxis_harness_plain_sidebar" / "extra.js"
    script.write_text("export function label(name) {\n  return `region ${name}` + ':';\n}\n")
    report = await check(plugin)
    assert (report["format"]["ok"], report["lint"]["ok"], report["types"]["ok"]) == (False, True, True), report
    settings = {
        "formatter": {"indentStyle": "space", "lineWidth": 120},
        "javascript": {"formatter": {"quoteStyle": "single"}},
        "linter": {"rules": {"style": {"useTemplate": "error"}}},
    }
    (plugin / "biome.json").write_text(json.dumps(settings))
    report = await check(plugin)
    assert "extra.js" not in report["format"].get("findings", "")
    assert "extra.js:2:10: lint/style/useTemplate" in report["lint"]["findings"]
    (plugin / "jsconfig.json").write_text(
        json.dumps(
            {
                "compilerOptions": {"allowJs": True, "checkJs": True, "noEmit": True, "strict": True},
                "include": ["pyxis_harness_plain_sidebar/extra.js"],
            }
        )
    )
    report = await check(plugin)
    assert report["types"]["findings"] == (
        "pyxis_harness_plain_sidebar/extra.js(1,23): error TS7006: Parameter 'name' implicitly has an 'any' type."
    )
