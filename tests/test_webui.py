"""
Web UI: boot manifest, client modules, plugin calls, page preferences, vendored scripts, workspace file
browsing, the inspect ``ui`` topic.
"""

from __future__ import annotations

import json

import httpx

from pyxis_harness import Harness, Profile
from pyxis_harness_api import edits, preview
from pyxis_harness_web_ui import VENDOR, PrefsStore
from pyxis_harness_workspace import files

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
        assert next(s for s in webui.slots() if s["name"] == "file.renderers")["kind"] == "keyed"
        # The agent knows that an HTML file it writes is shown beside the conversation.
        assert "opens in that panel" in h.get("prompt").render("standard")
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
            r = await c.post("/plugins/uiplugin/call/stats", json={"echo": 1})
            assert r.json() == {"result": {"greeting": "hello", "echo": 1}}
            assert (await c.post("/plugins/uiplugin/call/slow", json={})).json() == {"result": "async ok"}
            assert (await c.post("/plugins/uiplugin/call/stats", json={"fail": True})).status_code == 422
            assert (await c.post("/plugins/uiplugin/call/stats", json=[1])).status_code == 422
            assert (await c.post("/plugins/uiplugin/call/missing", json={})).status_code == 404
        # The inspect topic lists slots and clients.
        tool = next(t for t in h.get("tools").list() if t.name == "harness_inspect")
        ui = json.loads(tool.invoke({"topic": "ui"}))
        assert ui["clients"][0]["entry"] == "uiplugin" and any(s["name"] == "rightbar.tabs" for s in ui["slots"])
    # Without the plugin its module leaves the manifest and the page still renders.
    async with Harness(profile, patch=[HTTP_OFF]) as h, client(h) as c:
        page = (await c.get("/")).text
        assert "window.__PYH_BOOT__ = " in page and '"id": "uiplugin"' not in page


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
        page = (await c.get("/")).text
        assert "/vendor/katex.min.js" in page


async def test_a_previewed_file_is_served_under_a_sandbox(home, workspace, tmp_path):
    profile = Profile.init("web", home=str(home))
    site = workspace / "site"
    (site / "css").mkdir(parents=True)
    (site / "index.html").write_text("<html><body><h1>Hi</h1><link href='css/a.css'></body></html>")
    (site / "css" / "a.css").write_text("h1{color:red}")
    (workspace / "secret.txt").write_text("outside the site, inside the workspace")
    other = tmp_path / "other"
    other.mkdir()
    (other / "page.html").write_text("<p>other workspace</p>")
    async with Harness(profile, patch=[HTTP_OFF]) as h, client(h) as c:
        key = preview.root_key(None)
        page = await c.get(f"/api/workspaces/preview/{key}/site/index.html")
        assert page.status_code == 200 and page.headers["content-type"].startswith("text/html")
        # The document reports that it loaded and keeps its scroll position: nothing outside the frame can read it.
        assert b"say('shown')" in page.content and b"<script data-pyxis-preview>" in page.content
        assert b"say('picked'" in page.content and b"say('edited'" in page.content  # pointing at and editing the page
        assert b"pyh-scroll:" in page.content and page.content.index(b"pyh-scroll:") < page.content.index(b"</body>")
        policy = dict(part.split(" ", 1) for part in page.headers["content-security-policy"].split("; "))
        base = f"http://t/api/workspaces/preview/{key}/"
        assert policy["sandbox"] == "allow-scripts allow-popups allow-popups-to-escape-sandbox"  # an origin of its own
        assert policy["default-src"] == "'none'" and policy["form-action"] == "'none'"
        assert policy["connect-src"] == f"data: blob: https: {base}"  # the workspace and https; not the harness API
        assert all("'self'" not in value for value in policy.values()) and page.headers["cache-control"] == "no-store"

        # A relative link of the document resolves under the same key.
        css = await c.get(f"/api/workspaces/preview/{key}/site/css/a.css")
        assert css.text == "h1{color:red}" and css.headers["content-type"].startswith("text/css")
        assert "content-security-policy" in css.headers and b"pyh-scroll" not in css.content

        # The stamp changes with any file of the document's directory, and only then.
        head = await c.head(f"/api/workspaces/preview/{key}/site/index.html")
        assert head.status_code == 200 and head.content == b""
        assert head.headers["x-preview-stamp"] == page.headers["x-preview-stamp"]
        (workspace / "secret.txt").write_text("changed")
        assert (await c.head(f"/api/workspaces/preview/{key}/site/index.html")).headers[
            "x-preview-stamp"
        ] == page.headers["x-preview-stamp"]
        (site / "css" / "a.css").write_text("h1{color:blue}")
        assert (await c.head(f"/api/workspaces/preview/{key}/site/index.html")).headers[
            "x-preview-stamp"
        ] != page.headers["x-preview-stamp"]

        # Nothing outside the workspace; another workspace has its own key.
        assert (await c.get(f"/api/workspaces/preview/{key}/site/%2e%2e/%2e%2e/%2e%2e/etc/hosts")).status_code in (
            404,
            422,
        )
        assert (await c.get(f"/api/workspaces/preview/{key}/site")).status_code == 404
        assert (await c.get("/api/workspaces/preview/!!/x.html")).status_code == 422
        elsewhere = await c.get(f"/api/workspaces/preview/{preview.root_key(str(other))}/page.html")
        assert elsewhere.status_code == 200 and b"other workspace" in elsewhere.content
    assert preview.root_of(preview.root_key("/a/b c/笔记")) == "/a/b c/笔记" and preview.root_of("_") is None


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


