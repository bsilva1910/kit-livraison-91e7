"""The entity referential (lot 10, 11/12/2026, EX-103; docs/format-referentiel-entites.md): the entities of the group,
each with its Regent code and the name of its legal entity written exactly as in the official referential of the bank.
Until the official referential is reached (by Data Platform, as the other files), it is loaded as a file of the business.

Hypothesis to confirm with the team: one sheet, a row of titles with Regent code in A and Legal entity name in B, then
Country, Business line and Status (Active or Closed) if the file has them. A row without a code or a name, or a code
already met, refuses the file: the referential is the one place the names come from. A closed entity stays known (the
lines and the contracts still name it) and is no longer chosen.
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Sequence

from ito_production_service_management.models import ENTITIES, NEW, Entity
from ito_production_service_management.services import files
from ito_production_service_management.services.files import FLAGGED, REFUSED, Known, Note, Parsed, Row

COLUMNS = ("code", "name", "country", "business_line", "status")
CHECKS = {0: "Regent code", 1: "Legal entity name"}
STATUSES = ("Active", "Closed")
TITLES = "Regent code, Legal entity name, Country, Business line, Status"


def read(book: Dict[str, files.Grid]) -> List[Row]:
    """The rows of the first sheet that has the row of titles of the referential."""
    for _, grid in book.items():
        head = files.header_row(grid, CHECKS)
        if head is not None:
            return [(at + 1, files.cells_of(row, COLUMNS)) for at, row in enumerate(grid) if at > head and not files.empty_row(row)]
    raise files.FileError("This is not the entity referential: no row of titles %s." % TITLES)


def code_of(value: Any) -> str:
    text = files.text(value)
    return text[:-2] if text.endswith(".0") else text


def parse(rows: Sequence[Row], known: Known) -> Parsed:  # noqa: ARG001  (the referential is checked against nothing)
    notes: List[Note] = []
    items: List[Entity] = []
    first: Dict[str, int] = {}

    def note(row_no: int, level: str, said: str) -> None:
        notes.append(Note("entities", row_no, level, said))

    for row_no, cells in rows:
        code, name = code_of(cells.get("code")), files.text(cells.get("name"))
        if not code:
            note(row_no, REFUSED, "No Regent code (column A).")
            continue
        if code in first:
            note(row_no, REFUSED, "The Regent code %s is already on row %d: each code is one entity." % (code, first[code]))
            continue
        if not name:
            note(row_no, REFUSED, "No legal entity name (column B) for the Regent code %s." % code)
            continue
        first[code] = row_no
        status = files.text(cells.get("status")).capitalize() or "Active"
        if status not in STATUSES:
            note(row_no, FLAGGED, "Status (column E) is neither Active nor Closed: read as Active.")
            status = "Active"
        details = {"country": files.text(cells.get("country")), "business_line": files.text(cells.get("business_line")), "status": status}
        items.append(Entity(id=NEW, load_id=0, regent_code=code, name=name, details=json.dumps(details)))

    def write(work: Any, load_id: int) -> None:
        for item in items:
            item.load_id = load_id
        ENTITIES.insert_many(work, items)

    counts = {"Entities": len(items), "Closed": sum(1 for e in items if json.loads(e.details)["status"] == "Closed")}
    return Parsed(notes, counts, write)
