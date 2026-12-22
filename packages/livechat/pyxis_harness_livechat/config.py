from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, Field, field_validator

from pyxis_harness import package_toml

LIMITS: dict[str, Any] = package_toml(__file__)["LIMITS"]
SETTINGS = ("model", "voice", "instructions", "restore_memory")  # edited on the page
BLANK = re.compile(r"[\s\x00-\x1f\x7f]")
MODEL_PREFIX = "models/"


class Config(BaseModel):
    """
    Entry config of the voice assistant; the settings section edits the last four fields.

    | field            | meaning                                                                  |
    |------------------|--------------------------------------------------------------------------|
    | `credentials`    | credential references of the Gemini key, in lookup order                 |
    | `base_url`       | root of the Gemini API                                                   |
    | `model`          | Gemini Live model code, without ``models/``                              |
    | `voice`          | prebuilt voice name                                                      |
    | `instructions`   | system instruction appended to the built-in one                          |
    | `restore_memory` | a call starts with the session's earlier voice record                    |
    """

    credentials: list[str] = Field(default_factory=lambda: ["GOOGLE_API_KEY", "GEMINI_API_KEY"], min_length=1)
    base_url: str = "https://generativelanguage.googleapis.com"
    model: str = "gemini-4-live"
    voice: str = "Kore"
    instructions: str = Field("", max_length=LIMITS["INSTRUCTIONS_CHARS"])
    restore_memory: bool = True

    @field_validator("model", "voice")
    @classmethod
    def token(cls, value: str) -> str:
        value = value.removeprefix(MODEL_PREFIX)
        if not value or len(value) > LIMITS["TOKEN_CHARS"] or BLANK.search(value):
            raise ValueError(f"1 to {LIMITS['TOKEN_CHARS']} characters without whitespace")
        return value

    @field_validator("instructions")
    @classmethod
    def trimmed(cls, value: str) -> str:
        return value.strip()

    @field_validator("base_url")
    @classmethod
    def root(cls, value: str) -> str:
        value = value.strip().rstrip("/")
        if not re.match(r"https?://[^/\s]+", value):
            raise ValueError("an http(s) URL")
        return value
