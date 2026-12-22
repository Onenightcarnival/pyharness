from __future__ import annotations

import ipaddress
from urllib.parse import urlsplit

from fastapi import HTTPException, Request


def _loopback(host: str | None) -> bool:
    if not host:
        return False
    name = host.strip("[]").lower()
    if name == "localhost":
        return True
    try:
        address = ipaddress.ip_address(name)
    except ValueError:
        return False
    return (getattr(address, "ipv4_mapped", None) or address).is_loopback


def _authority(value: str) -> tuple[str | None, str]:
    """``(host, host:port)`` of a ``Host`` header or an origin; ``(None, "")`` when it does not parse."""
    try:
        parts = urlsplit(value if "://" in value else f"http://{value}")
        return parts.hostname, parts.netloc.lower()
    except ValueError:
        return None, ""


def same_origin_loopback(request: Request) -> None:
    """
    Route dependency: the request comes from this machine and from the harness's own page.

    | check                                                      | refuses                                  |
    |------------------------------------------------------------|------------------------------------------|
    | the peer's address is a loopback one                       | other machines                           |
    | the ``Host`` header names a loopback host                  | a foreign name resolving to this machine |
    | ``Sec-Fetch-Site`` is not ``cross-site``                   | another site's page                      |
    | ``Origin``, when sent, has the host of the ``Host`` header | another origin's script                  |
    """
    host, authority = _authority(request.headers.get("host") or "")
    origin = request.headers.get("origin")
    allowed = (
        request.client is not None
        and _loopback(request.client.host)
        and _loopback(host)
        and request.headers.get("sec-fetch-site") != "cross-site"
        and (origin is None or _authority(origin)[1] == authority)
    )
    if not allowed:
        raise HTTPException(403, "requests come from the harness's own page on this machine")
