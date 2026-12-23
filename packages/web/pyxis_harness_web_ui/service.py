from __future__ import annotations

import hashlib
import inspect
import json
import re
from collections.abc import Callable, Sequence
from pathlib import Path
from textwrap import dedent
from typing import Any, ClassVar

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel

from pyxis_harness import Service, package_prompts

INDEX = Path(__file__).with_name("index.html")
PAGE = Path(__file__).with_name("page").resolve()
PAGE_PREFIX = "/page"
TYPES = Path(__file__).with_name("types")  # declarations of the page's interface, for the type checker
PAGE_TYPES: dict[str, str] = {".js": "text/javascript", ".css": "text/css"}  # suffix -> content type
PANEL: str = package_prompts(__file__)["service"]["PANEL"]
PROMPT_ORDER = 140
VENDOR = Path(__file__).with_name("vendor")
VENDOR_FILES: dict[str, str] = {"katex.min.js": "application/javascript"}  # file name -> content type
PREF_IDS = 200  # ids in ``unpinnedPanels``
PREF_ID_CHARS = 200  # characters of one id
PREF_SEATS = 16  # seats with a chosen occupant
PAGE_API = 1  # version of what the page offers plugins; `PAGE_API` of page/base/plugins.js
IMPORT_MAP = {"imports": {"pyxis-harness/": f"{PAGE_PREFIX}/api/"}}  # the page's public modules, by name

# Extension slots the page declares; mirrored for ``harness_inspect`` and the plugin-authoring skill.
SLOTS: list[dict[str, Any]] = [
    {
        "name": "sidebar.panellist",
        "kind": "list",
        "entry": dedent(
            """
            {id, label, icon?, description?, order?}; selecting it opens the `main` panel with the same key;
            the user unpins an entry from its row and pins it back from the More menu, which lists unpinned entries
            """
        ).strip(),
        "props": {},
    },
    {
        "name": "sidebar.more",
        "kind": "list",
        "entry": "{id, label, icon?, order?, onPick()}; a row of the sidebar More menu",
        "props": {},
    },
    {
        "name": "topbar",
        "kind": "list",
        "entry": "{id, place?: lead | title | trail | below, order?} + mount(el); an item of the top bar",
        "props": {},
    },
    {
        "name": "main",
        "kind": "keyed",
        "entry": "{key, label?} + mount(el, props); a global panel; `conversation` and `plugins` are built in",
        "props": {"session": "current session record or null"},
    },
    {
        "name": "conversation.composer.dock",
        "kind": "list",
        "entry": "{id, order?} + mount(el, props); inline beside the composer controls",
        "props": {"session": "current session record or null"},
    },
    {
        "name": "settings.sections",
        "kind": "keyed",
        "entry": "{key, label, icon?, order?} + mount(el, props); a Settings tab",
        "props": {},
    },
    {
        "name": "settings.general",
        "kind": "list",
        "entry": "{id, order?} + mount(el, props); a block of the General tab of the Settings, below the built-in rows",
        "props": {},
    },
    {
        "name": "rightbar.tabs",
        "kind": "keyed",
        "entry": dedent(
            """
            a right-sidebar tab type: {key, label, icon?, guide?: {title, description?, order?}, multiple?,
            contentId?(params), title?(params)} + mount(el, props);
            `guide` (the start page), `files`, `preview` and `info` are built in;
            a type with `guide` gets a card on the start page
            """
        ).strip(),
        "props": {
            "session": "current session record or null",
            "workspace": "workspace root of the session",
            "tab": dedent(
                """
                {id, kind, params, title, store, setTitle(t), close(), openTab(kind, {params, replaceTab}),
                openFile(path), replaceWith(kind, opts)}
                """
            ).strip(),
        },
    },
    {
        "name": "file.renderers",
        "kind": "keyed",
        "entry": dedent(
            """
            a way to show a workspace file in the `preview` tab: {key, label, order?, match(name)} + mount(el, props),
            which returns a disposer or {dispose, reload?}; the renderers that match a file come first in the tab's
            renderer menu, by order, ahead of the built-in Markdown, code, plain-text and image ones; `pdf` is built
            in, `pyxis-harness-html` registers `html`
            """
        ).strip(),
        "props": {
            "path": "path of the file in the workspace",
            "root": "workspace root of the session",
            "name": "file name",
            "session": "current session record or null",
            "raw": "URL of the file's bytes (HTML is served as text there)",
            "takeReveal": dedent(
                """
                takeReveal(): the spot of this file the user asked to see (the `element` of a selection), once;
                null without one. The `reveal` event ({path, element}) says when one arrives for an open file
                """
            ).strip(),
            "point": dedent(
                """
                point({element?, lines?, excerpt, text?}): hands a spot of the file to the conversation; it travels
                with the next message. `element`: CSS selector of an element; `lines`: [first, last] of a text;
                `excerpt`: the element's HTML or the selected text; `text`: a short label for the chip's tooltip
                """
            ).strip(),
            "edited": dedent(
                """
                edited({old, new}?): tells the conversation that the renderer wrote the file at the user's hand;
                the next message carries it to the agent as an <attached-edit> block
                """
            ).strip(),
            "setTools": dedent(
                """
                setTools([{icon, title, pressed?, run()}]): the renderer's buttons in the tab's header, replaced
                on every call
                """
            ).strip(),
        },
    },
    {
        "name": "file.exports",
        "kind": "list",
        "entry": dedent(
            """
            a way to export a workspace file, listed in the export menu of the `preview` tab's header:
            {id, label, order?, match?(name), run(props)}; the menu button shows while an entry matches the file
            """
        ).strip(),
        "props": {
            "path": "path of the file in the workspace",
            "root": "workspace root of the session",
            "name": "file name",
            "session": "current session record or null",
        },
    },
]


