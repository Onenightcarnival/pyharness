"""HTML documents: the sandboxed preview, text replaced in the source, exports, the tool, the browser."""

from __future__ import annotations

import os
import re
import shlex
import struct
import sys

import httpx
import pytest

from pyxis_harness import Harness, Profile
from pyxis_harness_html import HtmlError, Launch, find_browser, open_tab, preview, source
from pyxis_harness_html.files import virtual_path, workspace_file
from pyxis_harness_html.render import load
from pyxis_harness_html.standalone import single_file
from pyxis_harness_workspaces import Workspace, files

HTTP_OFF = {"id": "http", "config": {"serve": False}}
# Arguments the browser needs where the tests run, e.g. `--no-sandbox` inside a container.
ARGUMENTS = shlex.split(os.environ.get("PYH_TEST_BROWSER_ARGUMENTS", ""))
HTML = {"id": "html", "config": {"arguments": ARGUMENTS}}
PNG = (  # one transparent pixel
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
    b"\x00\x00\x00\rIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
)
DECK = """<!doctype html><html><head><meta charset="utf-8"><style>
  body { margin: 0; } h1, p { margin: 0; }
  .slide { display: none; width: 100vw; height: 100vh; overflow: hidden; background: #14532d; color: #fff; }
  .slide.active { display: block; }
  @page { size: 1280px 720px; margin: 0; }
  @media print { .slide { display: block !important; width: 1280px; height: 720px; break-after: page; } }
</style></head><body>
<section class="slide active"><h1>One</h1></section><section class="slide"><h1>Two</h1><p id="out"></p></section>
<script>
  const probe = (url) => fetch(url).then((r) => r.ok ? r.text() : 'status ' + r.status, () => 'refused');
  Promise.all([probe('data/note.txt'), probe('http://127.0.0.1:9/'), probe('/missing.txt')]).then((got) => {
    document.getElementById('out').textContent = got.join(' | ');
  });
</script></body></html>"""
needs_browser = pytest.mark.skipif(find_browser() is None, reason="no Chromium-family browser on this machine")


def client(h):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=h.get("http").app), base_url="http://t", timeout=120)


def site(root):
    (root / "site" / "css").mkdir(parents=True)
    (root / "site" / "img").mkdir()
    (root / "site" / "css" / "a.css").write_text("h1 { background: url('../img/dot.png'); }")
    (root / "site" / "img" / "dot.png").write_bytes(PNG)
    (root / "site" / "app.js").write_text("document.title = '</script>';")
    (root / "site" / "page.html").write_text(
        '<html><head><link rel="stylesheet" href="css/a.css" media="screen">'
        '<link rel="stylesheet" href="https://cdn.example/x.css">'
        "<style>p { background: url(img/dot.png); }</style></head>"
        '<body><h1>Hi</h1><img src="img/dot.png" alt=""><img src="missing.png" alt="">'
        '<script src="app.js" defer></script></body></html>'
    )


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
        page = await c.get(f"/api/html/preview/{key}/site/index.html")
        assert page.status_code == 200 and page.headers["content-type"].startswith("text/html")
        # The document reports that it loaded and keeps its scroll position: nothing outside the frame can read it.
        assert b'say("shown")' in page.content and b"<script data-pyxis-preview>" in page.content
        assert b'say("picked"' in page.content and b'say("edited"' in page.content  # pointing at and editing the page
        assert b"pyh-scroll:" in page.content and page.content.index(b"pyh-scroll:") < page.content.index(b"</body>")
        policy = dict(part.split(" ", 1) for part in page.headers["content-security-policy"].split("; "))
        base = f"http://t/api/html/preview/{key}/"
        assert policy["sandbox"] == "allow-scripts allow-popups allow-popups-to-escape-sandbox"  # an origin of its own
        assert policy["default-src"] == "'none'" and policy["form-action"] == "'none'"
        assert policy["connect-src"] == f"data: blob: https: {base}"  # the workspace and https; not the harness API
        assert all("'self'" not in value for value in policy.values()) and page.headers["cache-control"] == "no-store"

        # A relative link of the document resolves under the same key.
        css = await c.get(f"/api/html/preview/{key}/site/css/a.css")
        assert css.text == "h1{color:red}" and css.headers["content-type"].startswith("text/css")
        assert "content-security-policy" in css.headers and b"pyh-scroll" not in css.content

        # The stamp changes with any file of the document's directory, and only then.
        head = await c.head(f"/api/html/preview/{key}/site/index.html")
        assert head.status_code == 200 and head.content == b""
        assert head.headers["x-preview-stamp"] == page.headers["x-preview-stamp"]
        (workspace / "secret.txt").write_text("changed")
        assert (await c.head(f"/api/html/preview/{key}/site/index.html")).headers["x-preview-stamp"] == page.headers[
            "x-preview-stamp"
        ]
        (site / "css" / "a.css").write_text("h1{color:blue}")
        assert (await c.head(f"/api/html/preview/{key}/site/index.html")).headers["x-preview-stamp"] != page.headers[
            "x-preview-stamp"
        ]

        # Nothing outside the workspace; another workspace has its own key.
        assert (await c.get(f"/api/html/preview/{key}/site/%2e%2e/%2e%2e/%2e%2e/etc/hosts")).status_code in (
            404,
            422,
        )
        assert (await c.get(f"/api/html/preview/{key}/site")).status_code == 404
        assert (await c.get("/api/html/preview/!!/x.html")).status_code == 422
        elsewhere = await c.get(f"/api/html/preview/{preview.root_key(str(other))}/page.html")
        assert elsewhere.status_code == 200 and b"other workspace" in elsewhere.content
    assert preview.root_of(preview.root_key("/a/b c/笔记")) == "/a/b c/笔记" and preview.root_of("_") is None


