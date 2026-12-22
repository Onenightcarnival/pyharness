from __future__ import annotations

import base64
import json
import re
import time
from collections.abc import AsyncGenerator, Callable
from typing import Any

import httpx

from .config import LIMITS

RATE = re.compile(r"rate=(\d+)")
RATES = (8000, 192_000)  # sample rates a PCM content type may state


class SpeechError(RuntimeError):
    """The speech service refused (``status`` set) or could not be reached (``status`` is ``None``)."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


def sample_rate_of(content_type: str | None) -> int:
    """The rate a PCM content type states (``audio/pcm;rate=24000;channels=1``); ``SAMPLE_RATE`` without one."""
    found = RATE.search(content_type or "")
    rate = int(found.group(1)) if found else 0
    return rate if RATES[0] <= rate <= RATES[1] else LIMITS["SAMPLE_RATE"]


def refusal(status: int, body: str) -> str:
    """What a refusal says: the message of a JSON ``{"error": {"message"}}`` body, else the body, bounded."""
    try:
        error = json.loads(body).get("error")
        message = error if isinstance(error, str) else (error or {}).get("message")
    except (ValueError, AttributeError):
        message = None
    if isinstance(message, str) and message:
        return f"HTTP {status}: {message}"
    text = body.strip()[: LIMITS["ERROR_CHARS"]]
    return f"HTTP {status}: {text}" if text else f"HTTP {status}"


def unreachable(url: str, exc: Exception) -> SpeechError:
    return SpeechError(f"could not reach {httpx.URL(url).host}: {exc or type(exc).__name__}")


async def transcribe(
    client: httpx.AsyncClient, base_url: str, key: str, model: str, wav: bytes, language: str = ""
) -> str:
    """The text of one WAV recording, trimmed; empty when it holds no speech."""
    url = f"{base_url}/audio/transcriptions"
    body: dict[str, Any] = {"model": model, "input_audio": {"data": base64.b64encode(wav).decode(), "format": "wav"}}
    if language:
        body["language"] = language
    try:
        response = await client.post(
            url, json=body, headers={"authorization": f"Bearer {key}"}, timeout=LIMITS["TRANSCRIBE_TIMEOUT"]
        )
    except httpx.HTTPError as exc:
        raise unreachable(url, exc) from None
    if not response.is_success:
        raise SpeechError(refusal(response.status_code, response.text), response.status_code)
    try:
        text = response.json().get("text")
    except (ValueError, AttributeError):
        text = None
    return text.strip() if isinstance(text, str) else ""


async def synthesize(
    client: httpx.AsyncClient, base_url: str, key: str, model: str, voice: str, text: str
) -> tuple[int, AsyncGenerator[bytes]]:
    """
    ``text`` spoken: ``(sample rate, 16-bit mono PCM chunks)``. The request is answered before this returns;
    closing the iterator ends the stream at the service.
    """
    url = f"{base_url}/audio/speech"
    request = client.build_request(
        "POST",
        url,
        json={"model": model, "input": text, "voice": voice, "response_format": "pcm"},
        headers={"authorization": f"Bearer {key}"},
        timeout=LIMITS["SPEAK_TIMEOUT"],
    )
    try:
        response = await client.send(request, stream=True)
    except httpx.HTTPError as exc:
        raise unreachable(url, exc) from None
    if not response.is_success:
        try:
            body = (await response.aread()).decode("utf-8", "replace")
        finally:
            await response.aclose()
        raise SpeechError(refusal(response.status_code, body), response.status_code)

    async def chunks() -> AsyncGenerator[bytes]:
        try:
            async for chunk in response.aiter_bytes():
                yield chunk
        finally:
            await response.aclose()

    return sample_rate_of(response.headers.get("content-type")), chunks()


def parse_models(transcription: list[Any], speech: list[Any]) -> dict[str, list[dict[str, Any]]]:
    """The two listings as ``{"transcription": [{id, name}], "speech": [{id, name, voices}]}``, sorted by id."""

    def model(entry: Any) -> dict[str, Any] | None:
        if not isinstance(entry, dict) or not isinstance(entry.get("id"), str) or not entry["id"]:
            return None
        name = entry.get("name")
        return {"id": entry["id"], "name": name if isinstance(name, str) and name else entry["id"]}

    spoken = []
    for entry in speech:
        if (base := model(entry)) is None:
            continue
        voices = entry.get("supported_voices")
        listed = [v for v in voices if isinstance(v, str) and v] if isinstance(voices, list) else []
        spoken.append({**base, "voices": listed[: LIMITS["CATALOG_VOICES"]]})
    heard = [m for m in map(model, transcription) if m is not None]
    return {
        "transcription": sorted(heard, key=lambda m: m["id"]),
        "speech": sorted(spoken, key=lambda m: m["id"]),
    }


class Catalog:
    """The speech service's models, kept ``CATALOG_TTL`` seconds."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self._kept: tuple[float, str, dict[str, list[dict[str, Any]]]] | None = None

    async def _list(self, client: httpx.AsyncClient, base_url: str, modality: str) -> list[Any]:
        url = f"{base_url}/models"
        try:
            response = await client.get(url, params={"output_modalities": modality}, timeout=LIMITS["CATALOG_TIMEOUT"])
        except httpx.HTTPError as exc:
            raise unreachable(url, exc) from None
        if not response.is_success:
            raise SpeechError(f"HTTP {response.status_code} listing {modality} models", response.status_code)
        try:
            data = response.json().get("data")
        except (ValueError, AttributeError):
            data = None
        return data[: LIMITS["CATALOG_MODELS"]] if isinstance(data, list) else []

    async def get(self, client: httpx.AsyncClient, base_url: str) -> dict[str, list[dict[str, Any]]]:
        kept = self._kept
        if kept is not None and kept[1] == base_url and self.clock() - kept[0] < LIMITS["CATALOG_TTL"]:
            return kept[2]
        models = parse_models(
            await self._list(client, base_url, "transcription"), await self._list(client, base_url, "speech")
        )
        self._kept = (self.clock(), base_url, models)
        return models