# Regions of the page a plugin can occupy; mirrored for ``harness_inspect`` and the plugin-authoring skill.
SEATS: list[dict[str, str]] = [
    {
        "name": "frame",
        "region": "the layout: seats sidebar, conversation and rightbar; shows the topbar and main slots",
    },
    {"name": "sidebar", "region": "the left sidebar"},
    {"name": "conversation", "region": "the conversation: transcript, composer, approvals"},
    {"name": "rightbar", "region": "the right sidebar and its tabs"},
    {"name": "settings", "region": "the Settings dialog"},
]


class Config(BaseModel):
    path: str = "/"
    plugins_prefix: str = "/plugins"


MODULE_NAME = re.compile(r"[a-z0-9][a-z0-9-]*\.js")  # a file beside the entry's `client.js`


class ClientModule:
    """
    The browser module of one entry: ``client.js`` and the modules it imports.

    | field     | content                                                         |
    |-----------|-----------------------------------------------------------------|
    | `path`    | the script the page loads                                       |
    | `modules` | name -> file beside it: ES modules the script imports by name   |
    | `calls`   | method -> function answering ``ctx.host.call``                  |
    """

    def __init__(
        self,
        entry: str,
        path: Path,
        calls: dict[str, Callable[..., Any]],
        inject: list[str],
        modules: dict[str, Path] | None = None,
    ) -> None:
        self.entry = entry
        self.path = path
        self.calls = calls
        self.inject = inject
        self.modules = modules or {}

    @staticmethod
    def _rev(path: Path) -> str:
        try:
            stat = path.stat()
        except OSError:
            return "0"
        return f"{int(stat.st_mtime)}-{stat.st_size}"

    @property
    def rev(self) -> str:
        return self._rev(self.path)

    def urls(self, prefix: str) -> dict[str, str]:
        """Name -> address of each further module, with its revision."""
        return {name: f"{prefix}/{self.entry}/{name}?rev={self._rev(file)}" for name, file in self.modules.items()}

    def describe(self) -> dict[str, Any]:
        return {
            "entry": self.entry,
            "path": str(self.path),
            "rev": self.rev,
            "calls": sorted(self.calls),
            "inject": list(self.inject),
            "modules": sorted(self.modules),
        }


