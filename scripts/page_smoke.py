"""
Walk the page of a running instance in a headless browser and report what broke; fails when a step did.

uv run python scripts/page_smoke.py http://127.0.0.1:8765

The instance needs a model that answers: two of the steps run a turn.
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
from collections.abc import Awaitable, Callable
from typing import Any

import httpx

from pyxis_harness_html.browser import Launch, Tab, find_browser, open_tab

WINDOW = "--window-size=1440,900"
POLL = 0.25  # seconds between two looks at the page
SETTLE = 0.4  # seconds a view is left to render after it appeared
READY = 60.0  # seconds for the page to load with its plugin panels
VIEW = 20.0  # seconds for a view to appear after a click
TURN = 240.0  # seconds for a turn to finish
REPLY = "Reply with the single word: pong"
WRITE = "Create the file smoke.md in the workspace with the single line `# smoke ok`. Do not ask anything."
SHELL = "Run the shell command `echo smoke-ok` and tell me what it printed. Do not ask anything."
FILE = "smoke.md"
BUILT_IN = "web-ui"  # the entry whose regions the page shows unless another is chosen
ROOTS = {
    "frame": "center",
    "sidebar": "sidebar",
    "conversation": "chatView",
    "rightbar": "rightbar",
}  # seat -> an element of its built-in region
MODE = "workspace-write"  # the permission mode whose gated tools ask the user

SEND = """
(text) => {
  const input = document.getElementById('input');
  input.value = text; input.dispatchEvent(new Event('input', { bubbles: true }));
  document.getElementById('composer').requestSubmit();
}
"""
SESSIONS = "fetch('/api/sessions').then((r) => r.json()).then((sessions) => sessions.length)"
COMMAND = """
(text) => {
  const input = document.getElementById('input');
  input.value = text; input.dispatchEvent(new Event('input', { bubbles: true }));
  input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }));
}
"""
HOST = """
(mark) => {
  if (mark) document.documentElement.dataset.window = mark; else delete document.documentElement.dataset.window;
  window.dispatchEvent(new Event('resize'));
}
"""
IDLE = "document.getElementById('send').dataset.mode !== 'stop' && !document.querySelector('#approval .approval')"
FAILED = "[...document.querySelectorAll('.pluginFail')].map((el) => el.textContent.trim())"


class Failure(Exception):
    """A step did not pass."""


class Page:
    """The instance's page in one tab, with what its console reported."""

    def __init__(self, tab: Tab, url: str) -> None:
        self.tab = tab
        self.url = url.rstrip("/") + "/"
        self.errors: list[str] = []
        self.session = ""
        self.features: dict[str, bool] = {}  # what the instance's composition offers the page

    def offers(self, feature: str) -> bool:
        return self.features.get(feature) is not False

    async def open(self) -> None:
        self.tab.on("Runtime.exceptionThrown", self._thrown)
        self.tab.on("Runtime.consoleAPICalled", self._logged)
        self.tab.on("Log.entryAdded", self._entry)
        for domain in ("Page", "Runtime", "Log"):
            await self.tab.call(f"{domain}.enable")
        await self.load()

    async def load(self) -> None:
        await self.tab.call("Page.navigate", url=self.url)
        ready = "document.readyState === 'complete' && !!document.querySelector('#panelSlots [data-panel]')"
        await self.wait(ready, READY, "the page with its plugin panels")
        await asyncio.sleep(SETTLE)

    def _thrown(self, params: dict[str, Any]) -> None:
        details = params.get("exceptionDetails") or {}
        text = (details.get("exception") or {}).get("description") or details.get("text") or "exception"
        self.errors.append(f"uncaught: {text}")

    def _logged(self, params: dict[str, Any]) -> None:
        if params.get("type") == "error":
            parts = [str(a.get("value") or a.get("description") or "") for a in params.get("args") or []]
            self.errors.append("console: " + " ".join(parts))

    def _entry(self, params: dict[str, Any]) -> None:
        entry = params.get("entry") or {}
        if entry.get("level") == "error":
            self.errors.append(f"log: {entry.get('text')} {entry.get('url') or ''}".strip())

    async def run(self, expression: str) -> Any:
        return await self.tab.evaluate(expression)

    async def call(self, function: str, *arguments: Any) -> Any:
        return await self.run(f"({function})({', '.join(json.dumps(a) for a in arguments)})")

    async def click(self, selector: str) -> None:
        found = await self.call("(s) => { const el = document.querySelector(s); el?.click(); return !!el; }", selector)
        if not found:
            raise Failure(f"nothing matches {selector}")

    async def wait(self, expression: str, seconds: float, what: str) -> Any:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            value = await self.run(expression)
            if value:
                return value
            await asyncio.sleep(POLL)
        raise Failure(f"no {what} within {seconds:g} s")

    async def turn(self, text: str, again: bool = False) -> int:
        """
        Send ``text`` and wait for the turn to end, approving what it asks; the number of approvals.
        ``again``: the form is submitted once more right after, as an impatient second click does.
        """
        bubbles = await self.run("document.querySelectorAll('#log .aiBlock').length")
        await self.call(SEND, text)
        if again:
            await self.run("document.getElementById('composer').requestSubmit()")
        approvals, end = 0, time.monotonic() + TURN
        started = False
        while time.monotonic() < end:
            if await self.run("!!document.querySelector('#approval .approval .btn.primary')"):
                await self.click("#approval .approval .btn.primary")
                approvals += 1
            started = started or await self.run("document.getElementById('send').dataset.mode === 'stop'")
            replied = await self.run("document.querySelectorAll('#log .aiBlock').length") > bubbles
            if replied and await self.run(IDLE):
                return approvals
            await asyncio.sleep(POLL)
        raise Failure(f"the turn did not end within {TURN:g} s" if started else "the message did not start a turn")


