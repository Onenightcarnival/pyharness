from __future__ import annotations

import asyncio
import base64
import contextlib
import mimetypes
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote, urlsplit

from pyxis_harness import package_toml

from .browser import LIMITS, ExportError, Tab, open_tab

PAGE: dict[str, Any] = package_toml(__file__)["page"]
SLIDES: dict[str, Any] = package_toml(__file__)["slides"]
ORIGIN: str = LIMITS["ORIGIN"]

# Every image of the document loaded, fonts ready, then a moment for scripts that draw after the load.
SETTLED = """
(async () => {
  await Promise.all([...document.images].map((image) => {
    image.loading = 'eager';
    return image.complete ? null : new Promise((done) => { image.onload = image.onerror = done; });
  }));
  await document.fonts.ready;
  await new Promise((done) => setTimeout(done, 100));
})()
"""
# Box (document coordinates) and text of each slide; a slide inside another one is part of it.
SLIDE_BOXES = """
(() => {
  const all = [...document.querySelectorAll(%s)];
  return all.filter((el) => !all.some((other) => other !== el && other.contains(el))).map((el) => {
    const box = el.getBoundingClientRect();
    return [box.left + scrollX, box.top + scrollY, box.width, box.height, (el.innerText || '').trim().slice(0, 2000)];
  });
})()
"""


@dataclass(frozen=True)
class Deck:
    """The slides of a document: CSS pixels of the first one; per slide a PNG, its CSS pixels and its text."""

    width: float
    height: float
    images: list[bytes]
    sizes: list[tuple[float, float]]
    texts: list[str]


def virtual_path(workspace: Any, path: str) -> str:
    """Path of a workspace file from the workspace root (``/site/index.html``). Raises ``ExportError``."""
    try:
        real = workspace.resolve(path)
        relative = real.relative_to(Path(workspace.root).resolve())
    except ValueError:
        raise ExportError(f"{path} is not a file of the workspace") from None
    if not real.is_file():
        raise ExportError(f"{path} is not a file of the workspace")
    return "/" + relative.as_posix()


def workspace_file(workspace: Any, virtual: str) -> Path | None:
    """The file a document asks for under ``ORIGIN``: inside the workspace root, outside what it protects."""
    root = Path(workspace.root).resolve()
    real = (root / virtual.lstrip("/")).resolve()
    if root not in real.parents or not real.is_file():
        return None
    if any(real == guarded or guarded in real.parents for guarded in getattr(workspace, "protected", [])):
        return None
    return real


def media_type(path: Path) -> str:
    guessed = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    textual = guessed.startswith("text/") or guessed.endswith(("json", "javascript", "xml"))
    return f"{guessed}; charset=utf-8" if textual else guessed


async def load(tab: Tab, workspace: Any, virtual: str, *, width: int, height: int, media: str | None = None) -> None:
    """
    Open a workspace document in the tab and wait until it has settled.

    | request of the document      | answer                                            |
    |------------------------------|---------------------------------------------------|
    | under ``ORIGIN``             | the workspace file at that path; 404 without one  |
    | `https:`                     | the network                                       |
    | anything else                | refused: no local address, no file of the machine |
    """

    async def answer(params: dict[str, Any]) -> None:
        request, url = params["requestId"], params["request"]["url"]
        with contextlib.suppress(ExportError):  # the tab is closing
            if url.startswith(ORIGIN + "/"):
                file = await asyncio.to_thread(workspace_file, workspace, unquote(urlsplit(url).path))
                if file is None or file.stat().st_size > LIMITS["MAX_FILE_BYTES"]:
                    await tab.call("Fetch.fulfillRequest", requestId=request, responseCode=404, body="")
                    return
                body = base64.b64encode(await asyncio.to_thread(file.read_bytes)).decode()
                headers = [{"name": "Content-Type", "value": media_type(file)}]
                await tab.call(
                    "Fetch.fulfillRequest", requestId=request, responseCode=200, responseHeaders=headers, body=body
                )
            elif url.startswith(("https://", "data:", "blob:")):
                await tab.call("Fetch.continueRequest", requestId=request)
            else:
                await tab.call("Fetch.failRequest", requestId=request, errorReason="BlockedByClient")

    loop = asyncio.get_running_loop()
    loaded: asyncio.Future[None] = loop.create_future()
    idle: asyncio.Future[None] = loop.create_future()

    def lifecycle(params: dict[str, Any]) -> None:
        if params.get("name") == "networkIdle" and loaded.done() and not idle.done():
            idle.set_result(None)

    tab.on("Fetch.requestPaused", answer)
    tab.on("Page.loadEventFired", lambda _: None if loaded.done() else loaded.set_result(None))
    tab.on("Page.lifecycleEvent", lifecycle)
    await tab.call("Fetch.enable", patterns=[{"urlPattern": "*"}])
    await tab.call("Page.enable")
    await tab.call("Page.setLifecycleEventsEnabled", enabled=True)
    await tab.call(
        "Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=PAGE["SCALE"], mobile=False
    )
    if media:
        await tab.call("Emulation.setEmulatedMedia", media=media)
    navigation = await tab.call("Page.navigate", url=ORIGIN + quote(virtual))
    if navigation.get("errorText"):
        raise ExportError(f"the document did not load: {navigation['errorText']}")
    try:
        await asyncio.wait_for(loaded, LIMITS["LOAD_TIMEOUT"])
    except TimeoutError:
        raise ExportError("the document did not finish loading") from None
    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(idle, LIMITS["IDLE_TIMEOUT"])
    await tab.evaluate(SETTLED)