def test_a_text_of_a_page_is_replaced_in_its_source():
    markup = (
        "<!doctype html>\r\n<html><head><title>T &amp; t</title><style>p { color: red; }</style></head>\r\n"
        '<body>\r\n  <h1 class="a">\r\n    Q2 &lt;report&gt;\r\n  </h1>\r\n'
        "  <p>one<br>two <b>bold</b> tail</p><!-- c --><p>one</p>\r\n"
        '  <script>var x = "<p>one</p>";</script>\r\n  <ul><li>one<li>caf&eacute;</ul>\r\n</body></html>'
    )
    shown = [(run.parent, run.text) for run in source.text_runs(markup) if run.text.strip()]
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
    changed = source.replace_text(markup, "one", "ONE & <1>", 1, "p")
    assert changed == markup.replace("<!-- c --><p>one</p>", "<!-- c --><p>ONE &amp; &lt;1&gt;</p>")
    heading = source.replace_text(markup, "\n    Q2 <report>\n  ", "\n    Q3\n  ", 0, "h1")
    assert '<h1 class="a">\r\n    Q3\r\n  </h1>' in heading  # the file's line ends kept
    assert "<li>tea</ul>" in source.replace_text(markup, "café", "tea", 0, "li")
    # A text under an element the browser added is found when it stands once in the file.
    assert "<td>X</td>" in source.replace_text("<table><tr><td>x</td></tr></table>", "x", "X", 0, "td")
    assert source.replace_text("<p>a<div>b</div> tail", " tail", " end", 0, "body").endswith("</div> end")
    for old, occurrence, parent in (("one", 2, "p"), ("absent", 0, "p"), ('var x = "<p>one</p>";', 0, "script")):
        try:
            source.replace_text(markup, old, "x", occurrence, parent)
        except HtmlError as exc:
            assert "a script of the page wrote it" in str(exc)
        else:
            raise AssertionError(old)


async def test_a_text_of_a_page_is_written_into_its_file(home, workspace, tmp_path):
    profile = Profile.init("web", home=str(home))
    page = workspace / "page.html"
    page.write_text("<h1>A</h1>\n<p>A</p>\n")
    (tmp_path / "outside.html").write_text("<p>A</p>")
    async with Harness(profile, patch=[HTTP_OFF]) as h, client(h) as c:
        done = await c.post(
            "/api/html/text", json={"path": "/page.html", "old": "A", "new": "B & C", "occurrence": 0, "parent": "p"}
        )
        assert done.status_code == 200 and page.read_text() == "<h1>A</h1>\n<p>B &amp; C</p>\n"
        assert done.json()["version"] == files.version(page)
        made = await c.post("/api/html/text", json={"path": "/page.html", "old": "made by a script", "new": "x"})
        assert made.status_code == 409 and "a script of the page wrote it" in made.json()["detail"]
        assert (await c.post("/api/html/text", json={"path": "/nope.html", "old": "a", "new": "b"})).status_code == 404
        outside = await c.post("/api/html/text", json={"path": "/../../outside.html", "old": "A", "new": "b"})
        assert outside.status_code in (404, 422) and (tmp_path / "outside.html").read_text() == "<p>A</p>"


def test_a_single_file_page_holds_the_workspace_files_it_links(tmp_path):
    site(tmp_path)
    (tmp_path.parent / "outside.css").write_text("x")
    ws = Workspace(tmp_path.resolve(), True)
    page = single_file(ws, "/site/page.html").decode()
    dot = "data:image/png;base64,iVBORw0KGgo"
    assert f'<style media="screen">\nh1 {{ background: url("{dot}' in page  # a stylesheet, its own links resolved
    assert f'<style>p {{ background: url("{dot}' in page and f'<img src="{dot}' in page
    assert "<script defer>\ndocument.title = '<\\/script>';\n</script>" in page  # the script cannot end its element
    assert 'href="https://cdn.example/x.css"' in page and 'src="missing.png"' in page  # remote and missing: as written
    assert "css/a.css" not in page and "app.js" not in page
    # A document reads the files of its workspace and nothing else.
    assert workspace_file(ws, "/site/img/dot.png") is not None
    assert workspace_file(ws, "/../outside.css") is None and workspace_file(ws, "/site") is None
    guarded = Workspace(tmp_path.resolve(), True, [tmp_path.resolve() / "site" / "img"])
    assert workspace_file(guarded, "/site/img/dot.png") is None


