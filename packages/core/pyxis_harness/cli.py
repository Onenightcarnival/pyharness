from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

from pyxis_harness_launcher import Supervisor, signal_restart
from pyxis_harness_launcher.environment import prepare

from . import manage
from .config import find
from .harness import Harness
from .preflight import preflight_in_process
from .profile import Profile
from .worker import run_generation, setup_logging

HEADLESS = "headless run: no one answers approvals"  # reason of a call rejected by `pyh exec --approvals reject`
ACP_ENTRY, ACP_PLUGIN, ACP_SERVICE = "acp-server", "pyxis-harness-acp-server", "acpAgent"  # what `pyh acp` serves


def _profile(args: argparse.Namespace, *, must_exist: bool = True) -> Profile:
    profile = Profile(args.profile, args.home)
    return profile.require() if must_exist else profile


def _print(data: Any) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2, default=str))


def cmd_init(args: argparse.Namespace) -> int:
    profile = Profile.init(args.profile, args.template, args.home, force=args.force)
    print(f"profile {profile.name!r} at {profile.dir}")
    print(f"bundles: {', '.join(profile.bundles()) or '(none)'}")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    setup_logging(args.log_level)
    profile = Profile(args.profile, args.home)
    if not profile.exists():
        Profile.init(args.profile, None, args.home)
    os.environ.setdefault("PYH_CWD", str(Path.cwd()))
    if args.no_supervisor:
        for problem in prepare(profile):
            print(f"environment: {problem}", file=sys.stderr)
        return asyncio.run(run_generation(profile, extra_patches=args.patch))
    return Supervisor(profile, extra_patches=args.patch, boot_timeout=args.boot_timeout, lifeline=args.lifeline).run()


def cmd_dump(args: argparse.Namespace) -> int:
    profile = _profile(args)
    result = profile.compose(args.patch)
    for warning in result.warnings:
        print(f"# warning: {warning}", file=sys.stderr)
    print(profile.dump(args.patch), end="")
    return 0


def cmd_preflight(args: argparse.Namespace) -> int:
    setup_logging("WARNING")
    report = asyncio.run(preflight_in_process(_profile(args), args.patch))
    _print(report if args.verbose else {k: report[k] for k in ("ok", "errors", "pending", "warnings") if k in report})
    return 0 if report["ok"] else 1


def cmd_plugin(args: argparse.Namespace) -> int:
    profile = _profile(args)
    preflight = not args.no_preflight
    action = args.action
    if action == "list":
        setup_logging("WARNING")
        report = asyncio.run(preflight_in_process(profile))
        rows = [
            {k: e.get(k) for k in ("id", "name", "state", "source", "missing", "error") if e.get(k)}
            for e in report["entries"]
        ]
        _print({"bundles": profile.installed_bundles(), "entries": rows})
        return 0
    if action == "install":
        if manage.looks_like_path(args.target):
            result = asyncio.run(manage.install_bundle(profile, args.target, preflight=preflight))
        else:
            result = asyncio.run(
                manage.install_package(profile, args.target, index_url=args.index_url, preflight=preflight)
            )
    elif action == "uninstall":
        result = asyncio.run(manage.uninstall_bundle(profile, args.target, preflight=preflight))
    elif action in ("enable", "disable"):
        result = asyncio.run(manage.set_entry_enabled(profile, args.target, action == "enable", preflight=preflight))
    elif action in ("enable-bundle", "disable-bundle"):
        result = asyncio.run(
            manage.set_bundle_enabled(profile, args.target, action == "enable-bundle", preflight=preflight)
        )
    else:  # pragma: no cover
        raise SystemExit(f"unknown action {action}")
    _print(result)
    if result.get("stage") == "checks":  # the findings as the tools print them
        print(manage.rejection(result), file=sys.stderr)
    if result.get("application") == "saved":
        if signal_restart(profile):
            print("restart signalled to the running supervisor", file=sys.stderr)
        else:
            print("saved; applies on the next start or `pyh restart`", file=sys.stderr)
    return 0 if result.get("application") in ("saved", "unchanged") else 1


