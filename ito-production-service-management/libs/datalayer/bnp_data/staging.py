"""Staging tables: the copy of each reference source in the database, written by the collection layer (bnp_data)
and read by the application. They are the only contract between the two: the collection layer never touches the tables
of the application, the application never calls a source.

Each load replaces the copy of a source in one transaction and leaves a line in LOADS (what was read, how many
rows were kept or rejected, why). When a source cannot be read, the previous copy stays untouched.

0.6.0 (18/11/2026): the tables are read and written through the contract of the library of the bank
(bnp_shared.sql_store: a dataclass and a Table each), in the schema of the application; the application creates them
in its own migration (bnp_data.staging.ddl() gives the statements).

0.8.0 (19/11/2026): an application alone in its schema says prefix = "" and its tables are source_loads and
source_records; with a prefix they stay <prefix>_src_loads and <prefix>_src_records (sc_src_loads for Snow Certif).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from bnp_data import app
from bnp_shared.sql_store import Table

# The prefix of the application ([tool.bnp-data] of its pyproject.toml): sc for Snow Certif, so that each application
# keeps the names its database already has; empty for an application alone in its own schema (Data).
PREFIX = app.prefix()
LOADS_NAME, RECORDS_NAME = ("%s_src_loads" % PREFIX, "%s_src_records" % PREFIX) if PREFIX else ("source_loads", "source_records")

LOAD_OK, LOAD_PARTIAL, LOAD_FAILED = "ok", "partial", "failed"


@dataclass(kw_only=True)
class SourceLoad:
    """One load of a source into its staging table."""

    id: Optional[int] = None
    source: str  # code of the source (config/sources/<code>.txt)
    started_at: datetime
    finished_at: datetime
    status: str  # ok / partial (some rows rejected) / failed (nothing loaded)
    origin: str = ""  # file or address read (never a password)
    triggered_by: str = "system"
    rows_read: int = 0
    rows_loaded: int = 0
    rows_rejected: int = 0
    exported_at: Optional[datetime] = None  # date of the extract, when the source gives it
    message: str = ""
    rejects_json: str = "[]"  # first rejected rows: line, key, reason
    detail_json: str = "{}"  # what was read that day: columns, key column, correspondences


@dataclass(kw_only=True)
class SourceRecordRow:
    """Copy of the sources declared by a file (config/sources/<source>.txt): one row per key of each source, its typed
    values in JSON under the normalised field names (dates as 2026-03-15, yes/no as true/false)."""

    source: str
    record_key: str
    values_json: str = "{}"
    search_text: str = ""  # the values in lower case, for the search of the viewer
    load_id: int


LOADS = Table(LOADS_NAME, SourceLoad, key=("id",), serial="id")
RECORDS = Table(RECORDS_NAME, SourceRecordRow, key=("source", "record_key"))


def ddl() -> str:
    """The statements that create the two staging tables, for the migration of the application."""
    return (
        (
            "CREATE TABLE {l} (\n    id SERIAL NOT NULL,\n    source VARCHAR(20) NOT NULL,\n"
            "    started_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,\n    finished_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,\n"
            "    status VARCHAR(10) NOT NULL,\n    origin VARCHAR(300) NOT NULL,\n    triggered_by VARCHAR(40) NOT NULL,\n"
            "    rows_read INTEGER NOT NULL,\n    rows_loaded INTEGER NOT NULL,\n    rows_rejected INTEGER NOT NULL,\n"
            "    exported_at TIMESTAMP WITHOUT TIME ZONE,\n    message TEXT NOT NULL,\n    rejects_json TEXT NOT NULL,\n"
            "    detail_json TEXT NOT NULL,\n    PRIMARY KEY (id)\n);\n"
            "CREATE INDEX ix_{l}_source ON {l} (source);\n"
            "CREATE TABLE {r} (\n    source VARCHAR(20) NOT NULL,\n    record_key VARCHAR(200) NOT NULL,\n"
            "    values_json TEXT NOT NULL,\n    search_text TEXT NOT NULL,\n    load_id INTEGER NOT NULL,\n"
            "    PRIMARY KEY (source, record_key),\n"
            "    CONSTRAINT fk_{r}_load FOREIGN KEY(load_id) REFERENCES {l} (id)\n);\n"
            "CREATE INDEX ix_{r}_load_id ON {r} (load_id);\n"
        )
        .replace("{l}", LOADS_NAME)
        .replace("{r}", RECORDS_NAME)
    )