async def panels(page: Page) -> str:
    keys = await page.run("[...document.querySelectorAll('#panelSlots [data-panel]')].map((b) => b.dataset.panel)")
    for key in keys:
        await page.click(f'#panelSlots [data-panel="{key}"]')
        shown = (
            "(() => { const el = document.getElementById('mainSlot'); return !el.hidden && el.children.length > 0; })()"
        )
        await page.wait(shown, VIEW, f"panel {key}")
        await asyncio.sleep(SETTLE)
        if failed := await page.run(FAILED):
            raise Failure(f"panel {key}: {failed}")
    await page.click("#navPlugins")
    await page.wait("document.getElementById('mainSlot').textContent.trim().length > 40", VIEW, "plugins page")
    await page.click("#newSession")
    await page.wait("!document.getElementById('chatView').hidden", VIEW, "conversation view")
    return f"{len(keys)} panels and the plugins page"


async def settings(page: Page) -> str:
    await page.click("#moreButton")
    await page.click('.menu:not([data-dismiss]) [data-act="settings"]')
    await page.wait("!document.getElementById('settingsModal').hidden", VIEW, "Settings")
    tabs = await page.run("[...document.querySelectorAll('#settingsNav [data-tab]')].map((b) => b.dataset.tab)")
    for key in tabs:
        await page.click(f'#settingsNav [data-tab="{key}"]')
        await page.wait("document.getElementById('settingsContent').children.length > 0", VIEW, f"Settings tab {key}")
        await asyncio.sleep(SETTLE)
        if failed := await page.run(FAILED):
            raise Failure(f"Settings tab {key}: {failed}")
    await page.click("#settingsClose")
    await page.wait("document.getElementById('settingsModal').hidden", VIEW, "Settings to close")
    return f"{len(tabs)} tabs"


async def theme(page: Page) -> str:
    current = "document.documentElement.dataset.theme"
    before = await page.run(current)
    for expected in ("dark" if before != "dark" else "light", before):
        await page.click("#moreButton")
        await page.click('.menu:not([data-dismiss]) [data-act="theme"]')
        await page.wait(f"{current} === {json.dumps(expected)}", VIEW, f"theme {expected}")
        if await page.run("!!document.querySelector('.menu:not([data-dismiss])')"):
            await page.click("#moreButton")
    return f"{before} and back"


