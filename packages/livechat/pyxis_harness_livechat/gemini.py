from __future__ import annotations

from datetime import UTC, datetime
from string import Template
from typing import Any

import httpx

from pyxis_harness import package_prompts

from .config import LIMITS, Config

PROMPTS = package_prompts(__file__)
NOTES: dict[str, str] = PROMPTS["notes"]
FUNCTIONS: dict[str, dict[str, str]] = PROMPTS["functions"]
START_TASK, ADD_TO_TASK, STOP_TASK, TASK_STATUS = "start_task", "add_to_task", "stop_task", "task_status"
TOKENS_PATH = "/v1beta/auth_tokens"
SOCKET_PATH = "/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContentConstrained"


class GeminiError(Exception):
    """A provider refusal (``status`` set) or a transport failure (``status`` ``None``)."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


def _iso(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _failure(response: httpx.Response) -> str:
    """The provider's message from a ``{"error": {"message"}}`` body, else the body itself, clipped."""
    try:
        message = response.json()["error"]["message"]
    except (ValueError, KeyError, TypeError):
        message = response.text
    text = str(message or "").strip()[: LIMITS["ERROR_CHARS"]]
    return f"HTTP {response.status_code}" + (f": {text}" if text else "")


async def create_token(client: httpx.AsyncClient, base_url: str, key: str, now: float) -> tuple[str, int]:
    """
    Create a single-use short-lived token; returns it with its expiry in Unix milliseconds.

    The browser opens the call's socket with the token; the key stays in the harness. ``GeminiError`` when
    the provider cannot be reached, refuses, or returns no token.
    """
    expires = now + LIMITS["TOKEN_LIFETIME"]
    body = {"uses": 1, "expireTime": _iso(expires), "newSessionExpireTime": _iso(now + LIMITS["TOKEN_START_WINDOW"])}
    try:
        response = await client.post(
            f"{base_url}{TOKENS_PATH}", headers={"x-goog-api-key": key}, json=body, timeout=LIMITS["REQUEST_TIMEOUT"]
        )
    except httpx.HTTPError as exc:
        raise GeminiError(f"could not reach {httpx.URL(base_url).host}: {exc}") from None
    if response.status_code >= 400:
        raise GeminiError(_failure(response), response.status_code)
    try:
        name = response.json()["name"]
    except (ValueError, KeyError, TypeError):
        name = None
    if not isinstance(name, str) or not name:
        raise GeminiError("the token response carries no name", response.status_code)
    return name, int(expires * 1000)


def socket_url(base_url: str, token: str) -> str:
    """``ws`` / ``wss`` address of one call, carrying the token."""
    url = httpx.URL(base_url + SOCKET_PATH)
    return str(url.copy_with(scheme="ws" if url.scheme == "http" else "wss", params={"access_token": token}))


def instructions(config: Config, tasks: bool) -> str:
    """System instruction of a call: the built-in one, then the configured one."""
    names = {"start": START_TASK, "add": ADD_TO_TASK, "stop": STOP_TASK, "status": TASK_STATUS}
    marks = {"note_prefix": NOTES["note_prefix"], "announce": NOTES["announce"]}
    body = PROMPTS["instructions"]
    rest = Template(body["TASKS"]).substitute(**names, **marks) if tasks else body["NO_TASKS"]
    built_in = " ".join(f"{body['BASE']} {rest}".split())
    return f"{built_in}\n\n{config.instructions}" if config.instructions else built_in


def function_declarations() -> list[dict[str, Any]]:
    """The task functions as Gemini function declarations."""
    declared = []
    for name in (START_TASK, ADD_TO_TASK, STOP_TASK, TASK_STATUS):
        function = FUNCTIONS[name]
        entry: dict[str, Any] = {"name": name, "description": function["description"]}
        if "instruction" in function:
            argument = {"type": "STRING", "description": function["instruction"]}
            entry["parameters"] = {
                "type": "OBJECT",
                "properties": {"instruction": argument},
                "required": ["instruction"],
            }
        declared.append(entry)
    return declared


def setup_message(config: Config, tasks: bool) -> dict[str, Any]:
    """
    First message of a call, without a resumption handle.

    Audio replies in the configured voice, transcripts of both sides, a sliding context window, resumable
    sessions; with ``tasks``, the task functions.
    """
    setup: dict[str, Any] = {
        "model": f"models/{config.model}",
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": config.voice}}},
        },
        "systemInstruction": {"parts": [{"text": instructions(config, tasks)}]},
        "inputAudioTranscription": {},
        "outputAudioTranscription": {},
        "contextWindowCompression": {"slidingWindow": {}},
        "sessionResumption": {},
    }
    if tasks:
        setup["tools"] = [{"functionDeclarations": function_declarations()}]
    return {"setup": setup}
