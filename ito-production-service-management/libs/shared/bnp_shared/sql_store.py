"""The tables of an application through the contract (interfaces): each table is a plain dataclass and one Table that
reads and writes it in parameterised SQL. Not an ORM: nothing is written that the code does not ask for (a changed
attribute is written by update(), never by itself), no object is cached, no query is made behind the code's back.

    @dataclass
    class Source:
        code: str
        label: str
        expected_hours: int = 24
        last_refresh_at: Optional[datetime] = None

    SOURCES = Table("bd_sources", Source, key=("code",))

    with database.transaction() as work:
        source = SOURCES.get(work, "RISK") or SOURCES.insert(work, Source("RISK", "Risk 360"))
        source.last_refresh_at = now
        SOURCES.update(work, source, "last_refresh_at")
    late = SOURCES.find(database, "last_refresh_at < %s", [limit], order="code")

A where or an order is SQL written in the code of the application, on the columns of the table; the values always go
in params (%s), never into the SQL. A reader is anything with read() (the database, or the work of a transaction); a
writer is the work of a transaction. open_database() makes the database of the application from its settings.
"""

from __future__ import annotations

import dataclasses
import itertools
from typing import Any, Dict, Iterable, List, Optional, Sequence, Type

from bnp_shared import databases, interfaces
from bnp_shared.config import CoreSettings
from bnp_shared.postgres import PostgresError, quoted
from bnp_shared.sql_access import Reader


def open_database(settings: CoreSettings, target: str = "Database") -> interfaces.WritableDatabase:
    """The database of the application, as its settings say (DATABASE_URL, DATABASE_SCHEMA, DATABASE_POOL,
    DATABASE_TIMEOUT, DATABASE_SLOW_MS): its own schema, a pool, never recorded as a call to a source. Opened by
    databases.connect_writable (0.21.0): the library of the bank the day it provides PostgreSQL."""
    return databases.connect_writable(
        settings.database_url,
        target=target,
        schema=settings.database_schema or None,
        pool=settings.database_pool,
        timeout=settings.database_timeout or None,
        slow_ms=settings.database_slow_ms,
        monitored=False,
    )