async def chat(page: Page) -> str:
    await page.click("#newSession")
    before = await page.run(SESSIONS)
    await page.turn(REPLY, again=True)
    page.session = await page.wait("document.querySelector('.sessionRow.selected')?.dataset.id", VIEW, "session row")
    opened, sent = (
        await page.run(SESSIONS) - before,
        await page.run("document.querySelectorAll('#log .userRow').length"),
    )
    if (opened, sent) != (1, 1):
        raise Failure(f"a second click on Send: {opened} sessions opened, {sent} messages sent")
    reply = await page.run("document.querySelector('#log .aiBlock .md').textContent.trim()")
    return f"reply {reply[:40]!r}; a second click on Send opens no second session"


async def tool(page: Page) -> str:
    approvals = await page.turn(WRITE)
    rows = await page.run("document.querySelectorAll('#log .tool').length")
    if not rows:
        raise Failure("the turn shows no tool call")
    return f"{rows} tool calls, {approvals} approvals"


async def approval(page: Page) -> str:
    pick = f'.menu:not([data-dismiss]) [data-pick="{MODE}"]'
    await page.click("#modeChip")
    await page.wait(f"!!document.querySelector('{pick}')", VIEW, "the permission mode menu")
    await page.click(pick)
    await page.wait("!document.querySelector('.menu:not([data-dismiss])')", VIEW, "the menu to close")
    approvals = await page.turn(SHELL)
    if not approvals:
        raise Failure("the shell command ran without an approval card")
    return f"mode {MODE}, {approvals} approved"


async def files(page: Page) -> str:
    if not page.offers("workspaces"):
        if await page.run("document.querySelectorAll('#rbTabs [data-tab=\"files\"]').length"):
            raise Failure("a file tab without a workspace service")
        return "no workspace service: no file tabs"
    await page.call(COMMAND, "/files")
    row = f'#rbBody .fileRow[data-path$="{FILE}"]'
    await page.wait(f"!document.getElementById('rightbar').hidden && !!document.querySelector('{row}')", VIEW, FILE)
    await page.click(row)
    await page.wait("document.getElementById('rbBody').textContent.includes('smoke ok')", VIEW, "the file's preview")
    tabs = await page.run("document.querySelectorAll('#rbTabs [data-tab]').length")
    return f"{tabs} tabs, {FILE} previewed"


async def trajectory(page: Page) -> str:
    await page.click('#viewTabs [data-view="trajectory"]')
    view = "document.getElementById('trajectoryView')"
    await page.wait(f"!{view}.hidden && {view}.textContent.trim().length > 20", VIEW, "trajectory")
    await page.click('#viewTabs [data-view="chat"]')
    await page.wait("!document.getElementById('scroll').hidden", VIEW, "conversation")
    return "listed"


async def history(page: Page) -> str:
    await page.load()
    await page.click(f'.sessionRow[data-id="{page.session}"]')
    await page.wait("document.querySelectorAll('#log .aiBlock').length >= 3", VIEW, "the session's messages")
    counts = await page.run(
        "[document.querySelectorAll('#log .aiBlock').length, document.querySelectorAll('#log .tool').length]"
    )
    return f"{counts[0]} replies, {counts[1]} tool calls after a reload"


async def navigation(page: Page) -> str:
    key = await page.run("document.querySelector('#panelSlots [data-panel]').dataset.panel")
    await page.click(f'#panelSlots [data-panel="{key}"]')
    panel = "document.getElementById('chatView').hidden && document.getElementById('viewTabs').hidden"
    await page.wait(
        f"{panel} && document.getElementById('rbExpand').hidden", VIEW, f"panel {key} in place of the session"
    )
    label = await page.run("document.getElementById('crumb').textContent")
    await page.click(f'.sessionRow[data-id="{page.session}"]')
    back = "!document.getElementById('chatView').hidden && !document.getElementById('viewTabs').hidden"
    await page.wait(
        f"{back} && document.getElementById('crumb').textContent !== {json.dumps(label)}", VIEW, "the session again"
    )
    title = await page.run("document.getElementById('crumb').textContent")
    if not label or not title:
        raise Failure(f"the top bar reads {label!r} on the panel and {title!r} on the session")
    return f"panel {label!r}, session {title[:24]!r}"


