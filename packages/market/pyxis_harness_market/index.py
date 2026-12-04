from __future__ import annotations

import configparser
import hashlib
import io
import os
import re
import zipfile
from dataclasses import dataclass
from email.parser import Parser
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urldefrag, urljoin

import httpx
from packaging.utils import InvalidWheelFilename, parse_wheel_filename
from packaging.version import Version

from pyxis_harness import BUNDLE_GROUP, package_toml

LIMITS: dict[str, Any] = package_toml(__file__)["index"]
SHA256 = re.compile(r"sha256=([0-9a-f]{64})")


class MarketError(RuntimeError):
    """An index that cannot be read as a market source; the message is shown to the user."""


@dataclass(frozen=True)
class File:
    """A file of a project page: its name, absolute URL and the SHA-256 the index states for it."""

    filename: str
    url: str
    sha256: str | None


class _Links(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[tuple[str, str]] = []
        self._href: str | None = None
        self._text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            self._href, self._text = dict(attrs).get("href"), []

    def handle_data(self, data: str) -> None:
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._href is not None:
            self.links.append((self._href, "".join(self._text).strip()))
            self._href = None


def parse_links(html: str) -> list[tuple[str, str]]:
    """``(href, text)`` of every anchor of a simple-index page (PEP 503)."""
    parser = _Links()
    parser.feed(html)
    return parser.links


def credentials(name: str) -> httpx.BasicAuth | None:
    """
    Basic credentials of the index ``name``, read where uv reads them: ``UV_INDEX_<NAME>_USERNAME`` and
    ``UV_INDEX_<NAME>_PASSWORD`` (``<NAME>``: upper case, other characters as ``_``).
    """
    key = re.sub(r"[^A-Z0-9]", "_", name.upper())
    user, password = os.environ.get(f"UV_INDEX_{key}_USERNAME"), os.environ.get(f"UV_INDEX_{key}_PASSWORD")
    return httpx.BasicAuth(user, password or "") if user else None


def latest_wheels(files: list[File]) -> list[tuple[Version, File]]:
    """One wheel per version of a project page, newest version first; other files are left out."""
    by_version: dict[Version, File] = {}
    for file in files:
        try:
            _, version, _, _ = parse_wheel_filename(file.filename)
        except InvalidWheelFilename:
            continue
        by_version.setdefault(version, file)
    return sorted(by_version.items(), key=lambda item: item[0], reverse=True)


def describe_wheel(data: bytes) -> dict[str, Any]:
    """
    What a wheel says about itself.

    | key                                                              | from                                  |
    |------------------------------------------------------------------|---------------------------------------|
    | `name`, `version`, `summary`, `homepage`, `author`, `requires`   | the headers of ``METADATA``           |
    | `license`, `keywords`, `requires_python`                         | the same                              |
    | `description`                                                    | the body of ``METADATA``: the readme, |
    |                                                                  | cut at ``MAX_DESCRIPTION`` characters |
    | `bundles`                                                        | its ``pyxis_harness.bundles`` entry   |
    |                                                                  | points, by name                       |
    """
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = archive.namelist()
        info = next((name for name in names if name.endswith(".dist-info/METADATA")), None)
        if info is None:
            raise MarketError("a wheel without METADATA")
        meta = Parser().parsestr(archive.read(info).decode("utf-8", "replace"))
        entry_points = info.replace("METADATA", "entry_points.txt")
        parser = configparser.ConfigParser(delimiters=("=",), interpolation=None)
        parser.optionxform = lambda optionstr: optionstr  # names keep their case
        if entry_points in names:
            parser.read_string(archive.read(entry_points).decode("utf-8", "replace"))
    urls = dict(item.split(",", 1) for item in meta.get_all("Project-URL") or [] if "," in item)
    homepage = meta.get("Home-page") or next(
        (url.strip() for label, url in urls.items() if "home" in label.lower()), None
    )
    body = meta.get_payload()
    keywords = re.split(r"[,\s]+", (meta.get("Keywords") or "").strip())
    return {
        "name": meta["Name"],
        "version": meta["Version"],
        "summary": meta.get("Summary") or "",
        "homepage": homepage,
        "author": meta.get("Author") or (meta.get("Author-email") or "").split("<")[0].strip() or None,
        "license": meta.get("License-Expression") or next(iter((meta.get("License") or "").strip().splitlines()), None),
        "keywords": [word for word in keywords if word],
        "requires_python": meta.get("Requires-Python"),
        "description": (body if isinstance(body, str) else "").strip()[: LIMITS["MAX_DESCRIPTION"]],
        "requires": list(meta.get_all("Requires-Dist") or []),
        "bundles": list(parser[BUNDLE_GROUP]) if parser.has_section(BUNDLE_GROUP) else [],
    }


class Index:
    """
    A simple index (PEP 503) read as a market source.

    | request                  | answer read as                                                         |
    |--------------------------|------------------------------------------------------------------------|
    | ``<url>/``               | the projects the index hosts                                           |
    | ``<url>/<project>/``     | 200: the project's files; a redirect or 404: the index does not host it |
    | a wheel                  | its bytes; checked against the SHA-256 of its link                     |

    Redirects are not followed: an index that forwards unknown projects to PyPI hosts only what it lists.
    """

    def __init__(self, name: str, url: str, *, transport: Any = None) -> None:
        self.name = name
        self.url = url if url.endswith("/") else url + "/"
        self.transport = transport

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            timeout=LIMITS["TIMEOUT"],
            follow_redirects=False,
            auth=credentials(self.name),
            headers={"accept": "text/html", "user-agent": "pyxis-harness-market"},
            transport=self.transport,
            trust_env=False,
        )

    async def projects(self, client: httpx.AsyncClient) -> list[str]:
        try:
            response = await client.get(self.url)
        except httpx.HTTPError as exc:
            raise MarketError(f"{self.url} is not reachable: {type(exc).__name__}: {exc}") from None
        if response.status_code != 200:
            raise MarketError(f"{self.url} answered {response.status_code}")
        names = [text for _, text in parse_links(response.text) if text]
        if len(names) > LIMITS["MAX_PROJECTS"]:
            raise MarketError(
                f"{self.url} lists {len(names)} projects; a market source is an index of plugins "
                f"(at most {LIMITS['MAX_PROJECTS']})"
            )
        return names

    async def files(self, client: httpx.AsyncClient, project: str) -> list[File]:
        page = urljoin(self.url, f"{project}/")
        response = await client.get(page)
        if response.status_code != 200:
            return []
        files = []
        for href, text in parse_links(response.text):
            url, fragment = urldefrag(urljoin(page, href))
            digest = SHA256.search(fragment)
            files.append(
                File(filename=text or url.rsplit("/", 1)[-1], url=url, sha256=digest.group(1) if digest else None)
            )
        return files

    async def wheel(self, client: httpx.AsyncClient, file: File) -> bytes:
        response = await client.get(file.url, follow_redirects=True)
        if response.status_code != 200:
            raise MarketError(f"{file.url} answered {response.status_code}")
        if len(response.content) > LIMITS["MAX_WHEEL_BYTES"]:
            raise MarketError(f"{file.filename} is larger than {LIMITS['MAX_WHEEL_BYTES']} bytes")
        if file.sha256 and hashlib.sha256(response.content).hexdigest() != file.sha256:
            raise MarketError(f"{file.filename} does not have the SHA-256 its link states")
        return response.content
