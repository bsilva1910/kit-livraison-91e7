"""Everything a service needs besides the work of the transaction: settings, clock and the database of the application.

A service takes the work of the transaction it is part of (Work: it reads and writes), opened once per request by the
screen (ui_web/deps.py: WORK), once per command (jobs.py): everything it does is kept together, or rolled back together
(lot 80, 25/11/2026: PostgreSQL through the contract of bnp-shared in place of SQLAlchemy, as TPRM Platform).

The work is a Unit: the work of the contract (interfaces.Writes), plus what a page keeps of what it read (info, page.py),
forgotten as soon as anything is written. A refused change is undone at once by roll_back(work), as the session of
SQLAlchemy did: every transaction opened here starts with a savepoint, and roll_back goes back to it; the transaction
stays open, so that the screen can still read and answer, and what it writes afterwards (the journal) is kept.
"""

from __future__ import annotations

import threading
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, Iterator, List, Optional, Sequence, Tuple

from bnp_shared import interfaces
from bnp_shared.clock import Clock
from bnp_shared.diagnostics import on_contract
from bnp_shared.sql_store import open_database
from ito_production_service_management.settings import Settings

APP_NAME = "ito_production_service_management"
START = "psm_start"  # the savepoint at the start of every transaction (roll_back)
CHANGES = ("INSERT", "UPDATE", "DELETE", "MERGE", "WITH")  # a read() that may write: INSERT ... RETURNING


WRITES = [0]  # statements of this server that change something (lot 83: services/page.py forgets what pages kept)
_WRITES_LOCK = threading.Lock()


def wrote() -> None:
    with _WRITES_LOCK:
        WRITES[0] += 1


class Unit:
    """The work of one transaction (interfaces.Writes), and what a page keeps of what it read (info). Every write counts
    (written): page.once forgets what it kept when the count moved."""

    def __init__(self, work: interfaces.Writes) -> None:
        self.work = work
        self.info: Dict[str, Any] = {}
        self.written = 0

    def _wrote(self) -> None:
        self.written += 1
        wrote()

    def read(self, query: str, params: interfaces.Params = None, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        words = query.split(None, 1)
        if words and words[0].upper() in CHANGES:
            self._wrote()
        return self.work.read(query, params, limit)

    def read_rows(self, query: str, params: interfaces.Params = None) -> List[Tuple[Any, ...]]:
        """The rows of a read of plain figures as tuples, in the order of the columns of the query (lot 84): unpacked
        where they are read, no name looked up for each of the 100 000 figures of a year. Each column of the query has a
        name of its own (an alias for a computed one): the rows come as dictionaries from the contract."""
        return [tuple(row.values()) for row in self.read(query, params)]

    def execute(self, statement: str, params: interfaces.Params = None) -> int:
        self._wrote()
        return self.work.execute(statement, params)

    def execute_many(self, statement: str, rows: Iterable[interfaces.Params]) -> int:
        self._wrote()
        return self.work.execute_many(statement, rows)

    def load(self, table: str, columns: Sequence[str], rows: Iterable[Sequence[Any]]) -> int:
        self._wrote()
        return self.work.load(table, columns, rows)


Work = Unit


@dataclass
class ServiceContext:
    settings: Settings
    clock: Clock
    database: Optional[interfaces.WritableDatabase] = field(default=None)


def build_database(settings: Settings) -> interfaces.WritableDatabase:
    """The database of ITO Production Service Management (DB_POSTGRES_* or DATABASE_URL, DATABASE_SCHEMA...): opened once, its connections
    kept in a pool. Refused before anything is sent when it is not a PostgreSQL one."""
    if not on_contract(settings):
        raise interfaces.DatabaseError(
            "ITO Production Service Management keeps its data on PostgreSQL only: set DB_POSTGRES_HOST, DB_POSTGRES_PORT, "
            "DB_POSTGRES_DATABASE, "
            "DB_POSTGRES_USER and DB_POSTGRES_PASSWORD (or DATABASE_URL=postgresql://...), its schema in DATABASE_SCHEMA (%s)."
            % (settings.database_schema or "the one of the account"),
            kind="setting",
        )
    return open_database(settings)


def build_context(settings: Settings, database: Optional[interfaces.WritableDatabase] = None) -> ServiceContext:
    return ServiceContext(settings, Clock(settings.today), database)


def database_of(ctx: ServiceContext) -> interfaces.WritableDatabase:
    """The database of the context, opened the first time it is needed (a command that never reads it opens nothing)."""
    if ctx.database is None:
        ctx.database = build_database(ctx.settings)
    return ctx.database


def begin(work: interfaces.Writes) -> Unit:
    """The savepoint roll_back goes back to, set at the start of a transaction."""
    work.execute("SAVEPOINT " + START)
    return Unit(work)


IF_UNDONE = "if_undone"  # in the info of a work: what to undo elsewhere should the transaction not be kept (lot 92)


def if_undone(work: Unit, undo: Callable[[], Any]) -> None:
    """undo() called should this transaction not be kept, or be rolled back by roll_back: a load kept in Data Platform
    (data_platform.loaded) is withdrawn from it when the base does not keep the file."""
    work.info.setdefault(IF_UNDONE, []).append(undo)


def _undo_elsewhere(work: Unit) -> None:
    for undo in work.info.pop(IF_UNDONE, []):
        undo()


def roll_back(work: Unit) -> None:
    """Everything the transaction wrote so far is undone; the transaction goes on (a refused change)."""
    work.execute("ROLLBACK TO SAVEPOINT " + START)
    _undo_elsewhere(work)
    work.info.clear()


@contextmanager
def transaction(database: interfaces.WritableDatabase) -> Iterator[Unit]:
    """One transaction of a command or of a request: kept when the block ends, undone on an error (the commit that
    fails too: what it did elsewhere, if_undone, is undone then)."""
    unit: Optional[Unit] = None
    try:
        with database.transaction() as work:
            unit = begin(work)
            yield unit
    except BaseException:
        if unit is not None:
            _undo_elsewhere(unit)
        raise


@contextmanager
def database_session(ctx: ServiceContext) -> Iterator[Unit]:
    """One transaction on the database of a command."""
    with transaction(database_of(ctx)) as work:
        yield work
