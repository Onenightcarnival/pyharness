from __future__ import annotations

from typing import Any

from acp.schema import EnvVariable, HttpHeader, HttpMcpServer, McpServerStdio, SseMcpServer

from .config import Config, Delivery, McpServer

HARNESS_SKILLS = ("toolkit", "skills")  # under the data directory of a `pyh acp` run: its user skills


def key_reference(service: str) -> str:
    """Name of a model service's key: in the credential store, and in the environment of an engine given it."""
    return f"ACP_MODEL_{service.upper().replace('-', '_')}_API_KEY"


def chosen_model(config: Config, delivery: Delivery) -> tuple[str, str] | None:
    """The engine's model as ``(service, model)``: the one named, else the first model of the first service."""
    service, _, model = (delivery.model or "").partition(":")
    if service in config.models:
        models = config.models[service].models
        return (service, model or models[0]) if model or models else None
    return next(((name, svc.models[0]) for name, svc in config.models.items() if svc.models), None)


def selected(names: list[str] | None, available: list[str]) -> list[str]:
    """The names an engine is given: all of ``available`` unless it names some."""
    return list(available) if names is None else [name for name in names if name in available]


def harness_patch(config: Config, delivery: Delivery) -> list[dict[str, Any]]:
    """
    The patch of a `pyh acp` run that makes the model services and MCP servers its own.

    | entry | config                                                                                |
    |-------|---------------------------------------------------------------------------------------|
    | `llm` | one route per model service, its key by reference; `default`: the engine's model.     |
    |       | It replaces the profile's routes; without a model service the profile keeps its own   |
    | `mcp` | the engine's MCP servers, added to the profile's                                      |
    """
    ops: list[dict[str, Any]] = []
    if config.models:
        providers = {}
        for name, service in config.models.items():
            route: dict[str, Any] = {"protocol": service.protocol, "api_key_env": key_reference(name)}
            route.update({k: v for k, v in (("title", service.title), ("base_url", service.base_url)) if v})
            route["models"] = [{"id": model} for model in service.models]
            providers[name] = route
        chosen = chosen_model(config, delivery)
        default = {"default": f"{chosen[0]}:{chosen[1]}"} if chosen else {}
        ops.append({"id": "llm", "config": {"providers": providers, **default}})
    servers = {name: _harness_server(config.mcp[name]) for name in selected(delivery.mcp, list(config.mcp))}
    if servers:
        ops.append({"id": "mcp", "merge": True, "config": {"servers": servers}})
    return ops


def _harness_server(server: McpServer) -> dict[str, Any]:
    if server.command:
        return {"command": server.command, "args": list(server.args), "env": dict(server.env)}
    transport = "sse" if server.transport == "sse" else "streamable_http"
    return {"url": server.url, "transport": transport, "headers": dict(server.headers)}


def model_env(config: Config, delivery: Delivery, keys: dict[str, str]) -> dict[str, str]:
    """
    The environment variables of ``delivery.model_env``, filled in for the engine's model.

    A variable whose text comes out empty is left out: a key that is not set, a service without an address.
    """
    chosen = chosen_model(config, delivery)
    if chosen is None:
        return {}
    service, model = chosen
    values = {
        "{base_url}": config.models[service].base_url or "",
        "{api_key}": keys.get(service, ""),
        "{model}": model,
        "{service}": service,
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
