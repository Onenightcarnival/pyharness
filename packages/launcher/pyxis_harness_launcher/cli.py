from __future__ import annotations

import argparse
import json
import logging
import os
import subprocess
import sys
from functools import partial
from pathlib import Path

from .environment import build, lock, prepare, prune
from .layout import ProfileDir
from .project import declare_kernel, launcher_version, read_project, write_project
from .protocol import CLI_MODULE, KERNEL, PREFLIGHT_MODULE
from .supervisor import Supervisor, signal_restart

USAGE = """\
usage: pyh [--home HOME] <command> [-p PROFILE] ...

commands of the launcher:
  run        build the profile's environment and run the profile under the supervisor
  upgrade    move the profile to this launcher's version of the harness (or --to VERSION)

every other command runs inside the profile's environment (`pyh <command> --help`):
  init, plugin, exec, acp, preflight, dump-config, restart
"""


def setup_logging(level: str | None = None) -> None:
    level = (level or os.environ.get("PYH_LOG_LEVEL") or "INFO").upper()
    logging.basicConfig(
        level=getattr(logging, level, logging.INFO),
        format="%(asctime)s [%(levelname).1s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
        stream=sys.stderr,
    )


def _environment(profile: ProfileDir) -> bool:
    """Build the profile's environment; ``False``, with the reasons on stderr, when there is none to run in."""
    problems = prepare(profile, bootstrap=True, echo=True)
    for problem in problems:
        print(f"environment: {problem}", file=sys.stderr)
    return profile.env() is not None


def _harness(profile: ProfileDir, argv: list[str]) -> int:
    """Run a command of the harness with the interpreter of the profile's environment."""
    return subprocess.call([profile.python(), "-m", CLI_MODULE, *argv])


def cmd_run(profile: ProfileDir, args: argparse.Namespace, argv: list[str]) -> int:
    setup_logging(args.log_level)
    if not _environment(profile):
        return 1
    if args.no_supervisor:
        return _harness(profile, argv)
    if not profile.exists():
        code = _harness(profile, ["--home", str(profile.home), "init", "--profile", profile.name])
        if code != 0:
            return code
    declared = read_project(profile).kernel()
    if declared not in (KERNEL, f"{KERNEL}=={launcher_version()}"):  # behind the launcher, or upgraded past it
        print(f"profile {profile.name!r} runs {declared}; this launcher is {launcher_version()}")
    os.environ.setdefault("PYH_CWD", str(Path.cwd()))
    if args.log_level:
        os.environ["PYH_LOG_LEVEL"] = args.log_level
    return Supervisor(
        profile, extra_patches=args.patch, boot_timeout=args.boot_timeout, bootstrap=True, lifeline=args.lifeline
    ).run()


def _overlays(profile: ProfileDir) -> list[str]:
    try:
        data = json.loads((profile.runtime / "overlays.json").read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return []
    return [str(path) for path in data] if isinstance(data, list) else []


def _preflight(profile: ProfileDir) -> list[str]:
    """Boot the profile without serving, in its environment; returns why it does not boot."""
    cmd = [profile.python(), "-m", PREFLIGHT_MODULE, "--profile", profile.name, "--home", str(profile.home), "--json"]
    for overlay in _overlays(profile):
        cmd += ["--patch", overlay]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode == 0:
        return []
    try:
        report = json.loads(proc.stdout.strip().splitlines()[-1])
    except (IndexError, json.JSONDecodeError):
        return [proc.stderr.strip()[-2000:] or f"the preflight exited {proc.returncode}"]
    return [f"{error.get('entry') or error.get('stage')}: {error.get('error')}" for error in report.get("errors", [])]


def cmd_upgrade(profile: ProfileDir, args: argparse.Namespace) -> int:
    """
    Move the profile to another version of the harness.

    | step | effect                                                                     |
    |------|----------------------------------------------------------------------------|
    | 1    | declare the harness at `--to`, default: this launcher's version             |
    | 2    | lock with the harness upgraded, build the new environment                  |
    | 3    | preflight in the new environment                                           |
    | 4    | it boots: keep, signal the running supervisor; it does not: restore        |
    """
    if not _environment(profile):
        return 1
    with profile.lock():
        saved = profile.read_state()
        project = read_project(profile)
        before = project.kernel()
        declare_kernel(project, version=args.to, force=True)
        write_project(profile, project)
        for step in (partial(lock, upgrade=KERNEL), build):
            code, out = step(profile, echo=True)
            if code != 0:
                profile.write_state(saved)
                print(f"upgrade rejected: {out.strip()[-4000:]}", file=sys.stderr)
                return 1
        errors = _preflight(profile) if profile.exists() else []
        if errors:
            profile.write_state(saved)
            prune(profile)
            for error in errors:
                print(f"preflight: {error}", file=sys.stderr)
            print(f"upgrade rejected; the profile stays at {before}", file=sys.stderr)
            return 1
        prune(profile)
    print(f"profile {profile.name!r}: {before} → {project.kernel()}")
    if signal_restart(profile):
        print("restart signalled to the running supervisor", file=sys.stderr)
    return 0


def main(argv: list[str] | None = None) -> None:
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(prog="pyh", add_help=False, allow_abbrev=False)
    parser.add_argument("--home", default=None)
    parser.add_argument("-p", "--profile", default=os.environ.get("PYH_PROFILE", "web"))
    located, rest = parser.parse_known_args(argv)
    command = next((arg for arg in rest if not arg.startswith("-")), None)
    if command is None:
        print(USAGE, end="")
        sys.exit(0 if {"-h", "--help"} & set(rest) else 2)
    try:
        profile = ProfileDir(located.profile, located.home)
    except ValueError as exc:
        sys.exit(str(exc))
    if command == "run":
        parser.add_argument("command")
        parser.add_argument("--patch", action="append", default=[])
        parser.add_argument("--no-supervisor", action="store_true")
        parser.add_argument("--lifeline", action="store_true")
        parser.add_argument("--boot-timeout", type=float, default=120.0)
        parser.add_argument("--log-level", default=None)
        sys.exit(cmd_run(profile, parser.parse_args(argv), argv))
    if command == "upgrade":
        parser.add_argument("command")
        parser.add_argument("--to", default=None, metavar="VERSION")
        sys.exit(cmd_upgrade(profile, parser.parse_args(argv)))
    if not _environment(profile):
        sys.exit(1)
    sys.exit(_harness(profile, argv))


if __name__ == "__main__":  # pragma: no cover
    main()