async def pins(page: Page) -> str:
    shown = "document.querySelectorAll('#panelSlots [data-panel]').length"
    before = await page.run(shown)
    await page.call(COMMAND, "/settings")
    await page.wait("!document.getElementById('settingsModal').hidden", VIEW, "Settings from /settings")
    await page.click('#settingsNav [data-tab="appearance"]')
    switch = "#settingsContent [data-panel-pin]"
    await page.wait(f"!!document.querySelector('{switch}')", VIEW, "the sidebar entries")
    for expected in (before - 1, before):
        await page.click(switch)
        await page.wait(f"{shown} === {expected}", VIEW, f"{expected} sidebar panels")
        state = "true" if expected == before else "false"
        await page.wait(
            f"document.querySelector('{switch}').getAttribute('aria-checked') === '{state}'", VIEW, "the switch"
        )
    await page.click("#settingsClose")
    return f"{before} panels, one unpinned and pinned back"


async def menus(page: Page) -> str:
    if page.offers("models"):
        await page.click("#modelChip")
        await page.wait("!!document.querySelector('.menu:not([data-dismiss]) [data-manage]')", VIEW, "the model menu")
        await page.click(".menu:not([data-dismiss]) [data-manage]")
        tab = "document.querySelector('#settingsNav [data-tab=\"models\"]').getAttribute('aria-current') === 'page'"
        await page.wait(
            f"!document.getElementById('settingsModal').hidden && {tab}", VIEW, "Settings on the models tab"
        )
        await page.click("#settingsClose")
    elif not await page.run("document.getElementById('modelChip').hidden"):
        raise Failure("a model menu without a model registry")
    await page.click("#modeChip")
    await page.wait(
        "!!document.querySelector('.menu:not([data-dismiss]) [data-pick]')", VIEW, "the permission mode menu"
    )
    await page.call(COMMAND, "/settings")
    await page.wait(
        "!document.getElementById('settingsModal').hidden && !document.querySelector('.menu:not([data-dismiss])')",
        VIEW,
        "Settings alone",
    )
    await page.click("#settingsClose")
    await page.call(COMMAND, "/new")
    await page.wait("document.getElementById('chatView').dataset.phase === 'hero'", VIEW, "a new session")
    empty = await page.run(
        "[document.getElementById('crumb').textContent, document.querySelectorAll('#log > *').length]"
    )
    if empty != ["", 0]:
        raise Failure(f"the new session shows {empty}")
    models = "model menu to Settings" if page.offers("models") else "no model registry: no model menu"
    return f"{models}, Settings closes menus, /new"


async def actions(page: Page) -> str:
    act = "(await import('pyxis-harness/actions.js')).act"
    before = await page.run(f"(async () => {act}('rightbarOpen'))()")
    await page.run(f"(async () => {act}('toggleRightbar'))()")
    after = await page.run(f"(async () => {act}('rightbarOpen'))()")
    await page.run(f"(async () => {act}('toggleRightbar'))()")
    known = await page.run(f"(async () => {act}('hasFile', 'no such file'))()")
    if after == before or known is not False:
        raise Failure(f"the right sidebar answers open {before} then {after}, and hasFile {known}")
    # A plugin sends a message as the user does; the draft in the input stays.
    replies = "document.querySelectorAll('#log .aiBlock').length"
    count = await page.run(replies)
    await page.run("document.getElementById('input').value = 'a draft'")
    send = f"await {act}('sendMessage', {json.dumps(REPLY)})"
    sent = f"(async () => {{ try {{ {send}; return 'sent'; }} catch (e) {{ return e.message; }} }})()"
    if (answer := await page.run(sent)) != "sent":
        raise Failure(f"sendMessage: {answer}")
    busy = await page.run(sent)
    await page.wait(f"{replies} > {count} && {IDLE}", TURN, "the reply to a sent message")
    draft = await page.run("document.getElementById('input').value")
    await page.run("document.getElementById('input').value = ''")
    if busy == "sent" or draft != "a draft":
        raise Failure(f"a second send while the turn ran answered {busy!r}; the draft is {draft!r}")
    await page.run(f"(async () => {{ await {act}('cancelRun'); }})()")
    return "the right sidebar answers its actions; a message sent through the page gets its reply"


