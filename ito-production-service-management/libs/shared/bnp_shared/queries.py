"""Count the statements a piece of code sends to its database, and say when that number grows with the data (0.24.0).

Bruno, 26/11/2026: the pages of TPRM Platform took seven to ten seconds at the bank, about 6 800 statements for one
page, one or more for each contract read in a loop. The fictive data of the tests (five lines) never showed it: "ça
devrait être performant de base vu le faible volume de données". A test of each application now opens its main pages
with few lines, then with many more, and counts the statements of each: a number that grows with the data is a read in
a loop, and the test says which statement grew.

    with queries.counted() as few:
        client.get("/contracts")
    ... ten times more contracts ...
    with queries.counted() as many:
        client.get("/contracts")
    queries.assert_flat(few, many)

Counted: what psycopg sends (bnp_shared.postgres, the library of the bank, or SQLAlchemy on psycopg), and what
SQLAlchemy sends on any other driver (SQLite in the tests of an application that has it). An application on the contract
alone never loads SQLAlchemy, here neither. Every thread is counted while
a block is open (the test client of FastAPI runs the application in a thread of its own). Nothing is counted outside a
block, and nothing is changed for the code that runs."""

from __future__ import annotations

import re
import sys
import threading
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

_LOCK = threading.RLock()
_OPEN: List[Count] = []
_SAVED: Dict[Any, Callable[..., Any]] = {}  # (class, name) -> the method of psycopg replaced while a block is open
SLACK = 2  # statements a page may add with ten times more data (a page of results, a second page of a pager)


@dataclass
class Count:
    """The statements sent while the block was open: their number, and each one written once with its count."""

    statements: Counter[str] = field(default_factory=Counter)

    @property
    def total(self) -> int:
        return sum(self.statements.values())


def shape(statement: Any) -> str:
    """A statement without its line breaks and its spaces in excess, cut at 200 characters: the same query read for
    two contracts is the same text, its values being apart."""
    return re.sub(r"\s+", " ", str(statement)).strip()[:200]


def _note(statement: Any) -> None:
    with _LOCK:
        for count in _OPEN:
            count.statements[shape(statement)] += 1


def _counting(original: Callable[..., Any]) -> Callable[..., Any]:
    def execute(self: Any, query: Any, *args: Any, **kwargs: Any) -> Any:
        _note(query)
        return original(self, query, *args, **kwargs)

    return execute


def _psycopg_classes() -> List[Any]:
    try:
        import psycopg
    except ImportError:  # an application without PostgreSQL: SQLAlchemy alone is counted
        return []
    return [c for c in (getattr(psycopg, "Cursor", None), getattr(psycopg, "ServerCursor", None)) if c is not None]


def _sqlalchemy_statement(conn: Any, cursor: Any, statement: Any, parameters: Any, context: Any, executemany: bool) -> None:
    if getattr(getattr(conn, "dialect", None), "driver", "") != "psycopg":  # psycopg is counted by itself
        _note(statement)


def _engines() -> Optional[Tuple[Any, Any]]:
    """(event, Engine) of SQLAlchemy when the application has loaded it; None for an application on the contract alone,
    which never loads it (0.20.0): it has no engine to count."""
    if "sqlalchemy.engine" not in sys.modules:
        return None
    from sqlalchemy import event
    from sqlalchemy.engine import Engine

    return event, Engine


def _start() -> None:
    for cls in _psycopg_classes():
        for name in ("execute", "executemany"):
            if name in vars(cls):
                _SAVED[(cls, name)] = vars(cls)[name]
                setattr(cls, name, _counting(vars(cls)[name]))
    found = _engines()
    if found is not None:
        event, engine = found
        event.listen(engine, "before_cursor_execute", _sqlalchemy_statement)
        _SAVED[("sqlalchemy", "listen")] = lambda: event.remove(engine, "before_cursor_execute", _sqlalchemy_statement)


def _stop() -> None:
    forget = _SAVED.pop(("sqlalchemy", "listen"), None)
    if forget is not None:
        forget()
    for (cls, name), method in _SAVED.items():
        setattr(cls, name, method)
    _SAVED.clear()


@contextmanager
def counted() -> Iterator[Count]:
    """The statements sent to the database until the block ends, by every thread. Blocks may be nested: each counts."""
    count = Count()
    with _LOCK:
        if not _OPEN:
            _start()
        _OPEN.append(count)
    try:
        yield count
    finally:
        with _LOCK:
            _OPEN.remove(count)
            if not _OPEN:
                _stop()


def grown(few: Count, many: Count, slack: int = SLACK) -> List[str]:
    """The statements sent more often with more data, the worst first, each with its two numbers: empty when the
    whole number did not grow by more than `slack`."""
    if many.total - few.total <= slack:
        return []
    found = [(n - few.statements.get(s, 0), s, few.statements.get(s, 0), n) for s, n in many.statements.items()]
    return ["%d -> %d  %s" % (before, after, s) for more, s, before, after in sorted(found, key=lambda x: (-x[0], x[1])) if more > 0]


def assert_flat(few: Count, many: Count, slack: int = SLACK, what: Optional[str] = None) -> None:
    """Fails when the statements grow with the data: a read in a loop (the message names the statements that grew)."""
    lines = grown(few, many, slack)
    if lines:
        head = "%s: %d statements with few lines, %d with many" % (what or "The page", few.total, many.total)
        raise AssertionError("\n".join([head + " (a read in a loop?)"] + lines[:10]))
