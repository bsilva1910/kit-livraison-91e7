"""The register of the contracts (docs/format-registre-contrats.md): the sheet Contracts Inventory, two rows of titles,
about 365 columns read by their position (the blocks of the annual reviews repeat the same titles).

One row is one version of a contract: the contract is its SC reference without the suffix of version (V01, V02...). Its
145 pairs « Service #nn, Service #nn Criticality » become its services, dated from the commencement of the services. The
status is the rule of the register (signed by the provider: Active; sent: Sent to Client; otherwise To be Sent);
Cancelled and Retired written by hand are kept. The three columns of days are computed from the dates, not loaded.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ito_production_service_management.models import (
    CONTRACT_CHASES,
    CONTRACT_REVIEWS,
    CONTRACT_SERVICES,
    CONTRACTS,
    NEW,
    ContractChase,
    ContractReview,
    ContractService,
    ContractVersion,
)
from ito_production_service_management.services import files
from ito_production_service_management.services.files import FLAGGED, REFUSED, Known, Note, Parsed, Row

SHEET = "Contracts Inventory"
REVIEW = (
    "done",
    "reviewed_on",
    "expires_on",
    "template_up_to_date",
    "information_up_to_date",
    "all_services_included",
    "legal_constraint",
    "conclusion",
    "comment",
)
PAIRS = 145
FIRST_SERVICE = 75  # BX
CHASES = range(65, 70)  # BN to BR
DESCRIPTION = (
    ["cluster", "region", "requirement", "entity_status", "follow_status", "next_action", "next_action_date"]
    + ["review%d_%s" % (block, name) for block in (1, 2, 3) for name in REVIEW]
    + ["beneficiary_business", "beneficiary_country", "beneficiary_entity", "beneficiary_code"]
    + ["provider_business", "provider_country", "provider_entity", "provider_code"]
    + ["request_date", "request_id", "draft_delivered_on", "", "draft_sent_on", "", "draft_signed_on", "fully_signed_on", ""]
    + ["sprint", "tool_b_reference", "tool_c_reference", "reference", "document_link", "written_status", "services_said"]
    + ["criticality_said", "document_type", "version_label", "sent_on", "final_draft_on", "signed_by_beneficiary_on"]
    + ["signed_by_provider_on"]
    + ["chase_%d" % n for n in range(1, 6)]
    + ["last_updated_on", "services_start_on", "schedule_a", "schedule_b", "schedule_d"]
)
assert len(DESCRIPTION) == FIRST_SERVICE  # noqa: S101  (the layout of the register, checked once at import)
COLUMNS = DESCRIPTION + [name for n in range(1, PAIRS + 1) for name in ("service_%03d" % n, "service_%03d_criticality" % n)]
CHECKS = {1: "Region", 54: "Contract Reference", 56: "Contract Status", FIRST_SERVICE: "Service #"}
DATES = (
    ("request_date", "Request Date"),
    ("draft_delivered_on", "Draft Delivered on"),
    ("draft_sent_on", "Draft sent to the beneficiary on"),
    ("draft_signed_on", "Draft signed by beneficiary on"),
    ("fully_signed_on", "Contract fully signed on"),
    ("sent_on", "Contract Sent Date"),
    ("final_draft_on", "Contract Final Draft Validated"),
    ("signed_by_beneficiary_on", "Signed by Beneficiary Date"),
    ("signed_by_provider_on", "Signed by Provider Date"),
    ("last_updated_on", "Last Updated"),
    ("services_start_on", "Services Commencement Date"),
)
TEXTS = (
    "cluster",
    "region",
    "requirement",
    "entity_status",
    "follow_status",
    "next_action",
    "next_action_date",
    "beneficiary_business",
    "beneficiary_country",
    "beneficiary_entity",
    "beneficiary_code",
    "provider_business",
    "provider_country",
    "provider_entity",
    "provider_code",
    "request_id",
    "sprint",
    "tool_b_reference",
    "tool_c_reference",
    "document_link",
    "document_type",
    "version_label",
)
ACTIVE, SENT, TO_SEND = "Active", "Sent to Client", "To be Sent"
BY_HAND = ("Cancelled", "Retired")
CRITICALITY = ("Critical", "Not Critical")
VERSION = re.compile(r"[\s_-]*V(\d+)(?:\.\d+)?\s*$", re.IGNORECASE)
CODES = re.compile(r"\bSC\d{3}(?:-[A-Z0-9]{1,3})?\b", re.IGNORECASE)


def read(book: Dict[str, files.Grid]) -> List[Row]:
    """The rows of the sheet Contracts Inventory (a CSV: its only sheet), by the position of their columns. A cell of a
    service pair left empty is not kept: a contract has a few services, the register room for 145."""
    name, grid = files.sheet_named(book, SHEET)
    head = files.header_row(grid, CHECKS)
    if head is None:
        raise files.FileError(
            "This is not the register of the contracts: no row of titles with Region in B, Contract Reference in BC, "
            "Contract Status in BE and Service #01 in BX%s." % (" (sheet %s)" % name if name else "")
        )
    rows: List[Row] = []
    for at, row in enumerate(grid):
        if at <= head or files.empty_row(row):
            continue
        cells = files.cells_of(row, COLUMNS)
        rows.append((at + 1, {k: v for k, v in cells.items() if not (k.startswith("service_") and v == "")}))
    return rows


def contract_of(reference: str) -> Tuple[str, Optional[int]]:
    """The contract of a reference (without its suffix of version) and the number of its version (None without one)."""
    found = VERSION.search(reference)
    if not found:
        return reference, None
    return reference[: found.start()], int(found.group(1))


def status_of(version: ContractVersion) -> str:
    """The rule of the register: signed by the provider, Active; sent, Sent to Client; otherwise To be Sent."""
    if version.signed_by_provider_on:
        return ACTIVE
    if version.sent_on:
        return SENT
    return TO_SEND


@dataclass
class _Version:
    version: ContractVersion
    services: List[ContractService] = field(default_factory=list)
    chases: List[ContractChase] = field(default_factory=list)
    reviews: List[ContractReview] = field(default_factory=list)


def parse(rows: Sequence[Row], known: Known) -> Parsed:
    notes: List[Note] = []
    items: List[_Version] = []
    seen: Dict[str, int] = {}

    def note(row_no: int, level: str, said: str) -> None:
        notes.append(Note("register", row_no, level, said))

    for row_no, cells in rows:
        reference = files.text(cells.get("reference"))
        if not reference:
            note(row_no, REFUSED, "No contract reference (column BC): a contract is known by its SC reference.")
            continue
        if reference in seen:
            note(row_no, FLAGGED, "The reference %s is already on row %d: both kept." % (reference, seen[reference]))
        seen.setdefault(reference, row_no)
        contract_ref, version_no = contract_of(reference)
        version = ContractVersion(id=NEW, load_id=0, row_no=row_no, contract_ref=contract_ref, reference=reference, version_no=version_no)
        for name in TEXTS:
            setattr(version, name, files.text(cells.get(name)))
        for name, title in DATES:
            read, bad = files.day(cells.get(name))
            setattr(version, name, read)
            if bad:
                note(row_no, FLAGGED, "%s is not a date (« %s »): left empty." % (title, files.text(cells.get(name))))
        for name, title in (("schedule_a", "Schedule A"), ("schedule_b", "Schedule B"), ("schedule_d", "Schedule D")):
            said, bad = files.yes_no(cells.get(name))
            setattr(version, name, said)
            if bad:
                note(row_no, FLAGGED, "%s is neither yes nor no: left empty." % title)
        if not version.beneficiary_code:
            note(row_no, FLAGGED, "No Regent code of the beneficiary (column AL).")
        for side in ("beneficiary", "provider"):
            code = getattr(version, side + "_code")
            if code and known.entities is not None and code not in known.entities:
                note(row_no, FLAGGED, "The Regent code %s of the %s is not in %s." % (code, side, known.where))
        version.written_status = files.text(cells.get("written_status"))
        rule = status_of(version)
        by_hand = next((s for s in BY_HAND if s.lower() == version.written_status.lower()), "")
        version.status = by_hand or rule
        if version.written_status and not by_hand and version.written_status.lower() != rule.lower():
            note(
                row_no,
                FLAGGED,
                "Contract Status says %s, the rule of the register gives %s: %s kept." % (version.written_status, rule, rule),
            )
        entry = _Version(version)
        entry.services = _services(row_no, cells, version.services_start_on, known, note)
        _compare(row_no, cells, entry.services, note)
        for position, at in enumerate(CHASES, start=1):
            read, bad = files.day(cells.get("chase_%d" % position))
            if read:
                entry.chases.append(ContractChase(id=NEW, load_id=0, version_id=0, position=position, chased_on=read))
            elif bad:
                note(row_no, FLAGGED, "Chase %d (column %s) is not a date: left out." % (position, files.column_letter(at)))
        entry.reviews = _reviews(row_no, cells, note)
        items.append(entry)

    def write(work: Any, load_id: int) -> None:
        for entry in items:
            entry.version.load_id = load_id
            CONTRACTS.insert(work, entry.version)
            for children in (entry.services, entry.chases, entry.reviews):
                for child in children:
                    child.load_id, child.version_id = load_id, entry.version.id
        CONTRACT_SERVICES.insert_many(work, (s for e in items for s in e.services))
        CONTRACT_CHASES.insert_many(work, (c for e in items for c in e.chases))
        CONTRACT_REVIEWS.insert_many(work, (r for e in items for r in e.reviews))

    statuses = Counter(e.version.status for e in items)
    counts = {
        "Contracts": len({e.version.contract_ref for e in items}),
        "Versions": len(items),
        **{"Status %s" % k: v for k, v in sorted(statuses.items())},
        "Services of the contracts": sum(len(e.services) for e in items),
        "Chases": sum(len(e.chases) for e in items),
        "Annual reviews": sum(len(e.reviews) for e in items),
    }
    return Parsed(notes, counts, write)


def _services(row_no: int, cells: Dict[str, Any], start: Optional[date], known: Known, note: Any) -> List[ContractService]:
    found: List[ContractService] = []
    gap = 0
    for n in range(1, PAIRS + 1):
        said = files.text(cells.get("service_%03d" % n))
        criticality = files.text(cells.get("service_%03d_criticality" % n))
        if not said:
            if criticality:
                note(row_no, FLAGGED, "Service #%02d has a criticality and no service: left out." % n)
            gap = gap or n
            continue
        if gap:
            note(row_no, FLAGGED, "Service #%02d comes after the empty pair #%02d: kept." % (n, gap))
            gap = 0
        code, _ = files.service_code(said)
        if not code:
            note(row_no, FLAGGED, "Service #%02d « %s » has no code SCnnn: kept, to attach to the catalogue by hand." % (n, said))
        elif known.services is not None and code not in known.services:
            note(row_no, FLAGGED, "Service #%02d: %s is not in the catalogue loaded: kept." % (n, code))
        shown = next((c for c in CRITICALITY if c.lower() == criticality.lower()), criticality)
        if shown not in CRITICALITY:
            note(row_no, FLAGGED, "Service #%02d: criticality « %s » is neither Critical nor Not Critical." % (n, criticality))
        found.append(
            ContractService(
                id=NEW, load_id=0, version_id=0, position=n, service_code=code, service_text=said, criticality=shown, valid_from=start
            )
        )
    return found


def _compare(row_no: int, cells: Dict[str, Any], services: List[ContractService], note: Any) -> None:
    """Contract Services (BF) repeats the pairs: said when it does not name the same codes (the pairs are kept)."""
    said = files.text(cells.get("services_said"))
    if not said:
        return
    listed = {code.upper() for code in CODES.findall(said)}
    paired = {s.service_code for s in services if s.service_code}
    if listed and listed != paired:
        note(row_no, FLAGGED, "Contract Services (column BF) does not name the same services as the pairs: the pairs are kept.")


def _reviews(row_no: int, cells: Dict[str, Any], note: Any) -> List[ContractReview]:
    found: List[ContractReview] = []
    for block in (1, 2, 3):
        values = {name: cells.get("review%d_%s" % (block, name)) for name in REVIEW}
        if all(files.text(v) == "" for v in values.values()):
            continue
        review = ContractReview(id=NEW, load_id=0, version_id=0, position=block)
        for name in REVIEW:
            if name in ("reviewed_on", "expires_on"):
                read, bad = files.day(values[name])
                setattr(review, name, read)
                if bad:
                    note(row_no, FLAGGED, "Annual review %d: %s is not a date: left empty." % (block, name.replace("_", " ")))
            else:
                setattr(review, name, files.text(values[name]))
        found.append(review)
    return found
