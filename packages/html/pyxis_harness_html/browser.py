from __future__ import annotations

import asyncio
import contextlib
import json
import os
import shutil
import signal
import sys
import tempfile
from collections.abc import AsyncGenerator, Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import websockets

from pyxis_harness import package_toml

from .errors import HtmlError

LIMITS: dict[str, Any] = package_toml(__file__)["browser"]

# Chromium-family browsers, in order of preference.
APPLICATIONS = ("Google Chrome", "Chromium", "Microsoft Edge", "Brave Browser")
COMMANDS = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge", "brave-browser")
WINDOWS = (
    r"Google\Chrome\Application\chrome.exe",
    r"Microsoft\Edge\Application\msedge.exe",
    r"Chromium\Application\chrome.exe",
)
ARGUMENTS = (
    "--headless=new",
    "--remote-debugging-port=0",
    "--no-first-run",
    "--no-default-browser-check",
    "--disable-extensions",
    "--disable-background-networking",
    "--disable-sync",
    "--hide-scrollbars",
    "--mute-audio",
    "--use-mock-keychain",  # macOS: the throwaway profile never asks for the user's keychain
    "--password-store=basic",  # Linux: nor for a keyring
)
# The browser leads a process group of its own, so that it can be ended together with its helper processes.
GROUP: dict[str, Any] = {"process_group": 0} if os.name == "posix" else {}


