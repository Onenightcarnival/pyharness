from __future__ import annotations

import asyncio
import contextlib
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, ClassVar

from pyxis_harness import Service, package_prompts

from . import render
from .browser import Launch, find_browser
from .config import Config
from .errors import HtmlError, NoBrowser
from .files import virtual_path
from .routes import build_router
from .standalone import single_file
from .tools import build_tools

PROMPTS = package_prompts(__file__)["service"]
PROMPT_ORDER = 141
SOURCES = (".html", ".htm")  # documents of this plugin


@dataclass(frozen=True)
class Format:
    """A file type of an export: the suffix of its file, its media type, whether a browser renders it."""

    suffix: str
    media_type: str
    browser: bool


FORMATS: dict[str, Format] = {
    "pdf": Format(".pdf", "application/pdf", True),
    "png": Format(".png", "image/png", True),
    "html": Format(".standalone.html", "text/html; charset=utf-8", False),
}


@dataclass(frozen=True)
class Exported:
    name: str
    media_type: str
    data: bytes


class HtmlService(Service):
    """HTML documents of the workspace: shown as live pages, edited in place, exported as PDF, image or single file."""

    key = "html"
    name = "pyxis-harness-html"
    inject: ClassVar[list[str]] = []
    Config = Config

    def __init__(self, ctx: Any, config: Config) -> None:
        super().__init__(ctx, config)
        self._slots = asyncio.Semaphore(config.concurrency)
        self._scratch: Path | None = None

    async def start(self) -> None:
        profile = self.ctx.get("profile", None)
        if profile is not None and hasattr(profile, "data"):
            self._scratch = Path(profile.data) / "html"
        self.ctx.on("app/ready", self._mount)

    def _mount(self) -> None:
        """
        What the plugin adds, by what the harness has.

        | present              | added                                                         |
        |----------------------|---------------------------------------------------------------|
        | the tools service    | `html_export` and its guidance (`EXPORT`)                     |
        | an HTTP server       | the routes under `/api/html`                                  |
        | the Web UI           | the browser module and the guidance about the panel (`PREVIEW`) |
        """
        tools, prompt = self.ctx.get("tools", None), self.ctx.get("prompt", None)
        if self.config.agent_tool and tools is not None:
            for tool in build_tools(self):
                tools.register(tool, approval=self.config.approval, tags=("html",))
            if prompt is not None:
                prompt.add("plugin:html:export", PROMPTS["EXPORT"], order=PROMPT_ORDER + 1)
        http = self.ctx.get("http", None)
        if http is None or not hasattr(http, "include_router"):
            return
        http.include_router(build_router(self), prefix="/api/html", tags=[self.name])
        webui = self.ctx.get("webui", None)
        if webui is not None and hasattr(webui, "register_client"):
            webui.register_client(Path(__file__).with_name("client.js"))
            if prompt is not None:
                prompt.add("plugin:html:preview", PROMPTS["PREVIEW"], order=PROMPT_ORDER)

    # ------------------------------------------------------------------ what there is
    def browser(self) -> str | None:
        return find_browser(self.config.browser)

    def describe(self) -> dict[str, Any]:
        return {
            "browser": self.browser() is not None,
            "sources": list(SOURCES),
            "formats": [{"id": key, "suffix": f.suffix, "browser": f.browser} for key, f in FORMATS.items()],
        }

    def workspace(self, root: str | None) -> Any:
        """The workspace at ``root``; the default one without it. Raises ``HtmlError``."""
        workspaces = self.ctx.get("workspace", None)
        if workspaces is None or not hasattr(workspaces, "open"):
            raise HtmlError("this harness has no workspace")
        try:
            return workspaces.open(root)
        except ValueError as exc:
            raise HtmlError(str(exc)) from None

    # ------------------------------------------------------------------ exporting
    async def export(self, workspace: Any, path: str, kind: str) -> Exported:
        """
        A document of the workspace as another file type.

        | ``kind`` | made by                                                    |
        |----------|------------------------------------------------------------|
        | `pdf`    | the browser printing the document                          |
        | `png`    | the browser capturing the whole page                       |
        | `html`   | ``standalone.single_file``: no browser                     |
        """
        target = FORMATS.get(kind)
        if target is None:
            raise HtmlError(f"{kind!r} is not an export format; one of {', '.join(FORMATS)}")
        virtual = virtual_path(workspace, path)
        if not virtual.lower().endswith(SOURCES):
            raise HtmlError(f"{virtual} is not an HTML document; exports start from one")
        name = PurePosixPath(virtual).stem + target.suffix
        if not target.browser:
            return Exported(name, target.media_type, await asyncio.to_thread(single_file, workspace, virtual))
        executable = self.browser()
        if executable is None:
            raise NoBrowser(
                "no Chrome, Chromium or Edge on this machine: pdf and png are rendered by one "
                "(install one, or set `browser` in the export plugin's configuration)"
            )
        async with self._slots:
            launch = Launch(executable, tuple(self.config.arguments), self._scratch)
            data = await (render.pdf if kind == "pdf" else render.png)(launch, workspace, virtual)
        return Exported(name, target.media_type, data)

    async def export_into(self, session_id: str | None, path: str, kind: str, output: str | None) -> dict[str, Any]:
        """Export a document of the session's workspace and write the result there; ``{"path", "bytes"}``."""
        record: dict[str, Any] | None = None
        agents = self.ctx.get("agents", None)
        if session_id and agents is not None and hasattr(agents, "get_session"):
            with contextlib.suppress(Exception):
                record = await agents.get_session(session_id)
        workspace = self.workspace((record or {}).get("workspace"))
        exported = await self.export(workspace, path, kind)
        source = virtual_path(workspace, path)
        destination = output or str(PurePosixPath(source).with_name(exported.name))
        try:
            real = workspace.resolve(destination)
            virtual = "/" + real.relative_to(Path(workspace.root).resolve()).as_posix()
        except ValueError:
            raise HtmlError(f"{destination} is not a path of the workspace") from None
        if virtual == source or real.is_dir():
            raise HtmlError(f"{destination} cannot hold the export")
        await asyncio.to_thread(real.parent.mkdir, parents=True, exist_ok=True)
        await asyncio.to_thread(real.write_bytes, exported.data)
        return {"path": virtual, "bytes": len(exported.data)}
