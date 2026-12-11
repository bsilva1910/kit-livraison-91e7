"""The invoice of an entity and the report of the costs (lot 6, 10/12/2026, EX-114).

The invoice of an entity for an exercise brings together the budget of the services invoiced to it (the lines of the
grid, with what the tool puts on top of them) and the recharges received from finance for it, as they are. The entity
invoiced is the recipient of the invoice (its Regent code), not always the beneficiary of the service: when the invoicing
is centralised, the services are detailed by country.

The report of the costs gives, for every entity invoiced, the initial charge of its services, their discount, what is
invoiced for them, the recharges, and the total: what the finance lead reads.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ito_production_service_management.models import RECHARGES, Recharge
from ito_production_service_management.services import business, grids
from ito_production_service_management.services import entities as known_entities


def recharges(session: Any, year: int, category: str) -> List[Recharge]:
    """The recharges of an exercise, from the file of recharges in place."""
    load = business.current(session, business.RECHARGES_KIND)
    if load is None:
        return []
    return RECHARGES.find(session, "load_id = %s AND year = %s AND category = %s", [load.id, year, category], order="row_no")


def _names(session: Any, rows: Sequence[Dict[str, Any]], extra: Sequence[Recharge]) -> Dict[str, str]:
    """The name of each entity invoiced: the entities known (lot 10: the referential first), else what its lines call it."""
    names = known_entities.names(session)
    for row in rows:
        names.setdefault(row.get("recipient_code") or "", row.get("recipient") or "")
    for item in extra:
        names.setdefault(item.recipient_code, item.recipient)
    names.pop("", None)
    return names


def entities(session: Any, exercise: grids.Exercise, rows: Optional[Sequence[Dict[str, Any]]] = None) -> List[Tuple[str, str]]:
    """The entities invoiced in an exercise, (Regent code, name), by name."""
    rows = grids.budget_rows(session, exercise) if rows is None else rows
    extra = [] if exercise.snapshot else recharges(session, exercise.year, exercise.category)
    names = _names(session, rows, extra)
    codes = {r.get("recipient_code") or "" for r in rows} | {i.recipient_code for i in extra}
    codes.discard("")
    return sorted(((c, names.get(c, c)) for c in codes), key=lambda pair: (pair[1].lower(), pair[0]))


@dataclass
class ServiceLine:
    service: str
    variant: str
    beneficiary: str
    volume: float
    unit: str
    charge: float
    derogation: bool


@dataclass
class Country:
    name: str
    lines: List[ServiceLine] = field(default_factory=list)

    @property
    def total(self) -> float:
        return sum(line.charge for line in self.lines)


@dataclass
class Invoice:
    code: str
    name: str
    exercise: grids.Exercise
    countries: List[Country]
    recharges: List[Recharge]

    @property
    def services_total(self) -> float:
        return sum(c.total for c in self.countries)

    @property
    def recharges_total(self) -> float:
        return sum(r.amount for r in self.recharges)

    @property
    def total(self) -> float:
        return self.services_total + self.recharges_total

    @property
    def centralised(self) -> bool:
        """Invoiced for more than one country: the services are said country by country."""
        return len(self.countries) > 1


def invoice(session: Any, exercise: grids.Exercise, code: str, rows: Optional[Sequence[Dict[str, Any]]] = None) -> Invoice:
    """The invoice of the entity of this Regent code for the exercise: its services by country, then its recharges."""
    rows = grids.budget_rows(session, exercise) if rows is None else rows
    mine = [r for r in rows if (r.get("recipient_code") or "") == code]
    extra = [] if exercise.snapshot else [r for r in recharges(session, exercise.year, exercise.category) if r.recipient_code == code]
    by_country: Dict[str, Country] = {}
    merged: Dict[Tuple[str, str, str, str], ServiceLine] = {}
    for row in sorted(mine, key=lambda r: ((r["country"] or "").lower(), r["service"].lower(), r["variant"], r["beneficiary"])):
        country = by_country.setdefault(row["country"] or "No country", Country(row["country"] or "No country"))
        key = (country.name, row["service"], row["variant"], row["beneficiary"])
        line = merged.get(key)
        if line is None or line.unit != row["unit"]:
            line = ServiceLine(row["service"], row["variant"], row["beneficiary"], 0.0, row["unit"], 0.0, False)
            merged[key] = line
            country.lines.append(line)
        line.volume += row["volume"] or 0.0
        line.charge += row["charge"] or 0.0
        line.derogation = line.derogation or row["derogation"] == "Derogation"
    names = _names(session, mine, extra)
    return Invoice(code, names.get(code, code), exercise, list(by_country.values()), extra)


@dataclass
class CostLine:
    code: str
    name: str
    lines: int = 0
    initial: float = 0.0
    discount: float = 0.0
    services: float = 0.0
    recharges: float = 0.0

    @property
    def total(self) -> float:
        return self.services + self.recharges


def costs(session: Any, exercise: grids.Exercise, rows: Optional[Sequence[Dict[str, Any]]] = None) -> Tuple[List[CostLine], CostLine]:
    """Every entity invoiced in the exercise with its costs, by name, and the total of all of them."""
    rows = grids.budget_rows(session, exercise) if rows is None else rows
    extra = [] if exercise.snapshot else recharges(session, exercise.year, exercise.category)
    names = _names(session, rows, extra)
    found: Dict[str, CostLine] = {}
    for row in rows:
        code = row.get("recipient_code") or ""
        line = found.setdefault(code, CostLine(code, names.get(code, code) or "No recipient"))
        line.lines += 1
        line.initial += row["initial"] or 0.0
        line.services += row["charge"] or 0.0
        line.discount += (row["initial"] or 0.0) - (row["charge"] or 0.0)
    for item in extra:
        found.setdefault(
            item.recipient_code, CostLine(item.recipient_code, names.get(item.recipient_code, item.recipient_code))
        ).recharges += item.amount
    out = sorted(found.values(), key=lambda c: (c.name.lower(), c.code))
    total = CostLine("", "Total")
    for line in out:
        total.lines += line.lines
        total.initial += line.initial
        total.discount += line.discount
        total.services += line.services
        total.recharges += line.recharges
    return out, total


INVOICE_HEADERS = ("Country", "Service", "Variant", "Beneficiary", "Volume", "Unit", "Charge (EUR)")
COST_HEADERS = (
    "Regent code",
    "Entity invoiced",
    "Lines",
    "Initial charge (EUR)",
    "Discount (EUR)",
    "Services (EUR)",
    "Recharges (EUR)",
    "Total (EUR)",
)


def invoice_rows(made: Invoice) -> List[List[Any]]:
    """The invoice as the Excel file gives it: the services, then the recharges, then the total."""
    out: List[List[Any]] = []
    for country in made.countries:
        for line in country.lines:
            out.append([country.name, line.service, line.variant, line.beneficiary, line.volume, line.unit, round(line.charge, 2)])
    for item in made.recharges:
        out.append(
            [item.country, "Recharge: %s" % (item.label or item.nature), item.reference, "", None, item.nature, round(item.amount, 2)]
        )
    out.append(["Total", "", "", "", None, "", round(made.total, 2)])
    return out


def cost_rows(lines: Sequence[CostLine], total: CostLine) -> List[List[Any]]:
    return [
        [c.code, c.name, c.lines, round(c.initial, 2), round(c.discount, 2), round(c.services, 2), round(c.recharges, 2), round(c.total, 2)]
        for c in [*lines, total]
    ]
