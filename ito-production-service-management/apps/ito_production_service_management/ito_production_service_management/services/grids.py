"""What the screens Contracts and Budget show (lot 3, 10/12/2026): the rows read from the loads in place, grouped in
cascade by the levels the reader chooses, as on HC Monitoring.

- A view is a grouping read every day, all its levels in one click (VIEWS): they follow the pivot tables of the
  budget file (by service to confirm, by exercise to communicate, forecast against budget) and the questions of the
  workshop of 10/12/2026 for the contracts. The levels can then be added, removed and put in another order (?by=).
- Contracts: one row per contract (its last version in the register loaded), or one row per service of a contract.
- Budget: the lines of one exercise (year and category), or of two side by side with their difference. The lines of
  an exercise are those of the last load not undone that holds it: a new budget file replaces only the exercises it
  brings, the others stay as they were loaded.
- A volume is added up only where its unit is one: elsewhere the sum would mean nothing, the cell says so.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from ito_production_service_management.models import (
    BUDGET,
    CONTRACT_SERVICES,
    CONTRACTS,
    LOADS,
    SNAPSHOT_LINES,
    SNAPSHOTS,
    BudgetLine,
    ContractService,
    ContractVersion,
    Service,
)
from ito_production_service_management.services import budget_entries, business, catalogue, contract_entries, entities

EMPTY = "(empty)"


@dataclass(frozen=True)
class Dim:
    """A level rows can be grouped by: its name in the address, its label, how a row gives its value."""

    name: str
    label: str
    read: Callable[[Dict[str, Any]], str]


def _field(name: str) -> Callable[[Dict[str, Any]], str]:
    return lambda row: str(row.get(name) or "") or EMPTY


field_reader = _field  # lot 11: a field added by the BPE is a level as the columns of the files


# ---------------------------------------------------------------- the rows


def _catalogue(session: Any) -> Dict[str, Service]:
    return catalogue.services(session)  # lot 9: the file and the changes of the tool


def contract_rows(session: Any, today: Optional[date] = None) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """The contracts of the register in place, one row each (its last version), then those of the tool (lot 4); and
    their services, one row each (for a contract of the tool, those subscribed today, or not ended without a day)."""
    load = business.current(session, business.CONTRACTS)
    versions = CONTRACTS.find(session, "load_id = %s", [load.id], order="row_no") if load is not None else []
    last: Dict[str, ContractVersion] = {}
    count: Dict[str, int] = {}
    for version in versions:
        count[version.contract_ref] = count.get(version.contract_ref, 0) + 1
        now = last.get(version.contract_ref)
        if now is None or (version.version_no or 0, version.row_no) >= (now.version_no or 0, now.row_no):
            last[version.contract_ref] = version
    services: Dict[int, List[ContractService]] = {}
    for line in CONTRACT_SERVICES.find(session, "load_id = %s", [load.id], order="position") if load is not None else []:
        services.setdefault(line.version_id, []).append(line)
    catalogue = _catalogue(session)
    contracts, lines = [], []
    for ref, version in sorted(last.items()):
        own = services.get(version.id, [])
        row = {
            "contract": ref,
            "reference": version.reference,
            "version": version.version_label or (("V%02d" % version.version_no) if version.version_no else ""),
            "versions": count[ref],
            "status": version.status,
            "region": version.region,
            "beneficiary": version.beneficiary_entity,
            "beneficiary_code": version.beneficiary_code,
            "beneficiary_business": version.beneficiary_business,
            "beneficiary_country": version.beneficiary_country,
            "provider": version.provider_entity,
            "provider_code": version.provider_code,
            "document_type": version.document_type,
            "sent_on": version.sent_on,
            "signed_on": version.signed_by_provider_on,
            "start_on": version.services_start_on,
            "link": version.document_link if version.document_link.startswith(("http://", "https://")) else "",
            "services": len(own),
            "critical": sum(1 for s in own if s.criticality == "Critical"),
            "tool_id": None,
            "in_register": True,
        }
        contracts.append(row)
        for line in own:
            known = catalogue.get(line.service_code)
            lines.append(
                dict(
                    row,
                    service=line.service_text,
                    service_code=line.service_code,
                    domain=known.domain if known else "",
                    criticality=line.criticality,
                    valid_from=line.valid_from,
                    in_catalogue=known is not None,
                )
            )
    registered = set(last)
    for contract, dated in contract_entries.all_contracts(session):
        subscribed = contract_entries.at_date(dated, today) if today is not None else [s for s in dated if s.valid_to is None]
        row = {
            "contract": contract.contract_ref,
            "reference": contract.reference,
            "version": "Entered in the tool",
            "versions": 1,
            "status": contract.state,
            "region": contract.region,
            "beneficiary": contract.beneficiary_entity,
            "beneficiary_code": contract.beneficiary_code,
            "beneficiary_business": "",
            "beneficiary_country": "",
            "provider": contract.provider_entity,
            "provider_code": contract.provider_code,
            "document_type": contract.document_type,
            "sent_on": None,
            "signed_on": None,
            "start_on": min((s.valid_from for s in dated), default=None),
            "link": contract.document_link,
            "services": len(subscribed),
            "critical": sum(1 for s in subscribed if s.criticality == "Critical"),
            "tool_id": contract.id,
            "in_register": contract.contract_ref in registered,
        }
        contracts.append(row)
        for entered in subscribed:
            known = catalogue.get(entered.service_code)
            lines.append(
                dict(
                    row,
                    service=entered.service_text,
                    service_code=entered.service_code,
                    domain=known.domain if known else "",
                    criticality=entered.criticality,
                    valid_from=entered.valid_from,
                    in_catalogue=known is not None,
                )
            )
    pairs = (("beneficiary", "beneficiary_code"), ("provider", "provider_code"))
    return named(session, contracts, pairs), named(session, lines, pairs)


@dataclass(frozen=True)
class Exercise:
    """A year and a category of the budget (2026 Budget), and the load its lines are read from."""

    year: int
    category: str
    load_id: int
    snapshot: int = 0  # lot 5: an Estimate as it stood on a day, read only
    taken_on: Optional[date] = None
    name: str = ""

    @property
    def key(self) -> str:
        return "%d-%s" % (self.year, self.category) + ("@%d" % self.snapshot if self.snapshot else "")

    @property
    def label(self) -> str:
        label = "%s %d" % (self.category, self.year)
        if self.snapshot and self.taken_on is not None:
            label += " at %s" % self.taken_on.strftime("%d/%m/%Y") + (" (%s)" % self.name if self.name else "")
        return label


CATEGORY_ORDER = {"Budget": 0, "Forecast": 1, "Estimate": 2}


def exercises(session: Any) -> List[Exercise]:
    """Every exercise loaded, each from the last load not undone that holds it, the latest year first."""
    found = session.read(
        "SELECT b.year, b.category, MAX(b.load_id) AS load_id FROM %s b JOIN %s l ON l.id = b.load_id "  # noqa: S608
        "WHERE l.kind = %%s AND l.undone_at IS NULL GROUP BY b.year, b.category" % (BUDGET.name, LOADS.name),
        [business.BUDGET_KIND],
    )
    out = [Exercise(int(r["year"]), str(r["category"]), int(r["load_id"])) for r in found]
    held = {(e.year, e.category) for e in out}
    added = session.read(
        "SELECT DISTINCT year, category FROM psm_budget_changes WHERE kind = 'add' AND dropped_at IS NULL"
    )  # an Estimate made in the tool alone, from a frozen line: no load holds it
    out += [Exercise(int(r["year"]), str(r["category"]), 0) for r in added if (int(r["year"]), str(r["category"])) not in held]
    out += [Exercise(s.year, s.category, 0, snapshot=s.id, taken_on=s.taken_on, name=s.name) for s in SNAPSHOTS.find(session, order="id")]
    return sorted(out, key=lambda e: (-e.year, CATEGORY_ORDER.get(e.category, 9), e.snapshot != 0, -e.snapshot))


def budget_rows(session: Any, exercise: Exercise) -> List[Dict[str, Any]]:
    """The lines of an exercise to invoice (never the lines of headcount), with what the tool puts on top of them (lot
    4: a change, a line added to the Estimate, a derogation), and what the screens group them by."""
    if exercise.snapshot:
        return snapshot_rows(session, exercise.snapshot)
    catalogue = _catalogue(session)
    over = budget_entries.overlay(session, exercise.year, exercise.category)
    rows, seen = [], set()
    where = "load_id = %s AND year = %s AND category = %s AND NOT headcount"
    found = BUDGET.find(session, where, [exercise.load_id, exercise.year, exercise.category], order="row_no") if exercise.load_id else []
    for line in found:
        key = budget_entries.key_of(line)
        seen.add(key)
        rows.append(_budget_row(line, catalogue, key, over))
    for key, change in over.changes.items():
        if key not in seen and change.kind == "add":
            rows.append(_budget_row(budget_entries.added_line(change), catalogue, key, over))
    return named(session, rows, (("recipient", "recipient_code"), ("beneficiary", "beneficiary_code")))


def named(session: Any, rows: List[Dict[str, Any]], pairs: Sequence[Tuple[str, str]]) -> List[Dict[str, Any]]:
    """Lot 10: the names of the entities as the referential writes them, once it is loaded (the file's name otherwise)."""
    names = entities.referential(session)
    if names:
        for row in rows:
            for name, code in pairs:
                row[name] = names.get(str(row.get(code) or ""), row.get(name))
    return rows


def _budget_row(line: BudgetLine, catalogue: Dict[str, Service], key: str, over: budget_entries.Overlay) -> Dict[str, Any]:
    known = catalogue.get(line.service_code)
    change = over.changes.get(key)
    now = budget_entries.effective(line, change, over.derogations.get(key))
    mark = ""
    if now["conflict"]:
        mark = "File differs"
    elif change is not None and change.kind == "add":
        mark = "" if line.load_id else "Added"  # a line added that the file now holds, with the same figures
    elif change is not None:
        mark = "Changed"
    return {
        "key": key,
        "mark": mark,
        "tool_derogation": now["derogation"],
        "unit_cost": now["unit_cost"],
        "discount_rate": line.discount or 0.0,
        "file_volume": line.volume,
        "file_unit_cost": line.unit_cost,
        "history": len(over.history.get(key, [])),
        "line": line.line_id,
        "recipient_code": line.recipient_code,  # lot 6: the invoice of an entity; lot 8: the perimeter of a beneficiary
        "beneficiary_code": line.beneficiary_code,
        "service_code": line.service_code,  # lot 8: the perimeter of a service owner
        "beneficiary": line.beneficiary,
        "country": line.country,
        "recipient": line.invoice_recipient,
        "issuer": line.invoice_issuer,
        "region": line.recipient_region,
        "service": line.service_text or EMPTY,
        "variant": line.variant,
        "domain": line.domain or (known.domain if known else ""),
        "recharge": line.recharge_model,
        "cost_nature": line.cost_nature,
        "derogation": "Derogation" if line.derogation or now["derogation"] is not None else "Standard price",
        "catalogue": "In the catalogue" if known else "Out of the catalogue",
        "unit": line.unit,
        "volume": now["volume"],
        "initial": now["initial"],
        "charge": now["charge"],
    }


SNAPSHOT_DROPPED = ("tool_derogation",)  # what a snapshot does not keep: the derogation as an object (its label stays)


def snapshot_row(row: Dict[str, Any]) -> str:
    """A row of the grid as a snapshot keeps it."""
    return json.dumps({k: v for k, v in row.items() if k not in SNAPSHOT_DROPPED}, default=str)


def snapshot_rows(session: Any, snapshot_id: int) -> List[Dict[str, Any]]:
    """The lines of a snapshot as the grid showed them on its day: read only, nothing marked on them."""
    out = []
    for line in SNAPSHOT_LINES.find(session, "snapshot_id = %s", [snapshot_id], order="row_no"):
        row = json.loads(line.row)
        row.update(tool_derogation=None, mark="", history=0)
        out.append(row)
    return out


# ---------------------------------------------------------------- the levels and the views

CONTRACT_DIMS = [
    Dim("status", "Status", _field("status")),
    Dim("region", "Region", _field("region")),
    Dim("beneficiary", "Beneficiary entity", lambda r: _entity(r, "beneficiary")),
    Dim("business", "Beneficiary business", _field("beneficiary_business")),
    Dim("country", "Beneficiary country", _field("beneficiary_country")),
    Dim("provider", "Provider entity", lambda r: _entity(r, "provider")),
    Dim("type", "Document type", _field("document_type")),
    Dim("signed", "Year signed", lambda r: str(r["signed_on"].year) if r.get("signed_on") else "Not signed"),
]
SERVICE_DIMS = [
    Dim("service", "Service", _field("service")),
    Dim("domain", "Domain", _field("domain")),
    Dim("criticality", "Criticality", _field("criticality")),
]
BUDGET_DIMS = [
    Dim("beneficiary", "Beneficiary", _field("beneficiary")),
    Dim("country", "Country", _field("country")),
    Dim("recipient", "Invoice recipient", _field("recipient")),
    Dim("service", "Service", _field("service")),
    Dim("variant", "Variant", _field("variant")),
    Dim("domain", "Domain", _field("domain")),
    Dim("region", "Region", _field("region")),
    Dim("issuer", "Invoice issuer", _field("issuer")),
    Dim("recharge", "Recharge model", _field("recharge")),
    Dim("cost_nature", "Cost nature", _field("cost_nature")),
    Dim("derogation", "Price", _field("derogation")),
    Dim("catalogue", "Catalogue", _field("catalogue")),
    Dim("line", "Line ID", _field("line")),
]
CONTRACT_VIEWS = (
    ("status,beneficiary", "Status › Beneficiary"),
    ("region,beneficiary", "Region › Beneficiary"),
    ("provider,beneficiary", "Provider › Beneficiary"),
    ("business,country", "Business › Country"),
)
SERVICE_VIEWS = (
    ("service,beneficiary", "Service › Beneficiary"),
    ("domain,service", "Domain › Service"),
    ("beneficiary,service", "Beneficiary › Service"),
    ("criticality,service", "Criticality › Service"),
)
BUDGET_VIEWS = (
    ("beneficiary,country,recipient,service,variant", "Communication"),
    ("service,beneficiary,country,variant", "Confirmation by service"),
    ("beneficiary,country,service", "Beneficiary › Country › Service"),
    ("domain,service,variant", "Domain › Service"),
    ("derogation,service,beneficiary", "Derogations"),
)


def _entity(row: Dict[str, Any], side: str) -> str:
    name, code = row.get(side) or "", row.get(side + "_code") or ""
    return ("%s (%s)" % (name, code) if name and code else name or code) or EMPTY


def dims_of(raw: Optional[str], known: Sequence[Dim], default: str) -> List[Dim]:
    """The levels the address names, known ones once each, in its order; the default view when it names none."""
    by_name = {d.name: d for d in known}
    out: List[Dim] = []
    for name in (raw if raw is not None else default).split(","):
        name = name.strip()
        if name in by_name and by_name[name] not in out:
            out.append(by_name[name])
    return out


# ---------------------------------------------------------------- the cascade


@dataclass
class Node:
    """A row of the grid: a group of a level (depth 0 is the first level) or a row of data (leaf). key is the path of
    its group, data-key of the page, so that a group folds the rows under it."""

    key: str
    parent: str
    depth: int
    label: str
    dim: str = ""
    leaf: bool = False
    count: int = 0
    values: Dict[str, Any] = field(default_factory=dict)
    row: Optional[Dict[str, Any]] = None
    members: List[Dict[str, Any]] = field(default_factory=list, repr=False)  # lot 5: the rows under a group


Measure = Callable[[List[Dict[str, Any]]], Dict[str, Any]]


def cascade(
    rows: Sequence[Dict[str, Any]], dims: Sequence[Dim], measure: Measure, leaves: bool = True
) -> Tuple[List[Node], Dict[str, Any]]:
    """The rows in cascade: each group of each level (sorted by its label, empty last) with its measures, then the
    rows of data under the last level when leaves; and the measures of all the rows (the total)."""
    out: List[Node] = []

    def walk(part: List[Dict[str, Any]], depth: int, parent: str) -> None:
        if depth == len(dims):
            if leaves:
                for n, row in enumerate(part):
                    out.append(Node("%s/r%d" % (parent, n), parent, depth, "", leaf=True, row=row, values=measure([row])))
            return
        dim = dims[depth]
        groups: Dict[str, List[Dict[str, Any]]] = {}
        for row in part:
            groups.setdefault(dim.read(row), []).append(row)
        for n, label in enumerate(sorted(groups, key=lambda v: (v == EMPTY, v.lower()))):
            members = groups[label]
            key = "%s/%d" % (parent, n) if parent else "g%d" % n
            last = not leaves and depth == len(dims) - 1
            out.append(
                Node(
                    key,
                    parent,
                    depth,
                    label,
                    dim=dim.label,
                    leaf=last,
                    count=len(members),
                    values=measure(members),
                    row=members[0] if last else None,
                    members=members,
                )
            )
            if not last:
                walk(members, depth + 1, key)

    walk(list(rows), 0, "")
    return out, measure(list(rows))


def contract_measure(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    return {
        "contracts": len({r["contract"] for r in rows}),
        "services": sum(r["services"] for r in rows) if rows and "service" not in rows[0] else len(rows),
        "critical": sum(r["critical"] for r in rows)
        if rows and "service" not in rows[0]
        else sum(1 for r in rows if r["criticality"] == "Critical"),
    }


def volume_of(rows: Iterable[Dict[str, Any]]) -> Tuple[Optional[float], str]:
    """The volume of rows and its unit, when they have one unit; (None, '') when they count in several."""
    rows = list(rows)
    units = {r["unit"] for r in rows}
    if len(units) != 1:
        return None, ""
    return sum(r["volume"] for r in rows), units.pop()


def budget_measure(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    volume, unit = volume_of(rows)
    return {
        "lines": len(rows),
        "volume": volume,
        "unit": unit,
        "initial": sum(r["initial"] for r in rows),
        "charge": sum(r["charge"] for r in rows),
        "discount": sum(r["initial"] - r["charge"] for r in rows),
    }


PAIR = Dim(
    "pair",
    "Line",
    lambda r: "\t".join((r["service"], r["variant"], r["recipient"], r["beneficiary"], r["country"])),
)  # a line of one exercise and its counterpart in the other: the line IDs change from one year to the next


def compared(first: List[Dict[str, Any]], second: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The lines of two exercises side by side: each line marked with its side, so that a group counts each side."""
    return [dict(r, side="a") for r in first] + [dict(r, side="b") for r in second]


def compare_measure(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    a = [r for r in rows if r["side"] == "a"]
    b = [r for r in rows if r["side"] == "b"]
    va, ua = volume_of(a)
    vb, ub = volume_of(b)
    ca, cb = sum(r["charge"] for r in a), sum(r["charge"] for r in b)
    return {
        "lines": len(rows),
        "volume_a": va,
        "unit_a": ua,
        "charge_a": ca,
        "volume_b": vb,
        "unit_b": ub,
        "charge_b": cb,
        "difference": cb - ca,
        "change": (cb - ca) / ca if ca else None,
    }
