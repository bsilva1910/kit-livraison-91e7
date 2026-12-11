"""Reading and writing a PostgreSQL database, with psycopg 3: the driver the applications already give
SQLAlchemy for their own database (DATABASE_URL=postgresql+psycopg://...), the same on the workstation and the server.

The connection is written as the application holds it: an address postgresql://user:password@host:5432/database (the
+psycopg of an SQLAlchemy address is accepted) or the words host=... port=... dbname=... user=... password=....
The SQL and the values always travel apart, never one written into the other: %s or %(name)s in the SQL, the values in
params. read() works in a read-only session; a transaction() writes several statements that are kept together if they
all worked, and rolled back together otherwise. The password of the connection never appears in an error.

    rows = postgres.read(connection, "SELECT code, name FROM ref WHERE kind = %s", ["vendor"], target="Referential")
    with postgres.transaction(connection, target="Buffer vendors") as work:
        work.execute("DELETE FROM buffer_vendors")
        work.load("buffer_vendors", ["code", "name"], rows)              # COPY: many rows at once

The database of an application (0.20.0) is a Database kept for its whole life: its own schema (search_path, so that
its SQL names its tables without a schema and never reaches the one of another application), a pool of connections,
so that a screen does not open a connection per query, the longest a statement may run (timeout) and the time from
which a statement is called slow in the technical journal (slow_ms). Inside a transaction, read() sees what it wrote
and gives back the rows of INSERT ... RETURNING.

    database = postgres.Database(settings.database_url, target="Database", schema="vendors_app", pool=5, timeout=30)
    with database.transaction() as work:
        new = work.read("INSERT INTO sources (code) VALUES (%s) RETURNING id", ["S1"])[0]["id"]
    database.close()                                                     # when the application stops

An error says what went wrong in the words of interfaces.DATABASE_ERRORS (kind: duplicate, reference, timeout,
permission...), with the SQLSTATE of PostgreSQL, the table, column and constraint concerned (names, never values), and
the reference of its trace in the technical journal. explain() gives the plan of a query, describe() the tables, keys
and figures of a database (never a value), for a person or a language model.
"""

from __future__ import annotations

import contextlib
import importlib
import json
import logging
import re
import threading
import time
import urllib.parse
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Callable, Dict, Iterable, Iterator, List, Optional, Sequence, Tuple

from bnp_shared import calls, interfaces
from bnp_shared.masking import hide

TIMEOUT = 30  # seconds to reach the server, unless the connection says otherwise (connect_timeout)
WAIT = 30  # seconds a call waits for a connection of a pool that are all taken
POOL_MAX = 100  # connections a pool may keep (DATABASE_POOL); the server's max_connections is shared by all
SLOW_MS = 1000  # a statement that takes longer is written in the technical journal, with its SQL (never its values)
CHECK_AFTER = 30.0  # seconds a connection may wait in a pool and be lent again without a round trip to check it
WAITED_MS = 1000  # a call that waited longer for a connection of a full pool is written in the technical journal
CONFLICT_TRIES = 3  # retried(): a transaction PostgreSQL gave up on (deadlock, serialization) is played at most this often
CONFLICT_PAUSE = 0.2  # seconds before the second try, doubled before each next one
sleep = time.sleep  # how retried() waits (a test sets its own)
DRIVER = "psycopg"
SCHEMES = ("postgresql", "postgres")
PASSWORD = re.compile(r"(?i)\bpassword\s*=\s*(?:'((?:[^'\\]|\\.)*)'|([^\s&;]+))")  # password='a b' or password=ab
NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_$]{0,62}$")  # a table, a column: a name, never SQL
SCHEMA = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")  # lower case: the name PostgreSQL keeps when it is not quoted
CHANGES = ("INSERT", "UPDATE", "DELETE", "MERGE")  # what a statement read() runs may have changed
clock = time.perf_counter  # how a statement is timed (a test sets its own)
monotonic = time.monotonic  # how long a connection waited in its pool (a test sets its own)
LOGGER = logging.getLogger("bnp_shared.postgres")  # the technical journal of the application catches it

# SQLSTATE of PostgreSQL -> kind of interfaces.DATABASE_ERRORS: the exact code first, then its class (two characters)
CODES = {
    "23505": "duplicate",
    "23503": "reference",
    "23502": "required",
    "23514": "invalid",
    "23P01": "duplicate",
    "57014": "timeout",
    "55P03": "timeout",
    "40001": "conflict",
    "40P01": "conflict",
    "25006": "read_only",
    "42501": "permission",
    "42P01": "missing",
    "42703": "missing",
    "42883": "missing",
    "3F000": "missing",
    "42704": "missing",
    "42601": "syntax",
    "57P01": "unreachable",
    "57P02": "unreachable",
    "57P03": "unreachable",
    "53300": "busy",
    "3D000": "missing",
}
CLASSES = {"08": "unreachable", "28": "login", "22": "invalid", "23": "invalid", "42": "syntax", "40": "conflict", "53": "busy"}
KINDS = {"r": "table", "p": "partitioned table", "v": "view", "m": "materialized view", "f": "foreign table"}

