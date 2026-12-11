"""The cycle of the budget (lot 5, 10/12/2026): many lines changed at once, the next year prepared from the Estimate, an
Estimate kept as it stood on a day.

- A formula (EX-089) applies to the lines of a group of the grid (a service, a beneficiary, a domain...): the volume
  multiplied or set, the unit cost multiplied (inflation) or discounted. Each line gets its own change of lot 4 (kept
  over the loads, flagged when the file says something else, in its history), tagged with the batch. A declared
  exercise no longer changes: the formula then goes in the Estimate of the year, as a single correction does.
- The Budget of the next year (EX-090) is prepared from the Estimate of the year, with an optional rule: an inflation
  on the unit costs, a growth of the volumes by domain. Its lines are lines of the tool ("Added"); the Line ID stays the
  same from one exercise to the next, so a file of that Budget loaded later meets them: where it says the same, nothing
  is flagged; where it says something else, "File differs", kept or dropped by the BPE. A derogation of the tool on the
  Estimate is carried over, its reason saying so.
- A snapshot (EX-091) keeps the lines of an Estimate as the grid shows them on its day, read only, listed among the
  exercises and compared like them.
"""

from __future__ import annotations

import dataclasses
import json
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ito_production_service_management.models import (
    BUDGET_BATCHES,
    BUDGET_CHANGES,
    DEROGATIONS,
    NEW,
    SNAPSHOT_LINES,
    SNAPSHOTS,
    BudgetBatch,
    BudgetChange,
    BudgetLine,
    Snapshot,
    SnapshotLine,
)
from ito_production_service_management.services import budget_entries, journal
from ito_production_service_management.services.budget_entries import ESTIMATE, EntryError, Why, label_of

VOLUME_OPS = {"keep": "Keep the volume", "multiply": "Multiply the volume by", "set": "Set the volume to"}
COST_OPS = {"keep": "Keep the unit cost", "multiply": "Multiply the unit cost by", "discount": "Discount the unit cost by (%)"}
PREPARED = "Budget"  # what is prepared from the Estimate of the year before


@dataclass(frozen=True)
class Formula:
    """What a formula does to each line: its volume, then its unit cost."""

    volume_op: str = "keep"
    volume_value: Optional[float] = None
    cost_op: str = "keep"
    cost_value: Optional[float] = None

    def checked(self) -> Formula:
        if self.volume_op not in VOLUME_OPS or self.cost_op not in COST_OPS:
            raise EntryError("Choose what the formula does to the volume and to the unit cost.")
        if self.volume_op == "keep" and self.cost_op == "keep":
            raise EntryError("The formula changes nothing: choose what it does to the volume or to the unit cost.")
        for op, value in ((self.volume_op, self.volume_value), (self.cost_op, self.cost_value)):
            if op != "keep" and (value is None or value < 0):
                raise EntryError("The value of the formula is a number, 0 or more.")
        if self.cost_op == "discount" and (self.cost_value or 0.0) > 100:
            raise EntryError("A discount is between 0 and 100 %.")
        return self

    def apply(self, volume: Optional[float], unit_cost: Optional[float]) -> Tuple[Optional[float], Optional[float]]:
        if self.volume_op == "multiply":
            volume = round((volume or 0.0) * (self.volume_value or 0.0), 4)
        elif self.volume_op == "set":
            volume = self.volume_value
        if unit_cost is not None and self.cost_op == "multiply":
            unit_cost = round(unit_cost * (self.cost_value or 0.0), 4)
        elif unit_cost is not None and self.cost_op == "discount":
            unit_cost = round(unit_cost * (1 - (self.cost_value or 0.0) / 100), 4)
        return volume, unit_cost

    def said(self) -> str:
        parts = []
        if self.volume_op != "keep":
            parts.append("volume %s %s" % ("x" if self.volume_op == "multiply" else "=", _plain(self.volume_value)))
        if self.cost_op == "multiply":
            parts.append("unit cost x %s" % _plain(self.cost_value))
        elif self.cost_op == "discount":
            parts.append("unit cost - %s %%" % _plain(self.cost_value))
        return ", ".join(parts)


@dataclass
class Planned:
    """A line a formula would change: its figures now and after."""

    key: str
    line: str
    volume: Optional[float]
    unit_cost: Optional[float]
    new_volume: Optional[float]
    new_unit_cost: Optional[float]
    charge: float
    new_charge: float


@dataclass
class Preview:
    """What a formula would do to the lines of a group, before it is applied."""

    target: Tuple[int, str]  # the exercise the changes go in: the one shown, or its Estimate when it is declared
    lines: List[Planned]
    unchanged: int
    before: float
    after: float


