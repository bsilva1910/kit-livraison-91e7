"""The checks of an exercise (lot 7, 10/12/2026, EX-097): what the budget manager looked at by hand in the file, as
rules that run on every reading of the lines. Each rule says what to look at on a line; the BPE marks an alert looked
at, with a note, and it is no longer counted, until the line changes so that the rule says something else. A case the
checks missed adds a rule here (the list is to complete with the team: workshop of 10/12/2026).
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Sequence

from ito_production_service_management.models import CHECK_REVIEWS, CheckReview
from ito_production_service_management.services import entities, grids, journal
from ito_production_service_management.services.budget_entries import EntryError

JUMP = 0.30  # a line invoiced more than 30 % above the same line of the year before


@dataclass
class Alert:
    rule: str
    key: str
    line: str
    service: str
    beneficiary: str
    said: str
    review: Optional[CheckReview] = None

    @property
    def seen(self) -> bool:
        return self.review is not None and self.review.said == self.said


@dataclass(frozen=True)
class Rule:
    code: str
    label: str
    run: Callable[[Any, grids.Exercise, Sequence[Dict[str, Any]]], List[tuple[Dict[str, Any], str]]]


def _jump(session: Any, exercise: grids.Exercise, rows: Sequence[Dict[str, Any]]) -> List[tuple[Dict[str, Any], str]]:
    """The lines of a service for a recipient, a beneficiary and a country, together, against the same lines of the year
    before (their line IDs change from one year to the next: paired as Compare pairs them); said on the first of them."""
    before = next(
        (e for e in grids.exercises(session) if (e.year, e.category, e.snapshot) == (exercise.year - 1, exercise.category, 0)), None
    )
    if before is None:
        return []
    old: Dict[str, float] = defaultdict(float)
    for row in grids.budget_rows(session, before):
        old[grids.PAIR.read(row)] += row["charge"] or 0.0
    now: Dict[str, float] = defaultdict(float)
    first: Dict[str, Dict[str, Any]] = {}
    count: Counter[str] = Counter()
    for row in rows:
        pair = grids.PAIR.read(row)
        now[pair] += row["charge"] or 0.0
        count[pair] += 1
        first.setdefault(pair, row)
    out = []
    for pair, row in first.items():
        was = old.get(pair)
        if was and now[pair] > was * (1 + JUMP):
            alike = " (with %d line%s alike)" % (count[pair] - 1, "s" if count[pair] > 2 else "") if count[pair] > 1 else ""
            out.append(
                (
                    row,
                    "%s EUR%s, %+.0f %% on %s %d (%s EUR)."
                    % (_eur(now[pair]), alike, (now[pair] / was - 1) * 100, exercise.category, exercise.year - 1, _eur(was)),
                )
            )
    return out


def _no_volume(session: Any, exercise: grids.Exercise, rows: Sequence[Dict[str, Any]]) -> List[tuple[Dict[str, Any], str]]:
    return [(r, "No volume, %s EUR invoiced." % _eur(r["charge"])) for r in rows if not r["volume"] and r["unit"]]


def _off_standard(session: Any, exercise: grids.Exercise, rows: Sequence[Dict[str, Any]]) -> List[tuple[Dict[str, Any], str]]:
    """A line off the standard price (another unit cost, or a discount: what the file marks a derogation) that no
    derogation of the tool covers, with its reason and who validated it (EX-065)."""
    prices: Dict[tuple[str, str], Counter[float]] = defaultdict(Counter)
    for row in rows:
        if row["unit_cost"] is not None and row["derogation"] != "Derogation":
            prices[(row["service"], row["variant"])][round(row["unit_cost"], 4)] += 1
    out = []
    for row in rows:
        if row["derogation"] != "Derogation" or row["tool_derogation"] is not None:
            continue
        counted = prices.get((row["service"], row["variant"]))
        said = []
        if counted and row["unit_cost"] is not None and abs(round(row["unit_cost"], 4) - counted.most_common(1)[0][0]) > 0.005:
            said.append("unit cost %s, the standard is %s" % (_eur(row["unit_cost"]), _eur(counted.most_common(1)[0][0])))
        if row["discount_rate"]:
            said.append("discount of %.0f %%" % (row["discount_rate"] * 100))
        out.append((row, "%s, and no derogation validated in the tool." % ("; ".join(said) or "Off the standard price").capitalize()))
    return out


def _unknown_entity(session: Any, exercise: grids.Exercise, rows: Sequence[Dict[str, Any]]) -> List[tuple[Dict[str, Any], str]]:
    legend = entities.names(session)  # lot 10: the referential, else the legend of the budget file
    if not legend:
        return []
    where = entities.WHERE[entities.source(session)]
    out = []
    for row in rows:
        unknown = [c for c in (row.get("recipient_code"), row.get("beneficiary_code")) if c and c not in legend]
        if unknown:
            out.append((row, "Regent code %s not in %s." % (", ".join(dict.fromkeys(unknown)), where)))
    return out


def _duplicate(session: Any, exercise: grids.Exercise, rows: Sequence[Dict[str, Any]]) -> List[tuple[Dict[str, Any], str]]:
    counted = Counter(r["key"] for r in rows)
    return [
        (r, "%d lines share this Line ID, recipient, beneficiary, service and variant." % counted[r["key"]])
        for r in rows
        if counted[r["key"]] > 1
    ]


RULES = (
    Rule("jump", "Far above the year before", _jump),
    Rule("no_volume", "Line without volume", _no_volume),
    Rule("off_standard", "Off the standard price, no derogation", _off_standard),
    Rule("unknown_entity", "Entity unknown", _unknown_entity),
    Rule("duplicate", "Same line twice", _duplicate),
)
LABELS = {r.code: r.label for r in RULES}


def run(session: Any, exercise: grids.Exercise, rows: Optional[Sequence[Dict[str, Any]]] = None) -> List[Alert]:
    """Every alert of the exercise, rule by rule, with what was noted of it."""
    rows = grids.budget_rows(session, exercise) if rows is None else rows
    reviews = {} if exercise.snapshot else _reviews(session, exercise)
    out = []
    for rule in RULES:
        for row, said in rule.run(session, exercise, rows):
            out.append(
                Alert(rule.code, row["key"], row["line"], row["service"], row["beneficiary"], said, reviews.get((rule.code, row["key"])))
            )
    return out


def _reviews(session: Any, exercise: grids.Exercise) -> Dict[tuple[str, str], CheckReview]:
    found: Dict[tuple[str, str], CheckReview] = {}
    for review in CHECK_REVIEWS.find(session, "year = %s AND category = %s", [exercise.year, exercise.category], order="id"):
        found[(review.rule, review.line_key)] = review  # the last one counts
    return found


def look(session: Any, exercise: grids.Exercise, rule: str, key: str, *, note: str, by: str, at: datetime) -> CheckReview:
    """An alert looked at, with what the BPE noted."""
    if exercise.snapshot:
        raise EntryError("A snapshot is read only.")
    alert = next((a for a in run(session, exercise) if (a.rule, a.key) == (rule, key)), None)
    if alert is None:
        raise EntryError("This alert is no longer raised.")
    if not note.strip():
        raise EntryError("Say what was looked at.")
    review = CHECK_REVIEWS.insert(
        session,
        CheckReview(
            year=exercise.year, category=exercise.category, rule=rule, line_key=key, said=alert.said, note=note.strip()[:1000], by=by, at=at
        ),
    )
    journal.record(
        session,
        at=at,
        actor=by,
        action="budget.check",
        entity="budget_line",
        entity_id="%s %s" % (exercise.key, alert.line or "no line ID"),
        details={"rule": rule, "said": alert.said, "note": review.note},
    )
    return review


def _eur(value: Optional[float]) -> str:
    return f"{value or 0.0:,.2f}".rstrip("0").rstrip(".")