Params = interfaces.Params


class PostgresError(interfaces.DatabaseError):
    """The database could not be read or written: connection, rights or SQL. The message never holds the password."""


class DriverMissing(PostgresError):
    """psycopg is not installed: the extra postgres of the application was left out."""

    def __init__(self, message: str = "") -> None:
        super().__init__(message, kind="driver")


def kind_of(code: str) -> str:
    """The kind of interfaces.DATABASE_ERRORS for a SQLSTATE of PostgreSQL."""
    return CODES.get(code) or CLASSES.get(code[:2], "other")


def _failure(what: str, exc: BaseException, secrets: Sequence[str], kind: str = "") -> PostgresError:
    """The error the application receives: what could not be done, the message of the server without any secret, and
    what the server says of it (its SQLSTATE, the table, column and constraint, names only)."""
    code = str(getattr(exc, "sqlstate", "") or "")
    diag = getattr(exc, "diag", None)

    def name(attribute: str) -> str:
        return str(getattr(diag, attribute, "") or "")

    table = ".".join(part for part in (name("schema_name"), name("table_name")) if part)
    return PostgresError(
        "Database not %s: %s" % (what, hide(str(exc), *secrets)),
        kind=kind_of(code) if code else (kind or "other"),
        code=code,
        table=table,
        column=name("column_name"),
        constraint=name("constraint_name"),
    )


# what libpq says when it refuses a connection, before any SQLSTATE: the account or its rights (a wrong password is not
# an unreachable server: retrying it changes nothing, 18/11/2026), a database that does not exist
REFUSED_CONNECTIONS = (
    ("password authentication failed", "login"),
    ("no pg_hba.conf entry", "login"),
    ('role "', "login"),
    ("permission denied", "permission"),
    ("does not exist", "missing"),
)


def connect_kind(message: str) -> str:
    """The kind of a refused connection, from the message of libpq: unreachable unless it names the account or the base."""
    lowered = message.lower()
    return next((kind for words, kind in REFUSED_CONNECTIONS if words in lowered), "unreachable")


def for_psycopg(connection: str) -> str:
    """The connection as psycopg reads it: the +driver of an SQLAlchemy address is dropped, another scheme refused."""
    text = connection.strip()
    scheme, found, rest = text.partition("://")
    if not found:
        return text  # the words host=... dbname=...
    base = scheme.lower().split("+")[0]
    if base not in SCHEMES:
        raise PostgresError(
            "Connection: %s:// is not a PostgreSQL address (write postgresql://<user>:<password>@<host>:5432/<database>)." % scheme,
            kind="setting",
        )
    return "postgresql://" + rest


def quoted(name: str, parts: int = 2) -> str:
    """A table ([schema.]table, parts=2) or a column (parts=1) written for the SQL, each part between double quotes;
    anything that is not a name is refused, so that no SQL can come in through it."""
    found = name.split(".")
    if not 1 <= len(found) <= parts or not all(NAME.match(part) for part in found):
        raise PostgresError(
            "Not a name of %s: %r (letters, digits and _ only%s)."
            % ("table" if parts > 1 else "column", name, ", schema.table at most" if parts > 1 else ""),
            kind="setting",
        )
    return ".".join('"%s"' % part for part in found)


def _module(name: str) -> Optional[Any]:
    try:
        return importlib.import_module(name)
    except ImportError:
        return None


def _secrets(connection: str) -> List[str]:
    """What must never be shown: the whole connection, and the password alone, as written and decoded."""
    found = [connection]
    if "://" in connection:
        with contextlib.suppress(ValueError):  # an address that cannot be read is still hidden as a whole
            password = urllib.parse.urlsplit(connection.strip()).password
            if password:
                found += [password, urllib.parse.unquote(password)]
    for quoted_value, plain in PASSWORD.findall(connection):
        value = quoted_value or plain
        found += [value, urllib.parse.unquote(value), value.replace("\\'", "'")]
    return found


def _options(connection: str, schema: Optional[str], timeout: Optional[float] = None) -> Dict[str, Any]:
    """The options given to psycopg beside the connection: the time to reach the server, the schema of the application
    and the longest a statement may run (statement_timeout, enforced by the server itself)."""
    conninfo = for_psycopg(connection).lower()
    options: Dict[str, Any] = {} if "connect_timeout" in conninfo else {"connect_timeout": TIMEOUT}
    server: List[str] = []
    if schema is not None:
        if not SCHEMA.match(schema):
            raise PostgresError("Schema %r: lower case letters, digits and _ only." % schema, kind="setting")
        server.append("-c search_path=%s" % schema)
    if timeout is not None:
        if not 0 < timeout <= 86400:
            raise PostgresError("Timeout of %s seconds: more than 0, a day at most." % timeout, kind="setting")
        server.append("-c statement_timeout=%d" % int(timeout * 1000))
    if server:
        if "options" in conninfo:
            raise PostgresError("Schema or timeout given twice: by the application and by options= in the connection.", kind="setting")
        options["options"] = " ".join(server)
    return options


