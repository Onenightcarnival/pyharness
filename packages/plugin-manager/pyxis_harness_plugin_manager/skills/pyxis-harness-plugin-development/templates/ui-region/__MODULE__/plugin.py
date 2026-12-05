from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

name = "__DIST__"
doc = "__TITLE__: a region of the Web UI page, offered for the ``sidebar`` seat."
inject = ["webui"]

CLIENT = Path(__file__).with_name("client.js")


class Config(BaseModel):
    limit: int = Field(30, ge=1, description="Sessions the sidebar lists.")


def apply(ctx: Any, config: Config) -> None:
    def options(args: dict[str, Any]) -> dict[str, Any]:
        # Called by the page: POST /plugins/__BUNDLE__/call/options with a JSON object; ValueError -> HTTP 422.
        return {"limit": config.limit}

    # Undone with the plugin: the module and its calls disappear when the entry stops.
    ctx.webui.register_client(CLIENT, calls={"options": options})
