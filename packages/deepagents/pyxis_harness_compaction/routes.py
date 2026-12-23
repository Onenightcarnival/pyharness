from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field


class Settings(BaseModel):
    """Fields of the configuration to change; ``None`` keeps the saved value."""

    auto: bool | None = None
    threshold_ratio: float | None = Field(None, gt=0, le=1)
    retain_ratio: float | None = Field(None, ge=0, lt=1)
    default_context_window: int | None = Field(None, gt=0)
    summary_model: str | None = Field(None, description="route:model; sent as null: the session's model.")


def build_router(service: Any) -> APIRouter:
    router = APIRouter()

    @router.get("/settings/compaction")
    async def get_settings() -> dict[str, Any]:
        return service.settings()

    @router.put("/settings/compaction")
    async def put_settings(body: Settings) -> dict[str, Any]:
        fields = {k: v for k, v in body.model_dump().items() if v is not None}
        if "summary_model" in body.model_fields_set:
            fields["summary_model"] = body.summary_model or None
        try:
            return {"application": "applied", **await service.save(fields)}
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None

    return router
