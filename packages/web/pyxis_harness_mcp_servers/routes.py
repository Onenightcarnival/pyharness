from __future__ import annotations

import re
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator, model_validator

from pyxis_harness import manage

from .config import ServerConfig

NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")


class Server(ServerConfig):
    @model_validator(mode="after")
    def one_transport(self) -> Server:
        if bool(self.command) == bool(self.url):
            raise ValueError("a server needs exactly one of command (stdio) or url (streamable_http / sse)")
        return self


class Settings(BaseModel):
    servers: dict[str, Server] = Field(default_factory=dict)

    @field_validator("servers")
    @classmethod
    def names(cls, value: dict[str, Server]) -> dict[str, Server]:
        for name in value:
            if not NAME.fullmatch(name):
                raise ValueError(f"server name {name!r}: letters, digits, - and _ only")
        return value


def build_router(service: Any) -> APIRouter:
    router = APIRouter()
    ctx = service.ctx

    @router.get("/settings/mcp")
    async def get_settings() -> dict[str, Any]:
        """Configured servers (:meth:`MCPService.servers`) with their connection status."""
        return {"servers": service.servers()}

    @router.put("/settings/mcp")
    async def put_settings(body: Settings) -> dict[str, Any]:
        """
        Replace the server list in the profile patch; ``application`` says how it takes effect
        (:meth:`McpRegistry.applied`).

        | ``application``            | the service                                                   |
        |----------------------------|---------------------------------------------------------------|
        | ``saved``                  | keeps servers as data: the list is in use at once             |
        | ``restart-scheduled``      | connected the tools at start; supervised: a restart is requested |
        | ``saved-restart-required`` | connected the tools at start; unsupervised                    |
        """
        profile = ctx.get("profile", None)
        if profile is None:
            raise HTTPException(409, "no profile: MCP servers are read-only in this harness")
        try:
            servers = {
                name: service.restore(name, server.model_dump(exclude_none=True))
                for name, server in body.servers.items()
            }
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        result = await manage.set_entry_config(
            profile, ctx.entry_id, {"servers": servers}, merge=False, preflight=False
        )
        if result.get("application") == "rejected":
            raise HTTPException(422, manage.rejection(result))
        if result.get("application") == "saved":
            validated = {name: ServerConfig.model_validate(server) for name, server in servers.items()}
            result["application"] = service.applied(validated, "MCP servers changed")
        return result

    return router
