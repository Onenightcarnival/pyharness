"""
Web UI: boot manifest, client modules, plugin calls, page preferences, vendored scripts, workspace file
browsing, the inspect ``ui`` topic.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import httpx
import pytest

from pyxis_harness import Harness, Profile
from pyxis_harness_web_ui import INDEX, PAGE, PAGE_API, PAGE_TYPES, TYPES, VENDOR, PrefsStore
from pyxis_harness_workspaces import files

HTTP_OFF = {"id": "http", "config": {"serve": False}}
UI_PLUGIN = {"id": "uiplugin", "name": "testkit.uiplugin", "after": "web-ui", "config": {"greeting": "hello"}}


def client(h):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=h.get("http").app), base_url="http://t", timeout=30)


async def test_page_carries_the_boot_manifest_and_serves_client_modules(home):
    profile = Profile.init("web", home=str(home))
    async with Harness(profile, patch=[HTTP_OFF, UI_PLUGIN]) as h:
        webui = h.get("webui")
        assert "uiplugin" in [c["entry"] for c in webui.clients()]  # beside built-in modules such as the terminal tab
        assert {s["name"] for s in webui.slots()} >= {"main", "sidebar.panellist", "rightbar.tabs", "settings.sections"}
        # A plugin with a few settings shows them in the General tab, from its own module.
        assert next(s for s in webui.slots() if s["name"] == "settings.general")["kind"] == "list"
        assert {"compaction", "auto-review"} <= {c["entry"] for c in webui.clients()}
        assert next(s for s in webui.slots() if s["name"] == "file.renderers")["kind"] == "keyed"
        # The agent knows what the user's pointing and hand edits look like.
        assert "<attached-selection" in h.get("prompt").render("standard")
        async with client(h) as c:
            page = (await c.get("/")).text
            boot = page.split("window.__PYH_BOOT__ = ", 1)[1].split(";</script>", 1)[0]
            manifest = json.loads(boot)
            plugin = next(p for p in manifest["plugins"] if p["id"] == "uiplugin")
            assert (
                plugin["id"] == "uiplugin"
                and plugin["url"].startswith("/plugins/uiplugin/client.js?rev=")
                and plugin["calls"] == ["slow", "stats"]
            )
            assert (await c.get("/plugins/boot.json")).json() == manifest
            js = await c.get(plugin["url"])
            assert (
                js.status_code == 200
                and js.headers["content-type"].startswith("application/javascript")
                and "__PyhModules__" in js.text
            )
            assert (await c.get("/plugins/nope/client.js")).status_code == 404
            # A further module of the entry: listed with its revision, served by its name alone.
            assert list(plugin["modules"]) == ["uiplugin-lib.js"]
            assert plugin["modules"]["uiplugin-lib.js"].startswith("/plugins/uiplugin/uiplugin-lib.js?rev=")
            module = await c.get(plugin["modules"]["uiplugin-lib.js"])
            assert module.headers["content-type"].startswith("text/javascript") and "export const" in module.text
            for missing in ("uiplugin.py", "uiplugin_client.js", "nope.js"):
                assert (await c.get(f"/plugins/uiplugin/{missing}")).status_code == 404
            r = await c.post("/plugins/uiplugin/call/stats", json={"echo": 1})
            assert r.json() == {"result": {"greeting": "hello", "echo": 1}}
            assert (await c.post("/plugins/uiplugin/call/slow", json={})).json() == {"result": "async ok"}
            assert (await c.post("/plugins/uiplugin/call/stats", json={"fail": True})).status_code == 422
            assert (await c.post("/plugins/uiplugin/call/stats", json=[1])).status_code == 422
            assert (await c.post("/plugins/uiplugin/call/missing", json={})).status_code == 404
        elsewhere = Path(__file__).with_name("js")  # a module of another directory comes as a path
        twice = ["uiplugin-lib.js", Path(__file__).with_name("testkit") / "uiplugin-lib.js"]
        for bad in ("../uiplugin.py", "uiplugin_client.js", "nope.js", "Upper.js", elsewhere / "absent.js", twice):
            with pytest.raises(ValueError, match=r"^module "):
                script = Path(__file__).with_name("testkit") / "uiplugin_client.js"
                webui.register_client(script, modules=bad if isinstance(bad, list) else [bad])
        # The inspect topic lists slots and clients.
        tool = next(t for t in h.get("tools").list() if t.name == "harness_inspect")
        ui = json.loads(tool.invoke({"topic": "ui"}))
        assert ui["clients"][0]["entry"] == "uiplugin" and any(s["name"] == "rightbar.tabs" for s in ui["slots"])
        assert ui["page_api"] == PAGE_API and ui["seats"][0]["name"] == "frame"
    # Without the plugin its module leaves the manifest and the page still renders.
    async with Harness(profile, patch=[HTTP_OFF]) as h, client(h) as c:
        page = (await c.get("/")).text
        assert "window.__PYH_BOOT__ = " in page and '"id": "uiplugin"' not in page
        # The page is its markup; its modules and style sheets are files of their own, preloaded.
        assert '<script type="module" src="/page/main.js"></script>' in page
        assert '<link rel="modulepreload" href="/page/main.js">' in page and "<style>" not in page
        assert 'href="/page/base/state.js"' in page and 'href="/page/api/state.js"' not in page
        main = await c.get("/page/main.js")
        assert main.headers["content-type"].startswith("text/javascript") and "module.wire()" in main.text
        assert main.headers["cache-control"] == "no-cache"
        again = await c.get("/page/main.js", headers={"If-None-Match": main.headers["etag"]})
        assert again.status_code == 304 and not again.content
        for name in page_files(page):
            assert (await c.get(f"/page/{name}")).status_code == 200, name
        for name in (
            "nope.js",
            "main.py",
            "base",
            "base/nope.js",
            "%2e%2e%2findex.html",
            "base/%2e%2e/%2e%2e/service.py",
        ):
            assert (await c.get(f"/page/{name}")).status_code == 404, name
        # A host window without a title bar marks the page; the page leaves the window's controls room.
        frame = (await c.get("/page/frame/frame.css")).text
        assert "html[data-window='darwin'] { --window-lead: 78px; }" in frame and "-webkit-app-region: drag" in frame
        # On macOS the mark and the name sit on a row of their own, below the window's buttons.
        assert 'grid-template: "lights collapse" 52px "brand brand" 44px / 1fr auto;' in frame


def page_files(page: str) -> list[str]:
    """Paths under ``/page/`` of the files the page links, the modules those import, and the public modules."""
    names = set(re.findall(r'"/page/([^"]+\.(?:js|css))"', page))
    for file in PAGE.rglob("*.js"):
        for target in re.findall(r'from "([^"]+)"', file.read_text("utf-8")):
            names.add((file.parent / target).resolve().relative_to(PAGE).as_posix())
    return sorted(names | {f.relative_to(PAGE).as_posix() for f in (PAGE / "api").glob("*.js")})


def test_every_page_file_is_served_and_linked():
    """Every page file is of a served type, and linked by the page, imported by a module, or public."""
    files = {f.relative_to(PAGE).as_posix() for f in PAGE.rglob("*") if f.is_file()}
    assert all(Path(name).suffix in PAGE_TYPES for name in files)
    assert set(page_files(INDEX.read_text("utf-8"))) == files


PUBLIC = {
    "state": {"state"},
    "events": {"emit", "on"},
    "actions": {"act", "provide"},
    "session": {"enterSession", "newSession", "openPanel", "openSession", "refreshSessions"},
    "slots": {"mountEntry", "onSlot", "showSlot", "slotGet", "slotList"},
    "seats": {"seatAt"},
}


def test_the_public_modules_offer_what_version_1_of_the_page_interface_names():
    """
    ``page/api/<module>.js`` re-exports names of ``page/base``; the page's import map names the directory.

    | a change to                 | goes with                                                |
    |-----------------------------|----------------------------------------------------------|
    | `PUBLIC`: a name added      | `PAGE_API` + 1                                           |
    | `PUBLIC`: a name gone       | `PAGE_API` + 1, and `PAGE_API_MIN` of the page set to it |
    """
    offered = {}
    for file in (PAGE / "api").glob("*.js"):
        text = file.read_text("utf-8")
        lines = re.findall(r'^export \{ ([^}]+) \} from "\.\./base/([a-z-]+)\.js";$', text, re.MULTILINE)
        assert len(lines) == text.count("\n"), f"{file.name} holds more than re-exports"
        for names, module in lines:
            source = (PAGE / "base" / f"{module}.js").read_text("utf-8")
            for name in names.split(", "):
                assert re.search(rf"^export (?:async )?(?:function|const|let) {name}\b", source, re.MULTILINE), name
                offered.setdefault(file.stem, set()).add(name)
    assert offered == PUBLIC
    loader = (PAGE / "base" / "plugins.js").read_text("utf-8")
    assert f"const PAGE_API = {PAGE_API};" in loader and "const PAGE_API_MIN = 1;" in loader and PAGE_API == 1


def test_the_declarations_name_what_the_page_offers():
    """
    ``types/page.d.ts`` declares the public modules and the helpers of ``require("pyxis-harness")`` by name.

    | declared                                   | equals                                        |
    |--------------------------------------------|-----------------------------------------------|
    | `declare module "pyxis-harness/<m>.js"`    | `PUBLIC[m]`                                   |
    | functions and constants of `pyxis-harness` | the keys `pluginRequire` returns in the page  |
    """
    text = (TYPES / "page.d.ts").read_text("utf-8")
    modules = dict(
        re.findall(r'^declare module "pyxis-harness(/?[a-z.]*)" \{\n(.*?)^\}', text, re.MULTILINE | re.DOTALL)
    )
    names = {
        name: set(re.findall(r"^  export (?:function|const) (\w+)", body, re.MULTILINE))
        for name, body in modules.items()
    }
    assert {name[1:-3]: found for name, found in names.items() if name} == PUBLIC
    loader = (PAGE / "base" / "plugins.js").read_text("utf-8")
    offered = loader.split('if (name === "pyxis-harness")', 1)[1].split("};", 1)[0]
    assert names[""] == set(re.findall(r"^      (\w+)[,:]", offered, re.MULTILINE))
    assert f"version {PAGE_API} (`PAGE_API`)" in text


def test_a_region_looks_up_its_own_elements():
    """
    ``$('id')`` in a module names an element of the module's own directory; in ``base``, one of ``index.html``.

    An element belongs to the directory whose scripts write its id: in markup (``id="x"``) or by assignment.
    One directory makes an id: a lookup by id finds the first element of that id in the page.
    """
    made = {directory.name: set() for directory in PAGE.iterdir() if directory.is_dir()}
    for file in PAGE.rglob("*.js"):
        if file.parent != PAGE:
            made[file.parent.name] |= set(re.findall(r"""\bid(?:=\\?"| = ")([A-Za-z]+)""", file.read_text("utf-8")))
    made["base"] |= set(re.findall(r'\bid="([A-Za-z]+)"', INDEX.read_text("utf-8")))
    makers = {name: sorted(d for d, ids in made.items() if name in ids) for ids in made.values() for name in ids}
    assert {name: found for name, found in makers.items() if len(found) > 1} == {}
    for file in PAGE.rglob("*.js"):
        own = made["base"] if file.parent == PAGE else made[file.parent.name]
        used = set(re.findall(r'\$\("([A-Za-z]+)"\)', file.read_text("utf-8")))
        assert used <= own, f"{file.relative_to(PAGE)} looks up {sorted(used - own)}"


def test_page_regions_meet_only_in_the_base():
    """
    A module imports from its own directory; a region's module also from ``base``; the entry from every directory.

    | module in           | imports                    |
    |---------------------|----------------------------|
    | `page/`             | `./<directory>/<module>`   |
    | `page/base/`        | `./<module>`               |
    | `page/<region>/`    | `./<module>`, `../base/<module>` |
    """
    for file in PAGE.rglob("*.js"):
        region = file.parent.relative_to(PAGE).as_posix()
        for target in re.findall(r'from "([^"]+)"', file.read_text("utf-8")):
            home = (file.parent / target).resolve().parent.relative_to(PAGE).as_posix()
            assert region == "." or home in {region, "base"}, f"{file.name} imports {target}"


async def test_page_preferences_are_validated_and_persist_per_profile(home):
    profile = Profile.init("web", home=str(home))
    stored = profile.data / "web-ui" / "prefs.json"
    async with Harness(profile, patch=[HTTP_OFF]) as h, client(h) as c:
        assert (await c.get("/api/webui/prefs")).json() == {"unpinnedPanels": []}
        assert not stored.exists()
        r = await c.put("/api/webui/prefs", json={"unpinnedPanels": ["memory", "gone-panel", "memory"]})
        assert r.status_code == 200 and r.json() == {"unpinnedPanels": ["memory", "gone-panel"]}
        assert json.loads(stored.read_text()) == {"unpinnedPanels": ["memory", "gone-panel"]}
        assert [f.name for f in stored.parent.iterdir()] == ["prefs.json"]
        invalid = [
            {"unpinnedPanels": "memory"},
            {"unpinnedPanels": ["memory", 1]},
            {"unpinnedPanels": ["x" * 201]},
            {"unpinnedPanels": [str(i) for i in range(201)]},
            {"unpinnedPanels": [], "other": 1},
            {},
            ["memory"],
        ]
        for body in invalid:
            assert (await c.put("/api/webui/prefs", json=body)).status_code == 400, body
        r = await c.put("/api/webui/prefs", content=b"{not json", headers={"content-type": "application/json"})
        assert r.status_code == 400
        assert (await c.get("/api/webui/prefs")).json() == {"unpinnedPanels": ["memory", "gone-panel"]}
        limits = {"unpinnedPanels": ["x" * 200, *[str(i) for i in range(199)]]}
        assert (await c.put("/api/webui/prefs", json=limits)).json() == limits
        assert (await c.put("/api/webui/prefs", json={"unpinnedPanels": ["rdb"]})).json() == {"unpinnedPanels": ["rdb"]}
    # A second harness on the same profile reads the stored set.
    async with Harness(profile, patch=[HTTP_OFF]) as h, client(h) as c:
        assert (await c.get("/api/webui/prefs")).json() == {"unpinnedPanels": ["rdb"]}
        assert (await c.put("/api/webui/prefs", json={"unpinnedPanels": []})).json() == {"unpinnedPanels": []}
        stored.write_text("{broken")
        assert (await c.get("/api/webui/prefs")).json() == {"unpinnedPanels": []}
        stored.write_text('{"unpinnedPanels": [1]}')
        assert (await c.get("/api/webui/prefs")).json() == {"unpinnedPanels": []}


async def test_the_occupant_chosen_for_a_seat_is_stored_and_reaches_the_page(home):
    profile = Profile.init("web", home=str(home))
    stored = profile.data / "web-ui" / "prefs.json"
    async with Harness(profile, patch=[HTTP_OFF]) as h, client(h) as c:
        assert (await c.get("/api/webui/seats")).json() == {}
        assert '"seats": {}' in (await c.get("/")).text
        r = await c.put("/api/webui/seats", json={"sidebar": "plain-sidebar"})
        assert r.status_code == 200 and r.json() == {"sidebar": "plain-sidebar"}
        assert '"seats": {"sidebar": "plain-sidebar"}' in (await c.get("/")).text
        assert (await c.get("/plugins/boot.json")).json()["seats"] == {"sidebar": "plain-sidebar"}
        # Panels and seats are kept apart in the one file.
        assert (await c.put("/api/webui/prefs", json={"unpinnedPanels": ["rdb"]})).json() == {"unpinnedPanels": ["rdb"]}
        assert json.loads(stored.read_text()) == {"seats": {"sidebar": "plain-sidebar"}, "unpinnedPanels": ["rdb"]}
        invalid = [
            ["sidebar"],
            {"sidebar": 1},
            {"sidebar": ""},
            {"": "plain-sidebar"},
            {"sidebar": "x" * 201},
            {str(i): "x" for i in range(17)},
        ]
        for body in invalid:
            assert (await c.put("/api/webui/seats", json=body)).status_code == 400, body
        assert (await c.get("/api/webui/seats")).json() == {"sidebar": "plain-sidebar"}
        # Choosing nothing leaves the file without the key.
        assert (await c.put("/api/webui/seats", json={})).json() == {}
        assert json.loads(stored.read_text()) == {"unpinnedPanels": ["rdb"]}
        stored.write_text('{"seats": {"sidebar": 1}, "unpinnedPanels": ["rdb"]}')
        assert (await c.get("/api/webui/seats")).json() == {}
        assert (await c.get("/api/webui/prefs")).json() == {"unpinnedPanels": ["rdb"]}
        # The page names the base modules for scripts that import them.
        assert (
            '<script type="importmap">{"imports": {"pyxis-harness/": "/page/api/"}}</script>' in (await c.get("/")).text
        )


def test_preferences_without_a_profile_stay_in_memory():
    store = PrefsStore(None)
    assert store.read() == {"unpinnedPanels": []}
    assert store.write({"unpinnedPanels": ["memory"]}) == {"unpinnedPanels": ["memory"]}
    assert store.read() == {"unpinnedPanels": ["memory"]}
    assert PrefsStore(None).read() == {"unpinnedPanels": []}


async def test_vendored_scripts_are_served_with_a_long_cache(home):
    profile = Profile.init("web", home=str(home))
    async with Harness(profile, patch=[HTTP_OFF]) as h, client(h) as c:
        r = await c.get("/vendor/katex.min.js")
        assert r.status_code == 200 and r.headers["content-type"].startswith("application/javascript")
        assert r.headers["cache-control"] == "public, max-age=31536000, immutable"
        assert r.content == (VENDOR / "katex.min.js").read_bytes() and b"renderToString" in r.content
        assert "Khan Academy" in (VENDOR / "katex.LICENSE").read_text()
        assert (await c.get("/vendor/katex.LICENSE")).status_code == 404
        assert (await c.get("/vendor/nope.js")).status_code == 404
        assert "/vendor/katex.min.js" in (await c.get("/page/base/markdown.js")).text


async def test_workspace_files_api(home, workspace, tmp_path):
    profile = Profile.init("web", home=str(home))
    ws = workspace
    (ws / "src").mkdir()
    (ws / "src" / "a.py").write_text("print(1)\n")
    (ws / ".hidden").write_text("x")
    (ws / "blob.bin").write_bytes(b"\x00\x01\x02")
    async with Harness(profile, patch=[HTTP_OFF]) as h, client(h) as c:
        d = (await c.get("/api/workspaces/files")).json()
        assert d["path"] == "/" and d["root"] == str(ws.resolve())
        assert [e["name"] for e in d["entries"]] == ["src", ".hidden", "blob.bin"]
        assert d["entries"][0]["dir"] is True and d["entries"][1]["hidden"] is True
        d = (await c.get("/api/workspaces/files", params={"path": "/src"})).json()
        assert d["path"] == "/src" and d["entries"][0]["path"] == "/src/a.py" and d["entries"][0]["size"] == 9
        f = (await c.get("/api/workspaces/file", params={"path": "/src/a.py"})).json()
        assert f["text"] == "print(1)\n" and f["binary"] is False and f["truncated"] is False
        f = (await c.get("/api/workspaces/file", params={"path": "/blob.bin"})).json()
        assert f["binary"] is True and f["text"] == ""
        f = (await c.get("/api/workspaces/file", params={"path": "/src/a.py", "limit": 3})).json()
        assert f["text"] == "pri" and f["truncated"] is True
        assert (await c.get("/api/workspaces/file", params={"path": "/src"})).status_code == 404
        raw = await c.get("/api/workspaces/file/raw", params={"path": "/blob.bin"})
        assert (
            raw.status_code == 200
            and raw.content == b"\x00\x01\x02"
            and raw.headers["content-type"] == "application/octet-stream"
        )
        (ws / "pic.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        raw = await c.get("/api/workspaces/file/raw", params={"path": "/pic.png"})
        assert raw.headers["content-type"] == "image/png" and raw.headers["cache-control"] == "no-store"
        assert (await c.get("/api/workspaces/file/raw", params={"path": "/src"})).status_code == 404
        assert (await c.get("/api/workspaces/files", params={"path": "/../"})).status_code in (404, 422)
        # Another workspace root: the session's own directory.
        other = tmp_path / "other"
        other.mkdir()
        (other / "note.md").write_text("n")
        d = (await c.get("/api/workspaces/files", params={"root": str(other)})).json()
        assert [e["name"] for e in d["entries"]] == ["note.md"]


async def test_workspace_files_are_written_by_hand(home, workspace, tmp_path):
    profile = Profile.init("web", home=str(home))
    page = workspace / "page.html"
    page.write_text("<h1>Old title</h1>\n<p>Old title</p>\n")
    page.chmod(0o640)
    (tmp_path / "outside.txt").write_text("out")
    async with Harness(profile, patch=[HTTP_OFF]) as h, client(h) as c:
        read = (await c.get("/api/workspaces/file", params={"path": "/page.html"})).json()
        assert read["version"] == files.version(page)
        # The whole text, at the version it was read: a file written since is not overwritten.
        saved = await c.put(
            "/api/workspaces/file",
            json={"path": "/page.html", "text": "<h1>A</h1>\n<p>A</p>\n", "version": read["version"]},
        )
        assert saved.status_code == 200 and saved.json()["version"] == files.version(page) != read["version"]
        assert page.read_text() == "<h1>A</h1>\n<p>A</p>\n" and page.stat().st_mode & 0o777 == 0o640
        stale = await c.put(
            "/api/workspaces/file", json={"path": "/page.html", "text": "x", "version": read["version"]}
        )
        assert (
            stale.status_code == 409 and "written again" in stale.json()["detail"] and "<h1>A</h1>" in page.read_text()
        )
        assert (
            await c.put("/api/workspaces/file", json={"path": "/page.html", "text": "<h1>A</h1>\n<p>A</p>\n"})
        ).status_code == 200
        assert not [p.name for p in workspace.iterdir() if p.name.startswith(".page.html.")]  # no temporary file left
        # Only existing files inside the workspace.
        assert (await c.put("/api/workspaces/file", json={"path": "/new.txt", "text": "x"})).status_code == 404
        assert (await c.put("/api/workspaces/file", json={"path": "/../../outside.txt", "text": "x"})).status_code in (
            404,
            422,
        )
        assert (tmp_path / "outside.txt").read_text() == "out"


async def test_plugin_management_routes(home):
    profile = Profile.init("web", home=str(home))
    async with Harness(profile, patch=[HTTP_OFF]) as h, client(h) as c:
        r = await c.post("/api/plugins/install", json={"path": str(home / "missing")})
        assert r.status_code == 422 and "does not exist" in r.json()["detail"]
        flawed = home / "flawed"
        flawed.mkdir()
        (flawed / "pyproject.toml").write_text('[project]\nname = "flawed"\nversion = "0"\n', encoding="utf-8")
        (flawed / "flawed.py").write_text("import os\n", encoding="utf-8")
        r = await c.post("/api/plugins/install", json={"path": str(flawed)})  # sources with findings
        assert r.status_code == 422 and r.json()["detail"].startswith("rejected at checks\nlint: ")
        assert (await c.post("/api/restart")).status_code == 409  # unsupervised test harness
        assert (await c.post("/api/plugins/install", json={"path": "/x", "package": "y"})).status_code == 422
        assert (await c.post("/api/plugins/install", json={})).status_code == 422
        r = await c.post("/api/plugins/install", json={"package": "not a requirement"})
        assert r.status_code == 422 and "not a package requirement" in r.json()["detail"]
        r = await c.put("/api/plugins/entries/nope", json={"enabled": False})
        assert r.status_code == 409  # unknown entries are not user plugins either
        # Built-in bundles and their entries are read-only through the Web API.
        assert (await c.put("/api/plugins/bundles/base", json={"enabled": False})).status_code == 409
        assert (await c.delete("/api/plugins/bundles/base")).status_code == 409
        r = await c.put("/api/plugins/entries/llm", json={"enabled": False})
        assert r.status_code == 409 and "built in" in r.json()["detail"]
        assert (await c.put("/api/plugins/bundles/nope", json={"enabled": True})).status_code == 409
        assert (await c.delete("/api/plugins/bundles/nope")).status_code == 409
