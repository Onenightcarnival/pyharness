from __future__ import annotations

from pydantic import BaseModel, Field


class Delivery(BaseModel):
    """
    What one engine is given.

    | field        | meaning                                                                          |
    |--------------|----------------------------------------------------------------------------------|
    | `model`      | ``route:model`` the engine starts with; none: the registry's default             |
    | `model_env`  | an agent that takes its model from the environment: variable -> text, in which    |
    |              | `{base_url}`, `{api_key}`, `{model}` and `{route}` stand for that model's     |
    | `mcp`        | names of the MCP servers; none: all the enabled ones                             |
    | `skills`     | names of the skills; none: all the enabled ones                                  |
    | `skills_dir` | an agent that reads skills from a directory of its own: that directory           |
    """

    model: str | None = None
    model_env: dict[str, str] = Field(default_factory=dict)
    mcp: list[str] | None = None
    skills: list[str] | None = None
    skills_dir: str | None = None


class Config(BaseModel):
    engines: dict[str, Delivery] = Field(default_factory=dict, description="What each engine is given, by engine id.")
