"""What the budget manager enters in the tool (lot 4, 10/12/2026): a line corrected, a derogation, an exercise declared.

- Kept apart from the loads, on top of every one of them (decision of the kit owner, 10/12/2026): a change names its
  line by its key (Line ID, Regent codes of the recipient and of the beneficiary, service, variant) in its exercise
  (year and category), and applies over whichever load is in place. It keeps the volume and the unit cost of the file
  it was made on: when the file now says something else, the change is flagged, and the BPE keeps it or drops it.
- Every change says who asked for it, the action done and, if wanted, the link of the mail of the request (EX-070).
- A derogation (EX-065) is a fixed price or another unit price, with its reason and who validated it. Its whole life is
  kept, a return to the standard price proposed and refused included.
- A Budget or a Forecast declared to the financial tool of the bank no longer changes (EX-066): its corrections go in
  the Estimate of the year, where a line the Estimate does not hold yet is added from the frozen one.

Hypotheses to confirm with the team: a derogation is set on a line (the workshop spoke of the contract or the client);
an exercise is declared in the tool by the BPE (the file says it line by line, column "declared on").
"""

from __future__ import annotations

import dataclasses
import json
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ito_production_service_management.models import (
    BUDGET,
    BUDGET_CHANGES,
    DECLARATIONS,
    DEROGATIONS,
    LOADS,
    NEW,
    BudgetChange,
    BudgetLine,
    Declaration,
    DerogationEvent,
)
from ito_production_service_management.services import business, journal

FROZEN = ("Budget", "Forecast")  # what is declared to the financial tool of the bank; the Estimate never is
ESTIMATE = "Estimate"
FORMS = {"fixed": "Fixed price", "unit": "Other unit price"}
EVENTS = {
    "set": "Derogation set",
    "return_proposed": "Return to the standard price proposed",
    "return_refused": "Return to the standard price refused",
    "return_accepted": "Back to the standard price",
}
TOLERANCE = 0.005


class EntryError(Exception):
    """An entry refused, with the reason the screen says."""


@dataclass(frozen=True)
class Why:
    """Why a change is made (EX-070): who asked for it, the action done, the link of the mail of the request."""

    requested_by: str
    action: str
    mail_link: str = ""

    def checked(self) -> Why:
        requested, action, link = self.requested_by.strip(), self.action.strip(), self.mail_link.strip()
        if not requested or not action:
            raise EntryError("Say who asked for this change and the action done.")
        if link and not link.startswith(("https://", "http://")):
            raise EntryError("The link of the mail starts with https://.")
        return Why(requested[:200], action[:500], link[:1000])


def key_of(line: BudgetLine) -> str:
    """The key of a line in its exercise: what stays the same from one load of the file to the next."""
    return "\t".join((line.line_id, line.recipient_code, line.beneficiary_code, line.service_text, line.variant))


def label_of(year: int, category: str) -> str:
    return "%s %d" % (category, year)


# ---------------------------------------------------------------- the declarations


def declarations(session: Any) -> Dict[Tuple[int, str], Declaration]:
    return {(d.year, d.category): d for d in DECLARATIONS.find(session, order="id")}


def declared(session: Any, year: int, category: str) -> Optional[Declaration]:
    return DECLARATIONS.first(session, "year = %s AND category = %s", [year, category])


def declare(session: Any, year: int, category: str, *, on: date, by: str, at: datetime) -> Declaration:
    """The exercise declared to the financial tool of the bank: frozen from then on."""
    if category not in FROZEN:
        raise EntryError("Only a Budget or a Forecast is declared: the Estimate keeps the corrections.")
    if _load_of(session, year, category) is None:
        raise EntryError("%s is not loaded." % label_of(year, category))
    if declared(session, year, category) is not None:
        raise EntryError("%s is already declared." % label_of(year, category))
    done = DECLARATIONS.insert(session, Declaration(year=year, category=category, declared_on=on, declared_by=by, declared_at=at))
    journal.record(
        session,
        at=at,
        actor=by,
        action="budget.declare",
        entity="exercise",
        entity_id="%d-%s" % (year, category),
        details={"declared_on": on.isoformat()},
    )
    return done