def find_browser(configured: str | None = None) -> str | None:
    """
    Executable of a Chromium-family browser.

    | platform | looked for                                                              |
    |----------|-------------------------------------------------------------------------|
    | any      | ``configured``: a path or a command, and nothing else when it is given  |
    | macOS    | ``APPLICATIONS`` under ``/Applications`` and ``~/Applications``         |
    | Windows  | ``WINDOWS`` under the Program Files and local application directories   |
    | any      | ``COMMANDS`` on ``PATH``                                                |
    """
    if configured:
        return configured if Path(configured).is_file() else shutil.which(configured)
    candidates: list[Path] = []
    if sys.platform == "darwin":
        for base in (Path("/Applications"), Path.home() / "Applications"):
            candidates += [base / f"{name}.app" / "Contents" / "MacOS" / name for name in APPLICATIONS]
    elif sys.platform == "win32":
        bases = [os.environ.get(key) for key in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
        candidates += [Path(base) / tail for base in bases if base for tail in WINDOWS]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return next((found for found in map(shutil.which, COMMANDS) if found), None)


class Tab:
    """A tab of the browser, driven over the DevTools protocol."""

    def __init__(self, socket: Any, session: str) -> None:
        self._socket = socket
        self.session = session  # the target commands go to; empty: the browser itself
        self._next = 0
        self._replies: dict[int, asyncio.Future[dict[str, Any]]] = {}
        self._handlers: dict[str, list[Callable[[dict[str, Any]], Awaitable[None] | None]]] = {}
        self._tasks: set[asyncio.Task[None]] = set()
        self._reader = asyncio.create_task(self._read())

    async def _read(self) -> None:
        try:
            async for raw in self._socket:
                message = json.loads(raw)
                reply = self._replies.pop(message.get("id", -1), None)
                if reply is not None and not reply.done():
                    reply.set_result(message)
                    continue
                for handler in self._handlers.get(message.get("method", ""), []):
                    outcome = handler(message.get("params") or {})
                    if asyncio.iscoroutine(outcome):
                        task = asyncio.create_task(outcome)
                        self._tasks.add(task)
                        task.add_done_callback(self._tasks.discard)
        except websockets.ConnectionClosed:
            pass
        finally:
            for reply in self._replies.values():
                if not reply.done():
                    reply.set_exception(HtmlError("the browser closed"))

    def on(self, event: str, handler: Callable[[dict[str, Any]], Awaitable[None] | None]) -> None:
        self._handlers.setdefault(event, []).append(handler)

    async def call(self, method: str, **params: Any) -> dict[str, Any]:
        self._next += 1
        reply: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()
        self._replies[self._next] = reply
        message = {"id": self._next, "method": method, "params": params}
        if self.session:
            message["sessionId"] = self.session
        await self._socket.send(json.dumps(message))
        try:
            answer = await asyncio.wait_for(reply, LIMITS["CALL_TIMEOUT"])
        except TimeoutError:
            raise HtmlError(f"the browser did not answer {method}") from None
        if "error" in answer:
            raise HtmlError(f"{method}: {answer['error'].get('message')}")
        return answer.get("result") or {}

    async def evaluate(self, expression: str) -> Any:
        """Value of a JavaScript expression in the page; a promise is awaited."""
        result = await self.call("Runtime.evaluate", expression=expression, awaitPromise=True, returnByValue=True)
        if "exceptionDetails" in result:
            raise HtmlError(f"the page raised: {result['exceptionDetails'].get('text')}")
        return (result.get("result") or {}).get("value")

    async def quit(self) -> None:
        """Ask the browser to exit: it closes its pages and ends its helper processes itself."""
        self.session = ""
        with contextlib.suppress(HtmlError, TimeoutError, websockets.ConnectionClosed, OSError):
            await asyncio.wait_for(self.call("Browser.close"), LIMITS["CLOSE_TIMEOUT"])

    async def close(self) -> None:
        self._reader.cancel()
        for task in list(self._tasks):
            task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await self._reader


async def _endpoint(directory: Path, process: asyncio.subprocess.Process, log: Path) -> str:
    """WebSocket URL of the browser, read from the file it writes once its debugging port is open."""
    port_file = directory / "DevToolsActivePort"
    deadline = asyncio.get_running_loop().time() + LIMITS["START_TIMEOUT"]
    while asyncio.get_running_loop().time() < deadline:
        if process.returncode is not None:
            said = " ".join(log.read_text(encoding="utf-8", errors="replace").split())[-LIMITS["LOG_CHARS"] :]
            hint = (
                "; where the browser cannot use its sandbox (a container, the root user), "
                "add --no-sandbox to `arguments` in the export plugin's configuration"
                if "sandbox" in said.lower()
                else ""
            )
            raise HtmlError(f"the browser exited with code {process.returncode}: {said}{hint}")
        with contextlib.suppress(OSError, ValueError):
            port, path = port_file.read_text(encoding="utf-8").split("\n")[:2]
            if int(port) and path:
                return f"ws://127.0.0.1:{int(port)}{path}"
        await asyncio.sleep(0.05)
    raise HtmlError("the browser did not open its debugging port")


async def _exited(process: asyncio.subprocess.Process) -> bool:
    """Whether the browser exits within ``CLOSE_TIMEOUT``."""
    try:
        await asyncio.wait_for(process.wait(), LIMITS["CLOSE_TIMEOUT"])
    except TimeoutError:
        return False
    return True


async def _end(process: asyncio.subprocess.Process) -> None:
    """
    Nothing of the browser runs afterwards.

    | platform | ended                                                                             |
    |----------|-----------------------------------------------------------------------------------|
    | POSIX    | the browser's process group: the browser and every helper process it started      |
    | Windows  | the browser's process                                                             |
    """
    if GROUP:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(process.pid, signal.SIGKILL)
    elif process.returncode is None:
        with contextlib.suppress(ProcessLookupError):
            process.kill()
    await process.wait()
    if not GROUP:
        return
    deadline = asyncio.get_running_loop().time() + LIMITS["CLOSE_TIMEOUT"]
    while asyncio.get_running_loop().time() < deadline:
        try:
            os.killpg(process.pid, 0)
        except (ProcessLookupError, PermissionError):  # no process is left in the group
            return
        await asyncio.sleep(0.02)


async def _remove(directory: Path) -> None:
    """Delete the browser's profile; on Windows its helper processes may still write there for a moment."""
    for _ in range(LIMITS["REMOVE_TRIES"]):
        await asyncio.to_thread(shutil.rmtree, directory, True)
        if not directory.exists():
            return
        await asyncio.sleep(0.1)


@dataclass(frozen=True)
class Launch:
    """
    How a browser is started for an export.

    | field        | meaning                                                                              |
    |--------------|--------------------------------------------------------------------------------------|
    | `executable` | the browser                                                                          |
    | `arguments`  | command-line arguments after ``ARGUMENTS``                                           |
    | `scratch`    | directory the browser's profile is made under; the system's temporary one by default |
    """

    executable: str
    arguments: tuple[str, ...] = ()
    scratch: Path | None = None


@contextlib.asynccontextmanager
async def open_tab(launch: Launch) -> AsyncGenerator[Tab, None]:
    """A blank tab of a browser started for it: headless, with a profile of its own, removed afterwards."""
    if launch.scratch is not None:
        launch.scratch.mkdir(parents=True, exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix="browser-", dir=launch.scratch))
    log = directory / "browser.log"
    with log.open("wb") as output:
        process = await asyncio.create_subprocess_exec(
            launch.executable,
            *ARGUMENTS,
            *launch.arguments,
            f"--user-data-dir={directory}",
            "about:blank",
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=output,
            **GROUP,
        )
    try:
        async with websockets.connect(await _endpoint(directory, process, log), max_size=None, proxy=None) as socket:
            tab = Tab(socket, "")
            target = (await tab.call("Target.createTarget", url="about:blank"))["targetId"]
            tab.session = (await tab.call("Target.attachToTarget", targetId=target, flatten=True))["sessionId"]
            try:
                yield tab
            finally:
                await tab.quit()
                await tab.close()
                await _exited(process)
    finally:
        await _end(process)
        await _remove(directory)
