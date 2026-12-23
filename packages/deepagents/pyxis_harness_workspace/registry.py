from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from deepagents.backends import FilesystemBackend, LocalShellBackend

from pyxis_harness_workspaces import Workspaces as Registry

from .config import Config
from .workspace import Workspace


class Workspaces(Registry):
    """The workspace registry of the harness's own engine: each workspace has its deepagents backend."""

    config: Config

    def __init__(self, ctx: Any, config: Config, default: Workspace, home: Path | None, remembered: Any = None) -> None:
        super().__init__(ctx, config, default, home, remembered)
        self.shell = config.shell
        self._backends: dict[tuple[Path, bool], Any] = {}

    @staticmethod
    def directory(root: Path, virtual_mode: bool, protected: list[Path]) -> Workspace:
        return Workspace(root, virtual_mode, protected)

    def permissions(self) -> list[Any]:
        return self.open(None).permissions()

    def open(self, path: str | os.PathLike[str] | None) -> Workspace:
        workspace = super().open(path)
        assert isinstance(workspace, Workspace)
        return workspace

    def backend_for(self, path: str | os.PathLike[str] | None, shell: bool | None = None) -> Any:
        """Backend for a workspace; ``shell`` overrides the configured shell setting (``False``: file tools only)."""
        workspace = self.open(path)
        use_shell = self.config.shell if shell is None else (shell and self.config.shell)
        key = (workspace.root, use_shell)
        if key not in self._backends:
            if use_shell:
                self._backends[key] = LocalShellBackend(
                    root_dir=workspace.root, virtual_mode=workspace.virtual_mode, timeout=self.config.shell_timeout
                )
            else:
                self._backends[key] = FilesystemBackend(root_dir=workspace.root, virtual_mode=workspace.virtual_mode)
        return self._backends[key]
