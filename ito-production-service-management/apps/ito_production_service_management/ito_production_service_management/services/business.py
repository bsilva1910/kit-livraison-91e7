"""The files of the business loaded (lot 2, 10/12/2026): the catalogue of the services, the register of the contracts,
the budget file. The only place where they are read, checked and written.

A file is first tried: read and checked, nothing written anywhere; the person sees what it holds, the rows refused and
the rows to look at. A file with a row refused is not loaded: all its rows or none. Loaded, its rows go to Data Platform
first (services/data_platform.py), then what Data gives back is read by the same rules and written here, under a new
load: every load is kept with its rows, so the whole history stays. What the screens read is the last load of a kind not
undone. Undoing a load keeps its rows (they say what was loaded) and withdraws it from Data.

The catalogue comes first: the contracts and the budget are checked against the services it holds, and the contracts
against the entities of the legend of the budget file.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from ito_production_service_management.models import ENTITIES, LOAD_NOTES, LOADS, Load, LoadNote
from ito_production_service_management.services import (
    budget_file,
    catalogue_file,
    contracts_file,
    data_platform,
    entities_file,
    files,
    journal,
    recharges_file,
)
from ito_production_service_management.services.files import FileError, Known, Parsed, Row
from ito_production_service_management.settings import Settings

CATALOGUE, CONTRACTS, BUDGET_KIND, RECHARGES_KIND = "services", "contracts", "budget", "recharges"
ENTITIES_KIND = "entities"  # lot 10: the entity referential
KINDS = (ENTITIES_KIND, CATALOGUE, CONTRACTS, BUDGET_KIND, RECHARGES_KIND)  # in the order they are best loaded
LABELS = {
    ENTITIES_KIND: "Entity referential",  # lot 10: the Regent codes and the names of the legal entities
    CATALOGUE: "Catalogue of the services",
    CONTRACTS: "Register of the contracts",
    BUDGET_KIND: "Budget file",
    RECHARGES_KIND: "Recharges received",  # lot 6: software and hardware priced by finance, as they are
}
SHOWN_NOTES = 200  # the notes a load keeps beyond this are counted, not written one by one


class LoadError(Exception):
    """A file that cannot be loaded or undone: nothing is written, the message says why."""


def kind_of(kind: str) -> str:
    if kind not in KINDS:
        raise LoadError("Unknown kind of file: %s (one of %s)." % (kind, ", ".join(KINDS)))
    return kind


def read(settings: Settings, kind: str, path: Path) -> List[Row]:
    """The rows of the file, as they are sent to Data Platform."""
    book = files.workbook(path)
    if kind_of(kind) == CATALOGUE:
        return catalogue_file.read(book, settings.catalogue_sheet)
    if kind == ENTITIES_KIND:
        return entities_file.read(book)
    if kind == CONTRACTS:
        return contracts_file.read(book)
    if kind == RECHARGES_KIND:
        return recharges_file.read(book)
    return budget_file.read(book)


def parse(kind: str, rows: List[Row], known: Known) -> Parsed:
    if kind_of(kind) == CATALOGUE:
        return catalogue_file.parse(rows, known)
    if kind == ENTITIES_KIND:
        return entities_file.parse(rows, known)
    if kind == CONTRACTS:
        return contracts_file.parse(rows, known)
    if kind == RECHARGES_KIND:
        return recharges_file.parse(rows, known)
    return budget_file.parse(rows, known)


def current(session: Any, kind: str) -> Optional[Load]:
    """The last load of the kind that is not undone: what the screens read."""
    return LOADS.first(session, "kind = %s AND undone_at IS NULL", [kind], order="id DESC")


def known(session: Any) -> Known:
    """What a file is checked against: the services of the catalogue (lot 9: and of the tool) and the entities known
    (lot 10: the referential, else the legend of the budget file in place)."""
    from ito_production_service_management.services import catalogue as services_of  # it leans on this module

    referential = current(session, ENTITIES_KIND)
    entities_load = referential or current(session, BUDGET_KIND)
    services = frozenset(services_of.services(session)) or None  # lot 9: the file and the services added in the tool
    codes = frozenset(e.regent_code for e in ENTITIES.find(session, "load_id = %s", [entities_load.id])) if entities_load else None
    return Known(services=services, entities=codes or None, referential=referential is not None)


@dataclass
class Tried:
    """A file read and checked, nothing written: what the person sees before loading it."""

    kind: str
    file_name: str
    rows: int
    parsed: Parsed

    @property
    def loadable(self) -> bool:
        return not self.parsed.refused


def tried(session: Any, settings: Settings, kind: str, path: Path, file_name: str) -> Tried:
    """The file read and checked as it would be loaded (its rows made plain as Data keeps them): nothing written."""
    rows = data_platform.plain_rows(read(settings, kind, path))
    if not rows:
        raise FileError("This file holds no row.")
    return Tried(kind, file_name, len(rows), parse(kind, rows, known(session)))


def load(session: Any, settings: Settings, kind: str, path: Path, *, file_name: str, by: str, at: datetime) -> Load:
    """The file loaded: refused with its first row refused, otherwise kept in Data, read back and written here under a
    new load, journaled. Raises LoadError, FileError or data_platform.DataError: nothing kept then."""
    rows = read(settings, kind, path)
    if not rows:
        raise FileError("This file holds no row.")
    checked = known(session)
    first = parse(kind, data_platform.plain_rows(rows), checked)
    if first.refused:
        note = first.refused[0]
        raise LoadError("%d row(s) refused, nothing is loaded: row %d, %s" % (len(first.refused), note.row_no, note.text))

    def written(row: Load, back: List[Row]) -> Load:
        parsed = parse(kind, back, checked)  # what Data gave back, read by the same rules
        parsed.write(session, row.id)
        _notes(session, row.id, parsed)
        event = journal.record(
            session,
            at=at,
            actor=by,
            action="file.load",
            entity="file",
            entity_id=file_name,
            details={"kind": kind, "load": row.id, "rows": len(back), **parsed.counts, "flagged": len(parsed.flagged)},
        )
        row.journal_id = int(event.id)
        LOADS.update(session, row, "journal_id")
        return row

    return data_platform.loaded(session, settings, kind, rows, file_name=file_name, by=by, at=at, load=written)


def _notes(session: Any, load_id: int, parsed: Parsed) -> None:
    kept = parsed.notes[:SHOWN_NOTES]
    LOAD_NOTES.insert_many(session, (LoadNote(load_id=load_id, sheet=n.sheet, row_no=n.row_no, level=n.level, text=n.text) for n in kept))
    if len(parsed.notes) > SHOWN_NOTES:
        rest = len(parsed.notes) - SHOWN_NOTES
        LOAD_NOTES.insert(
            session, LoadNote(load_id=load_id, level=files.FLAGGED, text="%d more row(s) to look at, not written one by one." % rest)
        )


def undo(session: Any, kind: str, *, by: str, at: datetime) -> Load:
    """The last load of the kind undone: its rows stay (what was loaded), the screens read the load before it; withdrawn
    from Data once the request has ended."""
    last = current(session, kind_of(kind))
    if last is None:
        raise LoadError("No %s is loaded: nothing to undo." % LABELS[kind].lower())
    data_platform.undone(session, last, at, by)
    journal.record(
        session, at=at, actor=by, action="file.unload", entity="file", entity_id=last.file_name, details={"kind": kind, "load": last.id}
    )
    return last


@dataclass
class Standing:
    """Where a kind of file stands: its load in place, the loads before it, what the one in place said."""

    kind: str
    label: str
    current: Optional[Load]
    loads: List[Load]
    notes: List[LoadNote]
    counts: Dict[str, Any]  # what the load in place held, as its line of the journal says


def standing(session: Any) -> List[Standing]:
    """Each kind of file, in the order they are best loaded."""
    out = []
    for kind in KINDS:
        loads = LOADS.find(session, "kind = %s", [kind], order="id DESC")
        now = next((each for each in loads if each.undone_at is None), None)
        notes = LOAD_NOTES.find(session, "load_id = %s", [now.id], order="id") if now else []
        counts: Dict[str, Any] = {}
        if now and now.journal_id:
            said = session.read("SELECT details FROM audit_events WHERE id = %s", [now.journal_id])
            counts = {k: v for k, v in json.loads((said[0]["details"] if said else None) or "{}").items() if k not in ("kind", "load")}
        out.append(Standing(kind, LABELS[kind], now, loads, notes, counts))
    return out
