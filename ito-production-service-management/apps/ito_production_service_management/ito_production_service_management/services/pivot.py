"""A pivot of the lines of the budget (lot 7, 10/12/2026, EX-095 and EX-096): rows and columns chosen among the levels
of the grid, a measure, the totals; and the standard reports, the same for everybody, made of the same pivots.

A pivot reads the lines as the Budget grid shows them (with what the tool puts on top of them), never anything else: a
question such as « how much is invoiced in 2026 to this entity, from this country, for which services? » is a pivot of
an exercise by entity invoiced, country and service.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ito_production_service_management.services import grids

MEASURES = {
    "charge": "Charge (EUR)",
    "initial": "Initial charge (EUR)",
    "volume": "Volume",
    "lines": "Lines",
}
INTERNAL = ("initial",)  # what a beneficiary alone never reads (lot 8: User.sees_costs)
NONE = ""


@dataclass
class Pivot:
    row_dim: grids.Dim
    col_dim: Optional[grids.Dim]
    measure: str
    rows: List[str]
    cols: List[str]
    cells: Dict[Tuple[str, str], float]
    row_totals: Dict[str, float] = field(default_factory=dict)
    col_totals: Dict[str, float] = field(default_factory=dict)
    total: float = 0.0

    def cell(self, row: str, col: str) -> Optional[float]:
        return self.cells.get((row, col))


def dim_of(name: str) -> Optional[grids.Dim]:
    return next((d for d in grids.BUDGET_DIMS if d.name == name), None)


def _value(row: Dict[str, Any], measure: str) -> float:
    return 1.0 if measure == "lines" else float(row[measure] or 0.0)


def pivot(rows: Sequence[Dict[str, Any]], row_dim: grids.Dim, col_dim: Optional[grids.Dim], measure: str) -> Pivot:
    """The measure of the rows by row_dim and col_dim (one column when there is none), sorted by label, empty last."""
    measure = measure if measure in MEASURES else "charge"
    cells: Dict[Tuple[str, str], float] = {}
    row_totals: Dict[str, float] = {}
    col_totals: Dict[str, float] = {}
    for row in rows:
        r = row_dim.read(row)
        c = col_dim.read(row) if col_dim else NONE
        value = _value(row, measure)
        cells[(r, c)] = cells.get((r, c), 0.0) + value
        row_totals[r] = row_totals.get(r, 0.0) + value
        col_totals[c] = col_totals.get(c, 0.0) + value

    def order(values: Sequence[str]) -> List[str]:
        return sorted(values, key=lambda v: (v == grids.EMPTY, v.lower()))

    return Pivot(
        row_dim, col_dim, measure, order(list(row_totals)), order(list(col_totals)), cells, row_totals, col_totals, sum(row_totals.values())
    )


def table(made: Pivot) -> Tuple[List[str], List[List[Any]]]:
    """The pivot as the Excel file gives it: its headers, its rows, its total."""
    headers = [made.row_dim.label, *([c or MEASURES[made.measure] for c in made.cols] if made.col_dim else [MEASURES[made.measure]])]
    if made.col_dim:
        headers.append("Total")
    out: List[List[Any]] = []
    for r in made.rows:
        line: List[Any] = [r, *[_round(made.cell(r, c)) for c in made.cols]]
        if made.col_dim:
            line.append(_round(made.row_totals[r]))
        out.append(line)
    total: List[Any] = ["Total", *[_round(made.col_totals[c]) for c in made.cols]]
    if made.col_dim:
        total.append(_round(made.total))
    out.append(total)
    return headers, out


def _round(value: Optional[float]) -> Optional[float]:
    return None if value is None else round(value, 2)


# ---------------------------------------------------------------- the standard reports

REPORTS = (
    ("entity", "Invoiced by entity and service", "recipient", "service", "charge"),
    ("service", "Invoiced by service and country", "service", "country", "charge"),
    ("domain", "Invoiced by domain", "domain", NONE, "charge"),
    ("volumes", "Volumes by service and beneficiary", "service", "beneficiary", "volume"),
)


def report(rows: Sequence[Dict[str, Any]], code: str) -> Optional[Tuple[str, Pivot]]:
    found = next((r for r in REPORTS if r[0] == code), None)
    if found is None:
        return None
    _, label, row_name, col_name, measure = found
    row_dim, col_dim = dim_of(row_name), dim_of(col_name) if col_name else None
    if row_dim is None:  # the reports name levels of the grid
        return None
    return label, pivot(rows, row_dim, col_dim, measure)


@dataclass
class YearLine:
    name: str
    now: float
    before: float

    @property
    def difference(self) -> float:
        return self.now - self.before

    @property
    def change(self) -> Optional[float]:
        return None if not self.before else self.now / self.before - 1


def year_on_year(rows: Sequence[Dict[str, Any]], before: Sequence[Dict[str, Any]], dim: grids.Dim) -> List[YearLine]:
    """What each entity (or service) is invoiced in the exercise and in the same exercise of the year before."""
    now: Dict[str, float] = {}
    was: Dict[str, float] = {}
    for row in rows:
        now[dim.read(row)] = now.get(dim.read(row), 0.0) + (row["charge"] or 0.0)
    for row in before:
        was[dim.read(row)] = was.get(dim.read(row), 0.0) + (row["charge"] or 0.0)
    names = sorted(set(now) | set(was), key=lambda v: (v == grids.EMPTY, v.lower()))
    return [YearLine(n, now.get(n, 0.0), was.get(n, 0.0)) for n in names]
