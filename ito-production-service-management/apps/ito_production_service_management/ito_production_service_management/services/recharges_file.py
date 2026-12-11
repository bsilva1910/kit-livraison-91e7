"""The recharges received from finance (lot 6, docs/format-refacturations.md): software and hardware already priced,
one line a recharge, added to the invoice of its entity as they are.

Hypothesis to confirm with the owner of the recharges (the workshop of 10/12/2026 did not see the file): one sheet, a
row of titles with Year in A, Category in B and Recipient Regent code in C, then Recipient, Beneficiary Regent code,
Country, Nature, Reference, Label and Amount (EUR). A line is never put right: an amount that is not a number, or a
category other than Budget, Forecast or Estimate, refuses the file; a Regent code the legend of the budget file does not
hold is flagged.
"""

from __future__ import annotations

from collections import Counter
from typing import Any, Dict, List, Sequence

from ito_production_service_management.models import NEW, RECHARGES, Recharge
from ito_production_service_management.services import files
from ito_production_service_management.services.files import FLAGGED, REFUSED, Known, Note, Parsed, Row

COLUMNS = ("year", "category", "recipient_code", "recipient", "beneficiary_code", "country", "nature", "reference", "label", "amount")
CHECKS = {0: "Year", 1: "Category", 2: "Recipient Regent code"}
CATEGORIES = ("Budget", "Forecast", "Estimate")
TITLES = "Year, Category, Recipient Regent code, Recipient, Beneficiary Regent code, Country, Nature, Reference, Label, Amount (EUR)"


def read(book: Dict[str, files.Grid]) -> List[Row]:
    """The rows of the first sheet that has the row of titles of the recharges."""
    for _, grid in book.items():
        head = files.header_row(grid, CHECKS)
        if head is not None:
            return [(at + 1, files.cells_of(row, COLUMNS)) for at, row in enumerate(grid) if at > head and not files.empty_row(row)]
    raise files.FileError("This is not a file of recharges: no row of titles %s." % TITLES)


def _code(value: Any) -> str:
    text = files.text(value)
    return text[:-2] if text.endswith(".0") else text


def parse(rows: Sequence[Row], known: Known) -> Parsed:
    notes: List[Note] = []
    items: List[Recharge] = []

    def note(row_no: int, level: str, said: str) -> None:
        notes.append(Note("recharges", row_no, level, said))

    for row_no, cells in rows:
        year, bad = files.number(cells.get("year"))
        if bad or year is None or not 2000 <= year <= 2100:
            note(row_no, REFUSED, "Year (column A) is not a year.")
            continue
        category = files.text(cells.get("category")).capitalize()
        if category not in CATEGORIES:
            note(row_no, REFUSED, "Category (column B) is not Budget, Forecast or Estimate.")
            continue
        amount, bad = files.number(cells.get("amount"))
        if bad or amount is None:
            note(row_no, REFUSED, "Amount (column J) is not a number.")
            continue
        item = Recharge(id=NEW, load_id=0, row_no=row_no, year=int(year), category=category, amount=amount)
        item.recipient_code = _code(cells.get("recipient_code"))
        item.beneficiary_code = _code(cells.get("beneficiary_code")) or item.recipient_code
        if not item.recipient_code:
            note(row_no, REFUSED, "No Recipient Regent code (column C): the recharge goes on no invoice.")
            continue
        where = known.where if known.referential else "the legend of the budget file"
        for code, column in ((item.recipient_code, "C"), (item.beneficiary_code, "E")):
            if known.entities is not None and code not in known.entities:
                note(row_no, FLAGGED, "The Regent code %s (column %s) is not in %s: kept." % (code, column, where))
        item.recipient = files.text(cells.get("recipient"))
        item.country = files.text(cells.get("country"))
        item.nature = files.text(cells.get("nature"))
        item.reference = files.text(cells.get("reference"))
        item.label = files.text(cells.get("label"))
        items.append(item)

    def write(work: Any, load_id: int) -> None:
        for item in items:
            item.load_id = load_id
        RECHARGES.insert_many(work, items)

    natures = Counter(i.nature or "No nature" for i in items)
    counts: Dict[str, Any] = {"Recharges": len(items), **{"Nature %s" % k: v for k, v in sorted(natures.items())}}
    counts["Amount (EUR)"] = round(sum(i.amount for i in items), 2)
    return Parsed(notes, counts, write)
