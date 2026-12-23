from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, ValidationError


class EngineBody(BaseModel):
    """An engine as the page edits it: how it is started, and what it is given."""

    engine: dict[str, Any] | None = Field(None, description="title, command, args, env, harness; null: unchanged.")
    delivery: dict[str, Any] | None = Field(None, description="model, model_env, mcp, skills, skills_dir.")


def build_router(service: Any) -> APIRouter:
    router = APIRouter()
    ctx = service.ctx

    def agents() -> Any:
        found = ctx.get("agents", None)
        if not hasattr(found, "describe_engines"):
            raise HTTPException(503, "the session service of this harness carries no engines")
        return found

    async def changed(action: Any) -> dict[str, Any]:
        try:
            await action
        except (ValueError, ValidationError) as exc:
            raise HTTPException(422, str(exc)) from None
        return service.describe()

    @router.get("")
    async def view() -> dict[str, Any]:
        return service.describe()

    @router.put("/engines/{engine}")
    async def put_engine(engine: str, body: EngineBody) -> dict[str, Any]:
        async def both() -> None:
            if body.engine is not None:
                await agents().set_engine(engine, body.engine)
            if body.delivery is not None:
                await service.set_delivery(engine, body.delivery)

        return await changed(both())

    @router.delete("/engines/{engine}")
    async def delete_engine(engine: str) -> dict[str, Any]:
        async def both() -> None:
            await agents().remove_engine(engine)
            await service.forget_engine(engine)

        return await changed(both())

    @router.post("/engines/{engine}/apply")
    async def apply_engine(engine: str) -> dict[str, Any]:
        """Start the engine over, so that it has the current configuration."""
        try:
            await agents().restart_engine(engine)
        except RuntimeError as exc:
            raise HTTPException(409, str(exc)) from None
        return await changed(agents().connect_engine(engine))

    return router