def _open(session: Any, year: int, category: str) -> None:
    found = declared(session, year, category)
    if found is not None:
        raise EntryError(
            "%s was declared on %s: it no longer changes. Correct the Estimate %d instead."
            % (label_of(year, category), found.declared_on.strftime("%d/%m/%Y"), year)
        )


# ---------------------------------------------------------------- the lines of the file


def _load_of(session: Any, year: int, category: str) -> Optional[int]:
    """The load the exercise is read from: the last one not undone that holds it."""
    found = session.read(
        "SELECT MAX(b.load_id) AS load_id FROM %s b JOIN %s l ON l.id = b.load_id "  # noqa: S608
        "WHERE l.kind = %%s AND l.undone_at IS NULL AND b.year = %%s AND b.category = %%s" % (BUDGET.name, LOADS.name),
        [business.BUDGET_KIND, year, category],
    )
    return int(found[0]["load_id"]) if found and found[0]["load_id"] is not None else None


def file_lines(session: Any, year: int, category: str) -> List[BudgetLine]:
    """The lines of the exercise to invoice, as the file in place says them (never the headcount)."""
    load_id = _load_of(session, year, category)
    if load_id is None:
        return []
    where = "load_id = %s AND year = %s AND category = %s AND NOT headcount"
    return BUDGET.find(session, where, [load_id, year, category], order="row_no")


def _file_line(session: Any, year: int, category: str, key: str) -> Optional[BudgetLine]:
    return next((line for line in file_lines(session, year, category) if key_of(line) == key), None)


# ---------------------------------------------------------------- what is on top of the file


@dataclass
class Derogation:
    """The derogation of a line now: the step that set it, and a return to the standard price waiting for an answer."""

    set: DerogationEvent
    proposed: Optional[DerogationEvent] = None

    @property
    def label(self) -> str:
        return "%s %s" % (FORMS[self.set.form], f"{self.set.value or 0.0:,.2f}")


@dataclass
class Overlay:
    """What the tool puts over the lines of one exercise: the last change not dropped of each line, the lines added,
    the derogation of each line, and every step for the history."""

    changes: Dict[str, BudgetChange] = field(default_factory=dict)
    derogations: Dict[str, Derogation] = field(default_factory=dict)
    history: Dict[str, List[Any]] = field(default_factory=dict)


def overlay(session: Any, year: int, category: str) -> Overlay:
    out = Overlay()
    for change in BUDGET_CHANGES.find(session, "year = %s AND category = %s", [year, category], order="id"):
        out.history.setdefault(change.line_key, []).append(change)
        if change.dropped_at is None:
            out.changes[change.line_key] = change
    for event in DEROGATIONS.find(session, "year = %s AND category = %s", [year, category], order="id"):
        out.history.setdefault(event.line_key, []).append(event)
        now = out.derogations.get(event.line_key)
        if event.event == "set":
            out.derogations[event.line_key] = Derogation(event)
        elif now is not None and event.event == "return_proposed":
            now.proposed = event
        elif now is not None and event.event == "return_refused":
            now.proposed = None
        elif event.event == "return_accepted":
            out.derogations.pop(event.line_key, None)
    for steps in out.history.values():
        steps.sort(key=lambda s: getattr(s, "changed_at", None) or s.at, reverse=True)
    return out


def differs(a: Optional[float], b: Optional[float]) -> bool:
    if a is None or b is None:
        return (a is None) != (b is None)
    return abs(a - b) > TOLERANCE


