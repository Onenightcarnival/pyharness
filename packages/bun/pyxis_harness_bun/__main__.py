from __future__ import annotations

import os
import subprocess
import sys

from .runtime import VERSION, BunError, ensure, environment, find, registry


def main() -> int:
    """Run bun with this process's arguments, installing it first when it is not there."""
    if find() is None:
        print(f"bun {VERSION}: downloading from {registry()}", file=sys.stderr)
    try:
        exe = ensure()
    except BunError as exc:
        print(f"bun: {exc}", file=sys.stderr)
        return 1
    return subprocess.run([str(exe), *sys.argv[1:]], env={**os.environ, **environment()}, check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main())