def unpinned_panels(value: Any) -> list[str]:
    """``value`` as a list of panel ids without repeats; ``ValueError`` when it is not one."""
    if not isinstance(value, list) or len(value) > PREF_IDS:
        raise ValueError(f"unpinnedPanels is a list of at most {PREF_IDS} strings")
    if not all(isinstance(item, str) and len(item) <= PREF_ID_CHARS for item in value):
        raise ValueError(f"unpinnedPanels holds strings of at most {PREF_ID_CHARS} characters")
    return list(dict.fromkeys(value))


def seat_choices(value: Any) -> dict[str, str]:
    """``value`` as a mapping of seat name to the entry that occupies it; ``ValueError`` when it is not one."""
    if not isinstance(value, dict) or len(value) > PREF_SEATS:
        raise ValueError(f"seats is an object of at most {PREF_SEATS} seat names with the entry that occupies each")
    if not all(isinstance(text, str) and 0 < len(text) <= PREF_ID_CHARS for pair in value.items() for text in pair):
        raise ValueError(f"seats holds non-empty strings of at most {PREF_ID_CHARS} characters")
    return dict(value)


class PrefsStore:
    """
    Page preferences as one JSON object at ``path``, written atomically; in memory when ``path`` is ``None``.

    | key              | value                                         | read by      | written by |
    |------------------|-----------------------------------------------|--------------|------------|
    | `unpinnedPanels` | panel ids, without repeats                    | `read`       | `write`    |
    | `seats`          | seat name -> entry; absent when none is chosen | `seats`      | `choose`   |
    """

    def __init__(self, path: Path | None) -> None:
        self.path = path
        self._memory: dict[str, Any] = {}

    def _stored(self) -> dict[str, Any]:
        """The stored object; a missing or unreadable file reads as empty."""
        if self.path is None:
            return self._memory
        try:
            stored = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return stored if isinstance(stored, dict) else {}

    def _store(self, stored: dict[str, Any]) -> None:
        if self.path is None:
            self._memory = stored
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps(stored, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tmp.replace(self.path)

    def read(self) -> dict[str, Any]:
        """The stored panel preferences; an unreadable value reads as the default."""
        try:
            unpinned = unpinned_panels(self._stored().get("unpinnedPanels", []))
        except ValueError:
            unpinned = []
        return {"unpinnedPanels": unpinned}

    def write(self, prefs: Any) -> dict[str, Any]:
        """Store ``prefs`` and return them; ``ValueError`` when ``prefs`` is not a preferences object."""
        if not isinstance(prefs, dict) or set(prefs) != {"unpinnedPanels"}:
            raise ValueError('preferences are an object {"unpinnedPanels": [ids]}')
        written = {"unpinnedPanels": unpinned_panels(prefs["unpinnedPanels"])}
        self._store({**self._stored(), **written})
        return written

    def seats(self) -> dict[str, str]:
        """The entry chosen for each seat; an unreadable value reads as none."""
        try:
            return seat_choices(self._stored().get("seats", {}))
        except ValueError:
            return {}

    def choose(self, seats: Any) -> dict[str, str]:
        """Store ``seats`` as the whole choice and return it; ``ValueError`` when it is not a mapping of seats."""
        chosen = seat_choices(seats)
        stored = {key: value for key, value in self._stored().items() if key != "seats"}
        self._store({**stored, "seats": chosen} if chosen else stored)
        return chosen


class WebUIService(Service):
    """The Web UI page and the client-module registry."""

    key = "webui"
    name = "pyxis-harness-web-ui"
    inject: ClassVar[list[str]] = ["http"]
    page_api: ClassVar[int] = PAGE_API
    Config = Config

    def __init__(self, ctx: Any, config: Config) -> None:
        super().__init__(ctx, config)
        self._clients: dict[str, ClientModule] = {}
        modules = sorted(f.relative_to(PAGE).as_posix() for f in PAGE.rglob("*.js") if f.parent.name != "api")
        preload = "".join(f'<link rel="modulepreload" href="{PAGE_PREFIX}/{name}">\n' for name in modules)
        names = f'<script type="importmap">{json.dumps(IMPORT_MAP)}</script>\n'
        self._html = INDEX.read_text(encoding="utf-8").replace("</head>", names + preload + "</head>", 1)
        self.prefs = PrefsStore(None)

    async def start(self) -> None:
        profile = self.ctx.get("profile", None)
        if profile is not None and hasattr(profile, "data"):
            self.prefs = PrefsStore(Path(profile.data) / "web-ui" / "prefs.json")
        self.ctx.http.include_router(self._router(), include_in_schema=False)
        self.ctx.on("app/ready", self._guide)

    def _guide(self) -> None:
        prompt = self.ctx.get("prompt", None)
        if prompt is not None:
            prompt.add("plugin:web-ui", PANEL, order=PROMPT_ORDER)

    # ------------------------------------------------------------------ registry
    def register_client(
        self,
        path: str | Path,
        *,
        calls: dict[str, Callable[..., Any]] | None = None,
        inject: list[str] | None = None,
        modules: Sequence[str | Path] = (),
    ) -> Callable[[], Any]:
        """
        Serve ``path`` as the calling plugin's browser module; ``calls`` answer ``ctx.host.call``.

        ``modules``: ES modules the script imports with ``ctx.module(name)``, each named ``[a-z0-9-]+.js``:
        a ``str`` is a file name in the directory of ``path``, a ``Path`` is a file anywhere, served under
        its own name. Returns the disposer.
        """
        entry = self.caller.entry_id
        file = Path(path).expanduser().resolve()
        if not file.is_file():
            raise ValueError(f"client module {file} does not exist")
        further: dict[str, Path] = {}
        for item in modules:
            source = item.expanduser().resolve() if isinstance(item, Path) else file.parent / item
            name = source.name if isinstance(item, Path) else item
            if not MODULE_NAME.fullmatch(name) or name == file.name or name in further:
                raise ValueError(f"module name {name!r} is not a `.js` file name of its own beside {file.name}")
            if not source.is_file():
                raise ValueError(f"module {source} does not exist")
            further[name] = source
        if entry in self._clients:
            raise ValueError(f"entry {entry!r} already registered a client module")
        self._clients[entry] = ClientModule(entry, file, dict(calls or {}), list(inject or []), further)
        return self.caller.on_dispose(lambda: self._clients.pop(entry, None))

    def clients(self) -> list[dict[str, Any]]:
        return [c.describe() for c in self._clients.values()]

    def slots(self) -> list[dict[str, Any]]:
        return [dict(s) for s in SLOTS]

    def seats(self) -> list[dict[str, str]]:
        return [dict(s) for s in SEATS]

    def boot_manifest(self) -> dict[str, Any]:
        prefix = self.config.plugins_prefix
        return {
            "plugins": [
                {
                    "id": c.entry,
                    "url": f"{prefix}/{c.entry}/client.js?rev={c.rev}",
                    "modules": c.urls(prefix),
                    "inject": c.inject,
                    "calls": sorted(c.calls),
                }
                for c in self._clients.values()
            ],
            "seats": self.prefs.seats(),
            "generation": self.ctx.lifecycle.generation,
        }

    # ------------------------------------------------------------------ routes
    def _router(self) -> APIRouter:
        router = APIRouter()
        prefix = self.config.plugins_prefix

        @router.get(self.config.path, response_class=HTMLResponse)
        async def index() -> str:
            boot = json.dumps(self.boot_manifest(), ensure_ascii=False).replace("<", "\\u003c")
            return self._html.replace("</head>", f"<script>window.__PYH_BOOT__ = {boot};</script>\n</head>", 1)

        @router.get(PAGE_PREFIX + "/{name:path}")
        async def page_file(name: str, request: Request) -> Response:
            file = (PAGE / name).resolve()
            media = PAGE_TYPES.get(file.suffix)
            if media is None or not file.is_relative_to(PAGE) or not file.is_file():
                raise HTTPException(404, f"no page file {name!r}")
            body = file.read_bytes()
            tag = f'"{hashlib.sha256(body).hexdigest()[:16]}"'
            headers = {"Cache-Control": "no-cache", "ETag": tag}
            if request.headers.get("if-none-match") == tag:
                return Response(status_code=304, headers=headers)
            return Response(body, media_type=media, headers=headers)

        @router.get(prefix + "/boot.json")
        async def boot_json() -> dict[str, Any]:
            # For pages served by another plugin (a patched copy of the UI) that lack the inline manifest.
            return self.boot_manifest()

        @router.get(prefix + "/{entry}/client.js")
        async def client_js(entry: str) -> Response:
            client = self._clients.get(entry)
            if client is None:
                raise HTTPException(404, f"no client module for entry {entry!r}")
            try:
                body = client.path.read_text(encoding="utf-8")
            except OSError as exc:
                raise HTTPException(404, str(exc)) from None
            return Response(body, media_type="application/javascript", headers={"Cache-Control": "no-cache"})

        @router.get(prefix + "/{entry}/{name}")
        async def client_module(entry: str, name: str) -> Response:
            client = self._clients.get(entry)
            file = client.modules.get(name) if client is not None else None
            if file is None:
                raise HTTPException(404, f"entry {entry!r} has no client module {name!r}")
            try:
                body = file.read_text(encoding="utf-8")
            except OSError as exc:
                raise HTTPException(404, str(exc)) from None
            return Response(body, media_type="text/javascript", headers={"Cache-Control": "no-cache"})

        @router.post(prefix + "/{entry}/call/{method}")
        async def call(entry: str, method: str, request: Request) -> dict[str, Any]:
            client = self._clients.get(entry)
            if client is None or method not in client.calls:
                raise HTTPException(404, f"no call {method!r} on entry {entry!r}")
            try:
                args = await request.json()
            except ValueError:
                args = {}
            if not isinstance(args, dict):
                raise HTTPException(422, "call arguments must be a JSON object")
            fn = client.calls[method]
            try:
                result = fn(args)
                if inspect.isawaitable(result):
                    result = await result
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from None
            return {"result": result}

        @router.get("/vendor/{name}")
        async def vendor(name: str) -> Response:
            media = VENDOR_FILES.get(name)
            if media is None:
                raise HTTPException(404, f"no vendored file {name!r}")
            try:
                body = (VENDOR / name).read_bytes()
            except OSError as exc:
                raise HTTPException(404, str(exc)) from None
            headers = {"Cache-Control": "public, max-age=31536000, immutable"}
            return Response(body, media_type=media, headers=headers)

        @router.get("/api/webui/prefs")
        async def read_prefs() -> dict[str, Any]:
            return self.prefs.read()

        @router.put("/api/webui/prefs")
        async def write_prefs(request: Request) -> dict[str, Any]:
            try:
                return self.prefs.write(await request.json())
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from None
            except OSError as exc:
                raise HTTPException(500, f"preferences not saved: {exc}") from None

        @router.get("/api/webui/seats")
        async def read_seats() -> dict[str, str]:
            return self.prefs.seats()

        @router.put("/api/webui/seats")
        async def choose_seats(request: Request) -> dict[str, str]:
            try:
                return self.prefs.choose(await request.json())
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from None
            except OSError as exc:
                raise HTTPException(500, f"seats not saved: {exc}") from None

        return router