def _connect(connection: str, schema: Optional[str], timeout: Optional[float]) -> Any:
    driver = _module(DRIVER)
    if driver is None:
        raise DriverMissing("The PostgreSQL driver (psycopg) is not installed: install the extra postgres of the application.")
    return driver.connect(for_psycopg(connection), autocommit=False, **_options(connection, schema, timeout))


def _broken(link: Any) -> bool:
    return bool(getattr(link, "closed", False)) or bool(getattr(link, "broken", False))


def _alive(link: Any) -> bool:
    """A connection kept in a pool still answers. The server may have closed it while it waited (a restart, an idle
    timeout, an administrator), which the driver only learns by sending something: one empty statement, outside any
    transaction (what psycopg-pool does), a round trip on the network and no work for the server."""
    if _broken(link):
        return False
    try:
        link.autocommit = True
        try:
            link.execute("")
        finally:
            link.autocommit = False
    except Exception:  # noqa: BLE001  (closed by the server: whatever the driver says, the connection is let go)
        return False
    return True


def _shape(statement: str, secrets: Sequence[str]) -> str:
    """A statement as the journal shows it: on one line, cut, without a secret (its values are never in it)."""
    return hide(" ".join(statement.split()), *secrets)[:300]


class _Links:
    """Where the connections of a database come from: opened for each call (size 0), or kept in a pool of size
    connections at most, a call waiting WAIT seconds when they are all taken. A connection goes back to the pool only
    when it ended clean (committed or rolled back) and the server did not drop it; otherwise it is closed. It also
    times each statement and writes the slow ones in the technical journal.

    A connection given back less than CHECK_AFTER seconds ago is lent again as it is (0.26.0, audit of performance of
    the shared layer, P1: the check cost one round trip before every call, 2.9 ms against 1.6 ms for a small read).
    One dropped by the server in that time (a restart, an administrator) fails at its first statement: read() and the
    first execute() or read() of a transaction are then sent again, once, on a new connection, nothing having been
    done on the old one. A connection that waited longer is checked first, as before."""

    def __init__(
        self,
        connection: str,
        schema: Optional[str],
        size: int,
        target: str = "PostgreSQL",
        timeout: Optional[float] = None,
        slow_ms: Optional[int] = None,
        monitored: bool = True,
    ) -> None:
        if not 0 <= size <= POOL_MAX:
            raise PostgresError("Pool of %s connections: from 0 (none kept) to %d." % (size, POOL_MAX), kind="setting")
        _options(connection, schema, timeout)  # a setting that cannot be used is said now, not at the first call
        self.connection, self.schema, self.size, self.target = connection, schema, size, target
        self.timeout, self.monitored = timeout, monitored
        self.slow_ms = SLOW_MS if slow_ms is None else slow_ms
        self.secrets = _secrets(connection)
        self._idle: List[Tuple[Any, float]] = []  # the connection, and when it was given back (monotonic)
        self._lock = threading.Lock()
        self._slots = threading.BoundedSemaphore(size) if size else None

    def take(self) -> Any:
        """A connection checked before it is lent (a stream, which cannot be sent again)."""
        return self.lend(check=True)[0]

    def lend(self, check: bool = False) -> Tuple[Any, bool]:
        """A connection, and whether it is lent unchecked: given back less than CHECK_AFTER seconds ago, so that the
        server may have dropped it unseen (the caller sends its first statement again on reopen() if so)."""
        self._wait_for_slot()
        try:
            while True:
                with self._lock:
                    kept = self._idle.pop() if self._idle else None
                if kept is None:
                    return self._open(), False
                link, since = kept
                if not check and not _broken(link) and monotonic() - since < CHECK_AFTER:
                    return link, True
                if _alive(link):  # checked outside the lock: the other calls do not wait for this round trip
                    return link, False
                with contextlib.suppress(Exception):  # dropped by the server while it waited: let go, take another
                    link.close()
        except BaseException:
            if self._slots is not None:
                self._slots.release()
            raise

    def _wait_for_slot(self) -> None:
        if self._slots is None:
            return
        if self._slots.acquire(blocking=False):
            return
        start = clock()
        if not self._slots.acquire(timeout=WAIT):
            raise PostgresError(
                "Database busy: the %d connections of the pool stayed taken for %d seconds." % (self.size, WAIT), kind="busy"
            )
        waited = int((clock() - start) * 1000)
        if waited >= WAITED_MS:  # the pool is too small for the calls at once: DATABASE_POOL to raise
            LOGGER.warning("postgres %s - pool full: waited %d ms for one of its %d connections", self.target, waited, self.size)

    def reopen(self, link: Any) -> Any:
        """A new connection in place of one the server dropped, in the same slot of the pool."""
        with contextlib.suppress(Exception):
            link.close()
        return self._open()

    def _open(self) -> Any:
        try:
            return _connect(self.connection, self.schema, self.timeout)
        except PostgresError:
            raise
        except Exception as exc:  # noqa: BLE001  (network, login, address: all reported the same way)
            raise _failure("reachable", exc, self.secrets, connect_kind(str(exc))) from exc

    def give_back(self, link: Any, clean: bool) -> None:
        try:
            if self.size and clean and not _broken(link):
                with self._lock:
                    self._idle.append((link, monotonic()))
                return
            with contextlib.suppress(Exception):  # gone already: nothing more to let go of
                link.close()
        finally:
            if self._slots is not None:
                self._slots.release()

    def close(self) -> None:
        with self._lock:
            idle, self._idle = self._idle, []
        for link, _ in idle:
            with contextlib.suppress(Exception):
                link.close()

    def idle(self) -> int:
        with self._lock:
            return len(self._idle)

    def run(self, statement: str, what: str, action: Callable[[], Any], rows: Callable[[], Optional[int]]) -> Any:
        """One statement: its error said in the words of the contract, its time measured, the journal told when slow."""
        start = clock()
        try:
            done = action()
        except Exception as exc:  # noqa: BLE001  (rights, SQL, constraint, a value of the wrong type)
            raise _failure(what, exc, self.secrets) from exc
        spent = int((clock() - start) * 1000)
        if self.slow_ms and spent >= self.slow_ms:
            LOGGER.warning("postgres %s - slow statement: %d ms, %s rows - %s", self.target, spent, rows(), _shape(statement, self.secrets))
        return done


