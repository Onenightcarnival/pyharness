from __future__ import annotations

from pydantic import BaseModel, Field, field_validator


class Source(BaseModel):
    """A market source: a simple index (PEP 503) of plugins."""

    name: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$", description="Name of the index in the profile's project.")
    url: str = Field(description="URL of the simple index, e.g. http://127.0.0.1:8081/simple/.")

    @field_validator("url")
    @classmethod
    def _http(cls, value: str) -> str:
        if not value.startswith(("http://", "https://")):
            raise ValueError("the URL of an index starts with http:// or https://")
        return value if value.endswith("/") else value + "/"


class Config(BaseModel):
    sources: list[Source] = Field(default_factory=list, description="Market sources, in the order they are listed.")
    harness_updates: bool = Field(
        True,
        description="Look up newer versions of the harness and offer the upgrade; off where its version is fixed.",
    )
