from __future__ import annotations

import base64
import re
from collections.abc import Callable
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import unquote, urlsplit

from pyxis_harness import package_toml

from .render import media_type, workspace_file

LIMITS: dict[str, Any] = package_toml(__file__)["standalone"]

LINK = re.compile(r"<link\b[^>]*>", re.IGNORECASE)
SCRIPT = re.compile(r"<script\b([^>]*)>\s*</script>", re.IGNORECASE)
STYLE = re.compile(r"(<style\b[^>]*>)(.*?)(</style>)", re.IGNORECASE | re.DOTALL)
SOURCE = re.compile(
    r"""(<(?:img|source|video|audio|input)\b[^>]*?\b(?:src|poster)\s*=\s*)(["'])(.*?)\2""", re.IGNORECASE
)
CSS_URL = re.compile(r"""url\(\s*(["']?)(.*?)\1\s*\)""", re.IGNORECASE)
REMOTE = re.compile(r"^(?:[a-z][a-z0-9+.-]*:|//|#)", re.IGNORECASE)


def _attribute(tag: str, name: str) -> str | None:
    found = re.search(rf"""\b{name}\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))""", tag, re.IGNORECASE)
    return next((group for group in found.groups() if group is not None), None) if found else None


def single_file(workspace: Any, virtual: str) -> bytes:
    """
    An HTML document of the workspace with the workspace files it links written into it.

    | link                                                    | becomes                                    |
    |---------------------------------------------------------|--------------------------------------------|
    | `<link rel="stylesheet" href>`                          | `<style>`, its own `url(…)` as data URLs   |
    | `<script src></script>`                                 | the script, inline                         |
    | `src`, `poster` of `img`, `source`, `video`, `audio`    | a data URL                                 |
    | `<link rel="icon" href>`                                | a data URL                                 |
    | `url(…)` in a `<style>`                                 | a data URL                                 |
    | a remote address, a missing file, one over the limit    | itself                                     |
    """

    def read(reference: str, folder: PurePosixPath) -> tuple[Path, bytes] | None:
        if not reference or REMOTE.match(reference):
            return None
        target = unquote(urlsplit(reference).path)
        file = workspace_file(workspace, str(folder / target) if not target.startswith("/") else target)
        if file is None or file.stat().st_size > LIMITS["MAX_ASSET_BYTES"]:
            return None
        return file, file.read_bytes()

    def data_url(reference: str, folder: PurePosixPath) -> str | None:
        found = read(reference, folder)
        if found is None:
            return None
        return f"data:{media_type(found[0]).split(';')[0]};base64,{base64.b64encode(found[1]).decode()}"

    def stylesheet(text: str, folder: PurePosixPath) -> str:
        return CSS_URL.sub(lambda m: f'url("{data_url(m.group(2), folder) or m.group(2)}")', text)

    home = PurePosixPath(virtual).parent
    document = workspace_file(workspace, virtual)
    assert document is not None
    html = document.read_text(encoding="utf-8", errors="replace")

    def link(match: re.Match[str]) -> str:
        tag = match.group(0)
        relation, reference = (_attribute(tag, "rel") or "").lower(), _attribute(tag, "href") or ""
        if "stylesheet" in relation:
            found = read(reference, home)
            if found is None:
                return tag
            folder = (home / unquote(urlsplit(reference).path)).parent
            media = _attribute(tag, "media")
            css = stylesheet(found[1].decode("utf-8", errors="replace"), folder).replace("</style", "<\\/style")
            return f"<style{f' media="{media}"' if media else ''}>\n{css}\n</style>"
        if "icon" in relation:
            url = data_url(reference, home)
            return tag.replace(reference, url) if url else tag
        return tag

    def script(match: re.Match[str]) -> str:
        attributes = match.group(1)
        found = read(_attribute(attributes, "src") or "", home)
        if found is None:
            return match.group(0)
        kept = re.sub(r"""\s*\bsrc\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)""", "", attributes, flags=re.IGNORECASE)
        code = found[1].decode("utf-8", errors="replace").replace("</script", "<\\/script")
        return f"<script{kept}>\n{code}\n</script>"

    def source(match: re.Match[str]) -> str:
        url = data_url(match.group(3), home)
        return f"{match.group(1)}{match.group(2)}{url}{match.group(2)}" if url else match.group(0)

    steps: list[tuple[re.Pattern[str], Callable[[re.Match[str]], str]]] = [
        (STYLE, lambda m: m.group(1) + stylesheet(m.group(2), home) + m.group(3)),
        (LINK, link),
        (SCRIPT, script),
        (SOURCE, source),
    ]
    for pattern, replace in steps:
        html = pattern.sub(replace, html)
    return html.encode("utf-8")
