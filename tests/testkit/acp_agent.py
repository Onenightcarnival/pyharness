"""
A stand-in ACP agent over standard input and output: ``python acp_agent.py``.

| prompt text contains | behaviour                                                              |
|----------------------|------------------------------------------------------------------------|
| anything             | answers ``echo: <text>`` and the value of ``ACP_TEST_MARK``            |
| ``tool``             | a tool call that asks for permission first; runs or fails by the answer |
| ``given``            | answers what it was started and opened with: ``TEST_*`` of the environment, MCP server names |
| ``where``            | answers the working directory its session was opened with             |
| ``write``            | writes ``written.txt`` into that directory                             |
| ``amend``            | an edit shown as a diff and a search, neither with a result; text after the edit |
| ``wait``             | holds the turn until ``session/cancel``                                |
"""

from __future__ import annotations

import asyncio
import json
import os
import uuid
from pathlib import Path
from typing import Any

from acp import PROTOCOL_VERSION, run_agent
from acp.schema import (
    AgentMessageChunk,
    ContentToolCallContent,
    FileEditToolCallContent,
    InitializeResponse,
    NewSessionResponse,
    PermissionOption,
    PromptResponse,
    TextContentBlock,
    ToolCallProgress,
    ToolCallStart,
    ToolCallUpdate,
)


def block(text: str) -> TextContentBlock:
    return TextContentBlock(type="text", text=text)


class StandIn:
    def __init__(self) -> None:
        self.client: Any = None
        self.cancelled: dict[str, asyncio.Event] = {}
        self.servers: dict[str, list[str]] = {}
        self.cwds: dict[str, str] = {}

    def on_connect(self, conn: Any) -> None:
        self.client = conn

    async def initialize(self, protocol_version: int, **_: Any) -> InitializeResponse:
        return InitializeResponse(protocol_version=PROTOCOL_VERSION)

    async def new_session(self, cwd: str, mcp_servers: list[Any] | None = None, **_: Any) -> NewSessionResponse:
        await asyncio.sleep(float(os.environ.get("ACP_TEST_OPEN_SECONDS", "0")))  # an agent slow to open a session
        session_id = uuid.uuid4().hex
        self.cancelled[session_id] = asyncio.Event()
        self.servers[session_id] = [server.name for server in mcp_servers or []]
        self.cwds[session_id] = cwd
        return NewSessionResponse(session_id=session_id)

    async def cancel(self, session_id: str, **_: Any) -> None:
        self.cancelled[session_id].set()

    async def prompt(self, session_id: str, prompt: list[Any], **_: Any) -> PromptResponse:
        text = "".join(getattr(part, "text", "") for part in prompt)
        say = self.client.session_update
        await say(session_id, AgentMessageChunk(content=block(f"echo: {text} {os.environ.get('ACP_TEST_MARK', '')}")))
        if "given" in text:
            given = {key: value for key, value in sorted(os.environ.items()) if key.startswith("TEST_")}
            report = json.dumps({"env": given, "mcp": self.servers.get(session_id, [])})
            await say(session_id, AgentMessageChunk(content=block(report)))
        if "where" in text:
            await say(session_id, AgentMessageChunk(content=block(self.cwds[session_id])))
        if "write" in text:
            Path(self.cwds[session_id], "written.txt").write_text("by the engine\n", encoding="utf-8")
        if "amend" in text:
            diff = FileEditToolCallContent(type="diff", path="/a.py", old_text="x = 1", new_text="x = 2")
            await say(session_id, ToolCallStart(tool_call_id="e1", title="Edit `/a.py`", kind="edit", content=[diff]))
            await say(session_id, AgentMessageChunk(content=block("amended")))
            await say(session_id, ToolCallStart(tool_call_id="s1", title="look", kind="search", raw_input={"q": "x"}))
        if "tool" in text:
            await say(session_id, ToolCallStart(tool_call_id="t1", title="wipe", raw_input={"what": text}))
            answer = await self.client.request_permission(
                session_id,
                ToolCallUpdate(tool_call_id="t1", title="wipe", raw_input={"what": text}),
                [
                    PermissionOption(option_id="yes", name="Allow", kind="allow_once"),
                    PermissionOption(option_id="no", name="Reject", kind="reject_once"),
                ],
            )
            allowed = getattr(answer.outcome, "option_id", None) == "yes"
            content = [ContentToolCallContent(type="content", content=block("wiped" if allowed else "left alone"))]
            status = "completed" if allowed else "failed"
            await say(session_id, ToolCallProgress(tool_call_id="t1", status=status, content=content))
            await say(session_id, AgentMessageChunk(content=block("done")))
        if "wait" in text:
            await self.cancelled[session_id].wait()
            self.cancelled[session_id].clear()
            return PromptResponse(stop_reason="cancelled")
        return PromptResponse(stop_reason="end_turn")


if __name__ == "__main__":
    asyncio.run(run_agent(StandIn()))  # ty: ignore[invalid-argument-type]
