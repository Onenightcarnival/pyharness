from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .config import Source
from .index import MarketError


class InstallBody(BaseModel):
    source: str = Field(description="Name of the market source.")
    name: str = Field(description="Distribution name of the plugin.")
    version: str | None = Field(None, description="Version to install; the newest one when absent.")


class SourcesBody(BaseModel):
    sources: list[Source]


def build_router(service: Any) -> APIRouter:
    router = APIRouter()

    @router.get("")
    async def catalog(refresh: bool = False) -> dict[str, Any]:
        """Sources and their plugins, compared with the profile; ``refresh`` reads the indexes again."""
        return await service.catalog(refresh=refresh)

    @router.put("/sources")
    async def put_sources(body: SourcesBody) -> dict[str, Any]:
        """Replace the market sources; returns the catalog read from them."""
        try:
            await service.save_sources(body.sources)
        except MarketError as exc:
            raise HTTPException(422, str(exc)) from None
        return await service.catalog(refresh=True)

    @router.post("/install")
    async def install(body: InstallBody) -> dict[str, Any]:
        """Install or update a plugin from a source; preflight, then restart when supervised."""
        try:
            result = await service.install(body.source, body.name, body.version)
        except MarketError as exc:
            raise HTTPException(422, str(exc)) from None
        if result.get("application") == "rejected":
            raise HTTPException(422, result.get("error") or f"rejected at {result.get('stage')}")
        lifecycle = service.ctx.lifecycle
        if lifecycle.supervised:
            lifecycle.request_restart(f"install {body.name} from market source {body.source}")
            result["application"] = "restart-scheduled"
        else:
            result["application"] = "saved-restart-required"
        return result

    return router
