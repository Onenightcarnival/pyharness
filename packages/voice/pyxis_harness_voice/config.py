from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, Field, field_validator

from pyxis_harness import package_toml

LIMITS: dict[str, Any] = package_toml(__file__)["LIMITS"]
SETTINGS = ("transcription_model", "speech_model", "voice", "language", "end_silence_ms")  # edited on the page
LANGUAGE = re.compile(r"[a-z]{2}")
BLANK = re.compile(r"[\s\x00-\x1f\x7f]")


class Config(BaseModel):
    """
    Entry config of voice mode; the settings section edits the last five fields.

    | field                 | meaning                                                              |
    |-----------------------|----------------------------------------------------------------------|
    | `api_key_env`         | credential reference of the speech service's key                     |
    | `base_url`            | root of the speech service's API                                     |
    | `transcription_model` | model that turns a recording into text                               |
    | `speech_model`        | model that speaks a sentence                                         |
    | `voice`               | voice of the speech model                                            |
    | `language`            | ISO 639-1 hint for transcription; empty: the model detects it        |
    | `end_silence_ms`      | pause that ends what the user says                                   |
    """

    api_key_env: str = "OPENROUTER_API_KEY"
    base_url: str = "https://openrouter.ai/api/v1"
    transcription_model: str = "qwen/qwen3-asr-1.7b"
    speech_model: str = "bytedance-seed/seed-tts-3-0"
    voice: str = "multi_female_wenrouzhishijieshuonv_v3_uranus_bigtts"
    language: str = ""
    end_silence_ms: int = Field(700, ge=LIMITS["END_SILENCE_MS"][0], le=LIMITS["END_SILENCE_MS"][1])

    @field_validator("transcription_model", "speech_model", "voice")
    @classmethod
    def _token(cls, value: str) -> str:
        if not value or len(value) > LIMITS["TOKEN_CHARS"] or BLANK.search(value):
            raise ValueError(f"1 to {LIMITS['TOKEN_CHARS']} characters without whitespace")
        return value

    @field_validator("language")
    @classmethod
    def _language(cls, value: str) -> str:
        if value and not LANGUAGE.fullmatch(value):
            raise ValueError("empty or a two-letter ISO 639-1 code")
        return value

    @field_validator("base_url")
    @classmethod
    def _base(cls, value: str) -> str:
        return value.rstrip("/")
