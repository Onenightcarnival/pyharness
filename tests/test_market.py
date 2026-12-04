"""Plugin market: a simple index read as a source, its plugins compared with the profile, installs pinned to it."""

from __future__ import annotations

import hashlib
import json
import shutil
import threading
import zipfile
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest
import yaml

from pyxis_harness import Harness, Profile
from pyxis_harness_launcher import environment, read_project
from pyxis_harness_market import File, MarketError, describe_wheel, latest_wheels, parse_links
from pyxis_harness_market.index import LIMITS, Index

HTTP_OFF = {"id": "http", "config": {"serve": False}}
METADATA = "Metadata-Version: 2.1\nName: {name}\nVersion: {version}\nSummary: {summary}\n{requires}"


def wheel(
    directory: Path, name: str, version: str, *, bundle: str | None = None, requires: tuple[str, ...] = ()
) -> Path:
    """A wheel with metadata alone: enough to be listed, not to be installed."""
    stem = f"{name.replace('-', '_')}-{version}"
    path = directory / f"{stem}-py3-none-any.whl"
    with zipfile.ZipFile(path, "w") as archive:
        lines = "".join(f"Requires-Dist: {requirement}\n" for requirement in requires)
        meta = METADATA.format(name=name, version=version, summary=f"{name} summary", requires=lines)
        archive.writestr(f"{stem}.dist-info/METADATA", meta)
        archive.writestr(f"{stem}.dist-info/WHEEL", "Wheel-Version: 1.0\nTag: py3-none-any\n")
        if bundle:
            entry_points = f"[pyxis_harness.bundles]\n{bundle} = {name.replace('-', '_')}:BUNDLE\n"
            archive.writestr(f"{stem}.dist-info/entry_points.txt", entry_points)
    return path


def publish(root: Path, wheels: list[Path]) -> None:
    """Lay ``wheels`` out as a static simple index (PEP 503) under ``root``."""
    packages = root / "packages"
    packages.mkdir(parents=True, exist_ok=True)
    projects: dict[str, list[str]] = {}
    for path in wheels:
        shutil.copy(path, packages / path.name)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        project = path.name.split("-")[0].replace("_", "-")
        projects.setdefault(project, []).append(f'<a href="../../packages/{path.name}#sha256={digest}">{path.name}</a>')
    simple = root / "simple"
    for project, links in projects.items():
        (simple / project).mkdir(parents=True, exist_ok=True)
        (simple / project / "index.html").write_text("<html><body>" + "<br>".join(links) + "</body></html>")
    listing = "<br>".join(f'<a href="{project}/">{project}</a>' for project in sorted(projects))
    (simple / "index.html").write_text(f"<html><body>{listing}</body></html>")


@pytest.fixture
def index(tmp_path, example_bundle):
    """A served simple index: the example plugin in two versions, a plugin for a later harness, two non-plugins."""
    built = tmp_path / "built"
    built.mkdir()
    for version in ("0.1.0", "0.2.0"):
        source = tmp_path / f"audit-{version}"
        shutil.copytree(example_bundle, source)
        project = source / "pyproject.toml"
        project.write_text(project.read_text().replace('version = "0.1.0"', f'version = "{version}"'))
        code, out = environment.run_uv("build", "--wheel", str(source), "--out-dir", str(built), offline_first=True)
        assert code == 0, out
    wheels = [
        *sorted(built.glob("*.whl")),
        wheel(built, "pyh-future", "1.0", bundle="future", requires=("pyxis-harness-core>=99", 'x; extra == "y"')),
        wheel(built, "plain-lib", "1.0"),  # no bundle entry point
        wheel(built, "pydantic", "99.0", bundle="fake"),  # a distribution of the harness
    ]
    root = tmp_path / "index"
    publish(root, wheels)
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=str(root)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}/simple/"
    server.shutdown()


def client(h):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=h.get("http").app), base_url="http://t", timeout=300)


