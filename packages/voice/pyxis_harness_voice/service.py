from __future__ import annotations

import ipaddress
import os
from pathlib import Path
from typing import Any, ClassVar

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ValidationError

from pyxis_harness import Service, manage

from .config import LIMITS, SETTINGS, Config
from .speech import Catalog, SpeechError, synthesize, transcribe

ENTRY = "voice"
PREFIX = "/api/voice"
SAMPLE_RATE_HEADER = "x-pyh-voice-sample-rate"
MODULES = ("audio.js", "mode.js")  # ES modules beside client.js


class Settings(BaseModel):
    """Settings of voice mode; a field left out keeps its value."""

    transcription_model: str | None = None
    speech_model: str | None = None
    voice: str | None = None
    language: str | None = None
    end_silence_ms: int | None = None


class Speak(BaseModel):
    """One sentence to speak; ``speech_model`` and ``voice`` replace the settings for this request only."""

    text: str
    speech_model: str | None = None
    voice: str | None = None


def _loopback(host: str | None) -> bool:
    if not host:
        return False
    name = host.strip("[]").lower()
    if name == "localhost":
        return True
    try:
        address = ipaddress.ip_address(name)
    except ValueError:
        return False
    return (getattr(address, "ipv4_mapped", None) or address).is_loopback


def same_origin_loopback(request: Request) -> None:
    """
    The request comes from this machine and from the harness's own page.

    | check                                                    | refuses                                  |
    |----------------------------------------------------------|------------------------------------------|
    | the peer's address is a loopback one                     | other machines                           |
    | the ``Host`` header names a loopback host                | a foreign name resolving to this machine |
    | ``Sec-Fetch-Site`` is not ``cross-site``                 | another site's page                      |
    | ``Origin``, when sent, has the host of the ``Host`` header | another origin's script                |
    """
    host = request.headers.get("host") or ""
    url = httpx.URL(f"http://{host}") if host else None
    origin = request.headers.get("origin")
    allowed = (
        request.client is not None
        and _loopback(request.client.host)
        and url is not None
        and _loopback(url.host)
        and request.headers.get("sec-fetch-site") != "cross-site"
        and (origin is None or httpx.URL(origin).netloc == url.netloc)
    )
    if not allowed:
        raise HTTPException(403, "voice: requests come from the harness's own page on this machine")