def cmd_restart(args: argparse.Namespace) -> int:
    if signal_restart(_profile(args)):
        print("restart signalled")
        return 0
    print("no running supervisor for this profile", file=sys.stderr)
    return 1


def cmd_exec(args: argparse.Namespace) -> int:
    setup_logging(args.log_level or "WARNING")
    profile = _profile(args)
    # Headless: `http` disabled; plugins injecting it stay PENDING, the required ones included.
    patch: list[dict[str, Any]] = [{"id": args.http_entry, "disabled": True}] if args.http_entry else []

    async def main() -> int:
        harness = Harness(
            profile,
            patch=[p for p in patch if _has_entry(profile, p["id"])],
            extra_patches=args.patch,
            partial=bool(patch),
        )
        async with harness:
            agents = harness.get("agents")
            session = await agents.create_session(title=args.prompt[:60], mode=args.mode)
            events = agents.start_run(session["id"], args.prompt)
            exit_code = 0
            while events is not None:
                requests: list[dict[str, Any]] | None = None
                async for event in events.subscribe():
                    kind = event["type"]
                    if kind == "token":
                        print(event["text"], end="", flush=True)
                    elif kind == "tool_call":
                        print(
                            f"\n[tool] {event['name']}({json.dumps(event.get('args', {}), ensure_ascii=False)})",
                            file=sys.stderr,
                        )
                    elif kind == "tool_result":
                        print(f"[tool result] {str(event.get('content', ''))[:300]}", file=sys.stderr)
                    elif kind == "interrupt":
                        requests = _approval_requests(event["interrupts"]) if args.approvals == "reject" else None
                        print(
                            f"\n[{'approval rejected' if requests else 'approval needed'}] "
                            f"{json.dumps(event['interrupts'], ensure_ascii=False)[:800]}",
                            file=sys.stderr,
                        )
                        exit_code = exit_code if requests else 2
                    elif kind == "error":
                        print(f"\n[error] {event['message']}", file=sys.stderr)
                        exit_code = 1
                events = (
                    agents.start_run(session["id"], decisions=[{"type": "reject", "message": HEADLESS}] * len(requests))
                    if requests
                    else None
                )
            print()
            print(f"session: {session['id']}", file=sys.stderr)
            return exit_code

    return asyncio.run(main())


def cmd_acp(args: argparse.Namespace) -> int:
    """
    The profile's own engine as an Agent Client Protocol agent on the standard streams, for one client.

    | item                 | rule                                                                           |
    |----------------------|--------------------------------------------------------------------------------|
    | composition          | the profile's, with the HTTP server not listening and the ACP entry added      |
    | standard output      | the protocol only: what the process prints goes to standard error              |
    | ``--data``           | the profile's data directory for this run: an engine's state apart from the profile's own |
    | a profile not there  | created from the template of its name, as ``pyh run`` does                     |
    | end                  | the client closes the streams                                                  |
    """
    setup_logging(args.log_level or "WARNING")
    protocol = sys.stdout
    if os.name != "nt":
        sys.stdout = sys.stderr
    profile = _profile(args, must_exist=False)
    if not profile.exists():
        profile = Profile.init(args.profile, home=args.home)
    if args.data:
        profile.data = Path(args.data).expanduser().resolve()
        profile.data.mkdir(parents=True, exist_ok=True)
    patch: list[dict[str, Any]] = []
    if args.http_entry and _has_entry(profile, args.http_entry):
        patch.append({"id": args.http_entry, "merge": True, "config": {"serve": False}})
    if not _has_entry(profile, ACP_ENTRY):
        patch.append({"id": ACP_ENTRY, "name": ACP_PLUGIN})

    async def main() -> int:
        async with Harness(profile, patch=patch, extra_patches=args.patch) as harness:
            await harness.get(ACP_SERVICE).serve(protocol)
        return 0

    return asyncio.run(main())


