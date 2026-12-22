from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any, ClassVar

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ValidationError

import pyxis_harness_voice
from pyxis_harness import Service, manage
from pyxis_harness_http import same_origin_loopback

from .config import SETTINGS, Config
from .gemini import NOTES, GeminiError, create_token, setup_message, socket_url
from .transcripts import TranscriptError, TranscriptStore

ENTRY = "livechat"
PREFIX = "/api/livechat"
AUDIO = Path(pyxis_harness_voice.__file__).with_name("audio.js")  # microphone capture and PCM playback
MODULES = ("call.js", "notes.js", "work.js", "controller.js", AUDIO)  # ES modules the page script imports


class Settings(BaseModel):
    """Settings of the voice assistant; a field left out keeps its value."""

    model: str | None = None
    voice: str | None = None
    instructions: str | None = None
    restore_memory: bool | None = None
    api_key: str | None = None  # a new key for the first credential reference; empty: remove the stored one


class Appended(BaseModel):
    session: str
    entries: list[dict[str, Any]]


class LivechatService(Service):
    """
    The voice assistant's host side: the provider key stays here; the page opens each call with a short-lived token.

    | member         | contract                                                              |
    |----------------|-----------------------------------------------------------------------|
    | `status()`     | whether a key resolves, its references, the settings                  |
    | `save(fields)` | validate and persist settings in the profile patch; effective at once |
    | `set_key(key)` | store or remove the key in the profile's credential file              |
    | `ticket()`     | a token, the socket address and the setup message of one call         |
    | `transcripts`  | the sessions' voice records (:class:`TranscriptStore`)                |
    """

    key = "livechat"
    name = "pyxis-harness-livechat"
    inject: ClassVar[list[str]] = ["http"]
    Config = Config

    def __init__(self, ctx: Any, config: Config) -> None:
        super().__init__(ctx, config)
        self.transport: Any = None  # httpx transport override (tests)
        self.transcripts = TranscriptStore(self._data() / "transcripts")

    def _data(self) -> Path:
        profile = self.ctx.get("profile", None)
        base = (
            Path(profile.data)
            if profile is not None and hasattr(profile, "data")
            else Path.home() / ".pyharness" / "data"
        )
        return base / "livechat"

    async def start(self) -> None:
        self.ctx.http.include_router(self._router(), prefix=PREFIX, tags=[self.name])
        self.ctx.on("agent/session-delete", self._forget)
        webui = self.ctx.get("webui", None)
        if webui is not None and hasattr(webui, "register_client"):
            webui.register_client(Path(__file__).with_name("client.js"), modules=MODULES)

    def _forget(self, session: dict[str, Any]) -> None:
        """A deleted session takes its voice record with it."""
        try:
            self.transcripts.clear(session.get("id"))
        except (TranscriptError, OSError):
            self.ctx.logger.warning("livechat: the voice record of a deleted session was not removed")

    # ------------------------------------------------------------------ settings
    def settings(self) -> dict[str, Any]:
        return {name: getattr(self.config, name) for name in SETTINGS}

    def _resolve(self, reference: str) -> str | None:
        profile = self.ctx.get("profile", None)
        key = profile.credentials.get(reference) if profile is not None and hasattr(profile, "credentials") else None
        return key or os.environ.get(reference) or None

    def api_key(self) -> str | None:
        """The key from the first credential reference that resolves."""
        return next((key for key in map(self._resolve, self.config.credentials) if key), None)

    def credential(self) -> dict[str, Any]:
        """The reference the key is read from, or the first one, and where it resolves; never its value."""
        references = self.config.credentials
        reference = next((ref for ref in references if self._resolve(ref)), references[0])
        profile = self.ctx.get("profile", None)
        if profile is not None and hasattr(profile, "credentials"):
            return profile.credentials.describe(reference)
        found = bool(os.environ.get(reference))
        return {"reference": reference, "configured": found, "source": "env" if found else None}

    def set_key(self, key: str) -> None:
        """
        Store ``key`` under the first credential reference; an empty one removes what is stored there.

        ``ValueError`` without a profile, or for a key that is not printable ASCII without spaces.
        """
        profile = self.ctx.get("profile", None)
        if profile is None or not hasattr(profile, "credentials"):
            raise ValueError("api_key: no profile, the key is read from the environment")
        reference = self.config.credentials[0]
        if key.strip():
            try:
                profile.credentials.set(reference, key)
            except ValueError as exc:
                raise ValueError(f"api_key: {exc}") from None
        else:
            profile.credentials.delete(reference)

    def status(self) -> dict[str, Any]:
        """
        What the page needs before a call.

        | field         | content                                                            |
        |---------------|--------------------------------------------------------------------|
        | `configured`  | a key resolves                                                     |
        | `credentials` | the references the key is read from, in lookup order               |
        | `credential`  | :meth:`credential`: `reference`, `configured`, `source` (`env`, `store`) |
        | `tasks`       | sessions take tasks in this composition                            |
        | `settings`    | the four settings                                                  |
        | `texts`       | ``[notes]`` of ``prompts.toml``: what the page tells the live model |
        """
        return {
            "configured": self.api_key() is not None,
            "credentials": list(self.config.credentials),
            "credential": self.credential(),
            "tasks": self.ctx.get("agents", None) is not None,
            "settings": self.settings(),
            "texts": dict(NOTES),
        }

    async def save(self, fields: dict[str, Any]) -> dict[str, Any]:
        """
        Change settings, and the key when ``api_key`` is given; ``ValueError`` names the first field that does
        not hold, and nothing is changed then.
        """
        key = fields.pop("api_key", None)
        try:
            config = Config.model_validate(
                {**self.config.model_dump(), **{k: v for k, v in fields.items() if v is not None}}
            )
        except ValidationError as exc:
            first = exc.errors()[0]
            raise ValueError(f"{first['loc'][0]}: {first['msg']}") from None
        changed = {
            name: getattr(config, name) for name in SETTINGS if getattr(config, name) != getattr(self.config, name)
        }
        if key is not None:
            self.set_key(key)
        profile = self.ctx.get("profile", None)
        if changed and profile is not None:
            await manage.set_entry_config(profile, ENTRY, changed, merge=True, preflight=False)
        for name, value in changed.items():
            setattr(self.config, name, value)
        return self.settings()

    # ------------------------------------------------------------------ calls
    async def ticket(self) -> dict[str, Any]:
        """Everything the page needs to open one call: ``url``, ``setup``, ``expires_at`` (Unix milliseconds)."""
        key = self.api_key()
        if key is None:
            raise HTTPException(503, f"credential {' / '.join(self.config.credentials)} is not set")
        try:
            async with httpx.AsyncClient(transport=self.transport, trust_env=False) as client:
                token, expires_at = await create_token(client, self.config.base_url, key, time.time())
        except GeminiError as exc:
            raise HTTPException(502, str(exc)) from None
        tasks = self.ctx.get("agents", None) is not None
        return {
            "url": socket_url(self.config.base_url, token),
            "setup": setup_message(self.config, tasks),
            "expires_at": expires_at,
        }

    # ------------------------------------------------------------------ routes
    def _router(self) -> APIRouter:
        """
        The routes under ``PREFIX``; every one passes ``same_origin_loopback`` first.

        | route                          | request                 | answer                         |
        |--------------------------------|-------------------------|--------------------------------|
        | `GET /status`                  |                         | :meth:`status`                 |
        | `GET /settings`                |                         | the settings                   |
        | `PUT /settings`                | settings fields, `api_key`? | the stored settings        |
        | `POST /token`                  |                         | :meth:`ticket`                 |
        | `GET /transcript?session=`     |                         | `{"entries"}`                  |
        | `POST /transcript`             | `{"session", "entries"}` | `{"written"}`                 |
        | `DELETE /transcript?session=`  |                         | `{"ok": true}`                 |

        | failure                                        | status |
        |------------------------------------------------|--------|
        | not from the harness's own page                | 403    |
        | a field, session id or entry that does not hold | 422   |
        | no key                                         | 503    |
        | the provider refused or is unreachable         | 502    |
        """
        router = APIRouter(dependencies=[Depends(same_origin_loopback)])
        service = self

        def invalid(exc: Exception) -> HTTPException:
            return HTTPException(422, str(exc))

        @router.get("/status")
        async def status() -> dict[str, Any]:
            return service.status()

        @router.get("/settings")
        async def get_settings() -> dict[str, Any]:
            return service.settings()

        @router.put("/settings")
        async def put_settings(body: Settings) -> dict[str, Any]:
            try:
                return await service.save(body.model_dump(exclude_unset=True))
            except ValueError as exc:
                raise invalid(exc) from None

        @router.post("/token")
        async def token() -> dict[str, Any]:
            return await service.ticket()

        @router.get("/transcript")
        async def read(session: str) -> dict[str, Any]:
            try:
                return {"entries": service.transcripts.read(session)}
            except TranscriptError as exc:
                raise invalid(exc) from None

        @router.post("/transcript")
        async def append(body: Appended) -> dict[str, Any]:
            try:
                return {"written": service.transcripts.append(body.session, body.entries)}
            except TranscriptError as exc:
                raise invalid(exc) from None

        @router.delete("/transcript")
        async def clear(session: str) -> dict[str, Any]:
            try:
                service.transcripts.clear(session)
            except TranscriptError as exc:
                raise invalid(exc) from None
            return {"ok": True}

        return router
