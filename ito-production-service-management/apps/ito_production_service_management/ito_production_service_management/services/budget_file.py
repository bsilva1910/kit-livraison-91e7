"""The budget file (docs/format-budget.md): its master sheet, columns A to AL, one row of titles, three exercises in the
same sheet (budget N, forecast N, budget N+1), and its legend of the Regent codes (the entities of the team).

The master sheet is the one whose row of titles has Line ID in D and Year in E (its name is not fixed); the legend is
the sheet whose name holds « code legend ». In a CSV, only the master sheet: the entities then come from the last
budget file loaded with its legend.

A line is checked, never put right: the initial charge against volume x unit cost, the charge against initial charge x
(1 - discount), to the euro. The standard unit cost of a service is, for its variant and year, the most frequent among
the lines of category Budget; a line at another unit cost, or with a discount, is a derogation (« Taken over from the
history », with no approver). A line of headcount gives the base of the volumes, it is never invoiced.
"""

from __future__ import annotations

import json
from collections import Counter
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ito_production_service_management.models import BUDGET, ENTITIES, NEW, BudgetLine, Entity
from ito_production_service_management.services import files
from ito_production_service_management.services.files import FLAGGED, REFUSED, Known, Note, Parsed, Row

COLUMNS = (
    "provider_code",
    "recipient_code",
    "beneficiary_code",
    "line_id",
    "year",
    "category",
    "recharge_model",
    "provider_cluster",
    "invoice_issuer",
    "invoice_recipient",
    "recipient_cluster",
    "cost_nature",
    "sold_type",
    "recipient_region",
    "beneficiary_cluster",
    "beneficiary",
    "country",
    "domain",
    "service_text",
    "variant",
    "project_code",
    "project_name",
    "volume",
    "unit",
    "unit_cost",
    "initial_charge",
    "discount",
    "charge",
    "provider_cost_center",
    "recipient_cost_center",
    "comment",
    "source",
    "financial_update",
    "declared_on",
    "to_declare",
    "control_comment",
    "",  # Flagship: a broken lookup, not loaded
    "",  # Macro stream: a broken lookup, not loaded
)
CHECKS = {3: "Line ID", 4: "Year", 5: "Financial category"}
LEGEND = "code legend"
LEGEND_ROW = 1_000_000  # the rows of the legend, numbered after those of the master sheet (one load, one numbering)
CATEGORIES = ("Budget", "Forecast", "Estimate")
HEADCOUNT = ("headcount", "head count", "hc", "fte", "effectif", "effectifs")
TEXTS = (
    "line_id",
    "provider_code",
    "recipient_code",
    "recharge_model",
    "provider_cluster",
    "invoice_issuer",
    "invoice_recipient",
    "recipient_cluster",
    "cost_nature",
    "sold_type",
    "recipient_region",
    "beneficiary_cluster",
    "beneficiary",
    "country",
    "domain",
    "service_text",
    "variant",
    "project_code",
    "project_name",
    "unit",
    "provider_cost_center",
    "recipient_cost_center",
    "comment",
    "source",
    "financial_update",
    "control_comment",
)
AMOUNTS = (
    ("volume", "Volumes", "W"),
    ("unit_cost", "Unit cost", "Y"),
    ("initial_charge", "Initial charge", "Z"),
    ("charge", "Charge", "AB"),
)
TOLERANCE = 1.0  # euro
DEROGATION = "Taken over from the history"


