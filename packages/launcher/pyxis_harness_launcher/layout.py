from __future__ import annotations

import contextlib
import hashlib
import os
import re
import sys
import sysconfig
from collections.abc import Generator
from pathlib import Path

from .protocol import ENV_READY

try:
    import fcntl
except ImportError:  # pragma: no cover - POSIX only
    fcntl = None


# A wheel a lock names by its path alone, as for one of a directory of wheels: the lock keeps no hash of it.
PATH_WHEEL = re.compile(r'^\s*\{ path = "([^"\n]+\.whl)" \},?\s*$', re.MULTILINE)


def harness_home(home: str | os.PathLike[str] | None = None) -> Path:
    raw = home or os.environ.get("PYH_HOME") or "~/.pyharness"
    return Path(raw).expanduser().resolve()


class ProfileDir:
    """Files of a profile: where they are, the snapshot of those a change touches, the environment of its lock."""

    def __init__(self, name: str = "web", home: str | os.PathLike[str] | None = None) -> None:
        if not name or "/" in name or name.startswith("."):
            raise ValueError(f"invalid profile name {name!r}")
        self.name = name
        self.home = harness_home(home)
        self.dir = self.home / "profiles" / name
        self.manifest_path = self.dir / "profile.yaml"
        self.patch_path = self.dir / "harness.patch.yaml"
        self.home_patch_path = self.home / "harness.patch.yaml"
        self.project_path = self.dir / "pyproject.toml"
        self.lock_path = self.dir / "uv.lock"
        self.wheels = self.dir / "wheels"
        self.envs = self.dir / "envs"
        self.site = self.dir / "site"  # written by earlier versions; read until it is migrated
        self.data = self.dir / "data"
        self.runtime = self.dir / "runtime"
        self.lkg = self.runtime / "last-known-good"
        self.credentials_path = self.dir / "credentials.yaml"
        self.documents = Path.home() / "Documents" / "pyharness" / name

    def exists(self) -> bool:
        return self.manifest_path.exists()

    # ------------------------------------------------------------------ environment
    def env_key(self, lock: str | None = None) -> str | None:
        """
        Name of the environment of a lock (default: ``uv.lock``) under this interpreter; ``None`` without a lock.

        | part of the name                        | why                                                          |
        |-----------------------------------------|--------------------------------------------------------------|
        | the interpreter's version, the lock     | an environment is of one lock                                |
        | the wheels the lock names by path alone | the lock keeps no hash of them: a wheel built again at the   |
        | (``PATH_WHEEL``): size, time of writing | same version is another wheel under the same lock            |
        """
        if lock is None:
            if not self.lock_path.exists():
                return None
            lock = self.lock_path.read_text(encoding="utf-8")
        tag = f"{sys.version_info.major}.{sys.version_info.minor}"
        return hashlib.sha256(f"{tag}\n{lock}{self._path_wheels(lock)}".encode()).hexdigest()[:16]

    def _path_wheels(self, lock: str) -> str:
        """Size and time of writing of each wheel the lock names by path alone; empty when it names none."""
        lines = []
        for written in sorted(set(PATH_WHEEL.findall(lock))):
            wheel = self.dir / written.replace("\\\\", "\\")
            try:
                stat = wheel.stat()
                lines.append(f"\n{written} {stat.st_size} {stat.st_mtime_ns}")
            except OSError:
                lines.append(f"\n{written} absent")
        return "".join(lines)

    def path_wheel_packages(self) -> list[str]:
        """Names of the packages ``uv.lock`` takes from wheels it names by path alone."""
        if not self.lock_path.exists():
            return []
        written = PATH_WHEEL.findall(self.lock_path.read_text(encoding="utf-8"))
        return sorted({Path(wheel).name.split("-")[0].replace("_", "-").lower() for wheel in written})

    def env(self) -> Path | None:
        """The built environment of ``uv.lock``; ``None`` without a lock or before it is built."""
        key = self.env_key()
        if key is None or not (self.envs / key / ENV_READY).exists():
            return None
        return self.envs / key

    def python(self) -> str:
        """Interpreter of :meth:`env`; the running interpreter when there is none."""
        env = self.env()
        if env is None:
            return sys.executable
        return str(env / "Scripts" / "python.exe") if os.name == "nt" else str(env / "bin" / "python")

    def site_packages(self) -> Path | None:
        """
        Directory of the packages installed into the profile.

        | profile                                   | directory                                    |
        |-------------------------------------------|----------------------------------------------|
        | ``uv.lock`` with a built environment      | ``envs/<env_key>/…/site-packages``           |
        | ``uv.lock`` without a built environment   | ``None``                                     |
        | no ``pyproject.toml``, a ``site/``        | ``site/``                                    |
        | neither                                   | ``None``                                     |
        """
        if self.lock_path.exists():
            env = self.env()
            if env is None:
                return None
            return Path(sysconfig.get_path("purelib", vars={"base": str(env), "platbase": str(env)}))
        if not self.project_path.exists() and self.site.is_dir():
            return self.site
        return None

    # ------------------------------------------------------------------ snapshots
    def _state_files(self) -> list[Path]:
        return [self.manifest_path, self.patch_path, self.project_path, self.lock_path]

    def read_state(self) -> dict[str, str | None]:
        return {str(p): (p.read_text(encoding="utf-8") if p.exists() else None) for p in self._state_files()}

    def write_state(self, state: dict[str, str | None]) -> None:
        for raw_path, text in state.items():
            path = Path(raw_path)
            if text is None:
                with contextlib.suppress(FileNotFoundError):
                    path.unlink()
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")

    def save_last_known_good(self, state: dict[str, str | None] | None = None) -> None:
        """
        Save ``state`` as last-known-good; default: the current files. Files outside ``state`` keep their saved copy.

        The worker passes the state it read before composing.
        """
        state = state if state is not None else self.read_state()
        self.lkg.mkdir(parents=True, exist_ok=True)
        for raw_path, text in state.items():
            target = self.lkg / Path(raw_path).name
            if text is None:
                target.unlink(missing_ok=True)
            else:
                target.write_text(text, encoding="utf-8")

    def last_known_good(self) -> dict[str, str | None] | None:
        if not self.lkg.exists():
            return None
        out: dict[str, str | None] = {}
        for path in self._state_files():
            saved = self.lkg / path.name
            out[str(path)] = saved.read_text(encoding="utf-8") if saved.exists() else None
        return out

    def restore_last_known_good(self) -> bool:
        """Restore last-known-good; returns ``False`` when the files already match."""
        saved = self.last_known_good()
        if saved is None or saved == self.read_state():
            return False
        self.write_state(saved)
        return True

    @contextlib.contextmanager
    def lock(self) -> Generator[None, None, None]:
        """Exclusive cross-process lock on the profile (``flock``; no-op without ``fcntl``)."""
        self.runtime.mkdir(parents=True, exist_ok=True)
        lock_path = self.runtime / "profile.lock"
        with lock_path.open("w") as fh:
            if fcntl is not None:
                fcntl.flock(fh, fcntl.LOCK_EX)
            yield
