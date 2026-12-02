"""Exports of workspace documents: single-file HTML, the presentation writer, the routes, the tool, the browser."""

from __future__ import annotations

import io
import re
import struct
import zipfile
from xml.dom import minidom

import httpx
import pytest

from pyxis_harness import Harness, Profile
from pyxis_harness_export import Deck, ExportError, find_browser
from pyxis_harness_export.pptx import presentation
from pyxis_harness_export.render import workspace_file
from pyxis_harness_export.standalone import single_file
from pyxis_harness_workspace import Workspace

HTTP_OFF = {"id": "http", "config": {"serve": False}}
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


def test_a_presentation_holds_one_picture_per_slide():
    deck = Deck(1280, 720, [PNG, PNG], [(1280, 720), (640, 720)], ['Title & "quotes"', ""])
    archive = zipfile.ZipFile(io.BytesIO(presentation(deck)))
    names = archive.namelist()
    for name in names:
        if name.endswith((".xml", ".rels")):
            minidom.parseString(archive.read(name))  # every part is well-formed XML
    assert [n for n in names if n.startswith("ppt/slides/slide")] == ["ppt/slides/slide1.xml", "ppt/slides/slide2.xml"]
    assert archive.read("ppt/media/image2.png") == PNG
    root = archive.read("ppt/presentation.xml").decode()
    assert '<p:sldSz cx="12192000" cy="6858000"/>' in root and root.count("<p:sldId ") == 2
    first, second = (archive.read(f"ppt/slides/slide{n}.xml").decode() for n in (1, 2))
    assert 'descr="Title &amp; &quot;quotes&quot;"' in first or "descr='Title &amp; \"quotes\"'" in first
    assert '<a:off x="0" y="0"/><a:ext cx="12192000" cy="6858000"/>' in first
    assert '<a:off x="3048000" y="0"/><a:ext cx="6096000" cy="6858000"/>' in second  # narrower: fitted and centred
    types = archive.read("[Content_Types].xml").decode()
    assert types.count("presentationml.slide+xml") == 2 and 'Extension="png"' in types


async def test_export_routes_and_the_tool(home, workspace):
    site(workspace)
    (workspace / "notes.md").write_text("# n")
    profile = Profile.init("web", home=str(home))
    no_browser = {"id": "export", "config": {"browser": str(home / "no-such-browser")}}
    async with Harness(profile, patch=[HTTP_OFF, no_browser]) as h, client(h) as c:
        described = (await c.get("/api/export/formats")).json()
        assert described["browser"] is False and described["sources"] == [".html", ".htm"]
        assert [f["id"] for f in described["formats"]] == ["pdf", "png", "pptx", "html"]
        got = await c.get("/api/export", params={"path": "/site/page.html", "format": "html"})
        assert got.status_code == 200 and got.headers["content-type"].startswith("text/html")
        assert got.headers["content-disposition"] == "attachment; filename*=UTF-8''page.standalone.html"
        assert b"data:image/png;base64," in got.content
        # Without a browser the rendered formats say so; other refusals name their reason.
        missing = await c.get("/api/export", params={"path": "/site/page.html", "format": "pdf"})
        assert missing.status_code == 503 and "Chrome" in missing.json()["detail"]
        for params in (
            {"path": "/site/page.html", "format": "docx"},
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
        assert "pptx" in h.get("prompt").render("standard")


@needs_browser
async def test_the_browser_renders_pdf_image_and_slides(home, workspace):
    site(workspace)
    (workspace / "data").mkdir()
    (workspace / "data" / "note.txt").write_text("beside")
    (workspace / "deck.html").write_text(DECK)
    profile = Profile.init("web", home=str(home))
    async with Harness(profile, patch=[HTTP_OFF]) as h, client(h) as c:
        service = h.get("export")
        ws = service.workspace(None)
        printed = await c.get("/api/export", params={"path": "/deck.html", "format": "pdf"})
        assert printed.status_code == 200 and printed.content.startswith(b"%PDF-")
        assert len(re.findall(rb"/Type\s*/Page\b(?!s)", printed.content)) == 2  # one page per slide
        assert b"/MediaBox [0 0 960 540]" in printed.content  # at the slide's size: 1280 x 720 CSS pixels
        image = (await service.export(ws, "/site/page.html", "png")).data
        assert image.startswith(b"\x89PNG") and struct.unpack(">I", image[16:20])[0] == 2560  # 1280 px, twice as dense
        deck = await c.get("/api/export", params={"path": "/deck.html", "format": "pptx"})
        assert deck.headers["content-disposition"].endswith("deck.pptx")
        archive = zipfile.ZipFile(io.BytesIO(deck.content))
        assert len([n for n in archive.namelist() if n.startswith("ppt/media/")]) == 2
        # The document read the file beside it; a local address is refused; a missing file is a 404.
        second = minidom.parseString(archive.read("ppt/slides/slide2.xml")).getElementsByTagName("p:cNvPr")[1]
        assert second.getAttribute("descr").split() == ["Two", "beside", "|", "refused", "|", "status", "404"]
        # A page without slides, and a deck whose slides do not show in print, say what is missing.
        with pytest.raises(ExportError, match="no slides"):
            await service.export(ws, "/site/page.html", "pptx")
        (workspace / "screen-only.html").write_text(DECK.replace("display: block !important;", ""))
        with pytest.raises(ExportError, match=r"slides \[2\] do not show"):
            await service.export(ws, "/screen-only.html", "pptx")
        assert not any(
            (home / "profiles" / "web" / "data" / "export").glob("browser-*")
        )  # the browser's profile is gone
