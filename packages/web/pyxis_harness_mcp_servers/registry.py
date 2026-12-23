from __future__ import annotations

import asyncio
import contextlib
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.sse import sse_client
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamablehttp_client

import pyxis_harness_bun
from pyxis_harness import Service

from .config import Config, ServerConfig
from .routes import build_router
from .templates import expand, has_template, redact, references

MASK = "••••"


def http_client(
    headers: dict[str, str] | None = None, timeout: httpx.Timeout | None = None, auth: httpx.Auth | None = None
) -> httpx.AsyncClient:
    """
    HTTP client of an MCP connection: MCP's own defaults (30 s; 300 s to read a stream), and ``trust_env=False``
    so the proxy settings of the environment and of the system do not apply.
    """
    return httpx.AsyncClient(
        headers=headers,
        timeout=timeout if timeout is not None else httpx.Timeout(30.0, read=300.0),
        auth=auth,
        trust_env=False,
    )


def connection_of(cfg: ServerConfig, home: str | os.PathLike[str] | None = None) -> dict[str, Any]:
    """
    Connection of one server: transport and its arguments, as ``MultiServerMCPClient`` takes them too.

    | server                               | connection                                                         |
    |--------------------------------------|--------------------------------------------------------------------|
    | stdio, command a bare `bun` / `bunx` | the pinned bun of the harness home `home` (`pyxis_harness_bun`)     |
    | stdio, any other command             | the command as written                                             |
    | `url`                                | `streamable_http` or `sse` through :func:`http_client`             |
    """
    if cfg.command:
        command, args, env = cfg.command, list(cfg.args), dict(cfg.env)
        bun = pyxis_harness_bun.command(command, home)
        if bun is not None:
            command, args, env = bun[0], [*bun[1:], *args], {**pyxis_harness_bun.environment(home), **env}
        conn: dict[str, Any] = {"transport": "stdio", "command": command, "args": args}
        if env:
            conn["env"] = env
        if cfg.cwd:
            conn["cwd"] = cfg.cwd
        return conn
    if not cfg.url:
        raise ValueError("a server needs `command` (stdio) or `url` (streamable_http / sse)")
    conn = {"transport": cfg.transport or "streamable_http", "url": cfg.url, "httpx_client_factory": http_client}
    if cfg.headers:
        conn["headers"] = dict(cfg.headers)
    return conn


async def tool_names(connection: dict[str, Any]) -> list[str]:
    """Connect as an MCP client, shake hands, and list the server's tools."""
    async with contextlib.AsyncExitStack() as stack:
        if connection["transport"] == "stdio":
            parameters = StdioServerParameters(
                command=connection["command"],
                args=connection["args"],
                env=connection.get("env"),
                cwd=connection.get("cwd"),
            )
            read, write = await stack.enter_async_context(stdio_client(parameters))
        elif connection["transport"] == "sse":
            opened = sse_client(connection["url"], headers=connection.get("headers"), httpx_client_factory=http_client)
            read, write = await stack.enter_async_context(opened)
        else:
            opened = streamablehttp_client(
                connection["url"], headers=connection.get("headers"), httpx_client_factory=http_client
            )
            read, write, _ = await stack.enter_async_context(opened)
        session = await stack.enter_async_context(ClientSession(read, write))
        await session.initialize()
        return [tool.name for tool in (await session.list_tools()).tools]