async def seats(page: Page) -> str:
    choices = "#settingsContent select[data-seat]"
    offered = (
        f"[...document.querySelectorAll('{choices}')].map((s) => [s.dataset.seat, [...s.options].map((o) => o.value)])"
    )
    change = "(s, v) => { const el = document.querySelector(s); el.value = v; el.dispatchEvent(new Event('change')); }"

    async def appearance() -> None:
        await page.call(COMMAND, "/settings")
        await page.wait("!document.getElementById('settingsModal').hidden", VIEW, "Settings")
        await page.click('#settingsNav [data-tab="appearance"]')
        await asyncio.sleep(SETTLE)

    async def choose(seat: str, owner: str) -> None:
        await appearance()
        await page.call(change, f'{choices}[data-seat="{seat}"]', owner)
        await asyncio.sleep(SETTLE)
        loaded = "document.readyState === 'complete' && !!document.getElementById('send')"
        await page.wait(
            f"{loaded} && !!document.querySelector('.sessionRow, #frame button')", READY, "the reloaded page"
        )

    await appearance()
    others = [(seat, owner) for seat, owners in await page.run(offered) for owner in owners if owner != BUILT_IN]
    await page.click("#settingsClose")
    for seat, owner in others:
        root = f"document.getElementById('{ROOTS[seat]}')"
        await choose(seat, owner)
        await page.wait(f"!{root}", READY, f"{owner} in the seat {seat}")
        if seat == "frame":
            await page.click(f'.sessionRow[data-id="{page.session}"]')
            await page.wait(
                "document.querySelectorAll('#log .aiBlock').length >= 3", VIEW, "the session in that layout"
            )
        await choose(seat, BUILT_IN)
        await page.wait(f"!!{root}", READY, f"the built-in {seat}")
    return ", ".join(f"{owner} took {seat} and gave it back" for seat, owner in others) or "no plugin offers a region"


async def reload(page: Page) -> str:
    check = "(async () => { await (await import('/page/base/reload.js')).checkStale(); })()"
    shown = "!document.getElementById('pageNotice').hidden"
    panel = "(async () => (await import('/page/base/state.js')).state.panel)()"
    await page.click("#navPlugins")
    await page.wait("document.getElementById('mainSlot').textContent.trim().length > 40", VIEW, "plugins page")
    await page.run(check)
    await asyncio.sleep(SETTLE)
    if await page.run(shown):
        raise Failure("the notice shows although the page runs what the harness serves")
    # The harness serves other modules than the page loaded: the notice offers the reload.
    await page.run("window.__PYH_BOOT__ = { ...window.__PYH_BOOT__, plugins: [] }")
    await page.run(check)
    await page.wait(shown, VIEW, "notice of changed plugins")
    await page.run("window.__reloaded = false")
    await page.click("#pageNotice .reloadPage")
    loaded = (
        "window.__reloaded === undefined && document.readyState === 'complete' && !!document.getElementById('send')"
    )
    await page.wait(f"{loaded} && !document.getElementById('mainSlot').hidden", READY, "the reloaded page")
    if await page.run(shown) or await page.run(panel) != "plugins":
        raise Failure(f"after the reload the page shows panel {await page.run(panel)}, notice {await page.run(shown)}")
    await page.click(f'.sessionRow[data-id="{page.session}"]')
    await page.wait("document.querySelectorAll('#log .aiBlock').length >= 3", VIEW, "the session")
    await page.run("(async () => { (await import('/page/base/reload.js')).reloadPage(); })()")
    await asyncio.sleep(SETTLE)
    await page.wait(f"{loaded} && document.querySelectorAll('#log .aiBlock').length >= 3", READY, "the session again")
    return "a notice when the plugins changed; the reloaded page shows the panel, then the session, it left"


