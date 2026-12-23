from __future__ import annotations

from pydantic import Field

from pyxis_harness_workspaces import Config as WorkspacesConfig


class Config(WorkspacesConfig):
    shell: bool = Field(False, description="`execute` tool on a local, unsandboxed shell.")
    shell_approval: bool = True
    shell_timeout: int = 120