def _rows(cursor: Any, limit: Optional[int]) -> List[Dict[str, Any]]:
    if cursor.description is None:
        return []  # a statement that gives no rows back
    columns = [column[0] for column in cursor.description]
    rows = cursor.fetchall() if limit is None else cursor.fetchmany(limit)
    return [dict(zip(columns, row, strict=True)) for row in rows]


def read(
    connection: str,
    query: str,
    params: Params = None,
    limit: Optional[int] = None,
    target: str = "PostgreSQL",
    schema: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """The rows of one query, as {column: value}, read in a read-only session; with a limit, only the first rows come
    back. The call is recorded by the monitoring under target, a label chosen by the application (never the address)."""
    return _read(_Links(connection, schema, 0, target), query, params, limit)


def _read(links: _Links, query: str, params: Params, limit: Optional[int]) -> List[Dict[str, Any]]:
    with calls.watch("postgres", links.target, links.monitored) as call:
        link, unchecked = links.lend()
        clean = False
        try:
            found: List[List[Dict[str, Any]]] = []

            def fetch() -> None:
                link.read_only = True
                cursor = link.cursor()
                cursor.execute(query, params)
                found.append(_rows(cursor, limit))

            try:
                links.run(query, "readable", fetch, lambda: len(found[0]) if found else None)
            except PostgresError:
                if not (unchecked and _broken(link)):
                    raise
                link = links.reopen(link)  # dropped by the server since it was given back: once more, on a new one
                links.run(query, "readable", fetch, lambda: len(found[0]) if found else None)
            rows = found[0]
            if links.size:  # ends the read-only transaction, so that the connection goes back to the pool idle
                with contextlib.suppress(Exception):  # the rows are read: a connection that cannot end is closed
                    link.rollback()
                    clean = True
        except Exception as exc:
            if links.size:  # a query refused leaves a good connection, once its failed transaction is ended
                with contextlib.suppress(Exception):
                    link.rollback()
                    clean = True
            if isinstance(exc, PostgresError):
                raise
            raise _failure("readable", exc, links.secrets) from exc  # the session itself refused (lost link)
        finally:
            links.give_back(link, clean)
        call.rows = len(rows)
    return rows


class _Stream:
    """The rows of one query as they come (interfaces.Stream): a cursor of the server (DECLARE, then FETCH size rows at a
    time), so that the result stays on the server and only one page is ever held here, in a read-only transaction ended
    and its connection given back when the rows are all taken, when reading fails, or at close(). Recorded by the
    monitoring once it ends, with the rows taken."""

    NAME = "stream_rows"  # a cursor of the server has a name; one stream at a time on a connection

    def __init__(self, links: _Links, query: str, params: Params, size: int) -> None:
        if size < 1:
            raise PostgresError("A stream reads at least one row at a time, not %s." % size, kind="setting")
        self._links, self._size = links, size
        self._link: Any = None
        self._cursor: Any = None
        self._ended = False
        self.columns: List[str] = []
        self._watch = calls.watch("postgres", links.target, links.monitored)
        self._call = self._watch.__enter__()
        self._taken = 0
        try:
            self._link = links.take()
            self._link.read_only = True
            self._cursor = self._link.cursor(name=self.NAME)
            links.run(query, "readable", lambda: self._cursor.execute(query, params), lambda: None)
            self.columns = [column[0] for column in self._cursor.description or ()]
        except BaseException as exc:
            failure = (
                exc if isinstance(exc, PostgresError) or not isinstance(exc, Exception) else _failure("readable", exc, links.secrets)
            )  # the session itself refused (lost link)
            self._end(failure)
            if failure is exc:
                raise
            raise failure from exc

    def __iter__(self) -> Iterator[Dict[str, Any]]:
        try:
            while not self._ended:
                try:
                    page = self._cursor.fetchmany(self._size)
                except Exception as exc:  # noqa: BLE001  (a value the driver cannot read, a lost link, a timeout)
                    raise _failure("readable", exc, self._links.secrets) from exc
                if not page:
                    break
                for row in page:
                    self._taken += 1
                    yield dict(zip(self.columns, row, strict=True))
        except GeneratorExit:  # the caller stopped taking rows: not a failure
            self.close()
            raise
        except BaseException as exc:
            self._end(exc)
            raise
        self.close()

    def close(self) -> None:
        self._end(None)

    def _end(self, exc: Optional[BaseException]) -> None:
        if self._ended:
            return
        self._ended = True
        if self._link is not None:
            clean = False
            with contextlib.suppress(Exception):  # ending the transaction closes the cursor of the server with it
                self._link.rollback()
                clean = True
            self._links.give_back(self._link, clean)
        self._call.rows = self._taken
        if exc is None:
            self._watch.__exit__(None, None, None)
        else:
            self._watch.__exit__(type(exc), exc, exc.__traceback__)


class Work:
    """The statements of one transaction. Each one tells how many rows it changed; rows is their total."""

    def __init__(self, cursor: Any, links: _Links, renew: Optional[Callable[[], Optional[Any]]] = None) -> None:
        self._cursor = cursor
        self._links = links
        self._renew = renew  # a new cursor on a new connection, when the first statement found the old one dropped
        self.rows = 0
        self.statements = 0

    def _first(self, run: Callable[[], Any]) -> Any:
        """A statement; the first one of the transaction is sent again, once, on a new connection when the one lent
        unchecked had been dropped by the server (nothing was done on it)."""
        try:
            return run()
        except PostgresError:
            renew, self._renew = self._renew, None
            fresh = renew() if renew is not None and not self.statements else None
            if fresh is None:
                raise
            self._cursor = fresh
            return run()

    def read(self, query: str, params: Params = None, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        """The rows of a query inside the transaction (it sees what was written before it), or those a statement gives
        back (INSERT ... RETURNING): the rows such a statement changed count in rows."""
        found: List[List[Dict[str, Any]]] = []

        def fetch() -> None:
            self._cursor.execute(query, params)
            found.append(_rows(self._cursor, limit))

        self._first(lambda: self._links.run(query, "readable", fetch, lambda: len(found[0]) if found else None))
        self._renew = None
        self.statements += 1
        status = str(getattr(self._cursor, "statusmessage", "") or "").split(" ")[0].upper()
        if status in CHANGES:
            self.rows += max(int(self._cursor.rowcount or 0), 0)
        return found[0]

    def execute(self, statement: str, params: Params = None) -> int:
        """One statement (INSERT, UPDATE, DELETE, CREATE...): the rows it changed."""
        changed = self._first(lambda: self._count(statement, lambda: self._cursor.execute(statement, params)))
        return int(changed)

    def execute_many(self, statement: str, rows: Iterable[Params]) -> int:
        """The same statement once per set of values (a load): the rows changed in all."""
        self._renew = None  # its values may be taken once only: never sent again
        return self._count(statement, lambda: self._cursor.executemany(statement, rows))

    def load(self, table: str, columns: Sequence[str], rows: Iterable[Sequence[Any]]) -> int:
        """Many rows into one table by COPY, the fastest way PostgreSQL has: the rows loaded. The values travel apart
        from the SQL, as with the other statements; the table and the columns must be names."""
        if isinstance(columns, str) or not columns:
            raise PostgresError("Load into %s: give the list of its columns." % table, kind="setting")
        statement = "COPY %s (%s) FROM STDIN" % (quoted(table), ", ".join(quoted(column, 1) for column in columns))
        loaded = [0]

        def copy_rows() -> None:
            with self._cursor.copy(statement) as copy:
                for row in rows:
                    copy.write_row(row)
                    loaded[0] += 1

        self._renew = None  # the rows of a load may be taken once only: never sent again
        self._links.run(statement, "writable", copy_rows, lambda: loaded[0])
        self.statements += 1
        self.rows += loaded[0]
        return loaded[0]

    def _count(self, statement: str, action: Callable[[], Any]) -> int:
        self._links.run(statement, "writable", action, lambda: max(int(self._cursor.rowcount or 0), 0))
        self._renew = None
        self.statements += 1
        changed = max(int(self._cursor.rowcount or 0), 0)  # -1 when the driver cannot tell
        self.rows += changed
        return changed


@contextmanager
def transaction(connection: str, target: str = "PostgreSQL", schema: Optional[str] = None) -> Iterator[Work]:
    """Statements kept together: committed when the block ends normally, all rolled back if anything fails in it (a
    statement, or the code of the application). Recorded by the monitoring with the rows changed."""
    with _transaction(_Links(connection, schema, 0, target)) as work:
        yield work


@contextmanager
def _transaction(links: _Links) -> Iterator[Work]:
    with calls.watch("postgres", links.target, links.monitored) as call:
        lent, unchecked = links.lend()
        held = [lent]  # the connection of the transaction: a new one if the first statement found it dropped
        work = Work(None, links)
        clean = False

        def renew() -> Optional[Any]:
            if not _broken(held[0]):
                return None  # refused by the server (rights, SQL...), not dropped: said as it is
            held[0] = links.reopen(held[0])
            held[0].read_only = False
            return held[0].cursor()

        try:
            links.run("BEGIN", "writable", lambda: setattr(held[0], "read_only", False), lambda: None)  # may come from a read
            work = Work(links.run("BEGIN", "writable", held[0].cursor, lambda: None), links, renew if unchecked else None)
            yield work
            links.run("COMMIT", "writable", held[0].commit, lambda: work.rows)  # a deferred constraint, the link lost
            clean = True
        except BaseException:
            with contextlib.suppress(Exception):  # the connection may be gone already: closing rolls back anyway
                held[0].rollback()
                clean = True
            raise
        finally:
            call.rows = work.rows
            links.give_back(held[0], clean)


def retried[Done](work: Callable[[], Done], tries: int = CONFLICT_TRIES, pause: float = CONFLICT_PAUSE) -> Done:
    """work() played again when PostgreSQL gave up its transaction because it crossed another one (kind conflict:
    deadlock 40P01, serialization 40001): the server rolled it back whole, nothing of it was kept, the same work may be
    tried again a moment later (0.40.0, a restore that crossed a background round of its application). work opens its
    own transaction, so that each try starts from what the base holds then. Any other error, or the last conflict, goes
    to the caller as it came. Each conflict played again is a warning of the technical journal (its SQLSTATE only)."""
    for attempt in range(1, max(1, tries) + 1):
        try:
            return work()
        except interfaces.DatabaseError as exc:
            if exc.kind != "conflict" or attempt >= tries:
                raise
            LOGGER.warning(
                "Transaction given up by the database (%s), played again (try %d of %d)", exc.code or exc.kind, attempt + 1, tries
            )
            sleep(pause * 2 ** (attempt - 1))
    raise AssertionError("unreachable")  # pragma: no cover - the loop returns or raises


def execute(connection: str, statement: str, params: Params = None, target: str = "PostgreSQL") -> int:
    """One statement in its own transaction: the rows it changed."""
    with transaction(connection, target) as work:
        return work.execute(statement, params)


def execute_many(connection: str, statement: str, rows: Iterable[Params], target: str = "PostgreSQL") -> int:
    """The same statement once per set of values, all in one transaction: the rows changed in all."""
    with transaction(connection, target) as work:
        return work.execute_many(statement, rows)


@dataclass(frozen=True)
class Step:
    """One step of a plan: what PostgreSQL does (Seq Scan, Index Scan, Hash Join...), on which table, the rows it
    expects and, with analyze, the rows it found and the time it took."""

    operation: str
    table: str
    expected_rows: int
    actual_rows: Optional[int]
    milliseconds: Optional[float]
    depth: int


@dataclass(frozen=True)
class Plan:
    """How PostgreSQL runs a query (EXPLAIN): its cost, the rows it expects, with analyze the time it really took, its
    steps, and what to look at (a whole table read where an index could serve)."""

    cost: float
    expected_rows: int
    milliseconds: Optional[float]
    steps: Tuple[Step, ...]
    warnings: Tuple[str, ...]
    raw: Any = field(repr=False, compare=False)


SCAN_WARNING = 10_000  # a whole table read over more rows than this, to keep a few, is worth an index
SIZES = """SELECT n.nspname || '.' || c.relname AS name, c.reltuples::bigint AS rows
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname || '.' || c.relname = ANY(%s::text[])"""


def _plan(found: Any, sizes: Optional[Dict[str, int]] = None) -> Plan:
    """The plan EXPLAIN gave (JSON); sizes: the rows of the tables it reads, as the catalog knows them."""
    if isinstance(found, str):
        found = json.loads(found)
    top = found[0] if isinstance(found, list) else found
    root = top["Plan"]
    steps: List[Step] = []
    filtered: List[bool] = []

    def walk(node: Dict[str, Any], depth: int) -> None:
        table = ".".join(part for part in (node.get("Schema", ""), node.get("Relation Name", "")) if part)
        loops = int(node.get("Actual Loops", 1) or 1)
        actual = node.get("Actual Rows")
        steps.append(
            Step(
                node.get("Node Type", ""),
                table,
                int(node.get("Plan Rows", 0)),
                None if actual is None else int(actual) * loops,
                None if node.get("Actual Total Time") is None else float(node["Actual Total Time"]) * loops,
                depth,
            )
        )
        filtered.append(bool(node.get("Filter")))
        for child in node.get("Plans", ()):
            walk(child, depth + 1)

    walk(root, 0)
    known = sizes or {}
    warnings = tuple(
        "%s reads all of %s (%d rows) to keep about %d: an index on the columns of its filter would serve"
        % (step.operation, step.table, known[step.table], step.actual_rows if step.actual_rows is not None else step.expected_rows)
        for step, filters in zip(steps, filtered, strict=True)
        if step.operation == "Seq Scan" and filters and known.get(step.table, 0) > SCAN_WARNING
    )
    total = top.get("Execution Time")
    return Plan(
        float(root.get("Total Cost", 0.0)),
        int(root.get("Plan Rows", 0)),
        None if total is None else float(total),
        tuple(steps),
        warnings,
        top,
    )


# describe(): pg_catalog, not information_schema (slow, and it hides what the login cannot change). Only what the login
# may read, never a value: pg_stats gives the share of empty values and the number of distinct ones, and its columns
# that hold values (most_common_vals, histogram_bounds) are never read.
TABLES = """SELECT c.oid::bigint AS oid, n.nspname AS schema, c.relname AS name, c.relkind::text AS kind,
       c.reltuples::bigint AS rows, COALESCE(obj_description(c.oid, 'pg_class'), '') AS comment
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE c.relkind IN ('r', 'p', 'v', 'm', 'f') AND NOT c.relispartition
  AND n.nspname NOT IN ('pg_catalog', 'information_schema') AND n.nspname NOT LIKE 'pg\\_%%'
  AND has_schema_privilege(n.oid, 'USAGE') AND has_table_privilege(c.oid, 'SELECT')
  AND (%(schemas)s::text[] IS NULL OR n.nspname = ANY(%(schemas)s::text[]))
ORDER BY n.nspname, c.relname"""
COLUMNS = """SELECT a.attrelid::bigint AS oid, a.attname AS name, format_type(a.atttypid, a.atttypmod) AS type,
       NOT a.attnotnull AS nullable, COALESCE(col_description(a.attrelid, a.attnum), '') AS comment,
       s.null_frac::float AS null_fraction, s.n_distinct::float AS distinct_values
FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid JOIN pg_namespace n ON n.oid = c.relnamespace
LEFT JOIN pg_stats s ON s.schemaname = n.nspname AND s.tablename = c.relname AND s.attname = a.attname
WHERE a.attnum > 0 AND NOT a.attisdropped AND a.attrelid = ANY(%(oids)s::oid[])
ORDER BY a.attrelid, a.attnum"""
KEYS = """SELECT k.conrelid::bigint AS oid, k.contype::text AS type, k.conname AS name,
       ARRAY(SELECT a.attname::text FROM unnest(k.conkey) WITH ORDINALITY u(num, pos)
             JOIN pg_attribute a ON a.attrelid = k.conrelid AND a.attnum = u.num ORDER BY u.pos) AS columns,
       COALESCE(fn.nspname || '.' || fc.relname, '') AS target,
       ARRAY(SELECT a.attname::text FROM unnest(k.confkey) WITH ORDINALITY u(num, pos)
             JOIN pg_attribute a ON a.attrelid = k.confrelid AND a.attnum = u.num ORDER BY u.pos) AS target_columns
FROM pg_constraint k LEFT JOIN pg_class fc ON fc.oid = k.confrelid LEFT JOIN pg_namespace fn ON fn.oid = fc.relnamespace
WHERE k.conrelid = ANY(%(oids)s::oid[]) AND k.contype IN ('p', 'u', 'f')
ORDER BY k.conrelid, k.contype, k.conname"""
INDEXES = """SELECT i.indrelid::bigint AS oid, x.relname AS name, i.indisunique AS is_unique,
       ARRAY(SELECT pg_get_indexdef(i.indexrelid, p, true) FROM generate_series(1, i.indnkeyatts) p) AS columns
FROM pg_index i JOIN pg_class x ON x.oid = i.indexrelid
WHERE i.indrelid = ANY(%(oids)s::oid[])
ORDER BY i.indrelid, x.relname"""


def _describe(reader: Callable[[str, Params], List[Dict[str, Any]]], schemas: Optional[Sequence[str]]) -> List[interfaces.TableInfo]:
    wanted = None if schemas is None else [str(s) for s in schemas]
    tables = reader(TABLES, {"schemas": wanted})
    if not tables:
        return []
    oids = {"oids": [int(t["oid"]) for t in tables]}
    columns: Dict[int, List[Dict[str, Any]]] = {}
    for row in reader(COLUMNS, oids):
        columns.setdefault(int(row["oid"]), []).append(row)
    keys: Dict[int, List[Dict[str, Any]]] = {}
    for row in reader(KEYS, oids):
        keys.setdefault(int(row["oid"]), []).append(row)
    indexes: Dict[int, List[Dict[str, Any]]] = {}
    for row in reader(INDEXES, oids):
        indexes.setdefault(int(row["oid"]), []).append(row)
    found: List[interfaces.TableInfo] = []
    for table in tables:
        oid = int(table["oid"])
        rows = int(table["rows"]) if table["rows"] is not None and int(table["rows"]) >= 0 else None  # -1: never analysed
        held = keys.get(oid, [])
        primary = next((tuple(k["columns"]) for k in held if k["type"] == "p"), ())
        found.append(
            interfaces.TableInfo(
                schema=table["schema"],
                name=table["name"],
                kind=KINDS.get(table["kind"], table["kind"]),
                columns=tuple(_column(c, primary, rows) for c in columns.get(oid, [])),
                primary_key=primary,
                unique=tuple(tuple(k["columns"]) for k in held if k["type"] == "u"),
                foreign_keys=tuple(
                    interfaces.ForeignKeyInfo(k["name"], tuple(k["columns"]), k["target"], tuple(k["target_columns"]))
                    for k in held
                    if k["type"] == "f"
                ),
                indexes=tuple(interfaces.IndexInfo(i["name"], tuple(i["columns"]), bool(i["is_unique"])) for i in indexes.get(oid, [])),
                rows=rows,
                comment=table["comment"] or "",
            )
        )
    return found


def _column(row: Dict[str, Any], primary: Tuple[str, ...], rows: Optional[int]) -> interfaces.ColumnInfo:
    distinct = row.get("distinct_values")
    count: Optional[int] = None
    if distinct is not None:  # n_distinct: a number, or minus a share of the rows when it grows with the table
        count = int(distinct) if distinct >= 0 else (int(round(-distinct * rows)) if rows is not None else None)
    share = row.get("null_fraction")
    return interfaces.ColumnInfo(
        row["name"],
        row["type"],
        bool(row["nullable"]),
        row["name"] in primary,
        row["comment"] or "",
        None if share is None else round(float(share), 4),
        count,
    )


@dataclass(frozen=True)
class Database:
    """A PostgreSQL database as an interfaces.WritableDatabase and interfaces.Discoverable.

    schema: the one of the application (its search_path, lower case), None to keep the one of the login. pool: how many
    connections are kept open for the next calls, 0 to open one per call (a source read now and then). timeout: the
    longest a statement may run, in seconds (the server stops it: error of kind timeout), None for the server's own.
    slow_ms: from how long a statement is written in the technical journal (0: never). monitored: False for the database
    of the application itself, whose queries are not calls to a source (its errors keep their reference and trace, the
    monitoring table does not get one write per query). A wrong setting is refused here, when the application starts."""

    connection: str = field(repr=False)
    target: str = "PostgreSQL"
    schema: Optional[str] = None
    pool: int = 0
    timeout: Optional[float] = None
    slow_ms: Optional[int] = None
    monitored: bool = True
    _links: _Links = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "_links", _Links(self.connection, self.schema, self.pool, self.target, self.timeout, self.slow_ms, self.monitored)
        )

    def read(self, query: str, params: Params = None, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        return _read(self._links, query, params, limit)

    def stream(self, query: str, params: Params = None, size: int = interfaces.STREAM_ROWS) -> _Stream:
        """The rows of a query as they come (interfaces.Streamable), a cursor of the server: a result of any size."""
        return _Stream(self._links, query, params, size)

    def transaction(self) -> AbstractContextManager[Work]:
        return _transaction(self._links)

    def close(self) -> None:
        self._links.close()

    def idle(self) -> int:
        """The connections kept open, waiting for the next call (for check and the tests)."""
        return self._links.idle()

    def explain(self, query: str, params: Params = None, analyze: bool = False) -> Plan:
        """The plan of a query. With analyze, PostgreSQL runs it to give the real rows and times: always in a read-only
        session, so that a statement that writes is refused, never run."""
        options = "FORMAT JSON, VERBOSE, ANALYZE, BUFFERS" if analyze else "FORMAT JSON, VERBOSE"  # VERBOSE: schemas
        found = next(iter(self.read("EXPLAIN (%s) %s" % (options, query), params)[0].values()))
        scanned = sorted({step.table for step in _plan(found).steps if step.operation == "Seq Scan" and step.table})
        sizes = {row["name"]: int(row["rows"]) for row in self.read(SIZES, [scanned])} if scanned else {}
        return _plan(found, sizes)

    def describe(self, schemas: Optional[Sequence[str]] = None) -> List[interfaces.TableInfo]:
        return _describe(lambda query, params: self.read(query, params), schemas)


def status() -> str:
    """Whether this machine can reach PostgreSQL, for the diagnostic (never connects)."""
    return "psycopg" if _module(DRIVER) is not None else "no PostgreSQL driver (extra postgres not installed)"


if TYPE_CHECKING:  # pragma: no cover - mypy proves the interface is kept
    _database: interfaces.WritableDatabase = Database("")
    _discoverable: interfaces.Discoverable = Database("")
    _streamable: interfaces.Streamable = Database("")
    _stream: interfaces.Stream = _Stream(_Links("", None, 0), "", None, 1)
