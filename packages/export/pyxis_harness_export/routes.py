from __future__ import annotations

from typing import Annotated, Any
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query, Response

from .browser import ExportError, NoBrowser


def build_router(service: Any) -> APIRouter:
    router = APIRouter()

    @router.get("/formats")
    async def formats() -> dict[str, Any]:
        """File types an HTML document is exported as, and whether this machine has a browser to render with."""
        return service.describe()

    @router.get("")
    async def export(path: str, kind: Annotated[str, Query(alias="format")], root: str | None = None) -> Response:
        """A workspace document as another file type: the file, to be saved by the browser."""
        try:
            exported = await service.export(service.workspace(root), path, kind)
        except NoBrowser as exc:
            raise HTTPException(503, str(exc)) from None
        except ExportError as exc:
            raise HTTPException(422, str(exc)) from None
        disposition = f"attachment; filename*=UTF-8''{quote(exported.name)}"
        headers = {"Content-Disposition": disposition, "Cache-Control": "no-store"}
        return Response(exported.data, media_type=exported.media_type, headers=headers)

    return router
