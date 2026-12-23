from __future__ import annotations

import asyncio
import json
from typing import Any


class Pipe:
    """
    One end of an in-process link between an ACP client and an ACP agent.

    The ACP connection classes take it as their message transport: ``send``, ``receive`` (``None`` at the end
    of the stream), ``close``. A message crosses as JSON text, as it would on a wire.
    """

    def __init__(self, outbox: asyncio.Queue[str | None], inbox: asyncio.Queue[str | None]) -> None:
        self.outbox = outbox
        self.inbox = inbox
        self.closed = False

    async def send(self, message: dict[str, Any]) -> None:
        if self.closed:
            raise ConnectionError("the link is closed")
        self.outbox.put_nowait(json.dumps(message))

    async def receive(self) -> dict[str, Any] | None:
        text = await self.inbox.get()
        if text is None:
            self.inbox.put_nowait(None)  # the end stays the end for a later read
            return None
        return json.loads(text)

    async def close(self) -> None:
        if not self.closed:
            self.closed = True
            self.outbox.put_nowait(None)
            self.inbox.put_nowait(None)


def pipe() -> tuple[Pipe, Pipe]:
    """Two linked ends: what one sends, the other receives."""
    forth: asyncio.Queue[str | None] = asyncio.Queue()
    back: asyncio.Queue[str | None] = asyncio.Queue()
    return Pipe(forth, back), Pipe(back, forth)
