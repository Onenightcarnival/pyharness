from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class Config(BaseModel):
    browser: str | None = Field(
        None, description="Path or command of a Chromium-family browser; found on the machine when absent."
    )
    arguments: list[str] = Field(
        default_factory=list,
        description="Command-line arguments added to the browser's, e.g. --no-sandbox inside a container.",
    )
    agent_tool: bool = Field(True, description="Register the html_export tool for the agent.")
    approval: bool | dict[str, Any] = Field(False, description="Approval gate for html_export.")
    concurrency: int = Field(2, ge=1, le=8, description="Exports rendered at once.")
