"""The interfaces the applications code against: a store of files, a database to read, a database to write.

An application writes its code with these and never with a connector: only the one line that makes the store names an
implementation, and a database is opened by an Opener, which chooses the library that provides it. Today
they are the connectors of this package (s3.Store, sharepoint.Store, fileshare.Store, sqlserver.Database,
postgres.Database); tomorrow another library may provide others (engine by engine), and
the application changes nothing. The calls of the connectors are told through calls (calls.Recorder), the interface of
the monitoring.

    store: FileStore = fileshare.Store(fileshare.Share(settings.exports_root), target="Exports")
    store.write("2026-10-26/vendors.csv", data)          # the same code with s3.Store or sharepoint.Store
    try:
        previous = store.read("2026-10-25/vendors.csv")
    except NotFound:
        previous = b""

Nothing here but the standard library: an implementation carries it wherever it goes.
"""

from __future__ import annotations

import fnmatch
from contextlib import AbstractContextManager
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any, Dict, Iterable, Iterator, List, Mapping, Optional, Protocol, Sequence, Tuple, Union

Params = Union[Sequence[Any], Mapping[str, Any], None]  # the values of a statement, never written into its SQL


class StoreError(Exception):
    """A store of files could not be used: not reachable, rights, path. Never holds a secret. reference ties it to its
    trace in the technical journal (given by calls.watch when the call fails)."""

    reference: str = ""


class NotFound(StoreError):
    """No file at this path."""


# What went wrong in a database, in the same words for every one: the application decides from the kind (say that the
# code already exists, try again, call the administrator of the base) without reading the message of a driver.
DATABASE_ERRORS: Dict[str, str] = {
    "unreachable": "the server does not answer or dropped the connection",
    "login": "the server refused the account (wrong password, unknown account, not allowed from this machine)",
    "busy": "every connection the application keeps is taken",
    "timeout": "the statement took longer than the application allows",
    "permission": "the login has no right on this schema, table or column",
    "missing": "a schema, table, column or function that does not exist",
    "syntax": "the SQL is not valid",
    "duplicate": "a unique key already holds this value",
    "reference": "a foreign key points to no row, or a row is still pointed to",
    "required": "a column that cannot be empty was left empty",
    "invalid": "a value of the wrong type, too long, out of range, or refused by a check",
    "conflict": "two transactions crossed (deadlock, serialization): the same work can be tried again",
    "read_only": "a write in a session that only reads",
    "setting": "a setting of the application refused before anything is sent (address, schema, name, pool)",
    "driver": "the driver of the database is not installed",
    "other": "anything else: the message and the reference tell more",
}
RETRYABLE = frozenset({"unreachable", "busy", "conflict"})  # trying the same work again a moment later may succeed


class DatabaseError(Exception):
    """A database could not be read or written. Never holds a password. kind is one of DATABASE_ERRORS; code is the one
    of the database (SQLSTATE 23505 for PostgreSQL); table, column and constraint are names, never values; reference
    ties the error to its trace in the technical journal (given by calls.watch when the call fails)."""

    def __init__(
        self,
        message: str = "",
        *,
        kind: str = "other",
        code: str = "",
        table: str = "",
        column: str = "",
        constraint: str = "",
        reference: str = "",
    ) -> None:
        super().__init__(message)
        self.kind = kind if kind in DATABASE_ERRORS else "other"
        self.code, self.table, self.column, self.constraint = code, table, column, constraint
        self.reference = reference

    @property
    def retryable(self) -> bool:
        return self.kind in RETRYABLE


@dataclass(frozen=True)
class StoredFile:
    name: str
    path: str  # from the root of the store, folder/name: what read() takes
    size: int  # bytes
    modified: Optional[datetime]  # UTC when the store says so


class FileStore(Protocol):
    """Files under one root (a folder of a share, a prefix of a bucket, a folder of a library). A path is written from
    that root, folder/name, with / or \\."""

    def files(self, folder: str = "", pattern: str = "*") -> List[StoredFile]:
        """The files right in folder (not in its sub-folders) whose name matches pattern (*.xlsx, any case), by name."""
        ...

    def read(self, path: str) -> bytes:
        """The content of one file; NotFound when there is none."""
        ...

    def write(self, path: str, data: bytes) -> None:
        """Stores data at path, replacing the file already there; a reader never sees half of it."""
        ...