def read(book: Dict[str, files.Grid]) -> List[Row]:
    """The rows of the master sheet, then those of the legend (their cells under sheet: legend)."""
    master: Optional[Tuple[str, files.Grid, int]] = None
    for name, grid in book.items():
        head = files.header_row(grid, CHECKS)
        if head is not None:
            master = (name, grid, head)
            break
    if master is None:
        raise files.FileError(
            "This is not the budget file: no sheet has a row of titles with Line ID in D, Year in E and Financial category in F."
        )
    _, grid, head = master
    rows = [(at + 1, files.cells_of(row, COLUMNS)) for at, row in enumerate(grid) if at > head and not files.empty_row(row)]
    legend = next((g for n, g in book.items() if LEGEND in n.lower()), None)
    for at, row in enumerate(legend or []):
        cells = [files.plain(v) for v in row if not files.blank(v)]
        if len(cells) >= 2 and files.text(cells[0]).isdigit():
            rows.append(
                (LEGEND_ROW + at + 1, {"sheet": "legend", "code": files.text(cells[0]), "name": files.text(cells[1]), "more": cells[2:]})
            )
    return rows


def headcount(unit: str) -> bool:
    return unit.strip().lower() in HEADCOUNT


def parse(rows: Sequence[Row], known: Known) -> Parsed:
    notes: List[Note] = []
    lines: List[BudgetLine] = []
    entities: List[Entity] = []
    keys: Dict[Tuple[Any, ...], int] = {}

    def note(row_no: int, level: str, said: str) -> None:
        notes.append(Note("budget", row_no, level, said))

    for row_no, cells in rows:
        if cells.get("sheet") == "legend":
            code = files.text(cells.get("code"))
            if code not in {e.regent_code for e in entities}:
                more = cells.get("more") or []
                entities.append(Entity(id=NEW, load_id=0, regent_code=code, name=files.text(cells.get("name")), details=json.dumps(more)))
            continue
        line = _line(row_no, cells, note)
        if line is None:
            continue
        key = (line.line_id, line.year, line.category, line.recipient_code, line.beneficiary_code, line.service_text, line.variant)
        if key in keys:
            note(
                row_no,
                FLAGGED,
                "Same Line ID, year, category, recipient, beneficiary, service and variant as row %d: both kept." % keys[key],
            )
        keys.setdefault(key, row_no)
        lines.append(line)

    codes = {e.regent_code for e in entities} or (set(known.entities) if known.entities is not None else None)
    if known.referential and known.entities is not None:  # lot 10: the referential, never the legend of the file, says
        codes = set(known.entities)
    if codes is None:
        notes.append(
            Note("budget", 0, FLAGGED, "No legend of the Regent codes, in this file or loaded before: the Regent codes are not checked.")
        )
    for line in lines:
        if line.service_text and not line.service_code:
            note(line.row_no, FLAGGED, "Service type « %s » has no code SCnnn: kept as out of the catalogue." % line.service_text)
        elif line.service_code and known.services is not None and line.service_code not in known.services:
            note(line.row_no, FLAGGED, "Service type %s is not in the catalogue loaded: kept as out of the catalogue." % line.service_code)
        for side, code in (("provider", line.provider_code), ("recipient", line.recipient_code), ("beneficiary", line.beneficiary_code)):
            if code and codes is not None and code not in codes and not (side == "beneficiary" and not line.beneficiary_given):
                note(line.row_no, FLAGGED, "The Regent code %s of the %s is not in %s." % (code, side, known.where))
    _standard(lines)

    def write(work: Any, load_id: int) -> None:
        for entity in entities:
            entity.load_id = load_id
        for line in lines:
            line.load_id = load_id
        ENTITIES.insert_many(work, entities)
        BUDGET.insert_many(work, lines)

    exercises = Counter("%s %s" % (line.year, line.category) for line in lines if not line.headcount)
    counts = {
        "Lines of budget": sum(1 for line in lines if not line.headcount),
        **{"Exercise %s" % k: v for k, v in sorted(exercises.items())},
        "Lines of headcount": sum(1 for line in lines if line.headcount),
        "Derogations": sum(1 for line in lines if line.derogation),
        "Entities of the legend": len(entities),
    }
    return Parsed(notes, counts, write)


