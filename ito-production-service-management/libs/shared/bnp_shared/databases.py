"""The one place that opens a database (19/11/2026, Bruno: the connectors tested here first, then taken over by the
library of the CTO Office, "le même contrat d'interface"). An application, and the libraries it carries, never name a
connector to read or write a database: they call connect(), which gives an interfaces.Database (a WritableDatabase for
PostgreSQL), and keep to the contract.

    database = databases.connect("postgresql://svc@db1:5432/ref", target="Referential")
    rows = database.read("SELECT code, name FROM ref WHERE kind = %s", ["vendor"], limit=100)

Which library opens it: the module PROVIDER of the library of the CTO Office when it is installed and opens that engine
(its connect() is an interfaces.Opener, its ENGINES the engines it opens), else the connectors of this package
(postgres, sqlserver). Nothing to change in an application the day the bank provides them, engine by engine: the
library of the bank is preferred as soon as it says it opens the engine. stream() gives the rows of a query as they
come, by the database itself when it can (interfaces.Streamable), else from its whole result. The stand-in of the development workstation
(libs/cto-office-standin) may provide the module to play that path; library() says which one is used, for check."""

from __future__ import annotations

import importlib
from typing import Any, Dict, Iterator, List, Optional, Tuple, cast

from bnp_shared import interfaces

PROVIDER = "cto_office.databases"  # connect(connection, *, target, schema, pool, timeout, slow_ms, monitored), ENGINES
OWN = "bnp-shared"


def _provider() -> Optional[Any]:
    try:
        return importlib.import_module(PROVIDER)
    except ImportError:
        return None


def chosen(engine: str) -> Tuple[str, Optional[interfaces.Opener]]:
    """The library that opens this engine and its Opener (None: the connectors of this package)."""
    module = _provider()
    if module is not None and engine in tuple(getattr(module, "ENGINES", ())) and callable(getattr(module, "connect", None)):
        name = "cto-office (stand-in)" if getattr(module, "STANDIN", False) else "cto-office"
        return name, cast(interfaces.Opener, module.connect)
    return OWN, None


def library(engine: str = "postgresql") -> str:
    """Which library opens this engine on this machine (never connects): cto-office, its stand-in, or bnp-shared."""
    return chosen(engine)[0]


def own(
    connection: str,
    *,
    target: str,
    schema: Optional[str] = None,
    pool: int = 0,
    timeout: Optional[float] = None,
    slow_ms: Optional[int] = None,
    monitored: bool = True,
) -> interfaces.Database:
    """The database opened by the connectors of this package (an interfaces.Opener): what the library of the bank does
    in its own way, and what its stand-in gives back."""
    engine = interfaces.engine_of(connection)
    if engine == "postgresql":
        from bnp_shared import postgres

        return postgres.Database(connection, target=target, schema=schema, pool=pool, timeout=timeout, slow_ms=slow_ms, monitored=monitored)
    if engine == "sqlserver":
        from bnp_shared import sqlserver

        if schema:
            raise interfaces.DatabaseError("%s: a schema is chosen for PostgreSQL only." % target, kind="setting")
        return sqlserver.Database(connection, target=target)
    raise interfaces.DatabaseError(
        "%s: the connection names no database this library opens: PostgreSQL "
        "(postgresql://...) or SQL Server (Server=...;Database=...)." % target,
        kind="setting",
    )


def connect(
    connection: str,
    *,
    target: str = "Database",
    schema: Optional[str] = None,
    pool: int = 0,
    timeout: Optional[float] = None,
    slow_ms: Optional[int] = None,
    monitored: bool = True,
) -> interfaces.Database:
    """The database a connection names, opened by the library chosen for its engine (an interfaces.Opener itself)."""
    engine = interfaces.engine_of(connection)
    _name, opener = chosen(engine)
    return (opener or own)(connection, target=target, schema=schema, pool=pool, timeout=timeout, slow_ms=slow_ms, monitored=monitored)


def connect_writable(
    connection: str,
    *,
    target: str = "Database",
    schema: Optional[str] = None,
    pool: int = 0,
    timeout: Optional[float] = None,
    slow_ms: Optional[int] = None,
    monitored: bool = True,
) -> interfaces.WritableDatabase:
    """A database to write (the one of an application): refused when the engine is read only (SQL Server)."""
    database = connect(connection, target=target, schema=schema, pool=pool, timeout=timeout, slow_ms=slow_ms, monitored=monitored)
    if not callable(getattr(database, "transaction", None)):
        database.close()
        raise interfaces.DatabaseError("%s: this database is read only here; an application writes in PostgreSQL." % target, kind="setting")
    return cast(interfaces.WritableDatabase, database)


def stream(
    database: interfaces.Database, query: str, params: interfaces.Params = None, size: int = interfaces.STREAM_ROWS
) -> interfaces.Stream:
    """The rows of a query as they come (0.23.0): by the database itself when it provides it (interfaces.Streamable,
    never the whole result held), else read whole by Database.read and given the same way, so that the caller does not
    depend on what the library of the bank provides."""
    own_stream = getattr(database, "stream", None)
    if callable(own_stream):
        return cast(interfaces.Stream, own_stream(query, params, size))
    return _Whole(database.read(query, params))


class _Whole:
    """A stream over a result already read whole (a library that provides Database.read only)."""

    def __init__(self, rows: List[Dict[str, Any]]) -> None:
        self._rows = rows
        self.columns: List[str] = list(rows[0]) if rows else []

    def __iter__(self) -> Iterator[Dict[str, Any]]:
        rows, self._rows = self._rows, []
        yield from rows

    def close(self) -> None:
        self._rows = []
