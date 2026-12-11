"""The time of each answer, said to the browser (lot 89, AUDIT_PERFORMANCE.md): a Server-Timing header with the time of
the server, the time spent in the base and the number of statements sent, for this request only. The tab Network of the
browser shows it (Timing): on a workstation of the bank, it says whether a slow page is the server or the browser.

Counted for the request alone, whatever runs at the same time: a ContextVar set by the middleware, which Starlette copies
into the task of the route and into its pool of threads (the routes of the screens are plain def); the object it holds is
the same, so what the route adds is read by the middleware. bnp_shared.queries counts every thread: it is for the tests.
A COPY (a load) is not counted: no page sends one."""

from __future__ import annotations

import time
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Callable, Optional

import psycopg


@dataclass
class Spent:
    statements: int = 0
    base: float = 0.0  # seconds


_SPENT: ContextVar[Optional[Spent]] = ContextVar("psm_timing_spent", default=None)
_installed = [False]


def install() -> None:
    """Every statement psycopg sends timed (lot 80: the contract of bnp-shared on psycopg, no SQLAlchemy), once for the
    process; counted only inside a request the middleware follows."""
    if _installed[0]:
        return
    _installed[0] = True
    for name in ("execute", "executemany"):
        setattr(psycopg.Cursor, name, _timed(getattr(psycopg.Cursor, name)))


def _timed(original: Callable[..., Any]) -> Callable[..., Any]:
    def run(self: Any, *args: Any, **kwargs: Any) -> Any:
        spent = _SPENT.get()
        if spent is None:
            return original(self, *args, **kwargs)
        started = time.perf_counter()
        try:
            return original(self, *args, **kwargs)
        finally:
            spent.base += time.perf_counter() - started
            spent.statements += 1

    return run


def begin() -> Spent:
    """What this request spends from now on."""
    spent = Spent()
    _SPENT.set(spent)
    return spent


def header(spent: Spent, seconds: float) -> str:
    """Server-Timing: app (the whole answer of the server) and db (the base, with the number of statements)."""
    return 'app;dur=%.1f;desc="Server", db;dur=%.1f;desc="%d statements"' % (seconds * 1000, spent.base * 1000, spent.statements)
