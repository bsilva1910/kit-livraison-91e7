"""Calling another application with the shared monitoring token: a redirect never takes the token to another server.
The default opener of urllib copies every header to wherever the answer sends it (audit of 02/12/2026)."""

from __future__ import annotations

import time
import urllib.parse
import urllib.request
from typing import Any, List, Optional, Tuple

MOST = 5_000_000  # bytes of one answer: the logs of an application are the longest, some 600 000
PORTS = {"http": 80, "https": 443}


def _place(url: str) -> Tuple[str, str, int]:
    parts = urllib.parse.urlsplit(url)
    return parts.scheme, (parts.hostname or "").lower(), parts.port or PORTS.get(parts.scheme, 0)


def same_server(before: str, after: str) -> bool:
    """The same server: scheme, host and port, or its http address sent to its https one."""
    try:
        old, new = _place(before), _place(after)
    except ValueError:  # a port that is not one
        return False
    return old == new or (old[1] == new[1] and old[0] == "http" and old[2] == 80 and new[0] == "https" and new[2] == 443)


class _NoTokenElsewhere(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Optional[urllib.request.Request]:
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None and not same_server(req.full_url, newurl):
            for kept in [k for k in new.headers if k.lower() != "accept"]:
                new.remove_header(kept)
        return new


def urlopen(request: urllib.request.Request, timeout: float) -> Any:
    """urllib.request.urlopen (the proxies of the moment included), without the headers of the call on another server."""
    return urllib.request.build_opener(_NoTokenElsewhere).open(request, timeout=timeout)


def body(answer: Any, most: int = MOST, seconds: float = 10.0) -> bytes:
    """The whole answer, no more than most bytes and seconds: the timeout of a socket bounds each read, not their sum,
    so an application that answers byte by byte held its reader for ever (audit of 02/12/2026)."""
    end = time.monotonic() + seconds
    parts: List[bytes] = []
    size = 0
    while True:
        part = answer.read1(65536)
        if not part:
            return b"".join(parts)
        size += len(part)
        if size > most:
            raise OSError("the answer is longer than %d bytes" % most)
        if time.monotonic() > end:
            raise TimeoutError("the answer took more than %d seconds" % seconds)
        parts.append(part)