class Table[T]:
    """One table of the application and the dataclass of its rows (its fields: the columns, in their order)."""

    def __init__(self, name: str, row: Type[T], key: Sequence[str], serial: Optional[str] = None) -> None:
        if not dataclasses.is_dataclass(row):
            raise PostgresError("Table %s: its rows must be a dataclass." % name, kind="setting")
        self.name = name
        self.row = row
        self.columns = [f.name for f in dataclasses.fields(row)]
        self.key = tuple(key)
        # the column the database numbers (bigserial): left out of a write while it is None. Usually the key; it may be
        # another column when the key is a business one (entity, day), for save()
        self.serial = serial
        if not self.key or not set(self.key) <= set(self.columns) or (serial is not None and serial not in self.columns):
            raise PostgresError("Table %s: its key %s must be fields of %s." % (name, list(key), row.__name__), kind="setting")
        self._table = quoted(name)
        self._quoted = {c: quoted(c, 1) for c in self.columns}
        self._select = ", ".join(self._quoted[c] for c in self.columns)
        self._where_key = " AND ".join("%s = %%s" % self._quoted[c] for c in self.key)

    def _make(self, found: Dict[str, Any]) -> T:
        return self.row(**found)

    def _key_of(self, item: T) -> List[Any]:
        return [getattr(item, c) for c in self.key]

    def get(self, reader: Reader, *key: Any) -> Optional[T]:
        """The row of this key, None when there is none."""
        if len(key) != len(self.key):
            raise PostgresError("Table %s: its key is %s." % (self.name, ", ".join(self.key)), kind="setting")
        rows = reader.read("SELECT %s FROM %s WHERE %s" % (self._select, self._table, self._where_key), list(key))
        return self._make(rows[0]) if rows else None

    def find(
        self,
        reader: Reader,
        where: str = "",
        params: interfaces.Params = None,
        order: str = "",
        limit: Optional[int] = None,
        offset: int = 0,
    ) -> List[T]:
        """The rows that meet where (SQL on the columns, its values in params), in the order asked."""
        sql = "SELECT %s FROM %s" % (self._select, self._table)
        if where:
            sql += " WHERE " + where
        if order:
            sql += " ORDER BY " + order
        if limit is not None:
            sql += " LIMIT %d" % int(limit)
        if offset:
            sql += " OFFSET %d" % int(offset)
        return [self._make(r) for r in reader.read(sql, params)]

    def first(self, reader: Reader, where: str = "", params: interfaces.Params = None, order: str = "") -> Optional[T]:
        found = self.find(reader, where, params, order, limit=1)
        return found[0] if found else None

    def count(self, reader: Reader, where: str = "", params: interfaces.Params = None) -> int:
        sql = "SELECT count(*) AS n FROM %s" % self._table + (" WHERE " + where if where else "")
        return int(reader.read(sql, params)[0]["n"])

    def _written(self, item: T) -> List[str]:
        return [c for c in self.columns if not (c == self.serial and getattr(item, c) is None)]

    def insert(self, work: interfaces.Writes, item: T) -> T:
        """Writes the row; the key the database numbers, and the defaults it gives, are set back on the item."""
        names = self._written(item)
        found = work.read(
            "INSERT INTO %s (%s) VALUES (%s) RETURNING %s"
            % (self._table, ", ".join(self._quoted[c] for c in names), ", ".join(["%s"] * len(names)), self._select),
            [getattr(item, c) for c in names],
        )[0]
        for column, value in found.items():
            setattr(item, column, value)
        return item

    def insert_many(self, work: interfaces.Writes, items: Iterable[T]) -> int:
        """Many rows at once (COPY): the key the database numbers is left to it; nothing is set back on the items. The
        items are taken as they come, never all held at once (0.26.0): a generator of a large load stays small."""
        given = iter(items)
        first = next(given, None)
        if first is None:
            return 0
        names = [c for c in self.columns if c != self.serial or getattr(first, c) is not None]
        return work.load(self.name, names, ([getattr(item, c) for c in names] for item in itertools.chain([first], given)))

    def update(self, work: interfaces.Writes, item: T, *only: str) -> int:
        """Writes the fields of the item (only those named, when named; never its key): the rows changed, 0 or 1."""
        names = list(only) or [c for c in self.columns if c not in self.key]
        unknown = [n for n in names if n not in self.columns or n in self.key]
        if unknown:
            raise PostgresError("Table %s: %s cannot be updated (not a field, or its key)." % (self.name, unknown), kind="setting")
        return work.execute(
            "UPDATE %s SET %s WHERE %s" % (self._table, ", ".join("%s = %%s" % self._quoted[n] for n in names), self._where_key),
            [getattr(item, n) for n in names] + self._key_of(item),
        )

    def save(self, work: interfaces.Writes, item: T) -> T:
        """Writes the row, or replaces the one of the same key (INSERT ... ON CONFLICT DO UPDATE)."""
        names = self._written(item)
        others = [c for c in names if c not in self.key and c != self.serial]
        change = (
            "DO UPDATE SET " + ", ".join("%s = EXCLUDED.%s" % (self._quoted[c], self._quoted[c]) for c in others)
            if others
            else "DO NOTHING"
        )
        found = work.read(
            "INSERT INTO %s (%s) VALUES (%s) ON CONFLICT (%s) %s RETURNING %s"
            % (
                self._table,
                ", ".join(self._quoted[c] for c in names),
                ", ".join(["%s"] * len(names)),
                ", ".join(self._quoted[c] for c in self.key),
                change,
                self._select,
            ),
            [getattr(item, c) for c in names],
        )
        for column, value in (found[0] if found else {}).items():
            setattr(item, column, value)
        return item

    def delete(self, work: interfaces.Writes, item: T) -> int:
        return work.execute("DELETE FROM %s WHERE %s" % (self._table, self._where_key), self._key_of(item))

    def delete_where(self, work: interfaces.Writes, where: str, params: interfaces.Params = None) -> int:
        """The rows that meet where are deleted; where is required (an empty one would empty the table)."""
        if not where.strip():
            raise PostgresError("Table %s: say which rows to delete." % self.name, kind="setting")
        return work.execute("DELETE FROM %s WHERE %s" % (self._table, where), params)
