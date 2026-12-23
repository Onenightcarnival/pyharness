from __future__ import annotations

import asyncio
import contextlib
import sys
from pathlib import Path
from typing import Any, ClassVar

from acp import run_agent
from acp.schema import SessionMode, SessionModeState
from acp.stdio import stdio_streams
from deepagents_acp.server import AgentServerACP, AgentSessionContext

from pyxis_harness import Service

from .pipe import Pipe, pipe


class Graphs:
    """
    The harness's graphs as the ACP agent asks for them: by working directory and permission mode.

    | member                | contract                                                                    |
    |-----------------------|-----------------------------------------------------------------------------|
    | `modes()`             | the loop's permission modes as ACP session modes                            |
    | `prepare(cwd, mode?)` | build the graph of a working directory and a mode (``None``: every mode)    |
    | `refresh(cwd)`        | build again the graphs of a working directory that went stale               |
    | `get(context)`        | the graph of a session; it was prepared before                              |
    | `invalidate()`        | every graph is stale: the tool set changed                                  |

    The agent's factory is synchronous and the loop builds asynchronously: a graph is built before the call
    that needs it. The agent preset is the loop's default one.
    """

    def __init__(self, ctx: Any) -> None:
        self.ctx = ctx
        self._graphs: dict[tuple[str, str], Any] = {}
        self._stale: set[tuple[str, str]] = set()

    @property
    def durable(self) -> bool:
        """The graphs keep their threads across restarts: sessions can be loaded again."""
        return self.ctx.get("checkpointer", None) is not None

    def modes(self) -> SessionModeState:
        loop = self.ctx.agentLoop
        listed = [SessionMode(id=m["id"], name=m["title"], description=m.get("description")) for m in loop.modes()]
        return SessionModeState(available_modes=listed, current_mode_id=loop.default_mode())

    def _workspace(self, cwd: str) -> str | None:
        """The loop's name of a working directory: ``None`` for the default workspace."""
        workspaces = self.ctx.get("workspace", None)
        default = Path(workspaces.root).resolve() if workspaces is not None else None
        return None if default is not None and Path(cwd).resolve() == default else cwd

    async def prepare(self, cwd: str, mode: str | None = None) -> None:
        loop = self.ctx.agentLoop
        for wanted in [mode] if mode else [m["id"] for m in loop.modes()]:
            key = (cwd, wanted)
            if key not in self._graphs or key in self._stale:
                self._graphs[key] = await loop.build(workspace=self._workspace(cwd), mode=wanted)
                self._stale.discard(key)

    async def refresh(self, cwd: str) -> None:
        for key in [k for k in self._stale if k[0] == cwd]:
            await self.prepare(*key)

    def models(self) -> list[dict[str, str]]:
        """The models of the registry as a session's choice: ``route:model`` values, the default first."""
        registry = self.ctx.get("llm", None)
        if registry is None or not hasattr(registry, "directory"):
            return []
        listed = registry.directory()
        rows = [{"value": m["spec"], "name": m.get("name") or m["spec"]} for g in listed["groups"] for m in g["models"]]
        return sorted(rows, key=lambda row: row["value"] != listed["default"])

    def get(self, context: AgentSessionContext) -> Any:
        graph = self._graphs[context.cwd, context.mode]
        return WithModel(graph, context.model) if context.model else graph

    def invalidate(self) -> None:
        self._stale = set(self._graphs)


class WithModel:
    """A graph whose runs name a session's model: ``configurable.model_spec``, as the loop reads it."""

    def __init__(self, graph: Any, spec: str) -> None:
        self._graph = graph
        self._spec = spec

    def astream(self, payload: Any, config: dict[str, Any] | None = None, **kwargs: Any) -> Any:
        config = dict(config or {})
        config["configurable"] = {**(config.get("configurable") or {}), "model_spec": self._spec}
        return self._graph.astream(payload, config, **kwargs)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._graph, name)


class HarnessAgent(AgentServerACP):
    """``AgentServerACP`` over the harness's graphs; each call first prepares the graphs it may ask for."""

    def __init__(self, graphs: Graphs) -> None:
        super().__init__(graphs.get, modes=graphs.modes(), models=graphs.models() or None, load_sessions=graphs.durable)
        self.graphs = graphs
        self.cwds: dict[str, str] = {}

    async def new_session(self, cwd: str, *args: Any, **kwargs: Any) -> Any:
        await self.graphs.prepare(cwd, self.graphs.modes().current_mode_id)
        response = await super().new_session(cwd, *args, **kwargs)
        self.cwds[response.session_id] = cwd
        return response

    async def load_session(self, cwd: str, session_id: str, *args: Any, **kwargs: Any) -> Any:
        await self.graphs.prepare(cwd)  # the session's mode is read from its thread
        self.cwds[session_id] = cwd
        return await super().load_session(cwd, session_id, *args, **kwargs)

    async def set_session_mode(self, mode_id: str, session_id: str, **kwargs: Any) -> Any:
        if session_id in self.cwds:
            await self.graphs.prepare(self.cwds[session_id], mode_id)
        return await super().set_session_mode(mode_id=mode_id, session_id=session_id, **kwargs)

    async def set_config_option(self, config_id: str, session_id: str, value: Any, **kwargs: Any) -> Any:
        if config_id == "mode" and session_id in self.cwds and isinstance(value, str):
            await self.graphs.prepare(self.cwds[session_id], value)
        return await super().set_config_option(config_id=config_id, session_id=session_id, value=value, **kwargs)

    async def prompt(self, prompt: Any, session_id: str, *args: Any, **kwargs: Any) -> Any:
        if session_id in self.cwds:
            await self.graphs.refresh(self.cwds[session_id])
        return await super().prompt(prompt, session_id, *args, **kwargs)


class DeepAgentsAcp(Service):
    """
    The harness's deepagents loop as an Agent Client Protocol agent, through ``deepagents-acp``.

    | member      | contract                                                                         |
    |-------------|----------------------------------------------------------------------------------|
    | `connect()` | one end of an in-process link to a new agent; the caller is its ACP client       |
    | `serve()`   | an agent on this process's standard streams, until its client closes them        |
    """

    key = "acpAgent"
    name = "pyxis-harness-acp-server"
    inject: ClassVar[list[str]] = ["agentLoop"]

    def __init__(self, ctx: Any, config: Any) -> None:
        super().__init__(ctx, config)
        self.graphs = Graphs(ctx)
        self._agents: list[tuple[Pipe, asyncio.Task[Any]]] = []

    async def start(self) -> None:
        self.ctx.on("tools/changed", self.graphs.invalidate)
        self.ctx.on("app/stopping", self.stop)

    def connect(self) -> Pipe:
        ours, theirs = pipe()
        agent = HarnessAgent(self.graphs)  # ty: ignore[abstract-class-instantiation]
        task = asyncio.get_running_loop().create_task(run_agent(agent, ours))
        self._agents.append((ours, task))
        return theirs

    async def serve(self, stdout: Any = None) -> None:
        """
        Serve one client over the standard streams of this process; returns when the client closes them.

        ``stdout``: the stream that carries the protocol, when ``sys.stdout`` has been pointed elsewhere to keep
        what the process prints out of it.
        """
        current = sys.stdout
        sys.stdout = stdout or current
        try:
            reader, writer = await stdio_streams()
        finally:
            sys.stdout = current
        agent = HarnessAgent(self.graphs)  # ty: ignore[abstract-class-instantiation]
        await run_agent(agent, writer, reader)

    async def stop(self) -> None:
        agents, self._agents = self._agents, []
        for end, task in agents:
            await end.close()
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
