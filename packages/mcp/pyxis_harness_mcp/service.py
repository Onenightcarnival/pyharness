from __future__ import annotations

import asyncio
import os
import re
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any, ClassVar

import httpx
from langchain_mcp_adapters.client import MultiServerMCPClient

from pyxis_harness import Service

from .config import Config, ServerConfig
from .routes import build_router
from .templates import expand, has_template, redact, references


def slug(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]+", "_", name).strip("_") or "server"


def managed_bun(data_dir: str | os.PathLike[str] | None) -> tuple[Path, dict[str, str]] | None:
    """
    The bun runtime installed by the configuration center (``<profile data>/toolkit/bun/bin/bun``) and its
    environment, or ``None`` when it is not installed.
    """
    if data_dir is None:
        return None
    root = Path(data_dir) / "toolkit" / "bun"
    exe = root / "bin" / ("bun.exe" if sys.platform == "win32" else "bun")
    if not exe.exists():
        return None
    return exe, {"BUN_INSTALL": str(root), "BUN_INSTALL_CACHE_DIR": str(root / "cache"), "NO_UPDATE_NOTIFIER": "1"}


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


def connection_of(cfg: ServerConfig, data_dir: str | os.PathLike[str] | None = None) -> dict[str, Any]:
    """
    The ``langchain-mcp-adapters`` connection for a server configuration. A bare ``bun`` / ``bunx`` command runs
    through the managed bun under ``data_dir`` when that runtime is installed.
    """
    if cfg.command:
        command, env = cfg.command, dict(cfg.env)
        bun = managed_bun(data_dir) if command.lower() in ("bun", "bunx", "bun.exe", "bunx.exe") else None
        if bun is not None:
            exe, bun_env = bun
            command = (
                str(exe.with_name(exe.name.replace("bun", "bunx", 1)))
                if command.lower().startswith("bunx")
                else str(exe)
            )
            env = {**bun_env, **env}
        conn: dict[str, Any] = {"transport": "stdio", "command": command, "args": list(cfg.args)}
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


MASK = "••••"


class MCPService(Service):
    """MCP servers as tools."""

    key = "mcp"
    name = "pyxis-harness-mcp"
    inject: ClassVar[list[str]] = ["tools"]
    Config = Config

    def __init__(self, ctx: Any, config: Config) -> None:
        super().__init__(ctx, config)
        self._status: dict[str, dict[str, Any]] = {}

    async def start(self) -> None:
        for name, cfg in self.config.servers.items():
            if not cfg.enabled:
                self._status[name] = {"state": "disabled", "tools": []}
                continue
            expanded, values, missing = expand(cfg, self._lookup())
            if missing:
                self._status[name] = {"state": "waiting-credentials", "missing": missing, "tools": []}
                self.ctx.logger.warning("mcp server %s waits for credentials: %s", name, ", ".join(missing))
                continue
            try:
                tools = await asyncio.wait_for(self._load(name, expanded), self.config.connect_timeout)
            except Exception as exc:  # noqa: BLE001 - one server must not stop the boot
                error = redact(f"{type(exc).__name__}: {exc}", values)
                self._status[name] = {"state": "error", "error": error[:500], "tools": []}
                self.ctx.logger.warning("mcp server %s unavailable: %s", name, error)
                continue
            registered: list[str] = []
            for tool in tools:
                if cfg.prefix:
                    tool.name = f"{slug(name)}_{tool.name}"
                try:
                    self.ctx.tools.register(tool, approval=cfg.approval, tags=("mcp", name))
                    registered.append(tool.name)
                except Exception as exc:  # noqa: BLE001 - name clash with another plugin's tool
                    self.ctx.logger.warning(
                        "mcp tool %s of %s not registered: %s", tool.name, name, redact(str(exc), values)
                    )
            self._status[name] = {"state": "connected", "tools": registered}
        self.ctx.on("app/ready", self._mount)

    def _mount(self) -> None:
        http = self.ctx.get("http", None)
        if http is not None and hasattr(http, "include_router"):
            http.include_router(build_router(self), prefix="/api", tags=[self.name])

    async def _load(self, name: str, cfg: ServerConfig) -> list[Any]:
        # The connection is a plain mapping whose keys depend on the transport.
        client = MultiServerMCPClient({name: connection_of(cfg, self.data_dir())})  # ty: ignore[invalid-argument-type]
        return list(await client.get_tools())

    def data_dir(self) -> Path | None:
        profile = self.ctx.get("profile", None)
        return Path(profile.data) if profile is not None and hasattr(profile, "data") else None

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
            tools = await asyncio.wait_for(self._load("probe", expanded), timeout or self.config.connect_timeout)
            return {"ok": True, "tools": [t.name for t in tools]}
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
        Per server: ``state`` (connected / error / disabled / waiting-credentials), ``tools`` (registered names),
        ``error``, ``missing`` (unresolved credential references).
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
            out[name] = {
                **data,
                **self._status.get(name, {"state": "disabled" if not cfg.enabled else "unknown", "tools": []}),
            }
        return out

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
