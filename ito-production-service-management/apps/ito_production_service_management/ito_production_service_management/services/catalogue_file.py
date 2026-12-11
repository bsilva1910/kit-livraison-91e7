"""The catalogue of the services (docs/format-catalogue-services.md): the sheet of the activity, columns A to Q, two rows
of titles. One service or sub-service a row, keyed by the code at the head of its Catalogue Name (SC123, SC123-A): the
Reference column alone is shared by the sub-services.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from typing import Any, Dict, List, Sequence

from ito_production_service_management.models import NEW, SERVICES, Service
from ito_production_service_management.services import files
from ito_production_service_management.services.files import FLAGGED, REFUSED, Known, Note, Parsed, Row

COLUMNS = (
    "status",
    "published",
    "updated_on",
    "domain",
    "availability",
    "reference",
    "catalogue_name",
    "url",
    "owner_name",
    "owner_email",
    "personal_data_role",
    "allocation_key",
    "description",
    "content",
    "criticality",
    "commitments",
    "support",
)
CHECKS = {0: "Status", 3: "Domain", 5: "Reference", 6: "Catalogue Name"}  # titles that name nothing internal
REGIONS = ("AMER", "APAC", "EMEA", "MEA")
TAG = re.compile(r"#\s*([A-Za-z]+)")
UNIT = re.compile(r"^\s*Unit\s*Rate\s*:\s*Amount\s+of\s+(.+?)\s*$", re.IGNORECASE)
KPI = re.compile(r"^(KPI\s*\d+)$", re.IGNORECASE)


def read(book: Dict[str, files.Grid], sheet: str) -> List[Row]:
    """The rows of the sheet of the activity (its name: CATALOGUE_SHEET), by the position of their columns."""
    name, grid = files.sheet_named(book, sheet)
    head = files.header_row(grid, CHECKS)
    if head is None:
        raise files.FileError(
            "This is not the catalogue of the services: no row of titles with Status in A, Domain in D, Reference in F and "
            "Catalogue Name in G%s." % (" (sheet %s)" % name if name else "")
        )
    return [(at + 1, files.cells_of(row, COLUMNS)) for at, row in enumerate(grid) if at > head and not files.empty_row(row)]


def kpis(commitments: str) -> List[List[str]]:
    """The KPIs of the commitments of a service, read from its table (id, name, Main or Secondary, tab separated)."""
    found = []
    for line in commitments.splitlines():
        parts = [part.strip() for part in line.split("\t") if part.strip()]
        if parts and KPI.match(parts[0]):
            found.append([re.sub(r"\s+", "", parts[0]).upper(), parts[1] if len(parts) > 1 else "", parts[2] if len(parts) > 2 else ""])
    return found


def parse(rows: Sequence[Row], known: Known) -> Parsed:  # noqa: ARG001  (the catalogue is checked against nothing)
    notes: List[Note] = []
    items: List[Service] = []
    first: Dict[str, int] = {}

    def note(row_no: int, level: str, said: str) -> None:
        notes.append(Note("catalogue", row_no, level, said))

    for row_no, cells in rows:
        code, name = files.service_code(cells.get("catalogue_name"))
        if not code:
            note(row_no, REFUSED, "No code SCnnn at the head of the Catalogue Name (column G).")
            continue
        if code in first:
            note(row_no, REFUSED, "The code %s is already on row %d: each code is one service." % (code, first[code]))
            continue
        first[code] = row_no
        service = Service(id=NEW, load_id=0, row_no=row_no, code=code, name=name)
        service.parent_code = code.split("-")[0] if "-" in code else ""
        service.reference = files.text(cells.get("reference"))
        service.status = files.text(cells.get("status"))
        service.published, bad = files.yes_no(cells.get("published"))
        if bad:
            note(row_no, FLAGGED, "Published on the portal (column B) is neither yes nor no: left empty.")
        service.updated_on, bad = files.day(cells.get("updated_on"))
        if bad:
            note(row_no, FLAGGED, "Last time update (column C) is not a date: left empty.")
        service.domain = files.text(cells.get("domain"))
        availability = files.text(cells.get("availability"))
        tags = [tag.upper() for tag in TAG.findall(availability)]
        service.regions = ", ".join(dict.fromkeys(tags))
        service.regions_note = "; ".join(re.findall(r"\(([^)]*)\)", availability))
        unknown = [tag for tag in dict.fromkeys(tags) if tag not in REGIONS]
        if unknown:
            note(row_no, FLAGGED, "Availability (column E) names %s, not among %s: kept." % (", ".join(unknown), ", ".join(REGIONS)))
        service.url = files.text(cells.get("url"))
        service.owner_name = files.text(cells.get("owner_name"))
        service.owner_email = files.text(cells.get("owner_email"))
        service.personal_data_role = files.text(cells.get("personal_data_role"))
        service.allocation_key = files.text(cells.get("allocation_key"))
        unit = UNIT.match(service.allocation_key)
        service.unit = unit.group(1) if unit else ""
        if service.allocation_key and not unit:
            note(row_no, FLAGGED, "Allocation key (column L) does not read « Unit Rate: Amount of ... »: no unit of volume.")
        service.description = files.text(cells.get("description"))
        service.content = files.text(cells.get("content"))
        service.criticality = files.text(cells.get("criticality"))
        service.commitments = files.text(cells.get("commitments"))
        service.support = files.text(cells.get("support"))
        service.kpis = json.dumps(kpis(service.commitments))
        items.append(service)

    def write(work: Any, load_id: int) -> None:
        for service in items:
            service.load_id = load_id
        SERVICES.insert_many(work, items)

    statuses = Counter(s.status or "No status" for s in items)
    counts = {"Services": len(items), **{"Status %s" % k: v for k, v in sorted(statuses.items())}}
    counts["Sub-services"] = sum(1 for s in items if s.parent_code)
    return Parsed(notes, counts, write)
