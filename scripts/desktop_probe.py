"""
Start a packaged desktop app once in its probe mode and report what the probe found; fails when it did not start.

uv run python scripts/desktop_probe.py <the app's executable>
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

TIMEOUT = 600.0  # the first start installs the runtime and builds the profile's environment
LOG_TAIL_CHARS = 4000


def main(executable: Path) -> None:
    """
    Run the app with ``PYH_DESKTOP_PROBE`` set to a new directory.

    | the probe's report                      | result            |
    |-----------------------------------------|-------------------|
    | `ok`, `/api/health` answered `ok`, and  | a summary; exit 0 |
    | bun is the one the app ships            |                   |
    | anything else, no report, a timeout     | why, and the end of the harness's log; exit 1 |
    """
    with tempfile.TemporaryDirectory(prefix="pyh-desktop-probe-", ignore_cleanup_errors=True) as directory:
        out = Path(directory)
        # A cache of its own: the environment is built from the wheels the app ships, whatever was built before.
        env = {**os.environ, "PYH_DESKTOP_PROBE": str(out), "UV_CACHE_DIR": str(out / "uv-cache")}
        try:
            subprocess.run([str(executable)], env=env, timeout=TIMEOUT, check=False)
        except subprocess.TimeoutExpired:
            print(f"the app did not finish its probe within {TIMEOUT:g} s")
        report_file, log_file = out / "probe.json", out / "user-data" / "logs" / "backend.log"
        report = json.loads(report_file.read_text(encoding="utf-8")) if report_file.exists() else {}
        page = report.get("page") or {}
        bun = page.get("bun") or {}
        shipped = bun.get("ready") and Path(bun.get("path") or "").parents[2].name == "runtime"
        if report.get("ok") and (page.get("health") or {}).get("ok") and shipped:
            harness = (page.get("harness") or {}).get("current")
            print(
                f"started: harness {harness}, {page.get('modules')} client modules, bun {bun.get('version')}, "
                f"Electron {report.get('electron')}"
            )
            return
        print(f"the app did not start: {report.get('error') or ('no report' if not report else f'bun: {bun}')}")
        if log_file.exists():
            print(log_file.read_text(encoding="utf-8", errors="replace")[-LOG_TAIL_CHARS:])
        raise SystemExit(1)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(Path(sys.argv[1]).resolve())
