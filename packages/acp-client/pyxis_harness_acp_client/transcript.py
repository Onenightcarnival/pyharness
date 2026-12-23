from __future__ import annotations

import uuid
from typing import Any

from pyxis_harness_sessions import attachments

RESULT_CHARS = 4000  # a tool result as the transcript keeps it


def text_of(content: Any) -> str:
    """Text of an ACP content block, or of a list of tool-call content items."""
    if content is None:
        return ""
    if isinstance(content, list):
        return "\n".join(part for part in map(text_of, content) if part)
    inner = getattr(content, "content", None)  # a tool-call content item wraps a block
    if inner is not None:
        return text_of(inner)
    text = getattr(content, "text", None)
    return text if isinstance(text, str) else ""


def events_of(update: Any, names: dict[str, str]) -> list[dict[str, Any]]:
    """
    The run events of one ``session/update``.

    | update                              | run event                                                    |
    |-------------------------------------|--------------------------------------------------------------|
    | `agent_message_chunk`               | `token`                                                      |
    | `agent_thought_chunk`               | `reasoning`                                                  |
    | `tool_call`                         | `tool_call`: `id`, `name` (the call's title), `args`         |
    | `tool_call_update`, completed or failed | `tool_result`: `id`, `name`, `status`, `content`         |
    | any other                           | none                                                         |

    ``names``: title by tool call id, kept from the call to its result.
    """
    kind = getattr(update, "session_update", None)
    if kind in ("agent_message_chunk", "agent_thought_chunk"):
        text = text_of(update.content)
        return [{"type": "token" if kind == "agent_message_chunk" else "reasoning", "text": text}] if text else []
    if kind == "tool_call":
        names[update.tool_call_id] = update.title
        args = update.raw_input if isinstance(update.raw_input, dict) else {}
        return [{"type": "tool_call", "id": update.tool_call_id, "name": update.title, "args": args}]
    if kind == "tool_call_update" and update.status in ("completed", "failed"):
        return [
            {
                "type": "tool_result",
                "id": update.tool_call_id,
                "name": names.pop(update.tool_call_id, update.title or ""),
                "status": "success" if update.status == "completed" else "error",
                "content": text_of(update.content)[:RESULT_CHARS],
            }
        ]
    return []


class Transcript:
    """
    The messages of one run, built from what was sent and from the run's events, in the shape
    ``serialize_message`` gives a stored message.

    | call                     | message                                                              |
    |--------------------------|----------------------------------------------------------------------|
    | `human(content, images)` | the user's message                                                   |
    | `observe(event)`         | `token`, `reasoning`, `tool_call`: the assistant message in the making |
    | `observe(event)`         | `tool_result`: a tool message; the assistant message is complete     |
    """

    def __init__(self) -> None:
        self.messages: list[dict[str, Any]] = []
        self._open: dict[str, Any] | None = None

    def human(self, content: str, images: list[str] | None = None, marker: dict[str, Any] | None = None) -> None:
        typed, attached = attachments.describe(content)
        message = {"id": uuid.uuid4().hex, "role": "human", "content": content, "text": typed, "attachments": attached}
        self.messages.append(
            {**message, **({"images": images} if images else {}), **({"harness": marker} if marker else {})}
        )
        self._open = None

    def _assistant(self) -> dict[str, Any]:
        if self._open is None:
            self._open = {"id": uuid.uuid4().hex, "role": "ai", "content": ""}
            self.messages.append(self._open)
        return self._open

    def observe(self, event: dict[str, Any]) -> None:
        kind = event.get("type")
        if kind == "token":
            self._assistant()["content"] += event["text"]
        elif kind == "reasoning":
            message = self._assistant()
            message["reasoning"] = message.get("reasoning", "") + event["text"]
        elif kind == "tool_call":
            call = {"id": event["id"], "name": event["name"], "args": event.get("args") or {}}
            self._assistant().setdefault("tool_calls", []).append(call)
        elif kind == "tool_result":
            result = {"id": uuid.uuid4().hex, "role": "tool", "content": event.get("content") or ""}
            self.messages.append(
                {**result, "tool_call_id": event["id"], "name": event.get("name"), "status": event.get("status")}
            )
            self._open = None
