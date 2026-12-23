from __future__ import annotations

from typing import Any

from .config import Config
from .registry import Workspaces
from .routes import build_router

name = "pyxis-harness-workspaces"
doc = (
    "Workspaces without an engine: ``ctx.workspace`` (workspace registry) and the HTTP routes of workspaces and files."
)
inject: list[str] = []


def mount(ctx: Any, workspaces: Workspaces, tag: str) -> None:
    """Provide the registry as ``ctx.workspace`` and mount its routes once the HTTP service is there."""
    ctx.provide("workspace", workspaces)

    def include() -> None:
        http = ctx.get("http", None)
        if http is not None and hasattr(http, "include_router"):
            http.include_router(build_router(workspaces), prefix="/api", tags=[tag])

    ctx.on("app/ready", include)


async def apply(ctx: Any, config: Config) -> None:
    mount(ctx, Workspaces.of(ctx, config), name)
