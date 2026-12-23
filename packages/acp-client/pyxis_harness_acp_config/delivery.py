from __future__ import annotations

from typing import Any

from acp.schema import EnvVariable, HttpHeader, HttpMcpServer, McpServerStdio, SseMcpServer

from .config import Config, Delivery, McpServer

HARNESS_SKILLS = ("toolkit", "skills")  # under the data directory of a `pyh acp` run: its user skills


def chosen_model(registry: Any, delivery: Delivery) -> tuple[str, str] | None:
    """The model an engine starts with, as ``(route, model)``: the one named, else the registry's default."""
    spec = delivery.model or getattr(registry, "default", None) if registry is not None else None
    route, _, model = (spec or "").partition(":")
    return (route, model) if route and model else None


def selected(names: list[str] | None, available: list[str]) -> list[str]:
    """The names an engine is given: all of ``available`` unless it names some."""
    return list(available) if names is None else [name for name in names if name in available]


def harness_routes(registry: Any) -> tuple[dict[str, Any], dict[str, str]]:
    """
    The registry's configured routes as another harness's configuration, and the environment that carries their
    keys: each key by the reference the registry has it under, never in the configuration.
    """
    routes: dict[str, Any] = {}
    env: dict[str, str] = {}
    for name, route in registry.config.providers.items():
        data = route.model_dump(mode="json", exclude_none=True, exclude_defaults=True)
        data.pop("api_key", None)
        value, found = registry.api_key_for(name, route)
        reference = found.get("reference") or f"{name.upper().replace('-', '_')}_API_KEY"
        if value:
            data["api_key_env"] = reference
            env[reference] = value
        routes[name] = data
    return routes, env


def harness_patch(config: Config, delivery: Delivery, registry: Any) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """
    The patch of a `pyh acp` run that makes the model routes and MCP servers its own, and the environment of
    that run.

    | entry | config                                                                                |
    |-------|---------------------------------------------------------------------------------------|
    | `llm` | the registry's routes, keys by reference; `default`: the engine's model. It replaces  |
    |       | the profile's routes; without a configured route the profile keeps its own            |
    | `mcp` | the engine's MCP servers, added to the profile's                                      |
    """
    ops: list[dict[str, Any]] = []
    env: dict[str, str] = {}
    if registry is not None and registry.config.providers:
        routes, env = harness_routes(registry)
        kept = registry.config.model_dump(mode="json", exclude_none=True, exclude={"providers", "default"})
        chosen = chosen_model(registry, delivery)
        default = {"default": f"{chosen[0]}:{chosen[1]}"} if chosen else {}
        ops.append({"id": "llm", "config": {**kept, "providers": routes, **default}})
    servers = {name: _harness_server(config.mcp[name]) for name in selected(delivery.mcp, list(config.mcp))}
    if servers:
        ops.append({"id": "mcp", "merge": True, "config": {"servers": servers}})
    return ops, env


def _harness_server(server: McpServer) -> dict[str, Any]:
    if server.command:
        return {"command": server.command, "args": list(server.args), "env": dict(server.env)}
    transport = "sse" if server.transport == "sse" else "streamable_http"
    return {"url": server.url, "transport": transport, "headers": dict(server.headers)}


def model_env(delivery: Delivery, registry: Any) -> dict[str, str]:
    """
    The environment variables of ``delivery.model_env``, filled in for the model the engine starts with.

    A variable whose text comes out empty is left out: a key that is not set, a route without an address.
    """
    chosen = chosen_model(registry, delivery)
    if chosen is None:
        return {}
    route, model = chosen
    described = registry.describe_route(route)
    values = {
        "{base_url}": described.get("effective_base_url") or "",
        "{api_key}": registry.api_key_for(route)[0] or "",
        "{model}": model,
        "{route}": route,
    }
    out = {}
    for variable, template in delivery.model_env.items():
        text = template
        for mark, value in values.items():
            text = text.replace(mark, value)
        if text:
            out[variable] = text
    return out


def acp_servers(config: Config, delivery: Delivery, *, http: bool, sse: bool) -> list[Any]:
    """
    The engine's MCP servers as `session/new` takes them.

    | server        | given when                              |
    |---------------|-----------------------------------------|
    | a command     | always                                  |
    | an address    | the agent declared that transport       |
    """
    out: list[Any] = []
    for name in selected(delivery.mcp, list(config.mcp)):
        server = config.mcp[name]
        if server.command:
            env = [EnvVariable(name=key, value=value) for key, value in server.env.items()]
            out.append(McpServerStdio(name=name, command=server.command, args=list(server.args), env=env))
            continue
        headers = [HttpHeader(name=key, value=value) for key, value in server.headers.items()]
        if server.transport == "sse" and sse:
            out.append(SseMcpServer(name=name, url=server.url or "", headers=headers))
        elif server.transport == "http" and http:
            out.append(HttpMcpServer(name=name, url=server.url or "", headers=headers))
    return out