async def pdf(executable: str, workspace: Any, virtual: str, *, scratch: Path | None = None) -> bytes:
    """The document printed: its own page size and margins where it names them, A4 otherwise; backgrounds kept."""
    async with open_tab(executable, scratch=scratch) as tab:
        await load(tab, workspace, virtual, width=PAGE["WIDTH"], height=PAGE["HEIGHT"])
        margins = {f"margin{side}": PAGE["MARGIN"] for side in ("Top", "Bottom", "Left", "Right")}
        printed = await tab.call(
            "Page.printToPDF",
            printBackground=True,
            preferCSSPageSize=True,
            paperWidth=PAGE["PAPER"][0],
            paperHeight=PAGE["PAPER"][1],
            **margins,
        )
        return base64.b64decode(printed["data"])


async def png(executable: str, workspace: Any, virtual: str, *, scratch: Path | None = None) -> bytes:
    """The whole page as it shows on a screen ``PAGE.WIDTH`` wide, cut at ``PAGE.MAX_HEIGHT``."""
    async with open_tab(executable, scratch=scratch) as tab:
        await load(tab, workspace, virtual, width=PAGE["WIDTH"], height=PAGE["HEIGHT"])
        size = (await tab.call("Page.getLayoutMetrics"))["cssContentSize"]
        clip = {
            "x": 0,
            "y": 0,
            "width": max(size["width"], PAGE["WIDTH"]),
            "height": min(max(size["height"], 1), PAGE["MAX_HEIGHT"]),
            "scale": 1,
        }
        shot = await tab.call("Page.captureScreenshot", format="png", clip=clip, captureBeyondViewport=True)
        return base64.b64decode(shot["data"])


async def deck(executable: str, workspace: Any, virtual: str, *, scratch: Path | None = None) -> Deck:
    """
    The slides of the document, each as an image.

    | step | effect                                                                              |
    |------|-------------------------------------------------------------------------------------|
    | 1    | the document is laid out for print in a window of the slide's size: every slide shows |
    | 2    | each element matching ``SLIDES.SELECTOR`` is captured at its box                     |
    """
    async with open_tab(executable, scratch=scratch) as tab:
        await load(tab, workspace, virtual, width=SLIDES["WIDTH"], height=SLIDES["HEIGHT"], media="print")
        boxes = await tab.evaluate(SLIDE_BOXES % repr(SLIDES["SELECTOR"]))
        if not boxes:
            raise ExportError(
                'the document has no slides: a slide is a <section class="slide"> (or an element with data-slide)'
            )
        if len(boxes) > SLIDES["MAX"]:
            raise ExportError(f"the document has {len(boxes)} slides; a presentation holds at most {SLIDES['MAX']}")
        hidden = [index + 1 for index, box in enumerate(boxes) if box[2] < 1 or box[3] < 1]
        if hidden:
            raise ExportError(
                f"slides {hidden} do not show when the document is printed: "
                "under @media print every slide must be visible, one after another"
            )
        images = []
        for left, top, width, height, _ in boxes:
            clip = {"x": left, "y": top, "width": width, "height": height, "scale": 1}
            shot = await tab.call("Page.captureScreenshot", format="png", clip=clip, captureBeyondViewport=True)
            images.append(base64.b64decode(shot["data"]))
        return Deck(
            width=boxes[0][2],
            height=boxes[0][3],
            images=images,
            sizes=[(box[2], box[3]) for box in boxes],
            texts=[box[4] for box in boxes],
        )
