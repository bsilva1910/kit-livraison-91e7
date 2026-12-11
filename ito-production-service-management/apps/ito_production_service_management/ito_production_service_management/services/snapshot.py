"""Every row of ITO Production Service Management at once (lot 80, 25/11/2026): read whole, and written back whole in place of what the
database holds. What the copies of the database (backup.py) and the copies of the data (data_copy.py) are made of.

Every table of models.ORDERED, and the sealed journal with them (audit_events and psm_journal_seals: a copy of the
database is the whole database, as the SQLite file was), each read in the order of its key. Written back in one
transaction: every table emptied, the rows written parents first (COPY), a unit or a plug under another one written
without its parent first and given it once every row is in, the numbering of each table set after its last row.
"""

from __future__ import annotations

import dataclasses
import sys
import typing
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from bnp_shared import interfaces
from bnp_shared.sql_access import Reader
from bnp_shared.sql_journal import Event
from ito_production_service_management import models

# The migrations after 0001_initial, in their order, and the columns each one added (nullable): a database or a copy
# of before them is read with these columns empty (a copy of the data)
ADDED: Tuple[Tuple[str, Mapping[str, Tuple[str, ...]]], ...] = ()
FIRST = "0001_initial"


def added_since(revision: str, here: str = "") -> Optional[Dict[str, Tuple[str, ...]]]:
    """The columns added by the migrations after revision, up to here (by default the last one), by table; None for a
    revision this version does not know, or one after here."""
    names = [FIRST] + [name for name, _ in ADDED]
    here = here or names[-1]
    if revision not in names or here not in names or names.index(revision) > names.index(here):
        return None
    out: Dict[str, Tuple[str, ...]] = {}
    for _name, columns in ADDED[names.index(revision) : names.index(here)]:
        for table, added in columns.items():
            out[table] = out.get(table, ()) + tuple(added)
    return out


# A row of a table under another one of the same table (the parent may come later in the order of the keys)
SELF: Dict[str, str] = {}


@dataclass(frozen=True)
class Part:
    """One table: its name, its columns, its key, the column the database numbers, and the kind of each column."""

    name: str
    columns: Tuple[str, ...]
    key: Tuple[str, ...]
    serial: Optional[str]
    kinds: Mapping[str, str]  # column -> date, datetime, bool, float, int, str


def _kinds(row: type) -> Dict[str, str]:
    hints = typing.get_type_hints(row, vars(sys.modules[row.__module__]))
    found = {}
    for f in dataclasses.fields(row):
        hint = hints[f.name]
        args = [a for a in typing.get_args(hint) if a is not type(None)]
        base = args[0] if args else hint
        found[f.name] = {datetime: "datetime", date: "date", bool: "bool", float: "float", int: "int"}.get(base, "str")
    return found


def _part(table: Any) -> Part:
    return Part(table.name, tuple(table.columns), tuple(table.key), table.serial, _kinds(table.row))


# The sealed journal: the shared table of the events (the rows of this schema) and the seals of ITO Production Service Management
EVENTS = Part("audit_events", tuple(f.name for f in dataclasses.fields(Event)), ("id",), "id", _kinds(Event))
SEALS = Part(
    models.SEALS_TABLE, ("event_id", "prev_hash", "hash"), ("event_id",), None, {"event_id": "int", "prev_hash": "str", "hash": "str"}
)
PARTS: Tuple[Part, ...] = tuple(_part(t) for t in models.ORDERED) + (EVENTS, SEALS)
BY_NAME = {p.name: p for p in PARTS}

Rows = List[List[Any]]
Picture = Dict[str, Rows]  # table -> its rows, each in the order of Part.columns


def _quoted(name: str) -> str:
    return '"%s"' % name


def read_all(reader: Reader) -> Picture:
    """Every row of every table, in the order of its key. A column or a table a migration still to come adds (the copy
    init-db takes before migrating, ADDED) is read empty."""
    held: Dict[str, set] = {}
    for r in reader.read("SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = current_schema()"):
        held.setdefault(r["table_name"], set()).add(r["column_name"])
    out: Picture = {}
    for part in PARTS:
        if part.name not in held:  # a table a migration still to come adds (ADDED): read empty
            out[part.name] = []
            continue
        there = [c for c in part.columns if c in held.get(part.name, part.columns)]
        sql = "SELECT %s FROM %s ORDER BY %s" % (  # noqa: S608 (names of the tables of ITO Production Service Management)
            ", ".join(_quoted(c) for c in there),
            part.name,
            ", ".join(_quoted(c) for c in part.key),
        )
        out[part.name] = [[r.get(c) for c in part.columns] for r in reader.read(sql)]
    return out