def _lines(session: Any, year: int, category: str) -> Dict[str, Tuple[BudgetLine, Optional[BudgetChange]]]:
    """Every line of an exercise by its key, with the change that applies to it: the file's, then the lines added."""
    over = budget_entries.overlay(session, year, category)
    out: Dict[str, Tuple[BudgetLine, Optional[BudgetChange]]] = {}
    for line in budget_entries.file_lines(session, year, category):
        out.setdefault(budget_entries.key_of(line), (line, over.changes.get(budget_entries.key_of(line))))
    for key, change in over.changes.items():
        if key not in out and change.kind == "add":
            out[key] = (budget_entries.added_line(change), change)
    return out


def _now(line: BudgetLine, change: Optional[BudgetChange]) -> Tuple[Optional[float], Optional[float]]:
    """The volume and the unit cost of a line before its derogation: the change's, or the file's."""
    return (change.volume, change.unit_cost) if change is not None else (line.volume, line.unit_cost)


def preview(session: Any, year: int, category: str, keys: Sequence[str], formula: Formula) -> Preview:
    """What the formula would do to these lines; a declared exercise sends it to its Estimate."""
    formula = formula.checked()
    target = (year, category) if budget_entries.declared(session, year, category) is None else (year, ESTIMATE)
    here = _lines(session, year, category)
    there = here if target == (year, category) else _lines(session, *target)
    derogations = budget_entries.overlay(session, *target).derogations
    planned, unchanged, before, after = [], 0, 0.0, 0.0
    for key in keys:
        found = there.get(key) or here.get(key)
        if found is None:
            continue
        line, change = found
        volume, unit_cost = _now(line, change)
        new_volume, new_unit_cost = formula.apply(volume, unit_cost)
        charge = budget_entries.effective(line, change, derogations.get(key))["charge"]
        if not budget_entries.differs(volume, new_volume) and not budget_entries.differs(unit_cost, new_unit_cost):
            unchanged += 1
            before, after = before + charge, after + charge
            continue
        fake = BudgetChange(
            line_key=key, year=year, category=category, volume=new_volume, unit_cost=new_unit_cost, changed_by="", changed_at=datetime.min
        )
        new_charge = budget_entries.effective(line, fake, derogations.get(key))["charge"]
        planned.append(Planned(key, line.line_id, volume, unit_cost, new_volume, new_unit_cost, charge, new_charge))
        before, after = before + charge, after + new_charge
    return Preview(target, planned, unchanged, before, after)


def apply_formula(
    session: Any,
    year: int,
    category: str,
    keys: Sequence[str],
    formula: Formula,
    *,
    scope: str,
    expected: int,
    why: Why,
    by: str,
    at: datetime,
) -> BudgetBatch:
    """The formula applied to the lines of a group: one batch, a change of lot 4 for each line it changes."""
    why = why.checked()
    if len(keys) != expected:
        raise EntryError("The lines of this group changed since the preview: look at the preview again.")
    seen = preview(session, year, category, keys, formula)
    if not seen.lines:
        raise EntryError("Nothing changes: the lines already say this.")
    target_year, target_category = seen.target
    batch = BUDGET_BATCHES.insert(
        session,
        BudgetBatch(
            year=target_year,
            category=target_category,
            kind="formula",
            scope=scope[:500],
            rule=json.dumps(dataclasses.asdict(formula)),
            lines=len(seen.lines),
            before_total=seen.before,
            after_total=seen.after,
            requested_by=why.requested_by,
            action=why.action,
            mail_link=why.mail_link,
            by=by,
            at=at,
        ),
    )
    for item in seen.lines:
        change = budget_entries.change_line if seen.target == (year, category) else budget_entries.correct_in_estimate
        change(
            session,
            year,
            category,
            item.key,
            volume=item.new_volume,
            unit_cost=item.new_unit_cost,
            why=why,
            by=by,
            at=at,
            batch_id=batch.id,
        )
    journal.record(
        session,
        at=at,
        actor=by,
        action="budget.batch",
        entity="exercise",
        entity_id="%d-%s" % (target_year, target_category),
        details={"scope": batch.scope, "formula": formula.said(), "lines": batch.lines, "before": seen.before, "after": seen.after},
    )
    return batch


# ---------------------------------------------------------------- the next year


def growth_of(text: str) -> Dict[str, float]:
    """The growth of the volumes by domain, as the form gives it: {domain: percent}."""
    out = {}
    for name, value in json.loads(text or "{}").items():
        out[str(name)] = float(value)
    return out


