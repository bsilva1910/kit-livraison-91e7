"""The cache of the static files (0.18.1, audit of performance of 26/11/2026): a file of /static/ asked for with the
stamp of the delivery (?v=) is kept by the browser for good, since the next delivery changes the stamp. The rule of
GovCo and HC Monitoring (15/10/2026: nine revalidations a page without it), given to every application by the kit:

    app.add_middleware(bnp_ui.StaticCache)

A plain ASGI middleware: the kit has no dependency at run time (no Starlette here)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, MutableMapping
from typing import Any
from urllib.parse import parse_qs

Scope = MutableMapping[str, Any]
Message = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]

FOREVER = "public, max-age=31536000, immutable"


def stamped(scope: Scope, prefix: str = "/static/") -> bool:
    """A request for a static file whose address carries the stamp of the delivery (?v=...)."""
    if scope.get("type") != "http" or prefix not in str(scope.get("path", "")):
        return False
    query = bytes(scope.get("query_string", b"")).decode("latin-1")
    return any(value for value in parse_qs(query).get("v", []))


class StaticCache:
    """Cache-Control: public, max-age=31536000, immutable on every 200 answer to a stamped static file; anything
    else (a page, a file without ?v=, a 304, a 404) goes through untouched."""

    def __init__(self, app: ASGIApp, prefix: str = "/static/", value: str = FOREVER) -> None:
        self.app = app
        self.prefix = prefix
        self.value = value.encode("latin-1")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if not stamped(scope, self.prefix):
            await self.app(scope, receive, send)
            return

        async def sending(message: Message) -> None:
            if message.get("type") == "http.response.start" and message.get("status") == 200:
                headers = [(k, v) for k, v in message.get("headers", []) if bytes(k).lower() != b"cache-control"]
                message = {**message, "headers": [*headers, (b"cache-control", self.value)]}
            await send(message)

        await self.app(scope, receive, sending)