def _approval_requests(interrupts: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
    """Action requests of the pending approval; ``None`` unless that approval is the only pending interrupt."""
    if len(interrupts) != 1 or not isinstance(interrupts[0].get("value"), dict):
        return None
    return interrupts[0]["value"].get("action_requests") or None


def _has_entry(profile: Profile, entry_id: str) -> bool:
    return find(profile.compose().tree, entry_id) is not None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="pyh", description="PyxisHarness: an everything-is-a-plugin agent harness")
    parser.add_argument("--home", default=None, help="harness home (default: $PYH_HOME or ~/.pyharness)")
    sub = parser.add_subparsers(dest="command", required=True)

    def with_profile(p: argparse.ArgumentParser) -> argparse.ArgumentParser:
        p.add_argument("-p", "--profile", default=os.environ.get("PYH_PROFILE", "web"))
        return p

    p = with_profile(sub.add_parser("init", help="create a profile from a template"))
    p.add_argument("--template", default=None, help="web (default), creator or empty")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_init)

    p = with_profile(sub.add_parser("run", help="run the profile under the supervisor"))
    p.add_argument("--patch", action="append", default=[], help="extra patch file applied last (repeatable)")
    p.add_argument(
        "--no-supervisor", action="store_true", help="run one generation without a supervisor; a restart request exits"
    )
    p.add_argument(
        "--lifeline",
        action="store_true",
        help="stop when standard input closes: for a program that starts pyh and keeps the other end open",
    )
    p.add_argument("--boot-timeout", type=float, default=120.0)
    p.add_argument("--log-level", default=None)
    p.set_defaults(func=cmd_run)

    p = with_profile(sub.add_parser("dump-config", help="print the composed configuration tree"))
    p.add_argument("--patch", action="append", default=[])
    p.set_defaults(func=cmd_dump)

    p = with_profile(sub.add_parser("preflight", help="boot the configuration without serving and print the report"))
    p.add_argument("--patch", action="append", default=[])
    p.add_argument("-v", "--verbose", action="store_true")
    p.set_defaults(func=cmd_preflight)

    p = with_profile(sub.add_parser("plugin", help="manage bundles and entries of a profile"))
    p.add_argument(
        "action",
        choices=["list", "install", "uninstall", "enable", "disable", "enable-bundle", "disable-bundle"],
    )
    p.add_argument(
        "target", nargs="?", help="bundle directory or package requirement (install), bundle name or entry id"
    )
    p.add_argument("--index-url", help="package index for install (default: PyPI)")
    p.add_argument("--no-preflight", action="store_true")
    p.set_defaults(func=cmd_plugin)

    p = with_profile(sub.add_parser("restart", help="restart the running worker (SIGHUP to the supervisor)"))
    p.set_defaults(func=cmd_restart)

    p = with_profile(sub.add_parser("exec", help="run one prompt headless (no HTTP server)"))
    p.add_argument("prompt")
    p.add_argument("--patch", action="append", default=[])
    p.add_argument("--http-entry", default="http", help="entry disabled for the run; '' disables none")
    p.add_argument("--mode", default=None, help="permission mode of the session (default: the profile's)")
    p.add_argument(
        "--approvals",
        choices=["stop", "reject"],
        default="stop",
        help="a tool call that asks for approval: stop the run with exit code 2 (default), or reject it and go on",
    )
    p.add_argument("--log-level", default=None)
    p.set_defaults(func=cmd_exec)

    p = with_profile(sub.add_parser("acp", help="serve the profile's engine as an ACP agent on the standard streams"))
    p.add_argument("--patch", action="append", default=[])
    p.add_argument("--data", default=None, help="data directory of this run (default: the profile's)")
    p.add_argument("--http-entry", default="http", help="entry whose server does not listen; '' leaves it")
    p.add_argument("--log-level", default=None)
    p.set_defaults(func=cmd_acp)
    return parser


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "plugin" and args.action != "list" and not args.target:
        parser.error(f"`pyh plugin {args.action}` needs a target")
    sys.exit(args.func(args))


if __name__ == "__main__":  # pragma: no cover
    main()