async def test_export_routes_and_the_tool(home, workspace):
    site(workspace)
    (workspace / "notes.md").write_text("# n")
    profile = Profile.init("web", home=str(home))
    no_browser = {"id": "html", "config": {"browser": str(home / "no-such-browser")}}
    async with Harness(profile, patch=[HTTP_OFF, no_browser]) as h, client(h) as c:
        described = (await c.get("/api/html/export/formats")).json()
        assert described["browser"] is False and described["sources"] == [".html", ".htm"]
        assert [f["id"] for f in described["formats"]] == ["pdf", "png", "html"]
        got = await c.get("/api/html/export", params={"path": "/site/page.html", "format": "html"})
        assert got.status_code == 200 and got.headers["content-type"].startswith("text/html")
        assert got.headers["content-disposition"] == "attachment; filename*=UTF-8''page.standalone.html"
        assert b"data:image/png;base64," in got.content
        # Without a browser the rendered formats say so; other refusals name their reason.
        missing = await c.get("/api/html/export", params={"path": "/site/page.html", "format": "pdf"})
        assert missing.status_code == 503 and "Chrome" in missing.json()["detail"]
        for params in (
            {"path": "/site/page.html", "format": "pptx"},
            {"path": "/notes.md", "format": "html"},
            {"path": "/nope.html", "format": "html"},
            {"path": "/../../etc/hosts", "format": "html"},
        ):
            assert (await c.get("/api/html/export", params=params)).status_code == 422
        # The agent's tool writes the export into the workspace, beside the source.
        tool = next(t for t in h.get("tools").list() if t.name == "html_export")
        assert "exported /site/page.html as /site/page.standalone.html" in await tool.ainvoke(
            {"file_path": "/site/page.html", "format": "html"}
        )
        assert b"data:image/png" in (workspace / "site" / "page.standalone.html").read_bytes()
        placed = await tool.ainvoke({"file_path": "site/page.html", "format": "html", "output_path": "/out/one.html"})
        assert "as /out/one.html" in placed and (workspace / "out" / "one.html").is_file()
        assert "export failed" in await tool.ainvoke({"file_path": "/site/page.html", "format": "pdf"})
        refused = await tool.ainvoke(
            {"file_path": "/site/page.html", "format": "html", "output_path": "/site/page.html"}
        )
        assert "cannot hold the export" in refused and "<link" in (workspace / "site" / "page.html").read_text()
        guidance = h.get("prompt").render("standard")
        assert "html_export" in guidance and "opens in the panel beside the conversation" in guidance


@needs_browser
async def test_the_browser_renders_pdf_and_image(home, workspace):
    site(workspace)
    (workspace / "data").mkdir()
    (workspace / "data" / "note.txt").write_text("beside")
    (workspace / "deck.html").write_text(DECK)
    profile = Profile.init("web", home=str(home))
    async with Harness(profile, patch=[HTTP_OFF, HTML]) as h, client(h) as c:
        service = h.get("html")
        ws = service.workspace(None)
        printed = await c.get("/api/html/export", params={"path": "/deck.html", "format": "pdf"})
        assert printed.status_code == 200 and printed.content.startswith(b"%PDF-")
        assert printed.headers["content-disposition"].endswith("deck.pdf")
        assert len(re.findall(rb"/Type\s*/Page\b(?!s)", printed.content)) == 2  # one page per slide
        assert b"/MediaBox [0 0 960 540]" in printed.content  # at the slide's size: 1280 x 720 CSS pixels
        image = (await service.export(ws, "/site/page.html", "png")).data
        assert image.startswith(b"\x89PNG") and struct.unpack(">I", image[16:20])[0] == 2560  # 1280 px, twice as dense
        # The document reads the file beside it; a local address is refused; a missing file is a 404.
        scratch = home / "profiles" / "web" / "data" / "html"
        async with open_tab(Launch(service.browser(), tuple(ARGUMENTS), scratch)) as tab:
            await load(tab, ws, virtual_path(ws, "/deck.html"), width=1280, height=720)
            assert await tab.evaluate("document.getElementById('out').textContent") == "beside | refused | status 404"
        # Every browser's profile is gone; a failure names what is left.
        assert sorted(p.relative_to(scratch).as_posix() for p in scratch.rglob("*")) == []


async def test_a_browser_that_does_not_start_says_why(home, workspace):
    site(workspace)
    profile = Profile.init("web", home=str(home))
    not_a_browser = {"id": "html", "config": {"browser": sys.executable}}  # exits at once: it knows no such flags
    async with Harness(profile, patch=[HTTP_OFF, not_a_browser]) as h, client(h) as c:
        refused = await c.get("/api/html/export", params={"path": "/site/page.html", "format": "pdf"})
        assert refused.status_code == 422 and "the browser exited with code" in refused.json()["detail"]
        assert "headless" in refused.json()["detail"]  # its own words, quoted
