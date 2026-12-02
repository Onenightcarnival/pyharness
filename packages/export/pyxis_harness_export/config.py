from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class Config(BaseModel):
    browser: str | None = Field(
        None, description="Path or command of a Chromium-family browser; found on the machine when absent."
    )
    agent_tool: bool = Field(True, description="Register the export_file tool for the agent.")
    approval: bool | dict[str, Any] = Field(False, description="Approval gate for export_file.")
    concurrency: int = Field(2, ge=1, le=8, description="Exports rendered at once.")
