from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from pyxis_harness import manage

from .models import AgentDefaults


def build_settings_router(ctx: Any) -> APIRouter:
    router = APIRouter()

    def profile() -> Any:
        profile = ctx.get("profile", None)
        if profile is None:
            raise HTTPException(409, "no profile: settings are read-only in this harness")
        return profile

    def limits() -> dict[str, Any]:
        """Limits of a turn: the agents service's, then the agent loop's."""
        agents = getattr(ctx.get("agents", None), "config", None)
        loop = getattr(ctx.get("agentLoop", None), "config", None)
        return {
            "approval_timeout": getattr(agents, "approval_timeout", None),
            "max_steps": getattr(agents, "max_steps", None),
            "max_parallel_tool_calls": getattr(loop, "max_parallel_tool_calls", None),
        }

    def engines() -> dict[str, Any]:
        """The engines of a session service that carries several; none of one that is its own engine."""
        agents = ctx.get("agents", None)
        if not hasattr(agents, "list_engines"):
            return {"engines": [], "default_engine": None}
        return {"engines": agents.list_engines(), "default_engine": agents.default_engine()}

    @router.get("/agent")
    async def agent_options() -> dict[str, Any]:
        loop = ctx.get("agentLoop", None)
        if loop is None or not hasattr(loop, "presets"):
            return {
                "presets": [],
                "modes": [],
                "default_preset": None,
                "default_mode": None,
                **engines(),
                **limits(),
            }
        return {
            **engines(),
            "presets": loop.presets(),
            "modes": loop.modes(),
            "default_preset": loop.config.default_preset,
            "default_mode": loop.default_mode(),
            **limits(),
        }

    @router.put("/settings/agent")
    async def put_agent_defaults(body: AgentDefaults) -> dict[str, Any]:
        loop = ctx.get("agentLoop", None)
        if loop is None or not hasattr(loop, "set_defaults"):
            raise HTTPException(503, "agent loop unavailable")
        try:
            defaults = loop.set_defaults(preset=body.default_preset, mode=body.default_mode)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        if body.default_preset is not None or body.default_mode is not None:
            await manage.set_entry_config(profile(), "agent-loop", defaults, merge=True, preflight=False)
        if body.max_parallel_tool_calls is not None:
            parallel = {"max_parallel_tool_calls": loop.set_parallel_tool_calls(body.max_parallel_tool_calls)}
            await manage.set_entry_config(profile(), "agent-loop", parallel, merge=True, preflight=False)
        agents = ctx.get("agents", None)
        changed: dict[str, Any] = {}
        if "approval_timeout" in body.model_fields_set and hasattr(agents, "set_approval_timeout"):
            changed["approval_timeout"] = agents.set_approval_timeout(body.approval_timeout)
        if "max_steps" in body.model_fields_set and hasattr(agents, "set_max_steps"):
            changed["max_steps"] = agents.set_max_steps(body.max_steps)
        if changed:
            await manage.set_entry_config(profile(), "agents", changed, merge=True, preflight=False)
        return {**defaults, "presets": loop.presets(), "modes": loop.modes(), **limits()}

    return router
