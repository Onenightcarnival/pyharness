from __future__ import annotations

from collections.abc import Callable
from typing import Any

from acp.schema import EnvVariable, HttpHeader, HttpMcpServer, McpServerStdio, SseMcpServer

from pyxis_harness_mcp_servers import connection_of, expand, references

from .config import Delivery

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


def enabled_servers(servers: Any, delivery: Delivery) -> dict[str, Any]:
    """The MCP servers an engine is given: the registry's enabled ones, all or those it names."""
    if servers is None:
        return {}
    enabled = {name: cfg for name, cfg in servers.config.servers.items() if cfg.enabled}
    return {name: enabled[name] for name in selected(delivery.mcp, list(enabled))}


def harness_patch(
    delivery: Delivery, registry: Any, servers: Any, lookup: Callable[[str], str | None]
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """
    The patch of a `pyh acp` run that makes the model routes and MCP servers its own, and the environment of
    that run.

    | entry | config                                                                                |
    |-------|---------------------------------------------------------------------------------------|
    | `llm` | the registry's routes, keys by reference; `default`: the engine's model. It replaces  |
    |       | the profile's routes; without a configured route the profile keeps its own            |
    | `mcp` | the engine's MCP servers as they are written, added to the profile's; the credentials |
    |       | their templates name travel by the environment                                        |
    """
    ops: list[dict[str, Any]] = []
    env: dict[str, str] = {}
    if registry is not None and registry.config.providers:
        routes, env = harness_routes(registry)
        kept = registry.config.model_dump(mode="json", exclude_none=True, exclude={"providers", "default"})
        chosen = chosen_model(registry, delivery)
        default = {"default": f"{chosen[0]}:{chosen[1]}"} if chosen else {}
        ops.append({"id": "llm", "config": {**kept, "providers": routes, **default}})
    given = enabled_servers(servers, delivery)
    if given:
        written = {name: cfg.model_dump(mode="json", exclude_defaults=True) for name, cfg in given.items()}
        ops.append({"id": "mcp", "merge": True, "config": {"servers": written}})
        for cfg in given.values():
            env.update({ref: value for ref in references(cfg) if (value := lookup(ref))})
    return ops, env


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


def acp_servers(
    delivery: Delivery,
    servers: Any,
    lookup: Callable[[str], str | None],
    *,
    http: bool,
    sse: bool,
    home: Any = None,
) -> tuple[list[Any], list[str]]:
    """
    The engine's MCP servers as `session/new` takes them, credentials filled in, and the names left out.

    | server                        | given                                      |
    |-------------------------------|--------------------------------------------|
    | a command                     | always; a bare `bun` is the harness's own  |
    | an address                    | when the agent declared that transport     |
    | one whose credential is unset | left out                                   |
    """
    out: list[Any] = []
    left: list[str] = []
    for name, cfg in enabled_servers(servers, delivery).items():
        expanded, _values, missing = expand(cfg, lookup)
        if missing:
            left.append(name)
            continue
        connection = connection_of(expanded, home)
        if connection["transport"] == "stdio":
            env = [EnvVariable(name=key, value=value) for key, value in (connection.get("env") or {}).items()]
            out.append(McpServerStdio(name=name, command=connection["command"], args=connection["args"], env=env))
            continue
        headers = [HttpHeader(name=key, value=value) for key, value in (connection.get("headers") or {}).items()]
        if connection["transport"] == "sse" and sse:
            out.append(SseMcpServer(name=name, url=connection["url"], headers=headers))
        elif connection["transport"] != "sse" and http:
            out.append(HttpMcpServer(name=name, url=connection["url"], headers=headers))
        else:
            left.append(name)
    return out, left