def test_pages_and_wheels_are_read(tmp_path):
    html = '<a href="/packages/a-1.0-py3-none-any.whl#sha256=ab">a-1.0-py3-none-any.whl</a><br><a href="b/"> b </a>'
    assert parse_links(html) == [("/packages/a-1.0-py3-none-any.whl#sha256=ab", "a-1.0-py3-none-any.whl"), ("b/", "b")]
    files = [File(name, f"http://i/{name}", None) for name in ("a-1.0-py3-none-any.whl", "a-1.0.tar.gz")]
    files += [
        File("a-2.0.dev1-py3-none-any.whl", "http://i/2", None),
        File("a-1.0-py2-none-any.whl", "http://i/3", None),
    ]
    assert [(str(version), file.url) for version, file in latest_wheels(files)] == [
        ("2.0.dev1", "http://i/2"),
        ("1.0", "http://i/a-1.0-py3-none-any.whl"),
    ]
    info = describe_wheel(wheel(tmp_path, "pyh-x", "1.0", bundle="x", requires=("httpx>=0.2",)).read_bytes())
    assert (info["name"], info["version"], info["bundles"], info["requires"]) == ("pyh-x", "1.0", ["x"], ["httpx>=0.2"])
    assert describe_wheel(wheel(tmp_path, "plain", "1.0").read_bytes())["bundles"] == []


async def test_an_index_hosts_what_it_answers_itself(tmp_path):
    payload = wheel(tmp_path, "pyh-x", "1.0", bundle="x").read_bytes()
    listing = "".join(f'<a href="p{n}/">p{n}</a>' for n in range(LIMITS["MAX_PROJECTS"] + 1))

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/simple/":
            return httpx.Response(200, text='<a href="pyh-x/">pyh-x</a>')
        if path == "/simple/pyh-x/":
            return httpx.Response(200, text='<a href="/packages/pyh_x-1.0-py3-none-any.whl#sha256=00">w</a>')
        if path == "/simple/requests/":  # as pypiserver answers for a project it does not host
            return httpx.Response(303, headers={"location": "https://pypi.org/simple/requests/"})
        if path == "/big/":
            return httpx.Response(200, text=listing)
        return httpx.Response(200, content=payload) if path.startswith("/packages/") else httpx.Response(404)

    index = Index("lab", "http://i/simple", transport=httpx.MockTransport(handler))
    async with index.client() as http:
        assert await index.projects(http) == ["pyh-x"]
        assert await index.files(http, "requests") == [] and await index.files(http, "absent") == []
        (file,) = await index.files(http, "pyh-x")
        assert (file.url, file.sha256) == ("http://i/packages/pyh_x-1.0-py3-none-any.whl", None)
        assert await index.wheel(http, file) == payload
        with pytest.raises(MarketError, match="SHA-256"):
            await index.wheel(http, File(file.filename, file.url, "0" * 64))
        with pytest.raises(MarketError, match="at most"):  # a mirror of a public index is not a market source
            await Index("big", "http://i/big/", transport=httpx.MockTransport(handler)).projects(http)


async def test_the_newest_harness_of_the_index_is_offered(home, monkeypatch):
    import pyxis_harness  # noqa: PLC0415 - the version the test sets

    offered = ["0.9.0", "1.0.0rc1", "1.0.0", "1.1.0.dev3"]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path != "/simple/pyxis-harness/":
            return httpx.Response(404)
        links = "".join(
            f'<a href="f/pyxis_harness-{v}-py3-none-any.whl">pyxis_harness-{v}-py3-none-any.whl</a>' for v in offered
        )
        return httpx.Response(200, text=f"<html><body>{links}</body></html>")

    monkeypatch.setenv("UV_DEFAULT_INDEX", "http://i/simple")
    profile = Profile.init("web", home=str(home))
    async with Harness(profile, patch=[HTTP_OFF]) as h, client(h) as c:
        service = h.get("market")
        service.transport = httpx.MockTransport(handler)
        # A release moves up to releases; a pre-release to any newer version.
        for current, latest in (
            ("0.9.0", "1.0.0"),
            ("1.0.0", None),
            ("1.0.0rc1", "1.1.0.dev3"),
            ("0.9.0.dev1", "1.1.0.dev3"),
        ):
            monkeypatch.setattr(pyxis_harness, "__version__", current)
            found = (await c.get("/api/market/harness", params={"refresh": "true"})).json()
            assert found == {"current": current, "latest": latest, "index": "http://i/simple/"}
        assert (await c.get("/api/market/harness")).json()["latest"] == "1.1.0.dev3"  # kept
        monkeypatch.setattr(pyxis_harness, "__version__", "1.0.0")
        r = await c.post("/api/market/harness/upgrade", json={})
        assert r.status_code == 422 and "newest version" in r.json()["detail"]
        r = await c.post("/api/market/harness/upgrade", json={"version": "not a version"})
        assert r.status_code == 422 and "is not a version" in r.json()["detail"]
        service.transport = httpx.MockTransport(lambda request: (_ for _ in ()).throw(httpx.ConnectError("down")))
        found = (await c.get("/api/market/harness", params={"refresh": "true"})).json()
        assert found["latest"] is None and "not reachable" in found["error"]
        # What starts the harness may fix its version: nothing is looked up, nothing is upgraded.
        service.config.harness_updates = False
        found = (await c.get("/api/market/harness", params={"refresh": "true"})).json()
        assert found == {"current": "1.0.0", "latest": None, "index": None, "fixed": True}
        r = await c.post("/api/market/harness/upgrade", json={"version": "1.1.0"})
        assert r.status_code == 422 and "fixed by what starts it" in r.json()["detail"]