class McpRegistry(Service):
    """
    MCP servers as data: how each is reached, its credentials by reference, a test of the connection.

    What makes a server's tools the agent's is an engine's: a subclass connects them at start and gives their
    state.
    """

    key = "mcp"
    name = "pyxis-harness-mcp-servers"
    Config = Config

    def __init__(self, ctx: Any, config: Config) -> None:
        super().__init__(ctx, config)
        self._status: dict[str, dict[str, Any]] = {}

    async def start(self) -> None:
        self.ctx.on("app/ready", self._mount)

    def _mount(self) -> None:
        http = self.ctx.get("http", None)
        if http is not None and hasattr(http, "include_router"):
            http.include_router(build_router(self), prefix="/api", tags=[self.name])

    def applied(self, servers: dict[str, ServerConfig] | None, reason: str) -> str:
        """
        Take a change that was saved: ``servers``, the new list (``None``: a credential changed). Returns how it
        takes effect, as the routes report it: here ``saved``, the list is the one in use from now on.
        """
        if servers is not None:
            self.config.servers = servers
        return "saved"

    def home(self) -> Path | None:
        """The harness home of the profile; ``None`` without a profile: the environment's."""
        profile = self.ctx.get("profile", None)
        return Path(profile.home) if profile is not None and hasattr(profile, "home") else None

    def _lookup(self) -> Callable[[str], str | None]:
        """Value of a credential reference: the profile credential store; without a profile, the environment."""
        profile = self.ctx.get("profile", None)
        if profile is not None and hasattr(profile, "credentials"):
            return profile.credentials.get
        return lambda reference: os.environ.get(reference) or None

    def _describe(self, reference: str) -> dict[str, Any]:
        """``reference``, ``configured`` and ``source`` (``env``, ``store`` or ``None``) of a credential reference."""
        profile = self.ctx.get("profile", None)
        if profile is not None and hasattr(profile, "credentials"):
            return profile.credentials.describe(reference)
        configured = bool(os.environ.get(reference))
        return {"reference": reference, "configured": configured, "source": "env" if configured else None}

    async def _tools(self, cfg: ServerConfig) -> list[str]:
        """The tool names of a server, asked of it."""
        return await tool_names(connection_of(cfg, self.home()))

    async def probe(self, cfg: ServerConfig, timeout: float | None = None) -> dict[str, Any]:
        """
        Connect to a server configuration without registering anything: ``{"ok", "tools": [names]}``.

        | failure               | ``ok`` is ``False``, with                                                      |
        |-----------------------|--------------------------------------------------------------------------------|
        | unresolved credential | ``"code": "waiting-credentials"``, ``"error": "missing credentials: A, B"``    |
        | no handshake in time  | ``"code": "timeout"``, ``error``                                               |
        | any other             | ``"code": "error"``, ``error``                                                 |
        """
        expanded, values, missing = expand(cfg, self._lookup())
        if missing:
            return {"ok": False, "code": "waiting-credentials", "error": f"missing credentials: {', '.join(missing)}"}
        try:
            names = await asyncio.wait_for(self._tools(expanded), timeout or self.config.connect_timeout)
            return {"ok": True, "tools": names}
        except TimeoutError:
            return {
                "ok": False,
                "code": "timeout",
                "error": f"no MCP handshake within {timeout or self.config.connect_timeout:g} s",
            }
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "code": "error", "error": redact(f"{type(exc).__name__}: {exc}", values)[:600]}

    # ------------------------------------------------------------------ views
    def status(self) -> dict[str, dict[str, Any]]:
        """
        Per server an engine connected: ``state`` (connected / error / disabled / waiting-credentials), ``tools``
        (registered names), ``error``, ``missing`` (unresolved credential references). None here.
        """
        return {name: dict(value) for name, value in self._status.items()}

    def servers(self) -> dict[str, dict[str, Any]]:
        """
        Configured servers with their status.

        | field                     | value                                                                      |
        |---------------------------|----------------------------------------------------------------------------|
        | ``env``, ``headers``      | a value with a credential template as written; any other value :data:`MASK` |
        | ``credentials``           | ``{reference, configured, source}`` per referenced credential, no value    |
        """
        out = {}
        for name, cfg in self.config.servers.items():
            data = cfg.model_dump()
            data["env"] = {key: value if has_template(value) else MASK for key, value in cfg.env.items()}
            data["headers"] = {key: value if has_template(value) else MASK for key, value in cfg.headers.items()}
            data["credentials"] = [self._describe(reference) for reference in references(cfg)]
            out[name] = {**data, **self._status.get(name, self._idle(cfg))}
        return out

    def _idle(self, cfg: ServerConfig) -> dict[str, Any]:
        """The state of a server nothing here connected: each engine connects the enabled ones itself."""
        return {"state": "engine" if cfg.enabled else "disabled", "tools": []}

    def restore(self, name: str, data: dict[str, Any]) -> dict[str, Any]:
        """
        A server as :meth:`servers` shows it, with the stored values back in place.

        | ``env``, ``headers`` value | becomes                                              |
        |----------------------------|------------------------------------------------------|
        | :data:`MASK`               | the stored value of server ``name``; none: refused   |
        | any other                  | itself                                               |
        """
        previous = self.config.servers.get(name)
        out = dict(data)
        for secret in ("env", "headers"):
            values = dict(data.get(secret) or {})
            for key, value in values.items():
                if value != MASK:
                    continue
                kept = getattr(previous, secret).get(key) if previous is not None else None
                if kept is None:
                    raise ValueError(f"{secret} {key} of server {name!r}: value required")
                values[key] = kept
            out.pop(secret, None)
            if values:
                out[secret] = values
        return out