class VoiceService(Service):
    """
    Voice mode's host side: the speech service's key stays here, the page sends recordings and sentences.

    | member         | contract                                                              |
    |----------------|-----------------------------------------------------------------------|
    | `status()`     | whether the key resolves, its reference, the settings                 |
    | `save(fields)` | validate and persist settings in the profile patch; effective at once |
    | `models()`     | the speech service's transcription and speech models                  |
    """

    key = "voice"
    name = "pyxis-harness-voice"
    inject: ClassVar[list[str]] = ["http"]
    Config = Config

    def __init__(self, ctx: Any, config: Config) -> None:
        super().__init__(ctx, config)
        self.transport: Any = None  # httpx transport override (tests)
        self.catalog = Catalog()

    async def start(self) -> None:
        self.ctx.http.include_router(self._router(), prefix=PREFIX, tags=[self.name])
        webui = self.ctx.get("webui", None)
        if webui is not None and hasattr(webui, "register_client"):
            webui.register_client(Path(__file__).with_name("client.js"), modules=MODULES)

    # ------------------------------------------------------------------ settings
    def settings(self) -> dict[str, Any]:
        return {name: getattr(self.config, name) for name in SETTINGS}

    def credential(self) -> dict[str, Any]:
        """The key's reference and whether it resolves; never its value."""
        ref = self.config.api_key_env
        profile = self.ctx.get("profile", None)
        if profile is not None and hasattr(profile, "credentials"):
            return profile.credentials.describe(ref)
        found = bool(os.environ.get(ref))
        return {"reference": ref, "configured": found, "source": "env" if found else None}

    def status(self) -> dict[str, Any]:
        credential = self.credential()
        return {"configured": credential["configured"], "credential": credential, "settings": self.settings()}

    async def save(self, fields: dict[str, Any]) -> dict[str, Any]:
        """Change settings; ``ValueError`` names the first field that does not hold."""
        changed = {k: v for k, v in fields.items() if v is not None and getattr(self.config, k) != v}
        try:
            config = Config.model_validate({**self.config.model_dump(), **changed})
        except ValidationError as exc:
            first = exc.errors()[0]
            raise ValueError(f"{first['loc'][0]}: {first['msg']}") from None
        profile = self.ctx.get("profile", None)
        if changed and profile is not None:
            await manage.set_entry_config(profile, ENTRY, changed, merge=True, preflight=False)
        for name in SETTINGS:
            setattr(self.config, name, getattr(config, name))
        return self.settings()

    # ------------------------------------------------------------------ speech service
    def api_key(self) -> str:
        """The speech service's key; 503 while its reference resolves to nothing."""
        ref = self.config.api_key_env
        profile = self.ctx.get("profile", None)
        key = profile.credentials.get(ref) if profile is not None and hasattr(profile, "credentials") else None
        key = key or os.environ.get(ref)
        if not key:
            raise HTTPException(503, f"credential {ref} is not set")
        return key

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=self.transport, trust_env=False)

    async def models(self) -> dict[str, list[dict[str, Any]]]:
        async with self.client() as client:
            return await self.catalog.get(client, self.config.base_url)

    # ------------------------------------------------------------------ routes
    def _router(self) -> APIRouter:
        """
        The routes under ``PREFIX``; every one passes :func:`same_origin_loopback` first.

        | route              | request                                  | answer                                  |
        |--------------------|------------------------------------------|-----------------------------------------|
        | `GET /status`      |                                          | `status()`                              |
        | `GET /settings`    |                                          | the settings                            |
        | `PUT /settings`    | settings fields                          | the stored settings                     |
        | `GET /models`      |                                          | `models()`                              |
        | `POST /transcribe` | a WAV file, at most ``AUDIO_BYTES``      | `{"text"}`                              |
        | `POST /speak`      | `{text, speech_model?, voice?}`          | 16-bit mono PCM; the rate in a header   |

        | failure                                       | status |
        |-----------------------------------------------|--------|
        | not from the harness's own page               | 403    |
        | a field or body that does not hold            | 4xx    |
        | the key is not set                            | 503    |
        | the speech service refused or is unreachable  | 502    |
        """
        router = APIRouter(dependencies=[Depends(same_origin_loopback)])
        service = self

        def upstream(exc: SpeechError) -> HTTPException:
            return HTTPException(502, str(exc))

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
                raise HTTPException(422, str(exc)) from None

        @router.get("/models")
        async def models() -> dict[str, Any]:
            try:
                return await service.models()
            except SpeechError as exc:
                raise upstream(exc) from None

        @router.post("/transcribe")
        async def transcribe_route(request: Request) -> dict[str, Any]:
            audio = bytearray()
            async for chunk in request.stream():
                audio += chunk
                if len(audio) > LIMITS["AUDIO_BYTES"]:
                    raise HTTPException(413, f"the recording exceeds {LIMITS['AUDIO_BYTES']} bytes")
            if not audio:
                raise HTTPException(400, "the recording is empty")
            key, config = service.api_key(), service.config
            try:
                async with service.client() as client:
                    text = await transcribe(
                        client, config.base_url, key, config.transcription_model, bytes(audio), config.language
                    )
            except SpeechError as exc:
                raise upstream(exc) from None
            return {"text": text}

        @router.post("/speak")
        async def speak(body: Speak) -> StreamingResponse:
            if not body.text.strip() or len(body.text) > LIMITS["SPEAK_CHARS"]:
                raise HTTPException(400, f"text is 1 to {LIMITS['SPEAK_CHARS']} characters")
            try:
                chosen = Config.model_validate(
                    {**service.config.model_dump(), **body.model_dump(exclude={"text"}, exclude_none=True)}
                )
            except ValidationError as exc:
                raise HTTPException(422, f"{exc.errors()[0]['loc'][0]}: {exc.errors()[0]['msg']}") from None
            key = service.api_key()
            client = service.client()
            try:
                rate, chunks = await synthesize(
                    client, chosen.base_url, key, chosen.speech_model, chosen.voice, body.text
                )
            except SpeechError as exc:
                await client.aclose()
                raise upstream(exc) from None

            async def stream() -> Any:
                try:
                    async for chunk in chunks:
                        yield chunk
                finally:
                    await chunks.aclose()
                    await client.aclose()

            return StreamingResponse(
                stream(),
                media_type="application/octet-stream",
                headers={"cache-control": "no-store", SAMPLE_RATE_HEADER: str(rate)},
            )

        return router
