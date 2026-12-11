"""Loader: writes the typed objects of a get_* service into the staging table of the source, in one transaction.

A load replaces the whole copy (the sources give complete extracts), unless it is told to add to it (replace=False,
0.18.0: a source an application sends load by load, each load keeping its rows beside those of the others). The
sources declared by a file share one table, <prefix>_src_records: a load replaces the rows of its own source only.
Nothing is replaced when the source could not be read or gave no usable row: the previous copy stays and the failed
load is recorded with its reason.

0.6.0: written through the contract (the work of a transaction of the application, interfaces.Writes), the rows of a
load copied at once (COPY) instead of one INSERT each.
"""

from __future__ import annotations

import itertools
import json
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

from bnp_data.common import Collected
from bnp_data.declared import Record
from bnp_data.staging import LOAD_FAILED, LOAD_OK, LOAD_PARTIAL, LOADS, PREFIX, RECORDS, SourceLoad, SourceRecordRow
from bnp_shared.interfaces import Writes
from bnp_shared.sql_store import Table

MAX_REJECTS_KEPT = 200


@dataclass
class LoadReport:
    source: str
    status: str
    origin: str
    rows_read: int = 0
    rows_loaded: int = 0
    rows_rejected: int = 0
    message: str = ""
    warnings: List[str] = field(default_factory=list)
    load_id: Optional[int] = None
    exported_at: Optional[datetime] = None


def _json_value(value: Any) -> Any:
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


_AS_JSON = json.JSONEncoder(ensure_ascii=False).encode  # made once: json.dumps(..., ensure_ascii=False) makes one per call


def record_row(source: str, item: Record, load_id: int) -> SourceRecordRow:
    values: Dict[str, Any] = {}
    for name, value in item.values.items():  # what _json_value gives, the usual types decided here
        kind = type(value)
        if kind is str or value is None:
            values[name] = value
        elif kind is float:
            values[name] = int(value) if value.is_integer() else value
        elif kind is date:
            values[name] = value.isoformat()
        else:
            values[name] = _json_value(value)
    search = " ".join([str(v) for v in values.values() if v is not None and v != ""]).lower()
    return SourceRecordRow(source=source, record_key=item.key, values_json=_AS_JSON(values), search_text=search, load_id=load_id)


# source -> (staging table, builder of one row); a source not listed is a declared one (<prefix>_src_records)
TABLES: Dict[str, Tuple[Table[Any], Callable[[Any, int], Any]]] = {}


MAX_COLUMNS_KEPT = 200  # a table nobody expected: the detail of a load keeps what a screen can show


def _detail(collected: Optional[Collected]) -> Dict[str, Any]:
    """What a screen needs, months later, to say why a load gave what it gave: the columns the extract really gave, the
    one that fed the key, and the file of correspondences at work that day. Never a value, never a password."""
    if collected is None:
        return {}
    return {
        "columns": [str(name) for name in collected.columns[:MAX_COLUMNS_KEPT]],
        "key_column": collected.key_column,
        "columns_file": collected.columns_file,
    }


def record_failure(
    work: Writes,
    source: str,
    origin: str,
    reason: str,
    started: datetime,
    now: datetime,
    triggered_by: str = "system",
    collected: Optional[Collected] = None,
) -> LoadReport:
    read = collected.read_rows if collected else 0
    rejects = [asdict(r) for r in collected.rejects] if collected else []
    load = LOADS.insert(
        work,
        SourceLoad(
            source=source,
            started_at=started,
            finished_at=now,
            status=LOAD_FAILED,
            origin=origin[:300],
            triggered_by=triggered_by,
            message=reason,
            rows_read=read,
            rows_rejected=len(rejects),
            rejects_json=json.dumps(rejects[:MAX_REJECTS_KEPT], ensure_ascii=False),
            detail_json=json.dumps(_detail(collected), ensure_ascii=False),
        ),
    )
    return LoadReport(source, LOAD_FAILED, origin, read, 0, len(rejects), reason, list(collected.warnings) if collected else [], load.id)


def _copy(work: Writes, table: Table[Any], rows: Iterator[Any]) -> int:
    """The rows written by COPY as they are built (0.9.0): Table.insert_many makes the list of them first, which for a
    large source held every row twice, as an object and as its text."""
    first = next(rows, None)
    if first is None:
        return 0
    names = [c for c in table.columns if c != table.serial or getattr(first, c) is not None]
    return work.load(table.name, names, ([getattr(row, c) for c in names] for row in itertools.chain([first], rows)))


def load(
    work: Writes, collected: Collected, started: datetime, now: datetime, triggered_by: str = "system", replace: bool = True
) -> LoadReport:
    """The typed objects written as the copy of the source, in place of the rows of before; beside them when replace is
    False (0.18.0: the rows of the loads before kept, each row naming its load)."""
    table: Table[Any]
    build: Callable[[Any, int], Any]
    code = collected.source
    table, build = TABLES.get(code) or (RECORDS, lambda item, load_id: record_row(code, item, load_id))
    if not collected.items:
        return _nothing(work, collected, started, now, triggered_by)
    load_row = _begin(work, collected, len(collected.items), started, now, triggered_by)
    number = int(load_row.id or 0)  # numbered by the database
    if replace and table is RECORDS:
        table.delete_where(work, "source = %s", [code])
    elif replace:  # a staging table of its own: the whole copy is the source
        table.delete_where(work, "true")
    _copy(work, table, (build(item, number) for item in collected.items))
    return _report(collected, load_row)


