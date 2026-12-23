from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field, model_validator

NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")  # of a model service, an MCP server
Protocol = Literal["openai-chat", "openai-responses", "anthropic-messages", "gemini"]
PROTOCOLS: dict[str, str] = {
    "openai-chat": "OpenAI Chat Completions",
    "openai-responses": "OpenAI Responses",
    "anthropic-messages": "Anthropic Messages",
    "gemini": "Gemini API",
}


class ModelService(BaseModel):
    """One model service: an endpoint, its wire protocol, the models it offers. Its key is in the credential store."""

    title: str | None = None
    protocol: Protocol = "openai-chat"
    base_url: str | None = None
    models: list[str] = Field(default_factory=list, description="Model ids; the first is the service's default.")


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
    | `model`      | ``service:model``; none: the first model of the first service                    |
    | `model_env`  | an agent that takes its model from the environment: variable -> text, in which    |
    |              | `{base_url}`, `{api_key}`, `{model}` and `{service}` stand for the model's    |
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
    models: dict[str, ModelService] = Field(default_factory=dict, description="Model services, by id.")
    mcp: dict[str, McpServer] = Field(default_factory=dict, description="MCP servers, by name.")
    skills_dir: str | None = Field(None, description="Directory of the skills; none: `skills` beside the workspaces.")
    engines: dict[str, Delivery] = Field(default_factory=dict, description="What each engine is given, by engine id.")

    @model_validator(mode="after")
    def _names(self) -> Config:
        for kind, names in (("model service", self.models), ("MCP server", self.mcp)):
            for name in names:
                if not NAME.match(name):
                    raise ValueError(f"{kind} {name!r}: lower-case letters, digits, `-` and `_`")
        return self
