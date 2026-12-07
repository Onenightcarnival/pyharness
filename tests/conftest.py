from __future__ import annotations

import base64
import hashlib
import io
import os
import platform
import shutil
import sys
import tarfile
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from pyxis_harness_bun import runtime as bun_runtime

try:
    from pip._internal.locations import USER_CACHE_DIR as PIP_CACHE
except ImportError:  # the uv fallback installs bundles
    PIP_CACHE = None

TESTS = Path(__file__).parent
ROOT = TESTS.parent
UV_CACHE = os.environ.get("UV_CACHE_DIR") or str(Path.home() / ".cache" / "uv")
sys.path.insert(0, str(TESTS))


def bun_archive(script: str) -> bytes:
    """An npm package of bun whose executable is ``script``."""
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        for name, body in (("package/package.json", b"{}"), ("package/bin/bun", script.encode())):
            info = tarfile.TarInfo(name)
            info.size = len(body)
            tar.addfile(info, io.BytesIO(body))
    return out.getvalue()


def integrity(data: bytes) -> str:
    return "sha512-" + base64.b64encode(hashlib.sha512(data).digest()).decode()


@pytest.fixture(scope="session")
def bun_stand_in(tmp_path_factory: pytest.TempPathFactory) -> Path:
    exe = tmp_path_factory.mktemp("bun") / "bun"
    exe.write_text(f"#!/bin/sh\necho {bun_runtime.VERSION}\n")
    exe.chmod(0o755)
    return exe


@pytest.fixture(autouse=True)
def bun(bun_stand_in: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Every test has a bun: a stand-in named by the environment, so that none is downloaded."""
    monkeypatch.setenv(bun_runtime.OVERRIDE, str(bun_stand_in))
    return bun_stand_in


@pytest.fixture
def javascript(monkeypatch: pytest.MonkeyPatch) -> Path:
    """
    The JavaScript tools of this checkout (``bun install``) on the bun of ``PATH``, for a test that checks
    scripts; the test is skipped without them. Returns the directory holding ``node_modules``.
    """
    real = shutil.which("bun")
    if real is None or not (ROOT / "node_modules" / "@biomejs" / "biome").is_dir():
        pytest.skip("checking scripts takes bun on PATH and `bun install` in the checkout")
    monkeypatch.setenv(bun_runtime.OVERRIDE, real)
    monkeypatch.setenv("PYH_JS_TOOLS", str(ROOT))
    return ROOT


@pytest.fixture
def bun_registry(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[..., Path]:
    """
    No bun, and a registry in a directory: ``publish(script, pinned=None)`` puts a bun there whose executable is
    ``script`` and pins its checksum (or ``pinned``); returns the archive's path.
    """
    monkeypatch.delenv(bun_runtime.OVERRIDE, raising=False)
    monkeypatch.setenv(bun_runtime.REGISTRY_VARIABLE, (tmp_path / "registry").as_uri())

    def publish(script: str, pinned: str | None = None) -> Path:
        data = bun_archive(script)
        build = bun_runtime.Target(sys.platform, (platform.machine().lower(),), "", "test", pinned or integrity(data))
        monkeypatch.setattr(bun_runtime, "target", lambda: build)
        path = tmp_path / "registry" / "@oven" / "bun-test" / "-" / f"bun-test-{bun_runtime.VERSION}.tgz"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    return publish


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    home = tmp_path / "home"
    monkeypatch.setenv("PYH_HOME", str(home))
    monkeypatch.setenv("PYH_CWD", str(tmp_path / "cwd"))
    for variable in ("HOME", "USERPROFILE"):  # the default workspace lies under the user's Documents
        monkeypatch.setenv(variable, str(tmp_path / "user"))
    for variable, cache in (("PIP_CACHE_DIR", PIP_CACHE), ("UV_CACHE_DIR", UV_CACHE)):  # installers keep their caches
        if cache:
            monkeypatch.setenv(variable, cache)
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join([str(TESTS), os.environ.get("PYTHONPATH", "")]))
    monkeypatch.delenv("PYH_MODEL", raising=False)
    (tmp_path / "cwd").mkdir()
    (tmp_path / "user").mkdir()
    path_before = list(sys.path)
    yield home
    # Profile sites activated by this test leave sys.path and the module cache, so a later test's bundle of the
    # same name resolves to its own site rather than to this test's (possibly removed) files.
    sys.path[:] = path_before
    prefix = str(tmp_path)
    for name, module in list(sys.modules.items()):
        file = getattr(module, "__file__", None)
        if file and file.startswith(prefix):
            del sys.modules[name]


@pytest.fixture
def workspace(home: Path) -> Path:
    """Default workspace of the ``web`` profile."""
    root = Path.home() / "Documents" / "pyharness" / "web" / "default-workspace"
    root.mkdir(parents=True)
    return root


@pytest.fixture
def example_bundle() -> Path:
    return ROOT / "examples" / "pyxis-harness-audit"
