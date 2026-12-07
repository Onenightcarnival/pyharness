"""The pinned bun: the build of a machine, download, verification, installation, lookup."""

from __future__ import annotations

import base64
import platform
import sys
import tomllib
from pathlib import Path

import pytest

import pyxis_harness_bun
from conftest import integrity
from pyxis_harness_bun import runtime

ROOT = Path(__file__).resolve().parents[1]
POSIX = pytest.mark.skipif(sys.platform == "win32", reason="the stand-in for bun is a shell script")


def test_the_distribution_carries_the_version_of_the_bun_it_pins():
    project = tomllib.loads((ROOT / "packages" / "bun" / "pyproject.toml").read_text())["project"]
    assert project["version"] == pyxis_harness_bun.VERSION
    assert project["dependencies"] == []


def test_every_build_is_pinned_by_a_sha512():
    names = [t.name for t in pyxis_harness_bun.TARGETS]
    assert len(names) == len(set(names)) == 8
    for build in pyxis_harness_bun.TARGETS:
        algorithm, _, digest = build.integrity.partition("-")
        assert algorithm == "sha512" and len(base64.b64decode(digest, validate=True)) == 64
        assert (build.libc in ("glibc", "musl")) == (build.system == "linux")


@pytest.mark.parametrize(
    ("system", "machine", "libc", "name"),
    [
        ("darwin", "arm64", "", "darwin-aarch64"),
        ("darwin", "x86_64", "", "darwin-x64"),
        ("linux", "x86_64", "glibc", "linux-x64"),
        ("linux", "aarch64", "glibc", "linux-aarch64"),
        ("linux", "x86_64", "musl", "linux-x64-musl"),
        ("linux", "aarch64", "musl", "linux-aarch64-musl"),
        ("win32", "AMD64", "", "windows-x64"),
        ("win32", "ARM64", "", "windows-aarch64"),
        ("linux", "riscv64", "glibc", None),
        ("freebsd14", "amd64", "", None),
    ],
)
def test_a_machine_maps_to_its_build(monkeypatch, system, machine, libc, name):
    monkeypatch.setattr(sys, "platform", system)
    monkeypatch.setattr(platform, "machine", lambda: machine)
    monkeypatch.setattr(platform, "libc_ver", lambda: (libc, "1"))
    build = pyxis_harness_bun.target()
    assert (build.name if build else None) == name


def test_the_registry_follows_npm_s_own_variable(monkeypatch):
    monkeypatch.delenv(runtime.REGISTRY_VARIABLE, raising=False)
    assert pyxis_harness_bun.registry() == "https://registry.npmjs.org"
    monkeypatch.setenv(runtime.REGISTRY_VARIABLE, "https://registry.npmmirror.com/")
    assert pyxis_harness_bun.registry() == "https://registry.npmmirror.com"


@POSIX
def test_ensure_installs_once_under_the_harness_home(tmp_path, bun_registry):
    home = tmp_path / "home"
    package = bun_registry(f"#!/bin/sh\necho {runtime.VERSION}\n")
    assert pyxis_harness_bun.find(home) is None and pyxis_harness_bun.command("bun", home) is None
    seen: list[tuple[int, int]] = []
    exe = pyxis_harness_bun.ensure(home, progress=lambda received, total: seen.append((received, total)))
    assert exe == (home / "bun" / runtime.VERSION / "bin" / "bun").resolve() and exe.stat().st_mode & 0o111
    assert seen[-1] == (package.stat().st_size, package.stat().st_size)
    assert [p.name for p in (home / "bun").iterdir()] == [runtime.VERSION]
    package.unlink()
    assert pyxis_harness_bun.ensure(home) == exe == pyxis_harness_bun.find(home)
    assert pyxis_harness_bun.command("bun", home) == [str(exe)]
    assert pyxis_harness_bun.command("bunx", home) == [str(exe), "x"]
    assert pyxis_harness_bun.command("node", home) is None and pyxis_harness_bun.command("/usr/bin/bun", home) is None
    state = (home / "bun" / "install").resolve()
    assert pyxis_harness_bun.environment(home) == {
        "BUN_INSTALL": str(state),
        "BUN_INSTALL_CACHE_DIR": str(state / "cache"),
        "NO_UPDATE_NOTIFIER": "1",
    }


@POSIX
@pytest.mark.parametrize(
    ("script", "pinned", "message"),
    [
        ("#!/bin/sh\necho 0.0.1\n", None, "reports 0.0.1"),
        ("#!/bin/sh\nexit 1\n", None, "reports nothing"),
        (f"#!/bin/sh\necho {runtime.VERSION}\n", integrity(b"another archive"), "checksum"),
    ],
)
def test_a_bun_that_is_not_the_pinned_one_is_not_installed(tmp_path, bun_registry, script, pinned, message):
    home = tmp_path / "home"
    bun_registry(script, pinned)
    with pytest.raises(pyxis_harness_bun.BunError, match=message):
        pyxis_harness_bun.ensure(home)
    assert pyxis_harness_bun.find(home) is None
    assert not (home / "bun").exists() or list((home / "bun").iterdir()) == []


def test_failures_name_the_cause(tmp_path, bun_registry, monkeypatch):
    bun_registry("unused").unlink()
    with pytest.raises(pyxis_harness_bun.BunError, match="bun-test"):
        pyxis_harness_bun.ensure(tmp_path / "home")
    monkeypatch.setattr(runtime, "target", lambda: None)
    with pytest.raises(pyxis_harness_bun.BunError, match="no build"):
        pyxis_harness_bun.ensure(tmp_path / "home")


def test_an_existing_bun_named_by_the_environment_is_used_as_it_is(tmp_path, monkeypatch):
    exe = tmp_path / "elsewhere" / "bun"
    monkeypatch.setenv(runtime.OVERRIDE, str(exe))
    assert pyxis_harness_bun.find(tmp_path / "home") is None
    exe.parent.mkdir()
    exe.write_text("")
    assert pyxis_harness_bun.find(tmp_path / "home") == exe == pyxis_harness_bun.ensure(tmp_path / "home")
    assert pyxis_harness_bun.command("bunx", tmp_path / "home") == [str(exe), "x"]


def test_the_harness_home_comes_from_the_environment(tmp_path, monkeypatch):
    monkeypatch.setenv(runtime.HOME_VARIABLE, str(tmp_path / "pyh"))
    assert pyxis_harness_bun.install_root() == (tmp_path / "pyh").resolve() / "bun" / runtime.VERSION
    assert (
        pyxis_harness_bun.install_root(tmp_path / "other") == (tmp_path / "other").resolve() / "bun" / runtime.VERSION
    )
