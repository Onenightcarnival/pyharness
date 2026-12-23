from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, ValidationError

from .config import NAME


class ModelBody(BaseModel):
    title: str | None = None
    protocol: str = "openai-chat"
    base_url: str | None = None
    models: list[str] = Field(default_factory=list)
    api_key: str | None = Field(None, description="A key to store; '' removes the stored one; null keeps it.")


class SkillsBody(BaseModel):
    directory: str | None = None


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

    def named(name: str) -> str:
        if not NAME.match(name):
            raise HTTPException(422, f"name {name!r}: lower-case letters, digits, `-` and `_`")
        return name

    async def changed(action: Any) -> dict[str, Any]:
        try:
            await action
        except (ValueError, ValidationError) as exc:
            raise HTTPException(422, str(exc)) from None
        return service.describe()

    @router.get("")
    async def view() -> dict[str, Any]:
        return service.describe()

    @router.put("/models/{name}")
    async def put_model(name: str, body: ModelBody) -> dict[str, Any]:
        return await changed(service.set_model(named(name), body.model_dump(exclude={"api_key"}), body.api_key))

    @router.delete("/models/{name}")
    async def delete_model(name: str) -> dict[str, Any]:
        return await changed(service.remove_model(name))

    @router.put("/mcp/{name}")
    async def put_mcp(name: str, body: dict[str, Any]) -> dict[str, Any]:
        return await changed(service.set_mcp(named(name), body))

    @router.delete("/mcp/{name}")
    async def delete_mcp(name: str) -> dict[str, Any]:
        return await changed(service.remove_mcp(name))

    @router.put("/skills")
    async def put_skills(body: SkillsBody) -> dict[str, Any]:
        return await changed(service.set_skills_dir(body.directory))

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