def prepare_year(
    session: Any,
    year: int,
    *,
    inflation: float = 0.0,
    growth: Optional[Dict[str, float]] = None,
    domains: Optional[Dict[str, str]] = None,
    why: Why,
    by: str,
    at: datetime,
) -> BudgetBatch:
    """The Budget of year + 1 prepared from the Estimate of year: each line copied, its unit cost raised by the
    inflation, its volume by the growth of its domain (in %). domains: the domain of each line by its key, when the
    file does not say it (the catalogue's)."""
    why = why.checked()
    growth, domains = growth or {}, domains or {}
    if inflation < -100 or any(g < -100 for g in growth.values()):
        raise EntryError("An inflation or a growth is -100 % or more.")
    target = year + 1
    source = _lines(session, year, ESTIMATE)
    if not source:
        raise EntryError("%s holds no line to prepare from." % label_of(year, ESTIMATE))
    if budget_entries.file_lines(session, target, PREPARED) or BUDGET_CHANGES.count(
        session, "year = %s AND category = %s", [target, PREPARED]
    ):
        raise EntryError("%s already exists: it is not prepared twice." % label_of(target, PREPARED))
    over = budget_entries.overlay(session, year, ESTIMATE)
    batch = BUDGET_BATCHES.insert(
        session,
        BudgetBatch(
            year=target,
            category=PREPARED,
            kind="prepare",
            scope=label_of(year, ESTIMATE),
            rule=json.dumps({"inflation": inflation, "growth": growth}),
            requested_by=why.requested_by,
            action=why.action,
            mail_link=why.mail_link,
            by=by,
            at=at,
        ),
    )
    before = after = 0.0
    for key, (line, change) in source.items():
        volume, unit_cost = _now(line, change)
        domain = line.domain or domains.get(key, "")
        new_volume = None if volume is None else round(volume * (1 + growth.get(domain, 0.0) / 100), 4)
        new_unit_cost = None if unit_cost is None else round(unit_cost * (1 + inflation / 100), 4)
        copied = {
            k: (v.isoformat() if isinstance(v, date) else v) for k, v in dataclasses.asdict(line).items() if k not in ("id", "load_id")
        }
        copied.update(year=target, category=PREPARED, declared_on=None, volume=new_volume, unit_cost=new_unit_cost)
        added = BudgetChange(
            line_key=key,
            year=target,
            category=PREPARED,
            kind="add",
            volume=new_volume,
            unit_cost=new_unit_cost,
            line=json.dumps(copied),
            requested_by=why.requested_by,
            action=why.action,
            mail_link=why.mail_link,
            changed_by=by,
            changed_at=at,
            batch_id=batch.id,
        )
        BUDGET_CHANGES.insert(session, added)
        derogation = over.derogations.get(key)
        if derogation is not None:
            carried = dataclasses.replace(
                derogation.set,
                id=NEW,
                year=target,
                category=PREPARED,
                reason=("Carried over from %s: %s" % (label_of(year, ESTIMATE), derogation.set.reason))[:1000],
                by=by,
                at=at,
            )
            DEROGATIONS.insert(session, carried)
        before += budget_entries.effective(line, change, derogation)["charge"]
        after += budget_entries.effective(budget_entries.added_line(added), added, derogation)["charge"]
    batch.lines, batch.before_total, batch.after_total = len(source), before, after
    BUDGET_BATCHES.update(session, batch, "lines", "before_total", "after_total")
    journal.record(
        session,
        at=at,
        actor=by,
        action="budget.prepare",
        entity="exercise",
        entity_id="%d-%s" % (target, PREPARED),
        details={"from": batch.scope, "inflation": inflation, "growth": growth, "lines": batch.lines, "before": before, "after": after},
    )
    return batch


def batches(session: Any, year: int, category: str) -> List[BudgetBatch]:
    """The batches of an exercise, the latest first."""
    return list(reversed(BUDGET_BATCHES.find(session, "year = %s AND category = %s", [year, category], order="id")))


# ---------------------------------------------------------------- the snapshots


def take_snapshot(
    session: Any, year: int, category: str, rows: Sequence[Dict[str, Any]], *, name: str, on: date, by: str, at: datetime
) -> Snapshot:
    """The lines of an Estimate as the grid shows them now (rows: grids.budget_rows), kept for the audit."""
    from ito_production_service_management.services import grids  # grids reads the snapshots: imported here

    if category != ESTIMATE:
        raise EntryError("A snapshot is taken of an Estimate: a Budget or a Forecast is frozen once declared.")
    if not rows:
        raise EntryError("%s holds no line." % label_of(year, category))
    snapshot = SNAPSHOTS.insert(
        session,
        Snapshot(
            year=year,
            category=category,
            name=name.strip()[:200],
            taken_on=on,
            lines=len(rows),
            total=sum(r["charge"] for r in rows),
            taken_by=by,
            taken_at=at,
        ),
    )
    SNAPSHOT_LINES.insert_many(
        session, [SnapshotLine(snapshot_id=snapshot.id, row_no=n, row=grids.snapshot_row(r)) for n, r in enumerate(rows)]
    )
    journal.record(
        session,
        at=at,
        actor=by,
        action="budget.snapshot",
        entity="exercise",
        entity_id="%d-%s" % (year, category),
        details={"snapshot": snapshot.id, "name": snapshot.name, "on": on.isoformat(), "lines": snapshot.lines, "total": snapshot.total},
    )
    return snapshot


def snapshots(session: Any, year: int, category: str) -> List[Snapshot]:
    return list(reversed(SNAPSHOTS.find(session, "year = %s AND category = %s", [year, category], order="id")))


def _plain(value: Optional[float]) -> str:
    return "none" if value is None else ("%.4f" % value).rstrip("0").rstrip(".")
