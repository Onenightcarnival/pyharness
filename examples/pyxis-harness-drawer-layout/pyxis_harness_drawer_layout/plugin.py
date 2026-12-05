from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

name = "pyxis-harness-drawer-layout"
doc = "Another layout for the Web UI: offered for the ``frame`` seat, chosen in Settings."
inject = ["webui"]

CLIENT = Path(__file__).with_name("client.js")


class Config(BaseModel):
    drawer_width: int = Field(300, ge=200, le=600, description="Width of the drawer the left sidebar opens in, px.")


def apply(ctx: Any, config: Config) -> None:
    ctx.webui.register_client(CLIENT, calls={"options": lambda args: {"drawerWidth": config.drawer_width}})