class Database(Protocol):
    """A database to read."""

    def read(self, query: str, params: Params = None, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        """The rows of one query as {column: value}, the first limit ones only when given. The marks of the values are
        those of the database (%s or %(name)s for PostgreSQL, ? or %(name)s for SQL Server)."""
        ...

    def close(self) -> None:
        """Lets go of the connections the database keeps open (a pool), when the application stops. Calling it twice, or
        on a database that keeps none, does nothing; a read after it opens again."""
        ...


STREAM_ROWS = 5000  # the rows a stream asks of the server at a time


class Stream(Protocol):
    """The rows of one query as they come, never all held (0.23.0): the names of its columns at once, then the rows as
    {column: value}, size rows asked of the server at a time. Iterated once. The connection is let go when the rows are
    all taken, when reading them fails, or at close() (rows left untaken); close() twice does nothing."""

    @property
    def columns(self) -> List[str]: ...

    def __iter__(self) -> Iterator[Dict[str, Any]]: ...

    def close(self) -> None: ...


class Streamable(Protocol):
    """A database that gives the rows of a query as they come, for a result too big to be held whole. Optional: a library
    may provide Database.read only; databases.stream() then reads the whole result and gives it the same way."""

    def stream(self, query: str, params: Params = None, size: int = STREAM_ROWS) -> Stream:
        """The query is sent now (an error of the query is raised here), its rows read while they are taken."""
        ...


class Writes(Protocol):
    """The statements of one transaction."""

    def read(self, query: str, params: Params = None, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        """The rows of one query inside the transaction, which sees what the transaction already wrote; also the rows a
        statement gives back (INSERT ... RETURNING id), the statement counting in the rows changed."""
        ...

    def execute(self, statement: str, params: Params = None) -> int:
        """One statement: the rows it changed."""
        ...

    def execute_many(self, statement: str, rows: Iterable[Params]) -> int:
        """The same statement once per set of values: the rows changed in all."""
        ...

    def load(self, table: str, columns: Sequence[str], rows: Iterable[Sequence[Any]]) -> int:
        """Many rows into one table at once, by the fastest way the database has (COPY for PostgreSQL): the rows
        loaded. The table ([schema.]table) and the columns are names, never SQL: anything else is refused."""
        ...


class WritableDatabase(Database, Protocol):
    """A database to read and write."""

    def transaction(self) -> AbstractContextManager[Writes]:
        """Statements kept together when the block ends normally, all rolled back if anything fails in it."""
        ...


ENGINES = {"postgresql": "PostgreSQL", "sqlserver": "SQL Server"}  # the databases an Opener is asked to open


def engine_of(connection: str) -> str:
    """The engine a connection names, "" when it names none: an address postgresql://... (postgres://, the +driver of
    SQLAlchemy accepted) or the words host=... dbname=... for PostgreSQL; Server=... (or Data Source=...) for SQL
    Server. Never connects, never shows the connection."""
    text = connection.strip()
    scheme = text.partition("://")[0].lower().split("+")[0] if "://" in text else ""
    if scheme in ("postgresql", "postgres"):
        return "postgresql"
    if scheme:
        return ""
    words = {part.split("=", 1)[0].strip().lower() for part in text.replace(";", " ;").split(";") if "=" in part}
    if words & {"server", "data source", "address", "addr", "dsn"}:  # a DSN: the SQL Server connector says what to write
        return "sqlserver"
    if "dbname=" in text.lower() or text.lower().startswith("host="):
        return "postgresql"
    return ""


class Opener(Protocol):
    """What opens a database from its connection: the one call an application makes to get a Database, whichever library
    provides it. A library that provides it says which engines it opens (ENGINES); for
    PostgreSQL it gives a WritableDatabase (and Discoverable), for SQL Server a Database (read only).

    target: the name shown in the monitoring and the errors. schema: the one of the application (PostgreSQL), None for
    the one of the login. pool: the connections kept open, 0 for one per call. timeout: the longest a statement may run,
    in seconds, None for the server's own. slow_ms: from how long a statement is written in the technical journal.
    monitored: False for the database of the application itself, whose queries are not calls to a source. A wrong
    setting raises a DatabaseError of kind setting; a missing driver, of kind driver."""

    def __call__(
        self,
        connection: str,
        *,
        target: str,
        schema: Optional[str] = None,
        pool: int = 0,
        timeout: Optional[float] = None,
        slow_ms: Optional[int] = None,
        monitored: bool = True,
    ) -> Database: ...


@dataclass(frozen=True)
class ColumnInfo:
    """One column as the database describes it: names, types and figures, never a value (so that the description can be
    shown, kept, or given to a language model). null_fraction and distinct come from the statistics of the database,
    None when it has none yet (a table never analysed); distinct is an estimate."""

    name: str
    type: str
    nullable: bool
    primary: bool = False
    comment: str = ""
    null_fraction: Optional[float] = None
    distinct: Optional[int] = None


@dataclass(frozen=True)
class ForeignKeyInfo:
    name: str
    columns: Tuple[str, ...]
    table: str  # schema.table pointed to
    to: Tuple[str, ...]  # its columns


@dataclass(frozen=True)
class IndexInfo:
    name: str
    columns: Tuple[str, ...]  # or the expressions of the index
    unique: bool


@dataclass(frozen=True)
class TableInfo:
    """One table or view: its columns, keys, links to other tables and indexes, and its rows (an estimate of the
    database, None when it has none yet)."""

    schema: str
    name: str
    kind: str  # table, view, materialized view, foreign table, partitioned table
    columns: Tuple[ColumnInfo, ...]
    primary_key: Tuple[str, ...] = ()
    unique: Tuple[Tuple[str, ...], ...] = ()
    foreign_keys: Tuple[ForeignKeyInfo, ...] = ()
    indexes: Tuple[IndexInfo, ...] = ()
    rows: Optional[int] = None
    comment: str = ""

    @property
    def full_name(self) -> str:
        return "%s.%s" % (self.schema, self.name)

    def as_dict(self) -> Dict[str, Any]:
        """Plain JSON (lists, numbers, text): what a screen, a file or a language model receives."""
        return asdict(self)


class Discoverable(Protocol):
    """A database that describes itself: what a person, or a language model, needs to understand it before reading it."""

    def describe(self, schemas: Optional[Sequence[str]] = None) -> List[TableInfo]:
        """The tables and views the login can read, of these schemas (all those it can use when None), by schema and
        name; never a value of a row."""
        ...


def matches(name: str, pattern: str) -> bool:
    """Whether a file name matches a pattern of FileStore.files(), whatever its case."""
    return fnmatch.fnmatch(name.lower(), pattern.lower())


def clean(path: str) -> str:
    """folder/name, whatever slashes were written."""
    return "/".join(part for part in path.replace("\\", "/").split("/") if part not in ("", "."))


def join(*paths: str) -> str:
    return "/".join(part for part in (clean(path) for path in paths) if part)
