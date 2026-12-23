from __future__ import annotations

import asyncio
import re
from typing import Any, ClassVar

from langchain_mcp_adapters.client import MultiServerMCPClient

from pyxis_harness_mcp_servers import McpRegistry, ServerConfig, connection_of, expand, redact


def slug(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]+", "_", name).strip("_") or "server"


class MCPService(McpRegistry):
    """MCP servers as tools: the registry of the harness's own engine connects them at start."""

    name = "pyxis-harness-mcp"
    inject: ClassVar[list[str]] = ["tools"]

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
        await super().start()

    def _idle(self, cfg: ServerConfig) -> dict[str, Any]:
        """A server saved after the start: not connected until the next generation."""
        return {"state": "unknown" if cfg.enabled else "disabled", "tools": []}

    def applied(self, servers: dict[str, ServerConfig] | None, reason: str) -> str:
        """The tools were connected at start: a change applies in the next generation."""
        lifecycle = self.ctx.lifecycle
        if lifecycle.supervised:
            lifecycle.request_restart(reason)
            return "restart-scheduled"
        return "saved-restart-required"

    async def _load(self, name: str, cfg: ServerConfig) -> list[Any]:
        # The connection is a plain mapping whose keys depend on the transport.
        client = MultiServerMCPClient({name: connection_of(cfg, self.home())})  # ty: ignore[invalid-argument-type]
        return list(await client.get_tools())

    async def _tools(self, cfg: ServerConfig) -> list[str]:
        return [tool.name for tool in await self._load("probe", cfg)]
