from __future__ import annotations

import html
import re
from collections.abc import Iterable, Mapping
from typing import Any

# What travels with a user's message, appended to the text they typed:
#
#     <attached-KIND name="value" …>
#     body
#     </attached-KIND>
PATTERN = re.compile(
    r"\n*<attached-(?P<kind>[a-z][a-z0-9-]*)\b(?P<attributes>[^>]*)>(?P<body>.*?)</attached-(?P=kind)>", re.DOTALL
)
ATTRIBUTE = re.compile(r'([a-z][a-z0-9-]*)="([^"]*)"')
PREVIEW_CHARS = 80


def block(kind: str, attributes: Mapping[str, Any], body: str = "") -> str:
    """
    One attachment.

    | part       | written as                                                                   |
    |------------|------------------------------------------------------------------------------|
    | attribute  | `name="value"`, HTML-escaped; ``True`` as `true`; ``None`` and ``False`` left out |
    | body       | between the tags, on lines of its own; `</attached-` inside it as `<\\/attached-` |
    | empty body | the tags follow each other                                                    |
    """
    rendered = "".join(
        f' {name}="{html.escape("true" if value is True else str(value))}"'
        for name, value in attributes.items()
        if value is not None and value is not False
    )
    if not body:
        return f"<attached-{kind}{rendered}></attached-{kind}>"
    return f"<attached-{kind}{rendered}>\n{body.replace('</attached-', '<\\/attached-')}\n</attached-{kind}>"


def append(text: str, blocks: Iterable[str]) -> str:
    """The typed text with attachments after it; the text itself when there are none."""
    blocks = list(blocks)
    return text.rstrip() + "\n\n" + "\n\n".join(blocks) if blocks else text


def strip(content: str) -> str:
    """The text the user typed: a message's content without its attachments."""
    return PATTERN.sub("", content or "").rstrip()


def describe(content: Any) -> tuple[str, list[dict[str, Any]]]:
    """
    ``(typed text, attachments)`` of a message's content.

    | key of an attachment | value                                                        |
    |----------------------|--------------------------------------------------------------|
    | `kind`               | `file`, `directory`, `selection`, `edit`, …                  |
    | its attribute names  | the attribute values                                         |
    | `preview`            | the first ``PREVIEW_CHARS`` characters of the body, white space folded |
    | `rows`               | lines of the body that are not blank                         |
    """
    found = []
    for match in PATTERN.finditer(content or ""):
        body = match.group("body").replace("<\\/attached-", "</attached-")
        found.append(
            {
                **{name: html.unescape(value) for name, value in ATTRIBUTE.findall(match.group("attributes"))},
                "kind": match.group("kind"),
                "preview": " ".join(body.split())[:PREVIEW_CHARS],
                "rows": sum(1 for line in body.splitlines() if line.strip()),
            }
        )
    return strip(content), found