def effective(line: BudgetLine, change: Optional[BudgetChange], derogation: Optional[Derogation]) -> Dict[str, Any]:
    """The figures of a line once the tool is applied: the file's as they are while nothing changes them; otherwise
    volume x unit cost x (1 - discount), or the fixed price of a derogation. conflict: the file now says another
    volume or unit cost than the file the change was made on."""
    volume, unit_cost = line.volume, line.unit_cost
    initial, charge = line.initial_charge or 0.0, line.charge or 0.0
    changed = change is not None
    if change is not None:
        volume, unit_cost = change.volume, change.unit_cost
    if derogation is not None and derogation.set.form == "unit":
        unit_cost = derogation.set.value
    if changed or derogation is not None:
        initial = (volume or 0.0) * (unit_cost or 0.0)
        charge = initial * (1 - (line.discount or 0.0))
        if derogation is not None and derogation.set.form == "fixed":
            charge = derogation.set.value or 0.0
    conflict = change is not None and (
        (change.kind == "edit" and (differs(change.base_volume, line.volume) or differs(change.base_unit_cost, line.unit_cost)))
        # lot 5: a line added in the tool (a year prepared, an Estimate corrected) that a file loaded since holds too
        or (
            change.kind == "add"
            and bool(line.load_id)
            and (differs(change.volume, line.volume) or differs(change.unit_cost, line.unit_cost))
        )
    )
    return {
        "volume": volume or 0.0,
        "unit_cost": unit_cost,
        "initial": initial,
        "charge": charge,
        "changed": changed,
        "conflict": conflict,
        "derogation": derogation,
    }


def added_line(change: BudgetChange) -> BudgetLine:
    """A line the file does not hold, as the change that added it keeps it."""
    fields = {f.name for f in dataclasses.fields(BudgetLine)}
    given = {k: v for k, v in json.loads(change.line or "{}").items() if k in fields and k not in ("id", "load_id")}
    for name in ("declared_on",):
        if given.get(name):
            given[name] = date.fromisoformat(given[name])
    return BudgetLine(load_id=0, **given)


# ---------------------------------------------------------------- the changes


def _figures(volume: Optional[float], unit_cost: Optional[float]) -> None:
    if volume is None or volume < 0:
        raise EntryError("The volume is a number, 0 or more.")
    if unit_cost is not None and unit_cost < 0:
        raise EntryError("The unit cost is a number, 0 or more.")


def _record(session: Any, change: BudgetChange, details: Dict[str, Any]) -> BudgetChange:
    done = BUDGET_CHANGES.insert(session, change)
    journal.record(
        session,
        at=change.changed_at,
        actor=change.changed_by,
        action="budget.change",
        entity="budget_line",
        entity_id="%d-%s %s" % (change.year, change.category, change.line_key.split("\t")[0] or "no line ID"),
        details=dict(details, requested_by=change.requested_by, action=change.action, mail_link=change.mail_link),
    )
    return done


def change_line(
    session: Any,
    year: int,
    category: str,
    key: str,
    *,
    volume: Optional[float],
    unit_cost: Optional[float],
    why: Why,
    by: str,
    at: datetime,
    batch_id: Optional[int] = None,
) -> BudgetChange:
    """A line corrected: its volume and its unit cost, on top of the file."""
    _open(session, year, category)
    _figures(volume, unit_cost)
    why = why.checked()
    line = _file_line(session, year, category, key)
    before = overlay(session, year, category).changes.get(key)
    if line is None and (before is None or before.kind != "add"):
        raise EntryError("This line is no longer in %s." % label_of(year, category))
    if line is not None:
        shown = effective(line, before, None)
        old = (shown["volume"], shown["unit_cost"])
    elif before is not None:
        old = (before.volume, before.unit_cost)
    if not differs(old[0], volume) and not differs(old[1], unit_cost):
        raise EntryError("Nothing changes: the line already says this.")
    change = BudgetChange(
        line_key=key,
        year=year,
        category=category,
        kind="edit" if line is not None else "add",
        volume=volume,
        unit_cost=unit_cost,
        base_volume=line.volume if line is not None else None,
        base_unit_cost=line.unit_cost if line is not None else None,
        line=before.line if before is not None and line is None else "{}",
        requested_by=why.requested_by,
        action=why.action,
        mail_link=why.mail_link,
        changed_by=by,
        changed_at=at,
        batch_id=batch_id,
    )
    return _record(session, change, {"volume": [old[0], volume], "unit_cost": [old[1], unit_cost]})


