"""Sources known by the collection layer and run(): read a source through the reader named by its setting, then load
it into its staging table. A declared source = one file config/sources/<source>.txt (see declared.py), loaded into the
shared table <prefix>_src_records. A source written in code by the application (its own get service, its own staging
table) is given here by register(), from the application: bnp-data never holds a source of one application."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence

from bnp_data import declared, loader, models, standards
from bnp_data.common import Collected, Schema, load_column_names
from bnp_data.readers import Row, SourceUnavailable, reader_for
from bnp_shared.interfaces import Writes
from bnp_shared.sql_access import Reader
from bnp_shared.sql_store import Table


@dataclass(frozen=True)
class Source:
    schema: Schema
    get: Callable[..., Collected]  # (reader, column names, rules of the Data quality screen)
    write_extract: Callable[..., Any]

    @property
    def code(self) -> str:
        return self.schema.source

    @property
    def label(self) -> str:
        return self.schema.label


SOURCES: Dict[str, Source] = {}
DECLARED: Dict[str, declared.Declared] = declared.load_dir()
SOURCES.update({code: Source(d.schema, d.get, d.write_extract) for code, d in DECLARED.items()})
CODED: Dict[str, Source] = {}  # the sources the application wrote in code, given by register()


def register(
    schema: Schema,
    get: Callable[..., Collected],
    write_extract: Callable[..., Any],
    table: Optional[Table[Any]] = None,
    build: Optional[Callable[[Any, int], Any]] = None,
) -> Source:
    """A source written in code by the application: its schema, its get service (rows of any reader -> typed objects),
    the writer of a fictive extract, and its own staging table with the builder of one of its rows (without table, the
    shared table of the declared sources). It comes before the declared ones, as the application lists them; a code
    already declared by a file is refused."""
    code = schema.source
    if code in DECLARED:
        raise ValueError("Source %s is already declared by config/sources/%s.txt" % (code, code))
    source = Source(schema, get, write_extract)
    CODED[code] = source
    if table is not None:
        if build is None:
            raise ValueError("Source %s: a staging table needs the builder of its rows" % code)
        loader.TABLES[code] = (table, build)
    ordered = {**CODED, **{c: s for c, s in SOURCES.items() if c not in CODED}}
    SOURCES.clear()
    SOURCES.update(ordered)
    return source


MODELS: Dict[str, models.Model] = models.load_dir()  # config/models/*.txt: what the application reads above the sources
_problems = models.problems(MODELS, DECLARED)
if _problems:
    raise ValueError("Models and sources do not hold together: " + "; ".join(_problems))


def model_rows(reader: Reader, model: str, only: Optional[Sequence[str]] = None) -> List[models.Row]:
    """Every row of a functional model, whatever the sources that bring it."""
    return models.rows(reader, MODELS[model], DECLARED, only)


def sources_of(model: str) -> List[str]:
    return models.sources_of(model, DECLARED)


def run(
    work: Writes,
    code: str,
    spec: str,
    now: Callable[[], datetime],
    *,
    columns_file: str = "",
    demo: Optional[Sequence[Row]] = None,
    triggered_by: str = "system",
    rules: Optional[standards.Rules] = None,
    connections: Optional[Mapping[str, str]] = None,
) -> loader.LoadReport:
    """Reads and loads one source. Never raises for a source problem: the failure is recorded and reported."""
    source = SOURCES[code]
    started = now()
    origin = spec or "demo"
    try:
        reader = reader_for(spec, demo, connections)
        origin = reader.origin
        collected = source.get(reader, load_column_names(source.schema, columns_file), rules)
        collected.columns_file = columns_file  # kept with the load: which correspondences were at work that day
    except (SourceUnavailable, ValueError, OSError) as exc:
        return loader.record_failure(work, code, origin, str(exc), started, now(), triggered_by)
    return loader.load(work, collected, started, now(), triggered_by)
