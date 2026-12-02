from __future__ import annotations

from typing import Any, Literal, Protocol

from langchain_core.tools import tool
from langgraph.config import get_config
from pydantic import BaseModel, ConfigDict, Field

from pyxis_harness import package_prompts

from .browser import ExportError

PROMPTS = package_prompts(__file__)


class Host(Protocol):
    """The service, as the tool uses it."""

    async def export_into(self, session_id: str | None, path: str, kind: str, output: str | None) -> dict[str, Any]: ...


class ExportArgs(BaseModel):
    """``export_file`` arguments; ``format`` is a Python builtin, so the field is ``format_`` with that alias."""

    model_config = ConfigDict(populate_by_name=True)
    file_path: str = Field(description="The HTML file of the workspace to export.")
    format_: Literal["pdf", "png", "pptx", "html"] = Field(alias="format", description="File type of the export.")
    output_path: str | None = Field(None, description="Where to write the export; beside the source by default.")


def _thread_id() -> str | None:
    try:
        return dict(get_config().get("configurable") or {}).get("thread_id")
    except RuntimeError:  # no run in progress
        return None


def build_tools(service: Host) -> list[Any]:
    """The ``export_file`` tool bound to a service."""

    @tool("export_file", description=PROMPTS["tools"]["export_file"], args_schema=ExportArgs)
    async def export_file(file_path: str, format_: str, output_path: str | None = None) -> str:
        try:
            written = await service.export_into(_thread_id(), file_path, format_, output_path)
        except ExportError as exc:
            return f"export failed: {exc}"
        return f"exported {file_path} as {written['path']} ({written['bytes']} bytes)"

    return [export_file]
