from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from pyxis_harness import manage

from .config import Source
from .index import MarketError


class InstallBody(BaseModel):
    source: str = Field(description="Name of the market source.")
    name: str = Field(description="Distribution name of the plugin.")
    version: str | None = Field(None, description="Version to install; the newest one when absent.")


class SourcesBody(BaseModel):
    sources: list[Source]


class UpgradeBody(BaseModel):
    version: str | None = Field(None, description="Version of the harness; the newest the index offers when absent.")


def build_router(service: Any) -> APIRouter:
    router = APIRouter()

    def scheduled(result: dict[str, Any], reason: str) -> dict[str, Any]:
        """A saved change as the API answers it: a restart is requested when supervised; a rejected one is a 422."""
        if result.get("application") == "rejected":
            raise HTTPException(422, manage.rejection(result))
        lifecycle = service.ctx.lifecycle
        if lifecycle.supervised:
            lifecycle.request_restart(reason)
            result["application"] = "restart-scheduled"
        else:
            result["application"] = "saved-restart-required"
        return result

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
        return scheduled(result, f"install {body.name} from market source {body.source}")

    @router.get("/harness")
    async def harness(refresh: bool = False) -> dict[str, Any]:
        """The running harness and the newest version its index offers; ``refresh`` reads the index again."""
        return await service.release(refresh=refresh)

    @router.post("/harness/upgrade")
    async def upgrade(body: UpgradeBody) -> dict[str, Any]:
        """Move the profile to a version of the harness: built and preflighted first; then a restart when supervised."""
        try:
            result = await service.upgrade(body.version)
        except MarketError as exc:
            raise HTTPException(422, str(exc)) from None
        return scheduled(result, f"upgrade the harness to {result['version']}")

    return router
