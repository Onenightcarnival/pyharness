from __future__ import annotations

from typing import Any

from pyxis_harness_workspaces import mount

from .config import Config
from .registry import Workspaces

name = "pyxis-harness-workspace"
doc = (
    "Workspace provider: ``ctx.workspace`` (workspace registry), ``ctx.backend`` (default deepagents backend) "
    "and the HTTP routes of workspaces and their files."
)
inject = ["tools"]


async def apply(ctx: Any, config: Config) -> None:
    workspaces = Workspaces.of(ctx, config)
    if config.shell and config.shell_approval:
        ctx.tools.require_approval("execute", {"allowed_decisions": ["approve", "reject"]})
    mount(ctx, workspaces, name)
    ctx.provide("backend", workspaces.backend_for(None))