def correct_in_estimate(
    session: Any,
    year: int,
    category: str,
    key: str,
    *,
    volume: Optional[float],
    unit_cost: Optional[float],
    why: Why,
    by: str,
    at: datetime,
    batch_id: Optional[int] = None,
) -> BudgetChange:
    """A line of a declared Budget or Forecast corrected in the Estimate of its year: the Estimate's own line when it
    holds one, otherwise a line added to the Estimate from the frozen one."""
    if category == ESTIMATE:
        raise EntryError("This line is already in the Estimate.")
    if _file_line(session, year, ESTIMATE, key) is not None or key in overlay(session, year, ESTIMATE).changes:
        return change_line(session, year, ESTIMATE, key, volume=volume, unit_cost=unit_cost, why=why, by=by, at=at, batch_id=batch_id)
    source = _file_line(session, year, category, key)
    if source is None:
        raise EntryError("This line is no longer in %s." % label_of(year, category))
    _figures(volume, unit_cost)
    why = why.checked()
    copied = {k: (v.isoformat() if isinstance(v, date) else v) for k, v in dataclasses.asdict(source).items() if k not in ("id", "load_id")}
    copied.update(category=ESTIMATE, row_no=0, derogation=False, derogation_reason="")
    change = BudgetChange(
        line_key=key,
        year=year,
        category=ESTIMATE,
        kind="add",
        volume=volume,
        unit_cost=unit_cost,
        line=json.dumps(copied),
        requested_by=why.requested_by,
        action=why.action,
        mail_link=why.mail_link,
        changed_by=by,
        changed_at=at,
        batch_id=batch_id,
    )
    return _record(session, change, {"added_from": label_of(year, category), "volume": [None, volume], "unit_cost": [None, unit_cost]})


def keep_change(session: Any, year: int, category: str, key: str, *, by: str, at: datetime) -> BudgetChange:
    """A change the file now contradicts, kept: made again over the file in place."""
    _open(session, year, category)
    change = overlay(session, year, category).changes.get(key)
    line = _file_line(session, year, category, key)
    if change is None or line is None:
        raise EntryError("There is no change of this line to keep.")
    kept = dataclasses.replace(
        change,
        id=NEW,
        kind="edit",  # over the file from now on, a line added that the file holds since included
        batch_id=None,
        base_volume=line.volume,
        base_unit_cost=line.unit_cost,
        action="Kept over the file loaded",
        changed_by=by,
        changed_at=at,
    )
    return _record(session, kept, {"kept_over": {"volume": line.volume, "unit_cost": line.unit_cost}})


def drop_changes(session: Any, year: int, category: str, key: str, *, by: str, at: datetime) -> int:
    """The changes of a line dropped: the line says what the file says again. They stay in its history."""
    _open(session, year, category)
    active = [
        c
        for c in BUDGET_CHANGES.find(session, "year = %s AND category = %s AND line_key = %s", [year, category, key])
        if c.dropped_at is None
    ]
    if not active:
        raise EntryError("There is no change of this line to drop.")
    for change in active:
        change.dropped_by, change.dropped_at = by, at
        BUDGET_CHANGES.update(session, change, "dropped_by", "dropped_at")
    journal.record(
        session,
        at=at,
        actor=by,
        action="budget.drop",
        entity="budget_line",
        entity_id="%d-%s %s" % (year, category, key.split("\t")[0] or "no line ID"),
        details={"changes": len(active)},
    )
    return len(active)


# ---------------------------------------------------------------- the derogations


def _event(session: Any, event: DerogationEvent, details: Dict[str, Any]) -> DerogationEvent:
    done = DEROGATIONS.insert(session, event)
    journal.record(
        session,
        at=event.at,
        actor=event.by,
        action="budget.derogation",
        entity="budget_line",
        entity_id="%d-%s %s" % (event.year, event.category, event.line_key.split("\t")[0] or "no line ID"),
        details=dict(details, step=event.event, requested_by=event.requested_by, action=event.action, mail_link=event.mail_link),
    )
    return done


def _known_line(session: Any, year: int, category: str, key: str) -> None:
    if _file_line(session, year, category, key) is None and key not in overlay(session, year, category).changes:
        raise EntryError("This line is no longer in %s." % label_of(year, category))


