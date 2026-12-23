from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field, model_validator

NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")  # of an MCP server


class McpServer(BaseModel):
    """One MCP server: a command to run, or an address to connect to."""

    command: str | None = None
    args: list[str] = Field(default_factory=list)
    env: dict[str, str] = Field(default_factory=dict)
    url: str | None = None
    transport: Literal["http", "sse"] = "http"
    headers: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _one_source(self) -> McpServer:
        if bool(self.command) == bool(self.url):
            raise ValueError("an MCP server is either a `command` to run or a `url` to connect to")
        return self


class Delivery(BaseModel):
    """
    What one engine is given.

    | field        | meaning                                                                          |
    |--------------|----------------------------------------------------------------------------------|
    | `model`      | ``route:model`` the engine starts with; none: the registry's default             |
    | `model_env`  | an agent that takes its model from the environment: variable -> text, in which    |
    |              | `{base_url}`, `{api_key}`, `{model}` and `{route}` stand for that model's     |
    | `mcp`        | names of the MCP servers; none: all of them                                      |
    | `skills`     | names of the skills; none: all of them                                           |
    | `skills_dir` | an agent that reads skills from a directory of its own: that directory           |
    """

    model: str | None = None
    model_env: dict[str, str] = Field(default_factory=dict)
    mcp: list[str] | None = None
    skills: list[str] | None = None
    skills_dir: str | None = None


class Config(BaseModel):
    mcp: dict[str, McpServer] = Field(default_factory=dict, description="MCP servers, by name.")
    skills_dir: str | None = Field(None, description="Directory of the skills; none: `skills` beside the workspaces.")
    engines: dict[str, Delivery] = Field(default_factory=dict, description="What each engine is given, by engine id.")

    @model_validator(mode="after")
    def _names(self) -> Config:
        for name in self.mcp:
            if not NAME.match(name):
                raise ValueError(f"MCP server {name!r}: lower-case letters, digits, `-` and `_`")
        return self
