from __future__ import annotations

import html
import os
import tempfile
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
RAW = {"script", "style"}  # elements whose content is not text of the page


class EditError(ValueError):
    """An edit that cannot be made; the message is shown to the user."""


def version(real: Path) -> str:
    """Changes when the file is written: its modification time and size."""
    stat = real.stat()
    return f"{stat.st_mtime_ns:x}-{stat.st_size:x}"


def write_text(real: Path, text: str, expected: str | None = None) -> str:
    """
    Replace the text of an existing file; returns its new ``version``.

    | case                                         | outcome                              |
    |----------------------------------------------|--------------------------------------|
    | ``expected`` given, the file's version differs | ``EditError``: written by someone else since |
    | otherwise                                    | written through a temporary file beside it; the file's mode kept |
    """
    if expected is not None and version(real) != expected:
        raise EditError(f"{real.name} was written again since it was read; read it again")
    mode = real.stat().st_mode
    handle, temporary = tempfile.mkstemp(prefix=f".{real.name}.", dir=real.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="") as out:
            out.write(text)
        Path(temporary).chmod(mode & 0o7777)
        Path(temporary).replace(real)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
    return version(real)


@dataclass(frozen=True)
class Run:
    """A run of text of an HTML source: its span, the element it stands in, the text a browser makes of it."""

    start: int
    end: int
    parent: str
    text: str


class _Runs(HTMLParser):
    def __init__(self, source: str) -> None:
        super().__init__(convert_charrefs=False)
        self.source = source
        self.lines = [0]
        for index, char in enumerate(source):
            if char == "\n":
                self.lines.append(index + 1)
        self.open: list[str] = []
        self.began: int | None = None
        self.runs: list[Run] = []
        self.feed(source)
        self.close()
        self._end(len(source))

    def _here(self) -> int:
        line, column = self.getpos()
        return self.lines[line - 1] + column

    def _text(self) -> None:
        if self.began is None:
            self.began = self._here()

    def _end(self, at: int) -> None:
        if self.began is None:
            return
        start, self.began = self.began, None
        parent = self.open[-1] if self.open else ""
        if parent in RAW or at <= start:
            return
        text = html.unescape(self.source[start:at]).replace("\r\n", "\n").replace("\r", "\n")
        self.runs.append(Run(start, at, parent, text))

    def handle_data(self, data: str) -> None:
        self._text()

    def handle_entityref(self, name: str) -> None:
        self._text()

    def handle_charref(self, name: str) -> None:
        self._text()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._end(self._here())
        if tag not in VOID:
            self.open.append(tag)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._end(self._here())

    def handle_endtag(self, tag: str) -> None:
        self._end(self._here())
        if tag in self.open:
            while self.open.pop() != tag:
                pass

    def handle_comment(self, data: str) -> None:
        self._end(self._here())

    def handle_decl(self, decl: str) -> None:
        self._end(self._here())

    def handle_pi(self, data: str) -> None:
        self._end(self._here())

    def unknown_decl(self, data: str) -> None:
        self._end(self._here())


def text_runs(source: str) -> list[Run]:
    """The runs of text of an HTML source, in order: what a browser turns into the text nodes of the page."""
    return _Runs(source).runs


def replace_text(source: str, old: str, new: str, occurrence: int = 0, parent: str | None = None) -> str:
    """
    The source with one run of text replaced.

    | argument     | meaning                                                                         |
    |--------------|---------------------------------------------------------------------------------|
    | `old`        | the text node as the page holds it, its white space included                    |
    | `new`        | the text to stand there; written with `&`, `<`, `>` escaped                     |
    | `parent`     | tag of the element the text node stands in                                      |
    | `occurrence` | which of the page's text nodes with this text and parent, counted from 0        |

    Raises ``EditError`` when the file does not hold the text where the page shows it: a script made it.
    """
    runs = text_runs(source)
    same = [run for run in runs if run.text == old]
    matches = [run for run in same if parent is None or run.parent == parent.lower()]
    if not matches and len(same) == 1:  # an element the browser added stands between the text and its tag
        matches, occurrence = same, 0
    if occurrence >= len(matches) or occurrence < 0:
        raise EditError("the file does not hold this text where the page shows it: a script of the page wrote it")
    run = matches[occurrence]
    written = html.escape(new, quote=False)
    if "\r\n" in source:
        written = written.replace("\r\n", "\n").replace("\n", "\r\n")
    return source[: run.start] + written + source[run.end :]