def set_derogation(
    session: Any,
    year: int,
    category: str,
    key: str,
    *,
    form: str,
    value: Optional[float],
    reason: str,
    validated_by: str,
    why: Why,
    by: str,
    at: datetime,
) -> DerogationEvent:
    """A fixed price or another unit price on a line, with its reason and who validated it."""
    _open(session, year, category)
    _known_line(session, year, category, key)
    if form not in FORMS:
        raise EntryError("Choose a fixed price or another unit price.")
    if value is None or value < 0:
        raise EntryError("The price of the derogation is a number, 0 or more.")
    if not reason.strip() or not validated_by.strip():
        raise EntryError("A derogation says its reason and who validated it.")
    why = why.checked()
    event = DerogationEvent(
        line_key=key,
        year=year,
        category=category,
        event="set",
        form=form,
        value=value,
        reason=reason.strip()[:1000],
        validated_by=validated_by.strip()[:200],
        requested_by=why.requested_by,
        action=why.action,
        mail_link=why.mail_link,
        by=by,
        at=at,
    )
    return _event(session, event, {"form": form, "value": value, "reason": event.reason, "validated_by": event.validated_by})


def propose_return(session: Any, year: int, category: str, key: str, *, reason: str, why: Why, by: str, at: datetime) -> DerogationEvent:
    """A return to the standard price proposed: the derogation stays until the answer."""
    _open(session, year, category)
    now = overlay(session, year, category).derogations.get(key)
    if now is None:
        raise EntryError("This line has no derogation set in the tool.")
    if now.proposed is not None:
        raise EntryError("A return to the standard price already waits for its answer.")
    why = why.checked()
    event = DerogationEvent(
        line_key=key,
        year=year,
        category=category,
        event="return_proposed",
        reason=reason.strip()[:1000],
        requested_by=why.requested_by,
        action=why.action,
        mail_link=why.mail_link,
        by=by,
        at=at,
    )
    return _event(session, event, {"reason": event.reason})


def answer_return(
    session: Any, year: int, category: str, key: str, *, accepted: bool, validated_by: str, reason: str, by: str, at: datetime
) -> DerogationEvent:
    """The answer to a return proposed: accepted (the standard price again) or refused (the derogation stays); kept
    either way."""
    _open(session, year, category)
    now = overlay(session, year, category).derogations.get(key)
    if now is None or now.proposed is None:
        raise EntryError("No return to the standard price waits for an answer on this line.")
    if not validated_by.strip():
        raise EntryError("Say who answered the proposal.")
    event = DerogationEvent(
        line_key=key,
        year=year,
        category=category,
        event="return_accepted" if accepted else "return_refused",
        reason=reason.strip()[:1000],
        validated_by=validated_by.strip()[:200],
        by=by,
        at=at,
    )
    return _event(session, event, {"reason": event.reason, "validated_by": event.validated_by})


def steps_of(history: Sequence[Any]) -> List[Dict[str, Any]]:
    """The history of a line, the latest first, as the window says it."""
    out = []
    for step in history:
        if isinstance(step, BudgetChange):
            what = ("Added in the tool" if step.kind == "add" else "Changed") + ": volume %s, unit cost %s" % (
                _plain(step.volume),
                _plain(step.unit_cost),
            )
            if step.dropped_at is not None:
                what += " (dropped on %s by %s)" % (step.dropped_at.strftime("%d/%m/%Y"), step.dropped_by)
            out.append(
                {
                    "at": step.changed_at,
                    "by": step.changed_by,
                    "what": what,
                    "requested_by": step.requested_by,
                    "action": step.action,
                    "mail_link": step.mail_link,
                }
            )
        else:
            what = EVENTS[step.event]
            if step.event == "set":
                what += ": %s %s" % (FORMS.get(step.form, step.form).lower(), _plain(step.value))
            if step.reason:
                what += ". Reason: %s" % step.reason
            if step.validated_by:
                what += ". Validated by %s" % step.validated_by
            out.append(
                {
                    "at": step.at,
                    "by": step.by,
                    "what": what,
                    "requested_by": step.requested_by,
                    "action": step.action,
                    "mail_link": step.mail_link,
                }
            )
    return out


def _plain(value: Optional[float]) -> str:
    if value is None:
        return "none"
    return ("%.2f" % value).rstrip("0").rstrip(".")
