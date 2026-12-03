from __future__ import annotations


class HtmlError(RuntimeError):
    """Something that cannot be done with a document; the message is shown to the user and to the agent."""


class NoBrowser(HtmlError):
    """No Chromium-family browser on this machine."""
