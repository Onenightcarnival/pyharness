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
    | `ok`, `/api/health` answered `ok`, bun  | a summary; exit 0 |
    | is the one the app ships, and the other |                   |
    | workbench ran a turn on the app's own   |                   |
    | engine and gave the first one back      |                   |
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
        report_file, logs = out / "probe.json", out / "user-data" / "logs"
        report = json.loads(report_file.read_text(encoding="utf-8")) if report_file.exists() else {}
        page = report.get("page") or {}
        bun = page.get("bun") or {}
        shipped = bun.get("ready") and Path(bun.get("path") or "").parents[2].name == "runtime"
        benches = report.get("workbenches") or {}
        other = benches.get("page") or {}
        turn = other.get("turn") or {}
        switched = turn.get("outcome") == "completed" and benches.get("kept") is True
        if report.get("ok") and (page.get("health") or {}).get("ok") and shipped and switched:
            harness = (page.get("harness") or {}).get("current")
            print(
                f"started: harness {harness}, {page.get('modules')} client modules, bun {bun.get('version')}, "
                f"Electron {report.get('electron')}"
            )
            print(
                f"workbenches: {[b['id'] for b in benches.get('listed') or []]}; profile "
                f"{(other.get('health') or {}).get('profile')} with engines {other.get('engines')}: a turn "
                f"{turn.get('outcome')}; the first workbench kept its page"
            )
            return
        why = report.get("error") or ("no report" if not report else f"bun: {bun}; workbenches: {benches}")
        print(f"the app did not start: {why}")
        for log in sorted(logs.glob("*.log")) if logs.is_dir() else []:
            print(f"--- {log.name}")
            print(log.read_text(encoding="utf-8", errors="replace")[-LOG_TAIL_CHARS:])
        raise SystemExit(1)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(Path(sys.argv[1]).resolve())