def counts(reader: Reader) -> Dict[str, int]:
    """How many rows each table holds."""
    return {p.name: int(reader.read("SELECT count(*) AS n FROM %s" % p.name)[0]["n"]) for p in PARTS}  # noqa: S608 (names of the tables of ITO Production Service Management)


def write_all(work: interfaces.Writes, picture: Mapping[str, Rows]) -> Dict[str, int]:
    """Every table emptied, then the rows of the picture written (a table it does not name stays empty). Gives the rows
    written by table. The caller holds the transaction: nothing is kept if anything fails."""
    work.execute("TRUNCATE %s RESTART IDENTITY" % ", ".join(p.name for p in PARTS))
    written: Dict[str, int] = {}
    for part in PARTS:
        rows = picture.get(part.name) or []
        parent = SELF.get(part.name)
        at = part.columns.index(parent) if parent else -1
        later: List[Tuple[Any, Any]] = []
        if parent:
            key = part.columns.index(part.key[0])
            later = [(r[key], r[at]) for r in rows if r[at] is not None]
            rows = [r[:at] + [None] + r[at + 1 :] for r in rows]
        written[part.name] = work.load(part.name, list(part.columns), rows) if rows else 0
        if later:
            work.execute_many(
                "UPDATE %s SET %s = %%s WHERE %s = %%s" % (part.name, parent, part.key[0]),  # noqa: S608 (names of ITO Production Service Management)
                [[value, key] for key, value in later],
            )
        if part.serial:
            work.execute(
                "SELECT setval(pg_get_serial_sequence(%%s, %%s), COALESCE((SELECT max(%s) FROM %s), 0) + 1, false)"  # noqa: S608 (names of the tables of ITO Production Service Management)
                % (part.serial, part.name),
                [part.name, part.serial],
            )
    return written


# ---------------------------------------------------------------- values outside the database (a file, SQLite)


def to_text(part: Part, rows: Iterable[Sequence[Any]]) -> List[List[Any]]:
    """The rows as a file of JSON keeps them: a date and a timestamp written in ISO."""
    return [[v.isoformat() if isinstance(v, (date, datetime)) else v for v in row] for row in rows]


def from_text(part: Part, rows: Iterable[Sequence[Any]]) -> Rows:
    """The rows of a file of JSON, or of a SQLite database (dates as texts, booleans as 0 and 1), as the database takes
    them."""
    kinds = [part.kinds.get(c, "str") for c in part.columns]
    return [[_value(kind, v) for kind, v in zip(kinds, row, strict=True)] for row in rows]


def _value(kind: str, value: Any) -> Any:
    if value is None:
        return None
    if kind == "datetime":
        return value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
    if kind == "date":
        if isinstance(value, datetime):
            return value.date()
        return value if isinstance(value, date) else date.fromisoformat(str(value)[:10])
    if kind == "bool":
        return bool(value)
    if kind == "float":
        return float(value)
    if kind == "int":
        return int(value)
    return value


def too_long(reader: Reader, picture: Mapping[str, Rows]) -> List[str]:
    """The values a column of the database would refuse for their length (SQLite kept them): table.column and how many."""
    sizes: Dict[Tuple[str, str], int] = {}
    for r in reader.read(
        "SELECT table_name, column_name, character_maximum_length AS n FROM information_schema.columns "
        "WHERE table_schema = current_schema() AND character_maximum_length IS NOT NULL"
    ):
        sizes[(r["table_name"], r["column_name"])] = int(r["n"])
    out = []
    for part in PARTS:
        for i, column in enumerate(part.columns):
            size = sizes.get((part.name, column))
            if size is None:
                continue
            over = sum(1 for row in picture.get(part.name) or [] if isinstance(row[i], str) and len(row[i]) > size)
            if over:
                out.append("%s.%s: %d value(s) longer than %d characters" % (part.name, column, over, size))
    return out