async def test_a_wheel_is_read_once_across_generations(home, tmp_path):
    payload = wheel(tmp_path, "pyh-x", "1.0", bundle="x").read_bytes()
    plain = wheel(tmp_path, "plain-lib", "1.0").read_bytes()
    files = {"pyh_x-1.0-py3-none-any.whl": payload, "plain_lib-1.0-py3-none-any.whl": plain}
    hits = {"pages": 0, "wheels": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/simple/":
            return httpx.Response(200, text='<a href="pyh-x/">pyh-x</a><a href="plain-lib/">plain-lib</a>')
        if path.startswith("/packages/"):
            hits["wheels"] += 1
            return httpx.Response(200, content=files[path.rsplit("/", 1)[1]])
        hits["pages"] += 1
        name = next(file for file in files if file.startswith(path.split("/")[2].replace("-", "_")))
        digest = hashlib.sha256(files[name]).hexdigest()
        return httpx.Response(200, text=f'<a href="/packages/{name}#sha256={digest}">{name}</a>')

    profile = Profile.init("web", home=str(home))
    market = {"id": "market", "merge": True, "config": {"sources": [{"name": "lab", "url": "http://i/simple/"}]}}
    for generation in (1, 2):  # a restart: another process, the same profile
        async with Harness(profile, patch=[HTTP_OFF, market]) as h:
            service = h.get("market")
            service.transport = httpx.MockTransport(handler)
            catalog = await service.catalog()
            assert [plugin["name"] for plugin in catalog["plugins"]] == ["pyh-x"]
            assert hits == {"pages": 2 * generation, "wheels": 2}  # the pages are read again, the wheels are not
    kept = json.loads((profile.data / "market" / "wheels.json").read_text())
    assert sorted(entry["name"] for entry in kept["wheels"].values()) == ["plain-lib", "pyh-x"]  # no wheel bytes
    assert set(next(iter(kept["wheels"].values()))) >= {"summary", "description", "bundles", "requires"}


async def test_plugins_of_a_source_are_listed_installed_and_updated(home, index):
    profile = Profile.init("web", home=str(home))
    async with Harness(profile, patch=[HTTP_OFF]) as h, client(h) as c:
        assert (await c.get("/api/market")).json() == {"sources": [], "plugins": []}
        bad = await c.put("/api/market/sources", json={"sources": [{"name": "a b", "url": index}]})
        assert bad.status_code == 422

        catalog = (await c.put("/api/market/sources", json={"sources": [{"name": "lab", "url": index}]})).json()
        assert catalog["sources"] == [{"name": "lab", "url": index, "error": None, "problems": [], "plugins": 2}]
        future, audit = catalog["plugins"]  # by name; neither the plain library nor the harness's own distribution
        assert (audit["name"], audit["version"], audit["versions"]) == (
            "pyxis-harness-audit",
            "0.2.0",
            ["0.2.0", "0.1.0"],
        )
        assert audit["bundles"] == ["audit"] and audit["source"] == "lab" and audit["summary"].startswith("Example")
        assert (audit["installed"], audit["update"], audit["incompatible"]) == (None, False, [])
        assert future["name"] == "pyh-future" and len(future["incompatible"]) == 1
        assert future["incompatible"][0].startswith("pyxis-harness-core>=99: the harness has ")
        ops = {op["id"]: op for op in yaml.safe_load(profile.patch_path.read_text())}
        assert ops["market"]["config"] == {"sources": [{"name": "lab", "url": index}]}

        # An earlier version on request; the package is pinned to the source's index and to no other.
        body = {"source": "lab", "name": "pyxis-harness-audit", "version": "0.1.0"}
        result = (await c.post("/api/market/install", json=body)).json()
        assert (result["application"], result["version"]) == ("saved-restart-required", "0.1.0"), result
        project = read_project(profile)
        assert project.dependencies == ["pyxis-harness", "pyxis-harness-audit==0.1.0"]
        assert project.sources["pyxis-harness-audit"] == {"index": "lab"} and project.indexes == {"lab": index}
        assert {b["bundle"]: b["origin"] for b in profile.installed_bundles()}["audit"] == "index:lab"
        assert (
            f'registry = "{index}"' in profile.lock_path.read_text()
            and "explicit = true" in profile.project_path.read_text()
        )
        audit = (await c.get("/api/market")).json()["plugins"][1]
        assert (audit["installed"], audit["installed_from"], audit["update"]) == ("0.1.0", "lab", True)

        # Without a version: the newest one.
        result = (await c.post("/api/market/install", json={"source": "lab", "name": "pyxis-harness-audit"})).json()
        assert result["version"] == "0.2.0" and read_project(profile).dependencies[1] == "pyxis-harness-audit==0.2.0"
        audit = (await c.get("/api/market")).json()["plugins"][1]
        assert (audit["installed"], audit["update"]) == ("0.2.0", False)

        # What cannot be installed is rejected and leaves the profile as it is.
        state = profile.read_state()
        rejected = await c.post("/api/market/install", json={"source": "lab", "name": "pyh-future"})
        assert rejected.status_code == 422 and profile.read_state() == state
        assert (await c.post("/api/market/install", json={"source": "nowhere", "name": "x"})).status_code == 422
        assert (await c.post("/api/market/install", json={"source": "lab", "name": "absent"})).status_code == 422

        # A source that is gone: reported with the source; the plugins installed from it stay.
        down = [{"name": "lab", "url": index}, {"name": "down", "url": "http://127.0.0.1:9/simple/"}]
        catalog = (await c.put("/api/market/sources", json={"sources": down})).json()
        assert [source["error"] is None for source in catalog["sources"]] == [True, False]
        assert "not reachable" in catalog["sources"][1]["error"] and len(catalog["plugins"]) == 2
    assert [d.version for d in profile.package_distributions()] == ["0.2.0"]


async def test_the_agent_searches_the_market_and_installs_from_it(home, index):
    profile = Profile.init("web", home=str(home))
    market = {"id": "market", "merge": True, "config": {"sources": [{"name": "lab", "url": index}]}}
    calls = [
        {"name": "plugin_manager", "args": {"action": "market", "target": "audit"}, "id": "m1"},
        {"name": "plugin_manager", "args": {"action": "install_bundle", "target": "pyxis-harness-audit"}, "id": "m2"},
    ]
    replies = [{"content": "", "tool_calls": [call]} for call in calls] + [{"content": "done"}]
    patch = [
        {"id": "scripted", "name": "testkit.scripted", "after": "llm", "config": {"replies": replies}},
        {"id": "llm", "config": {"default": "scripted:test"}},
        HTTP_OFF,
        market,
    ]
    async with Harness(profile, patch=patch) as h:
        agents = h.get("agents")
        session = await agents.create_session(preset="creator", mode="workspace-write")
        events = await agents.start_run(session["id"], "find an audit plugin and install it").wait()
        listed = next(e for e in events if e["type"] == "tool_result")["content"]
        assert '"name": "pyxis-harness-audit"' in listed and "pyh-future" not in listed  # the search words filter
        assert any(e["type"] == "interrupt" for e in events)  # the install waits for approval; the search did not
        await agents.start_run(session["id"], decisions=[{"type": "approve"}]).wait()
    assert read_project(profile).sources["pyxis-harness-audit"] == {"index": "lab"}
    assert [d.version for d in profile.package_distributions()] == ["0.2.0"]
