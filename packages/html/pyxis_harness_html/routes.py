from __future__ import annotations

import asyncio
from typing import Annotated, Any
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field

from pyxis_harness_workspaces import files as workspace_files

from . import preview, source
from .errors import HtmlError, NoBrowser
from .files import media_type, workspace_file


class TextEdit(BaseModel):
    path: str = Field(min_length=1, max_length=1024, description="An HTML file of the workspace.")
    root: str | None = None
    old: str = Field(min_length=1, max_length=20000, description="A text node as the page holds it.")
    new: str = Field(max_length=20000, description="The text to stand there.")
    occurrence: int = Field(0, ge=0, description="Which of the page's text nodes with this text and parent.")
    parent: str | None = Field(None, max_length=64, description="Tag of the element the text node stands in.")


def build_router(service: Any) -> APIRouter:
    router = APIRouter()

    def workspace(root: str | None) -> Any:
        try:
            return service.workspace(root)
        except HtmlError as exc:
            raise HTTPException(422, str(exc)) from None

    @router.api_route("/preview/{key}/{path:path}", methods=["GET", "HEAD"])
    async def preview_file(key: str, path: str, request: Request) -> Response:
        """
        A file of a workspace as a browser loads it: for the frame that previews a document.

        | part of the answer           | value                                                                   |
        |------------------------------|-------------------------------------------------------------------------|
        | URL                          | ``key``: :func:`preview.root_key` of the workspace; ``path`` under it,  |
        |                              | so that the relative links of a document resolve                        |
        | ``Content-Security-Policy``  | :func:`preview.policy`: sandboxed, limited to the workspace and https   |
        | ``X-Preview-Stamp``          | :func:`preview.stamp` of the file's directory: changes with its files   |
        | an HTML document             | carries ``preview.CLIENT``: the script the page talks to                |
        """
        try:
            root = preview.root_of(key)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        real = workspace_file(workspace(root), "/" + path)
        if real is None:
            raise HTTPException(404, f"/{path} is not a file of the workspace")
        if real.stat().st_size > preview.LIMITS["MAX_BYTES"]:
            raise HTTPException(413, f"/{path} is larger than {preview.LIMITS['MAX_BYTES']} bytes")
        headers = {
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": preview.policy(str(request.url_for("preview_file", key=key, path=""))),
            "X-Preview-Stamp": await asyncio.to_thread(preview.stamp, real.parent),
        }
        media = media_type(real)
        if request.method == "HEAD":
            return Response(b"", media_type=media, headers=headers)
        data = await asyncio.to_thread(real.read_bytes)
        return Response(
            preview.document(data) if media.startswith("text/html") else data, media_type=media, headers=headers
        )

    @router.post("/text")
    async def replace_text(body: TextEdit) -> dict[str, Any]:
        """Replace one text node of an HTML file in its source; 409 when the source does not hold it."""
        try:
            real = workspace_files.inside(workspace(body.root), body.path)
        except ValueError:
            raise HTTPException(422, f"{body.path} is not a path of the workspace") from None
        if not real.is_file():
            raise HTTPException(404, f"{body.path} is not a file")
        try:
            changed = source.replace_text(
                real.read_bytes().decode("utf-8"), body.old, body.new, body.occurrence, body.parent
            )
            await asyncio.to_thread(workspace_files.write_text, real, changed)
        except UnicodeDecodeError:
            raise HTTPException(409, f"{body.path} is not UTF-8 text") from None
        except HtmlError as exc:
            raise HTTPException(409, str(exc)) from None
        return {"path": body.path, "size": real.stat().st_size, "version": workspace_files.version(real)}

    @router.get("/export/formats")
    async def formats() -> dict[str, Any]:
        """File types an HTML document is exported as, and whether this machine has a browser to render with."""
        return service.describe()

    @router.get("/export")
    async def export(path: str, kind: Annotated[str, Query(alias="format")], root: str | None = None) -> Response:
        """A workspace document as another file type: the file, to be saved by the browser."""
        try:
            exported = await service.export(workspace(root), path, kind)
        except NoBrowser as exc:
            raise HTTPException(503, str(exc)) from None
        except HtmlError as exc:
            raise HTTPException(422, str(exc)) from None
        disposition = f"attachment; filename*=UTF-8''{quote(exported.name)}"
        headers = {"Content-Disposition": disposition, "Cache-Control": "no-store"}
        return Response(exported.data, media_type=exported.media_type, headers=headers)

    return router
