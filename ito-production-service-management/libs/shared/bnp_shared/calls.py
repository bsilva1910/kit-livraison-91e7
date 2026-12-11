"""The calls of the connectors, as they tell them: the interface between a connector and whatever records its calls.

A connector wraps each call in watch(); the application installs one recorder at start-up (install()), the one of
monitoring (its table in the database of the application) or any other object with the same record() method, a
supervision tool of the company for example. Without a recorder, nothing is written and nothing changes.

Nothing here but the standard library: a connector carries only this module, interfaces and masking with it,
wherever it goes.
"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Iterator, Optional, Protocol

LOGGER = logging.getLogger("bnp_shared.monitoring")  # the technical journal of the application catches it


class Recorder(Protocol):
    """What records the calls. message never holds a secret once the connector has hidden it; a recorder that cannot
    write must log it and return: the call it watches always goes on."""

    def record(
        self, connector: str, target: str, ok: bool, duration_ms: int, rows: Optional[int] = None, reference: str = "", message: str = ""
    ) -> None: ...


@dataclass
class Call:
    """What a connector tells about the call it is making: the rows it brought back, when it knows them."""

    rows: Optional[int] = None


_RECORDER: Optional[Recorder] = None


def install(recorder: Optional[Recorder]) -> None:
    """The recorder the connectors write to; None stops the recording (the tests, a command that must not write)."""
    global _RECORDER  # noqa: PLW0603 - one recorder per process, installed at start-up
    _RECORDER = recorder


def installed() -> Optional[Recorder]:
    return _RECORDER


_QUIET = threading.local()  # inside unrecorded(): the calls of this thread are not recorded


@contextmanager
def unrecorded() -> Iterator[None]:
    """The calls made in this block, by this thread, are not recorded: what a recorder that writes through a connector
    wraps its own write in, so that recording a call never records itself again (0.20.0)."""
    before = getattr(_QUIET, "on", False)
    _QUIET.on = True
    try:
        yield
    finally:
        _QUIET.on = before


def reference() -> str:
    """The few characters shown to the person and written beside the trace (the shape of logs.reference())."""
    return uuid.uuid4().hex[:6].upper()


@contextmanager
def watch(connector: str, target: str, record: bool = True) -> Iterator[Call]:
    """Around one call of a connector: times it and records it; a failure gets a reference written with its trace in
    the technical journal, then goes on to the caller unchanged. An error that has a reference attribute (the errors of
    interfaces) carries it, so that the screen shows the same reference as the journal and the monitoring (0.20.0:
    with or without a recorder). record=False: the reference and the trace only, nothing recorded (the database of the
    application itself, whose every query would otherwise become a write of the monitoring). An exception whose class
    says refusal = True (nobody declared, no right) is the answer of the application raised inside the block, not a
    failure of the connector: neither an error nor a trace, the call is a good one (0.33.0)."""
    record = record and not getattr(_QUIET, "on", False)
    call = Call()
    start = time.perf_counter()
    try:
        yield call
    except Exception as exc:
        if getattr(type(exc), "refusal", False) is True:
            if record:
                _write(connector, target, True, start, call.rows, "", "")
            raise
        mark = str(getattr(exc, "reference", "") or "") or reference()
        if hasattr(exc, "reference"):
            exc.reference = mark
        LOGGER.error("%s %s - reference %s - %s: %s", connector, target, mark, type(exc).__name__, exc, exc_info=exc)
        if record:
            _write(connector, target, False, start, call.rows, mark, "%s: %s" % (type(exc).__name__, exc))
        raise
    if record:
        _write(connector, target, True, start, call.rows, "", "")


def _write(connector: str, target: str, ok: bool, start: float, rows: Optional[int], mark: str, message: str) -> None:
    if _RECORDER is not None:
        _RECORDER.record(connector, target, ok, int((time.perf_counter() - start) * 1000), rows, mark, message)
