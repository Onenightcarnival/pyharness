from __future__ import annotations

import base64
import mimetypes
import os
import re
from pathlib import Path

DEFAULT_KEY = "_"  # the default workspace
MAX_BYTES = 50 * 1024 * 1024  # a file served to a preview
STAMP_FILES = 4000  # files walked for a stamp
SKIPPED = {".git", "node_modules", "__pycache__", ".venv"}
SANDBOX = "allow-scripts allow-popups allow-popups-to-escape-sandbox"
KEY = re.compile(r"[A-Za-z0-9_-]{2,}")

# Runs inside a previewed document, whose frame cannot be read from outside.
# | part     | effect                                                                 |
# |----------|------------------------------------------------------------------------|
# | `shown`  | tells the page that holds the frame that the document was loaded       |
# | scroll   | keeps the scroll position across reloads, in `window.name`             |
CLIENT = (
    b"<script>(()=>{try{if(parent!==window)parent.postMessage({pyxisPreview:'shown'},'*');"
    b"const k='pyh-scroll:';const n=window.name||'';"
    b"if(n.startsWith(k)){const m=n.slice(k.length).split(',');"
    b"addEventListener('load',()=>scrollTo(+m[0]||0,+m[1]||0));}"
    b"let t;addEventListener('scroll',()=>{clearTimeout(t);"
    b"t=setTimeout(()=>{window.name=k+scrollX+','+scrollY;},100);},{passive:true});}catch(e){}})();</script>"
)


def root_key(root: str | None) -> str:
    """Path segment that stands for a workspace root in a preview URL."""
    if not root:
        return DEFAULT_KEY
    return base64.urlsafe_b64encode(root.encode()).decode().rstrip("=")


def root_of(key: str) -> str | None:
    """Workspace root of a preview URL's key; ``None`` for the default workspace. Raises ``ValueError``."""
    if key == DEFAULT_KEY:
        return None
    try:
        if not KEY.fullmatch(key):
            raise ValueError
        return base64.urlsafe_b64decode(key + "=" * (-len(key) % 4)).decode()
    except (ValueError, UnicodeDecodeError):
        raise ValueError("not a workspace key") from None


def policy(base: str) -> str:
    """
    Content-Security-Policy of a previewed file.

    | directive                | effect                                                                    |
    |--------------------------|---------------------------------------------------------------------------|
    | `sandbox`                | an origin of its own: no access to the harness page, its storage, cookies |
    | sources                  | the workspace under ``base``, `https:`, `data:`, `blob:`, inline          |
    | everything else, forms   | blocked: a document cannot call the harness API                           |
    """
    remote = f"https: {base}"
    return "; ".join(
        [
            f"sandbox {SANDBOX}",
            "default-src 'none'",
            f"script-src 'unsafe-inline' 'unsafe-eval' blob: {remote}",
            f"style-src 'unsafe-inline' {remote}",
            f"img-src data: blob: {remote}",
            f"font-src data: {remote}",
            f"media-src data: blob: {remote}",
            f"connect-src data: blob: {remote}",
            f"frame-src {remote}",
            "worker-src blob:",
            "form-action 'none'",
            "base-uri 'none'",
        ]
    )


def media_type(path: Path) -> str:
    guessed = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    return (
        f"{guessed}; charset=utf-8"
        if guessed.startswith("text/") or guessed.endswith(("json", "javascript"))
        else guessed
    )


def stamp(directory: Path) -> str:
    """Changes when a file under ``directory`` is written, added or removed (the first ``STAMP_FILES`` files)."""
    newest, count = 0, 0
    for current, dirs, files in os.walk(directory):
        dirs[:] = sorted(d for d in dirs if d not in SKIPPED)
        for name in sorted(files):
            try:
                newest = max(newest, (Path(current) / name).stat().st_mtime_ns)
            except OSError:
                continue
            count += 1
            if count >= STAMP_FILES:
                return f"{newest:x}-{count}"
    return f"{newest:x}-{count}"


def document(data: bytes) -> bytes:
    """An HTML document with ``CLIENT`` before ``</body>`` (at the end without one)."""
    at = data.lower().rfind(b"</body>")
    return data + CLIENT if at < 0 else data[:at] + CLIENT + data[at:]
