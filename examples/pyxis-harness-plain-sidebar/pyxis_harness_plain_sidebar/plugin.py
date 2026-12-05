from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

name = "pyxis-harness-plain-sidebar"
doc = "Another left sidebar for the Web UI: offered for the ``sidebar`` seat, chosen in Settings."
inject = ["webui"]

CLIENT = Path(__file__).with_name("client.js")


class Config(BaseModel):
    limit: int = Field(30, ge=1, description="Sessions the sidebar lists.")


def apply(ctx: Any, config: Config) -> None:
    ctx.webui.register_client(CLIENT, calls={"options": lambda args: {"limit": config.limit}})