def test_a_text_of_a_page_is_replaced_in_its_source():
    source = (
        "<!doctype html>\r\n<html><head><title>T &amp; t</title><style>p { color: red; }</style></head>\r\n"
        '<body>\r\n  <h1 class="a">\r\n    Q2 &lt;report&gt;\r\n  </h1>\r\n'
        "  <p>one<br>two <b>bold</b> tail</p><!-- c --><p>one</p>\r\n"
        '  <script>var x = "<p>one</p>";</script>\r\n  <ul><li>one<li>caf&eacute;</ul>\r\n</body></html>'
    )
    shown = [(run.parent, run.text) for run in edits.text_runs(source) if run.text.strip()]
    assert shown == [
        ("title", "T & t"),
        ("h1", "\n    Q2 <report>\n  "),  # as a browser holds it: references decoded, line ends as \n
        ("p", "one"),
        ("p", "two "),
        ("b", "bold"),
        ("p", " tail"),
        ("p", "one"),
        ("li", "one"),
        ("li", "café"),
    ]  # the script's text is not text of the page
    changed = edits.replace_text(source, "one", "ONE & <1>", 1, "p")
    assert changed == source.replace("<!-- c --><p>one</p>", "<!-- c --><p>ONE &amp; &lt;1&gt;</p>")
    heading = edits.replace_text(source, "\n    Q2 <report>\n  ", "\n    Q3\n  ", 0, "h1")
    assert '<h1 class="a">\r\n    Q3\r\n  </h1>' in heading  # the file's line ends kept
    assert "<li>tea</ul>" in edits.replace_text(source, "café", "tea", 0, "li")
    # A text under an element the browser added is found when it stands once in the file.
    assert "<td>X</td>" in edits.replace_text("<table><tr><td>x</td></tr></table>", "x", "X", 0, "td")
    assert edits.replace_text("<p>a<div>b</div> tail", " tail", " end", 0, "body").endswith("</div> end")
    for old, occurrence, parent in (("one", 2, "p"), ("absent", 0, "p"), ('var x = "<p>one</p>";', 0, "script")):
        try:
            edits.replace_text(source, old, "x", occurrence, parent)
        except edits.EditError as exc:
            assert "a script of the page wrote it" in str(exc)
        else:
            raise AssertionError(old)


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
        # One text of the page, in its source.
        done = await c.post(
            "/api/workspaces/file/text",
            json={"path": "/page.html", "old": "A", "new": "B & C", "occurrence": 0, "parent": "p"},
        )
        assert done.status_code == 200 and page.read_text() == "<h1>A</h1>\n<p>B &amp; C</p>\n"
        made = await c.post(
            "/api/workspaces/file/text", json={"path": "/page.html", "old": "made by a script", "new": "x"}
        )
        assert made.status_code == 409 and "a script of the page wrote it" in made.json()["detail"]
        # Only existing files inside the workspace.
        assert (await c.put("/api/workspaces/file", json={"path": "/new.txt", "text": "x"})).status_code == 404
        assert (await c.put("/api/workspaces/file", json={"path": "/../../outside.txt", "text": "x"})).status_code in (
            404,
            422,
        )
        assert (
            await c.post("/api/workspaces/file/text", json={"path": "/nope.html", "old": "a", "new": "b"})
        ).status_code == 404
        assert (tmp_path / "outside.txt").read_text() == "out"


async def test_plugin_management_routes(home):
    profile = Profile.init("web", home=str(home))
    async with Harness(profile, patch=[HTTP_OFF]) as h, client(h) as c:
        r = await c.post("/api/plugins/install", json={"path": str(home / "missing")})
        assert r.status_code == 422 and "does not exist" in r.json()["detail"]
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