def _line(row_no: int, cells: Dict[str, Any], note: Any) -> Optional[BudgetLine]:
    year, bad = files.number(cells.get("year"))
    if year is None or bad or not year.is_integer() or not 1990 < year < 2100:
        note(row_no, REFUSED, "Year (column E) is not a year: « %s »." % files.text(cells.get("year")))
        return None
    said = files.text(cells.get("category"))
    category = next((c for c in CATEGORIES if said.lower().startswith(c.lower())), "")
    if not category:
        note(row_no, REFUSED, "Financial category (column F) « %s » is not Budget, Forecast or Estimate." % said)
        return None
    line = BudgetLine(id=NEW, load_id=0, row_no=row_no, year=int(year), category=category)
    for name in TEXTS:
        value = cells.get(name)
        if files.broken(value):
            note(row_no, FLAGGED, "%s holds %s: left empty." % (name.replace("_", " ").capitalize(), files.text(value)))
            value = ""
        setattr(line, name, files.text(value))
    line.beneficiary_code = files.text(cells.get("beneficiary_code"))
    line.beneficiary_given = bool(line.beneficiary_code)
    if not line.beneficiary_given:
        line.beneficiary_code = line.recipient_code  # the recipient of the invoice is the beneficiary
    line.service_code, _ = files.service_code(line.service_text)
    for name, title, column in AMOUNTS:
        value, bad = files.number(cells.get(name))
        setattr(line, name, value)
        if bad:
            note(row_no, FLAGGED, "%s (column %s) « %s » is not a number: left empty." % (title, column, files.text(cells.get(name))))
    line.discount, bad = files.share(cells.get("discount"))
    if bad:
        note(row_no, FLAGGED, "Discount (column AA) « %s » is not a percentage: left empty." % files.text(cells.get("discount")))
    line.declared_on, bad = files.day(cells.get("declared_on"))
    if bad:
        note(row_no, FLAGGED, "The date of declaration (column AH) is not a date: left empty.")
    line.to_declare, bad = files.yes_no(cells.get("to_declare"))
    if bad:
        note(row_no, FLAGGED, "To declare (column AI) is neither yes nor no: left empty.")
    line.headcount = headcount(line.unit)
    _check(line, note)
    return line


def _check(line: BudgetLine, note: Any) -> None:
    """The amounts of the file against their rule, to the euro: said, never put right."""
    if line.volume is not None and line.unit_cost is not None and line.initial_charge is not None:
        expected = line.volume * line.unit_cost
        if abs(line.initial_charge - expected) > TOLERANCE:
            note(
                line.row_no,
                FLAGGED,
                "Initial charge %s is not volumes x unit cost = %s: kept as in the file." % (_eur(line.initial_charge), _eur(expected)),
            )
    if line.initial_charge is not None and line.charge is not None:
        expected = line.initial_charge * (1 - (line.discount or 0))
        if abs(line.charge - expected) > TOLERANCE:
            note(
                line.row_no,
                FLAGGED,
                "Charge %s is not initial charge x (1 - discount) = %s: kept as in the file." % (_eur(line.charge), _eur(expected)),
            )


def _eur(amount: float) -> str:
    return f"{amount:,.2f} EUR".replace(",", " ")


def _standard(lines: List[BudgetLine]) -> None:
    """The standard unit cost of each service, variant and year (the most frequent of its Budget lines; on a tie, the
    first met), then the derogations: a discount, or another unit cost."""
    met: Dict[Tuple[str, str, int], Counter[float]] = {}
    for line in lines:
        if line.category == "Budget" and not line.headcount and line.unit_cost is not None and line.service_text:
            met.setdefault((line.service_code or line.service_text, line.variant, line.year), Counter())[round(line.unit_cost, 4)] += 1
    standard = {key: costs.most_common(1)[0][0] for key, costs in met.items()}
    for line in lines:
        if line.headcount:
            continue
        line.standard_cost = standard.get((line.service_code or line.service_text, line.variant, line.year))
        other = line.unit_cost is not None and line.standard_cost is not None and abs(line.unit_cost - line.standard_cost) > 0.00005
        line.derogation = bool(line.discount) or other
        line.derogation_reason = DEROGATION if line.derogation else ""
