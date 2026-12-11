"""Fictive files of the business, built in tmp_path with the shape of the real ones (docs/format-*.md): the same sheets,
the same positions of columns, two rows of titles where the real file has two. Every value is invented: services
SC9nn, entities with Regent codes 90nnn, no name of a real entity, person or tool."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from openpyxl import Workbook

from ito_production_service_management.services import budget_file, catalogue_file, contracts_file


def _book(path: Path, sheets: Dict[str, List[List[Any]]]) -> Path:
    book = Workbook()
    book.remove(book.active)
    for name, rows in sheets.items():
        sheet = book.create_sheet(name)
        for row in rows:
            sheet.append(row)
    book.save(path)
    return path


def _row(width: int, cells: Dict[int, Any]) -> List[Any]:
    row: List[Any] = [None] * width
    for at, value in cells.items():
        row[at] = value
    return row


# ---------------------------------------------------------------- the catalogue

CATALOGUE_TITLES = [
    "Status",
    "Published",
    "Last time update",
    "Domain",
    "Availability",
    "Reference",
    "Catalogue Name",
    "Services URLs",
    "Name",
    "Email",
    "Personal Data - Role of Supplier",
    "Allocation key",
    "Service Description",
    "Service Content",
    "Service Criticality",
    "Service Commitments",
    "Support",
]
COMMITMENTS = (
    "The KPIs applicable for this service are:\nKPI ID\tKPI Name\tType\nKPI91\tFictive satisfaction\tMain\nKPI92\tFictive speed\tSecondary"
)


def service(code: str, name: str, **more: Any) -> Dict[str, Any]:
    cells = {
        "status": "Active",
        "published": "Yes",
        "updated_on": date(2026, 3, 1),
        "domain": "Fictive domain",
        "availability": "#EMEA #AMER (fictive country only)",
        "reference": code.split("-")[0],
        "catalogue_name": "%s - %s" % (code, name),
        "url": "https://catalogue.example.invalid/sheet/1",
        "owner_name": "Thomas BERNARD",
        "owner_email": "thomas.bernard@example.invalid",
        "personal_data_role": "Processor",
        "allocation_key": "Unit Rate: Amount of users",
        "description": "Available when the provider is located in the region of: #EMEA\nA fictive service; with a semicolon.",
        "content": "- one\n- two",
        "criticality": "Critical",
        "commitments": COMMITMENTS,
        "support": "SERVICE HOURS\n8:00 - 18:00",
    }
    cells.update(more)
    return cells


SERVICES = [
    service("SC901", "Fictive workplace"),
    service("SC902-A", "Fictive storage - Block"),
    service("SC902-B", "Fictive storage - File", allocation_key="Unit Rate: Amount of TB", criticality="Not Critical"),
    service("SC903", "Fictive messaging", status="Retired"),
]


def catalogue(path: Path, services: Sequence[Dict[str, Any]] = SERVICES, sheet: str = "ITO Production") -> Path:
    rows: List[List[Any]] = [_row(17, {8: "Service Owner"}), list(CATALOGUE_TITLES)]
    for cells in services:
        rows.append([cells.get(name) for name in catalogue_file.COLUMNS])
    return _book(path, {sheet: rows, "Other line of business": [["Status"]], "Catalogue review": [["Review"]]})


# ---------------------------------------------------------------- the register of the contracts

REGISTER_TITLES = {1: "Region", 54: "CONTRACT REFERENCE", 56: "Contract Status", 75: "Service #01", 76: "Service #01 Criticality"}


def contract(reference: str, services: Sequence[tuple[str, str]] = (), **more: Any) -> Dict[str, Any]:
    cells: Dict[str, Any] = {
        "cluster": "Fictive cluster",
        "region": "EMEA",
        "requirement": "N/A",
        "beneficiary_business": "Fictive business",
        "beneficiary_country": "Fictiveland",
        "beneficiary_entity": "Fictive Entity A",
        "beneficiary_code": 90001,
        "provider_business": "Fictive production",
        "provider_country": "Fictiveland",
        "provider_entity": "Fictive Provider",
        "provider_code": 90000,
        "request_date": date(2025, 1, 10),
        "reference": reference,
        "document_link": "https://documents.example.invalid/contract",
        "written_status": "Active",
        "sent_on": date(2025, 2, 1),
        "signed_by_provider_on": date(2025, 3, 1),
        "services_start_on": date(2025, 4, 1),
        "schedule_a": "Yes",
        "schedule_b": "No",
    }
    for n, (said, criticality) in enumerate(services, start=1):
        cells["service_%03d" % n] = said
        cells["service_%03d_criticality" % n] = criticality
    cells.update(more)
    return cells


CONTRACTS = [
    contract("SC_ITO_90000_90001_V01", [("SC901 - Fictive workplace", "Critical")], written_status="Retired"),
    contract(
        "SC_ITO_90000_90001_V02",
        [("SC901 - Fictive workplace", "Critical"), ("SC902-A - Fictive storage - Block", "Not Critical")],
        services_said="SC901 - Fictive workplace, SC902-A - Fictive storage - Block",
        chase_1=date(2025, 2, 15),
        review1_done="Yes",
        review1_reviewed_on=date(2026, 2, 1),
    ),
    contract(
        "SC_ITO_90000_90002_V01",
        [("Old fictive service", "Critical")],
        beneficiary_code=90002,
        signed_by_provider_on=None,
        written_status="Sent to Client",
    ),
]


def register(path: Path, contracts: Sequence[Dict[str, Any]] = CONTRACTS) -> Path:
    width = len(contracts_file.COLUMNS)
    rows: List[List[Any]] = [_row(width, {0: "Contract Management", 34: "Beneficiary Information"}), _row(width, REGISTER_TITLES)]
    for cells in contracts:
        rows.append([cells.get(name) if name else None for name in contracts_file.COLUMNS])
    return _book(path, {contracts_file.SHEET: rows})


# ---------------------------------------------------------------- the budget file

BUDGET_TITLES = {3: "Line ID", 4: "Year", 5: "Financial category", 18: "Service type"}


def line(line_id: str, year: Any, category: str, service: str, volume: Any, cost: Optional[float], **more: Any) -> Dict[str, Any]:
    computed = isinstance(volume, (int, float)) and cost is not None
    initial = more.pop("initial_charge", volume * cost if computed else 0)  # type: ignore[operator]
    discount = more.get("discount", 0)
    cells: Dict[str, Any] = {
        "provider_code": 90000,
        "recipient_code": 90001,
        "line_id": line_id,
        "year": year,
        "category": category,
        "invoice_issuer": "Fictive Provider",
        "invoice_recipient": "Fictive business Fictiveland",
        "beneficiary": "Fictive business",
        "country": "Fictiveland",
        "domain": "Fictive domain",
        "service_text": service,
        "variant": "Standard",
        "volume": volume,
        "unit": "users",
        "unit_cost": cost,
        "initial_charge": initial,
        "discount": discount,
        "charge": initial * (1 - discount) if isinstance(discount, (int, float)) else initial,
        "provider_cost_center": "C99999",
        "source": "Confirmed by the service team",
        "declared_on": date(2025, 11, 1),
        "to_declare": "No",
        "flagship": "#REF!",
    }
    cells.update(more)
    return cells


LINES = [
    line("EMEA-2026-001", 2026, "Budget", "SC901 - Fictive workplace", 100, 10.0),
    line("EMEA-2026-002", 2026, "Budget", "SC901 - Fictive workplace", 50, 10.0, recipient_code=90002, beneficiary_code=90001),
    line("EMEA-2026-003", 2026, "Budget", "SC901 - Fictive workplace", 20, 12.0, recipient_code=90002),
    line("EMEA-2026-004", 2026, "Budget", "SC902-B - Fictive storage - File", 4, 500.0, discount=0.26, unit="TB"),
    line("EMEA-2026-001", 2026, "Forecast", "SC901 - Fictive workplace", 110, 10.0),
    line("EMEA-2027-001", 2027, "Budget", "SC901 - Fictive workplace", 120, 11.0),
    line("EMEA-2026-005", 2026, "Budget", "Fictive hardware recharged", 1, None, initial_charge=3000.0),
    line("EMEA-2026-006", 2026, "Budget", "", 800, 0.0, unit="Headcount"),
]
LEGEND = [
    ["Regent Code", "Entity", "Country"],
    [90000, "Fictive Provider", "Fictiveland"],
    [90001, "Fictive Entity A", "Fictiveland"],
    [90002, "Fictive Entity B", "Otherland"],
]


def budget(path: Path, lines: Sequence[Dict[str, Any]] = LINES, legend: Optional[List[List[Any]]] = LEGEND) -> Path:
    width = 38
    rows: List[List[Any]] = [_row(width, BUDGET_TITLES)]
    names = list(budget_file.COLUMNS)
    names[36] = "flagship"
    for cells in lines:
        rows.append([cells.get(name) if name else None for name in names])
    sheets: Dict[str, List[List[Any]]] = {"Checklist": [["Mail prepared", "Beneficiary"]], "Master": rows}
    if legend is not None:
        sheets["Regent code legend"] = legend
    return _book(path, sheets)


def csv_of(path: Path, rows: Sequence[Sequence[Any]]) -> Path:
    """A CSV as Excel exports it on a French workstation: ';', a decimal comma, quotes around a cell that needs them."""
    import csv

    with path.open("w", encoding="utf-8-sig", newline="") as out:
        writer = csv.writer(out, delimiter=";")
        for row in rows:
            writer.writerow(["" if v is None else str(v).replace(".", ",") if isinstance(v, float) else v for v in row])
    return path


# ---------------------------------------------------------------- the recharges received (lot 6, a fictive file)

RECHARGE_TITLES = [
    "Year",
    "Category",
    "Recipient Regent code",
    "Recipient",
    "Beneficiary Regent code",
    "Country",
    "Nature",
    "Reference",
    "Label",
    "Amount (EUR)",
]
RECHARGES = [
    [2026, "Budget", 90001, "Fictive business Fictiveland", 90001, "Fictiveland", "Software", "SW-001", "Fictive office suite", 1200.0],
    [2026, "Budget", 90001, "Fictive business Fictiveland", 90001, "Fictiveland", "Hardware", "HW-001", "Fictive laptops", 800.0],
    [2026, "Budget", 90002, "Fictive Entity B", 90002, "Otherland", "Software", "SW-002", "Fictive database", 500.0],
    [2026, "Forecast", 90001, "Fictive business Fictiveland", 90001, "Fictiveland", "Software", "SW-001", "Fictive office suite", 1300.0],
]


def recharges(path: Path, rows: Sequence[List[Any]] = RECHARGES) -> Path:
    return _book(path, {"Recharges": [["Recharges received from finance"], RECHARGE_TITLES, *[list(r) for r in rows]]})


# ---------------------------------------------------------------- the entity referential (lot 10, a fictive file)

ENTITY_TITLES = ["Regent code", "Legal entity name", "Country", "Business line", "Status"]
ENTITIES = [
    [90000, "Fictive Provider SA", "Fictiveland", "Fictive production", "Active"],
    [90001, "Fictive Entity A SA", "Fictiveland", "Fictive retail", "Active"],
    [90002, "Fictive Entity B Ltd", "Otherland", "Fictive markets", "Active"],
    [90009, "Fictive Entity Closed SA", "Otherland", "Fictive markets", "Closed"],
]


def entities(path: Path, rows: Sequence[List[Any]] = ENTITIES) -> Path:
    return _book(path, {"Referential": [["Entity referential (fictive)"], ENTITY_TITLES, *[list(r) for r in rows]]})
