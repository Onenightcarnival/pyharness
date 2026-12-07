from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Any

import pyxis_harness_bun


class BunManager:
    """
    The pinned bun (`pyxis_harness_bun`) of one harness home, as Settings → Environment shows it.

    | state         | meaning                                         |
    |---------------|-------------------------------------------------|
    | `ready`       | installed                                       |
    | `downloading` | an installation runs; `progress` in percent     |
    | `error`       | the last installation failed: `error`           |
    | `missing`     | not installed                                   |
    | `unsupported` | not installed; bun has no build for this machine |
    """

    def __init__(self, home: str | os.PathLike[str] | None = None) -> None:
        self.home = home
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._progress: int | None = None
        self._error: str | None = None
        self._versions: dict[Path, str] = {}

    def version(self, exe: Path) -> str:
        """What ``exe`` reports as its version; asked once."""
        if exe not in self._versions:
            try:
                self._versions[exe] = pyxis_harness_bun.reported(exe)
            except pyxis_harness_bun.BunError:
                self._versions[exe] = ""
        return self._versions[exe]

    def status(self) -> dict[str, Any]:
        build, exe = pyxis_harness_bun.target(), pyxis_harness_bun.find(self.home)
        working = self._thread is not None and self._thread.is_alive()
        states = (
            (exe is not None, "ready"),
            (working, "downloading"),
            (self._error is not None, "error"),
            (build is not None, "missing"),
        )
        out: dict[str, Any] = {
            "state": next((state for holds, state in states if holds), "unsupported"),
            "ready": exe is not None,
            "supported": build is not None or exe is not None,
            "target": build.name if build is not None else None,
            "recommendedVersion": pyxis_harness_bun.VERSION,
            "path": str(exe) if exe is not None else None,
            "dataDirectory": str(pyxis_harness_bun.bun_home(self.home)),
        }
        if exe is not None:
            out["version"] = self.version(exe)
        elif working:
            out["progress"] = self._progress
        elif self._error is not None:
            out["error"] = self._error
        return out

    def install(self) -> dict[str, Any]:
        """Start an installation unless one runs; the status right after."""
        with self._lock:
            if self._thread is None or not self._thread.is_alive():
                self._progress, self._error = None, None
                self._thread = threading.Thread(target=self._install, name="bun-install", daemon=True)
                self._thread.start()
        return self.status()

    def wait(self, timeout: float | None = None) -> None:
        if self._thread is not None:
            self._thread.join(timeout)

    def _install(self) -> None:
        try:
            pyxis_harness_bun.ensure(self.home, progress=self._follow)
        except pyxis_harness_bun.BunError as exc:
            self._error = str(exc)

    def _follow(self, received: int, total: int) -> None:
        self._progress = received * 100 // total if total else None