async def sidebar(page: Page) -> str:
    width = "Math.round(document.getElementById('sidebarSeat').getBoundingClientRect().width)"
    rail = "document.getElementById('sidebar').hasAttribute('data-rail')"
    wide = await page.run(width)
    await page.click("#collapse")
    await page.wait(f"{rail} && {width} === 56", VIEW, "the sidebar as a rail")
    await page.click("#logoRow")
    await page.wait(f"!{rail} && {width} === {wide}", VIEW, "the sidebar at its width again")

    async def drag(start: int, end: int) -> None:
        for kind, x in (
            ("mousePressed", start),
            ("mouseMoved", (start + end) // 2),
            ("mouseMoved", end),
            ("mouseReleased", end),
        ):
            await page.tab.call(
                "Input.dispatchMouseEvent", type=kind, x=x, y=300, button="left", buttons=1, clickCount=1
            )

    await drag(wide, wide + 60)
    await page.wait(f"{width} === {wide + 60}", VIEW, "the sidebar 60 px wider after a drag of its border")
    await drag(wide + 60, wide)
    await page.wait(f"{width} === {wide}", VIEW, "the sidebar at its width after the drag back")

    await page.call(HOST, "darwin")
    await page.click("#collapse")
    seat = "Math.round(document.getElementById('expand').getBoundingClientRect().left)"
    await page.wait(f"{width} === 0 && {seat} === 88", VIEW, "no sidebar, and its controls after the window's buttons")
    await page.click("#expand")
    await page.wait(f"{width} === {wide}", VIEW, "the sidebar back from the leading seat")
    await page.call(HOST, None)
    return f"{wide} px wide, a 56 px rail, dragged to {wide + 60} px and back; gone and back in a macOS window"


async def quiet(page: Page) -> str:
    if page.session:
        await page.run(f"fetch('/api/sessions/{page.session}', {{ method: 'DELETE' }}).then((r) => r.status)")
    if page.errors:
        raise Failure("; ".join(dict.fromkeys(page.errors)))
    return "no console errors"


STEPS: list[tuple[str, Callable[[Page], Awaitable[str]]]] = [
    ("panels", panels),
    ("settings", settings),
    ("theme", theme),
    ("chat", chat),
    ("tool", tool),
    ("approval", approval),
    ("files", files),
    ("trajectory", trajectory),
    ("history", history),
    ("navigation", navigation),
    ("pins", pins),
    ("menus", menus),
    ("actions", actions),
    ("reload", reload),
    ("sidebar", sidebar),
    ("seats", seats),
    ("console", quiet),
]


async def main(url: str) -> None:
    """
    Run ``STEPS`` in order against ``url``; a step that fails is reported and the walk goes on.

    | step         | passes when                                                              |
    |--------------|--------------------------------------------------------------------------|
    | `panels`     | every sidebar panel and the plugins page mount without a failure card    |
    | `settings`   | every Settings tab renders without a failure card                        |
    | `theme`      | the More menu switches the theme and back                                |
    | `chat`       | a message in a new session gets a reply                                  |
    | `tool`       | a turn that writes a file shows its tool call                            |
    | `approval`   | in mode `MODE` a shell command shows an approval card; it is approved    |
    | `files`      | `/files` opens the tree and the written file opens in a preview tab      |
    | `trajectory` | the trajectory view lists the session                                    |
    | `history`    | after a reload the session opens from the sidebar with its messages      |
    | `navigation` | a panel takes the session's place, top bar included; the session comes back |
    | `pins`       | a switch in Settings unpins a sidebar panel and pins it back              |
    | `menus`      | the model menu opens Settings; opening Settings closes a menu; `/new`    |
    | `actions`    | a module imported by a page script reaches the right sidebar's actions   |
    | `sidebar`    | it collapses to a rail and back, follows a drag of its border, leaves a macOS window whole |
    | `seats`      | each region a plugin offers takes its seat and gives it back              |
    | `console`    | the page logged no error and raised nothing; the session is deleted      |

    A step follows what the instance's composition offers (`features` of `/api/health`): without a workspace
    service `files` passes when there is no file tab, without a model registry `menus` when there is no model menu.
    """
    executable = find_browser()
    if executable is None:
        raise SystemExit("no browser found")
    failed = 0
    async with open_tab(Launch(executable, (WINDOW,))) as tab:
        page = Page(tab, url)
        async with httpx.AsyncClient(trust_env=False, timeout=10) as client:
            page.features = (await client.get(page.url + "api/health")).json().get("features") or {}
        try:
            await page.open()
        except Failure as exc:
            raise SystemExit(f"load: {exc}; {'; '.join(page.errors)}") from None
        for name, step in STEPS:
            try:
                print(f"ok    {name}: {await step(page)}")
            except Failure as exc:
                failed += 1
                print(f"FAIL  {name}: {exc}")
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    asyncio.run(main(sys.argv[1]))
