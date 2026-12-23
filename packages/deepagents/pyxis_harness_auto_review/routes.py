from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from pyxis_harness import manage
from pyxis_harness_llm import LLMConfigError


class Settings(BaseModel):
    model: str | None = Field(None, description="Reviewer model, `route:model`; null: the model of the reviewed call.")


def build_router(ctx: Any, config: Any) -> APIRouter:
    router = APIRouter()

    @router.get("/settings/review")
    async def get_settings() -> dict[str, Any]:
        return {"model": config.model}

    @router.put("/settings/review")
    async def put_settings(body: Settings) -> dict[str, Any]:
        """Apply in place (the next review uses the model) and persist in the profile patch."""
        if body.model:
            try:
                ctx.llm.resolve(body.model)
            except (LLMConfigError, ValueError) as exc:
                raise HTTPException(422, f"unknown model {body.model!r}: {exc}") from None
        config.model = body.model or None
        profile = ctx.get("profile", None)
        if profile is not None:
            await manage.set_entry_config(profile, ctx.entry_id, {"model": config.model}, merge=True, preflight=False)
        return {"application": "applied", "model": config.model}

    return router
