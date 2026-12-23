from __future__ import annotations

from typing import Any

from deepagents import FilesystemPermission

from pyxis_harness_workspaces import Workspace as Directory


class Workspace(Directory):
    def permissions(self) -> list[Any]:
        """deepagents ``FilesystemPermission`` rules: deny read and write on protected paths."""
        rules = []
        for guarded in self.protected:
            base = "/" + guarded.relative_to(self.root).as_posix() if self.virtual_mode else guarded.as_posix()
            rules.append(
                FilesystemPermission(operations=["read", "write"], paths=[base, base.rstrip("/") + "/**"], mode="deny")
            )
        return rules
