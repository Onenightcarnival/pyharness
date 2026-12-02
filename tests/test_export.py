"""Exports of workspace documents: single-file HTML, the routes, the tool, the browser."""

from __future__ import annotations

import os
import re
import shlex
import struct
import sys

import httpx
import pytest

from pyxis_harness import Harness, Profile
from pyxis_harness_export import Launch, find_browser, open_tab
from pyxis_harness_export.render import load, virtual_path, workspace_file
from pyxis_harness_export.standalone import single_file
from pyxis_harness_workspace import Workspace

HTTP_OFF = {"id": "http", "config": {"serve": False}}
# Arguments the browser needs where the tests run, e.g. `--no-sandbox` inside a container.
ARGUMENTS = shlex.split(os.environ.get("PYH_TEST_BROWSER_ARGUMENTS", ""))
EXPORT = {"id": "export", "config": {"arguments": ARGUMENTS}}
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
    no_browser = {"id": "export", "config": {"browser": str(home / "no-such-browser")}}
    async with Harness(profile, patch=[HTTP_OFF, no_browser]) as h, client(h) as c:
        described = (await c.get("/api/export/formats")).json()
        assert described["browser"] is False and described["sources"] == [".html", ".htm"]
        assert [f["id"] for f in described["formats"]] == ["pdf", "png", "html"]
        got = await c.get("/api/export", params={"path": "/site/page.html", "format": "html"})
        assert got.status_code == 200 and got.headers["content-type"].startswith("text/html")
        assert got.headers["content-disposition"] == "attachment; filename*=UTF-8''page.standalone.html"
        assert b"data:image/png;base64," in got.content
        # Without a browser the rendered formats say so; other refusals name their reason.
        missing = await c.get("/api/export", params={"path": "/site/page.html", "format": "pdf"})
        assert missing.status_code == 503 and "Chrome" in missing.json()["detail"]
        for params in (
            {"path": "/site/page.html", "format": "pptx"},
            {"path": "/notes.md", "format": "html"},
            {"path": "/nope.html", "format": "html"},
            {"path": "/../../etc/hosts", "format": "html"},
        ):
            assert (await c.get("/api/export", params=params)).status_code == 422
        # The agent's tool writes the export into the workspace, beside the source.
        tool = next(t for t in h.get("tools").list() if t.name == "export_file")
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
        assert "export_file" in h.get("prompt").render("standard")


@needs_browser
async def test_the_browser_renders_pdf_and_image(home, workspace):
    site(workspace)
    (workspace / "data").mkdir()
    (workspace / "data" / "note.txt").write_text("beside")
    (workspace / "deck.html").write_text(DECK)
    profile = Profile.init("web", home=str(home))
    async with Harness(profile, patch=[HTTP_OFF, EXPORT]) as h, client(h) as c:
        service = h.get("export")
        ws = service.workspace(None)
        printed = await c.get("/api/export", params={"path": "/deck.html", "format": "pdf"})
        assert printed.status_code == 200 and printed.content.startswith(b"%PDF-")
        assert printed.headers["content-disposition"].endswith("deck.pdf")
        assert len(re.findall(rb"/Type\s*/Page\b(?!s)", printed.content)) == 2  # one page per slide
        assert b"/MediaBox [0 0 960 540]" in printed.content  # at the slide's size: 1280 x 720 CSS pixels
        image = (await service.export(ws, "/site/page.html", "png")).data
        assert image.startswith(b"\x89PNG") and struct.unpack(">I", image[16:20])[0] == 2560  # 1280 px, twice as dense
        # The document reads the file beside it; a local address is refused; a missing file is a 404.
        scratch = home / "profiles" / "web" / "data" / "export"
        async with open_tab(Launch(service.browser(), tuple(ARGUMENTS), scratch)) as tab:
            await load(tab, ws, virtual_path(ws, "/deck.html"), width=1280, height=720)
            assert await tab.evaluate("document.getElementById('out').textContent") == "beside | refused | status 404"
        assert not any(scratch.glob("browser-*"))  # the browser's profile is gone


async def test_a_browser_that_does_not_start_says_why(home, workspace):
    site(workspace)
    profile = Profile.init("web", home=str(home))
    not_a_browser = {"id": "export", "config": {"browser": sys.executable}}  # exits at once: it knows no such flags
    async with Harness(profile, patch=[HTTP_OFF, not_a_browser]) as h, client(h) as c:
        refused = await c.get("/api/export", params={"path": "/site/page.html", "format": "pdf"})
        assert refused.status_code == 422 and "the browser exited with code" in refused.json()["detail"]
        assert "headless" in refused.json()["detail"]  # its own words, quoted