def _nothing(work: Writes, collected: Collected, started: datetime, now: datetime, triggered_by: str) -> LoadReport:
    reason = "; ".join(collected.warnings) or "No usable row"
    return record_failure(work, collected.source, collected.origin, reason + " - previous copy kept", started, now, triggered_by, collected)


def _begin(
    work: Writes, collected: Collected, loaded: int, started: datetime, now: datetime, triggered_by: str, load_id: Optional[int] = None
) -> SourceLoad:
    """The line of a load that has rows to write, numbered by the database (or under the number reserved for it)."""
    rejects = [asdict(r) for r in collected.rejects]
    return LOADS.insert(
        work,
        SourceLoad(
            id=load_id,
            source=collected.source,
            started_at=started,
            finished_at=now,
            status=LOAD_PARTIAL if rejects else LOAD_OK,
            origin=collected.origin[:300],
            triggered_by=triggered_by,
            rows_read=collected.read_rows,
            rows_loaded=loaded,
            rows_rejected=len(rejects),
            exported_at=collected.exported_at,
            message="; ".join(collected.warnings),
            rejects_json=json.dumps(rejects[:MAX_REJECTS_KEPT], ensure_ascii=False),
            detail_json=json.dumps(_detail(collected), ensure_ascii=False),
        ),
    )


def _report(collected: Collected, load_row: SourceLoad) -> LoadReport:
    return LoadReport(
        collected.source,
        load_row.status,
        collected.origin,
        collected.read_rows,
        load_row.rows_loaded,
        load_row.rows_rejected,
        load_row.message,
        list(collected.warnings),
        load_row.id,
        collected.exported_at,
    )


# ------------------------------------------------------------------ through a temporary table of the database (0.11.0)
#
# The records of a declared source written as they are typed, never held (Bruno, 20/11/2026: "fais passer les
# enregistrements typés par une table temporaire"): stage() copies them (COPY) into a temporary table of the
# transaction, load_staged() makes them the copy of the source by one statement of the database, and whoever only
# wants to know what a load would do compares the two tables there (INCOMING), then calls unstage(). The table is
# created on the fly and goes with the transaction (ON COMMIT DROP): no migration, but the account of the application
# must be allowed temporary tables (TEMP on its database, which PostgreSQL gives by default).

INCOMING = "%s_src_incoming" % PREFIX if PREFIX else "source_incoming"
INCOMING_COLUMNS = ("source", "line", "record_key", "values_json", "search_text")
STAGED_AT_ONCE = 5000  # records copied at a time: what is held of a source while it is loaded


def incoming(work: Writes, source: str) -> None:
    """The temporary table of the transaction, made when it is not there yet, without what was staged in it for this
    source (0.18.0: whoever fills it by a statement of the database, then calls load_staged)."""
    work.execute(
        "CREATE TEMPORARY TABLE IF NOT EXISTS %s (source VARCHAR(20) NOT NULL, line INTEGER NOT NULL, "
        "record_key VARCHAR(200) NOT NULL, values_json TEXT NOT NULL, search_text TEXT NOT NULL) ON COMMIT DROP" % INCOMING
    )
    unstage(work, source)


def stage(work: Writes, source: str, records: Iterator[Record]) -> int:
    """The records of a source copied into the temporary table as they come, STAGED_AT_ONCE at a time, in their order
    (line); those staged before for the same source in this transaction are replaced. The records staged."""
    incoming(work, source)

    staged = 0
    for batch in itertools.batched(enumerate(records, start=1), STAGED_AT_ONCE, strict=False):  # taken before they are copied: the
        rows = []  # records may be read through this very connection (rows staged by the application), busy while it copies
        for line, item in batch:
            row = record_row(source, item, 0)
            rows.append([source, line, row.record_key, row.values_json, row.search_text])
        staged += work.load(INCOMING, INCOMING_COLUMNS, rows)
    return staged


def unstage(work: Writes, source: str) -> None:
    work.execute("DELETE FROM %s WHERE source = %%s" % INCOMING, [source])  # noqa: S608 (a constant)


def load_staged(
    work: Writes,
    collected: Collected,
    staged: int,
    started: datetime,
    now: datetime,
    triggered_by: str = "system",
    replace: bool = True,
    load_id: Optional[int] = None,
) -> LoadReport:
    """load, for the records stage() copied (staged of them): they replace the copy of the source by one statement of
    the database. Nothing is replaced when there is none, as load does. replace=False (0.18.0): they are added beside
    the rows of the loads before; load_id: the number reserve() gave the load beforehand."""
    code = collected.source
    if code in TABLES:
        raise ValueError("Source %s has a staging table of its own: load it with load()" % code)
    if not staged:
        unstage(work, code)
        return _nothing(work, collected, started, now, triggered_by)
    load_row = _begin(work, collected, staged, started, now, triggered_by, load_id)
    if replace:
        RECORDS.delete_where(work, "source = %s", [code])
    work.execute(
        "INSERT INTO %s (source, record_key, values_json, search_text, load_id) "  # noqa: S608 (constants)
        "SELECT source, record_key, values_json, search_text, %%s FROM %s WHERE source = %%s" % (RECORDS.name, INCOMING),
        [int(load_row.id or 0), code],
    )
    unstage(work, code)
    return _report(collected, load_row)


def reserve(work: Writes) -> int:
    """A number for a load to come, taken now from the numbers of the loads (0.18.0: a load an application opens, then
    sends in several calls, is known by it from the start; load_staged writes it under that number)."""
    found = work.read("SELECT nextval(pg_get_serial_sequence(%s, 'id')) AS id", [LOADS.name])
    return int(found[0]["id"])
