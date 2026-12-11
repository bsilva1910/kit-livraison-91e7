"""The fields the BPE adds to a contract or to a line of budget (lot 11, 11/12/2026; EX-104 and EX-105).

The workshop of 10/12/2026 asked for fields kept as one adds a column to the file: add one, rename it, take it away,
without a development. A field has a label and a kind (text, number, date, list of choices). Renamed, its values stay;
retired, it is no longer shown nor filled, and its values stay in the base and in the journal.

A value belongs to a contract (its reference: the register and the tool share it) or to a line of budget (its exercise
and its key, services/budget_entries.key_of). A value is never overwritten: the last one written says it. The grids
show the fields as levels to group by, as the other columns of the files.

Hypothesis to confirm with the team: the list of the fields to add or retire (awaited by mail after the workshop).
"""

from __future__ import annotations

import json
from datetime import date, datetime
from typing import Any, Dict, Iterable, List, Mapping, Optional

from ito_production_service_management.models import CUSTOM_FIELDS, CUSTOM_VALUES, CustomField, CustomValue
from ito_production_service_management.services import journal
from ito_production_service_management.services.budget_entries import EntryError
from ito_production_service_management.services.files import number

CONTRACT, BUDGET_LINE = "contract", "budget_line"
TARGETS = {CONTRACT: "Contract", BUDGET_LINE: "Line of budget"}
KINDS = {"text": "Text", "number": "Number", "date": "Date", "choice": "List of choices"}
LABEL_MAX, VALUE_MAX, MOST = 60, 500, 20  # at most 20 fields in use on each kind of object
PREFIX = "f"  # a field is the level f<id> of a grid


def target_of(target: str) -> str:
    if target not in TARGETS:
        raise EntryError("A field is added to a contract or to a line of budget.")
    return target


def fields(session: Any, target: str, *, retired: bool = False) -> List[CustomField]:
    """The fields of a kind of object, in their order (the retired ones last, when asked)."""
    found = CUSTOM_FIELDS.find(session, "target = %s", [target_of(target)], order="retired_at NULLS FIRST, position, id")
    return [f for f in found if retired or f.retired_at is None]


def choices(field: CustomField) -> List[str]:
    found = json.loads(field.choices or "[]")
    return [str(c) for c in found] if isinstance(found, list) else []


def _get(session: Any, field_id: Any) -> CustomField:
    found = CUSTOM_FIELDS.get(session, int(field_id)) if str(field_id).isdigit() else None
    if found is None:
        raise EntryError("This field is no longer in the tool.")
    return found


def _label(session: Any, target: str, label: str, but: Optional[int] = None) -> str:
    said = " ".join(label.split())[:LABEL_MAX]
    if not said:
        raise EntryError("A field has a label.")
    for other in fields(session, target):
        if other.id != but and other.label.lower() == said.lower():
            raise EntryError("The field %s is already there." % said)
    return said


def _choices(kind: str, given: str) -> List[str]:
    if kind != "choice":
        return []
    found = list(dict.fromkeys(c.strip()[:100] for c in given.replace(";", "\n").splitlines() if c.strip()))
    if len(found) < 2:
        raise EntryError("A list gives two choices at least, one a line.")
    return found


def add(session: Any, target: str, label: str, kind: str, given_choices: str, *, by: str, at: datetime) -> CustomField:
    target = target_of(target)
    if kind not in KINDS:
        raise EntryError("The kind of a field is text, number, date or a list of choices.")
    if len(fields(session, target)) >= MOST:
        raise EntryError("%s already has %d fields: retire one first." % (TARGETS[target], MOST))
    made = CUSTOM_FIELDS.insert(
        session,
        CustomField(
            target=target,
            label=_label(session, target, label),
            kind=kind,
            choices=json.dumps(_choices(kind, given_choices)),
            position=len(fields(session, target, retired=True)),
            created_by=by,
            created_at=at,
        ),
    )
    journal.record(
        session,
        at=at,
        actor=by,
        action="field.add",
        entity="field",
        entity_id=str(made.id),
        details={"target": target, "label": made.label, "kind": kind},
    )
    return made


def change(session: Any, field_id: Any, label: str, given_choices: str, *, by: str, at: datetime) -> CustomField:
    """A field renamed (its values stay), or the choices of a list changed (a value no longer offered stays as it is)."""
    field = _get(session, field_id)
    if field.retired_at is not None:
        raise EntryError("The field %s is retired." % field.label)
    before = (field.label, field.choices)
    field.label = _label(session, field.target, label, but=field.id)
    if field.kind == "choice":
        field.choices = json.dumps(_choices(field.kind, given_choices))
    if (field.label, field.choices) == before:
        raise EntryError("Nothing changes: the field already says this.")
    CUSTOM_FIELDS.update(session, field, "label", "choices")
    journal.record(
        session,
        at=at,
        actor=by,
        action="field.change",
        entity="field",
        entity_id=str(field.id),
        details={"label": [before[0], field.label], "choices": [json.loads(before[1]), choices(field)]},
    )
    return field


def retire(session: Any, field_id: Any, *, by: str, at: datetime) -> CustomField:
    """A field taken away: no longer shown nor filled; its values stay."""
    field = _get(session, field_id)
    if field.retired_at is not None:
        raise EntryError("The field %s is already retired." % field.label)
    field.retired_by, field.retired_at = by, at
    CUSTOM_FIELDS.update(session, field, "retired_by", "retired_at")
    journal.record(session, at=at, actor=by, action="field.retire", entity="field", entity_id=str(field.id), details={"label": field.label})
    return field


# ---------------------------------------------------------------- the values


def budget_key(year: int, category: str, line_key: str) -> str:
    return "%d-%s\t%s" % (year, category, line_key)


def values(session: Any, target: str, keys: Optional[Iterable[str]] = None) -> Dict[str, Dict[int, str]]:
    """key -> field id -> value, the last written of each (empty values left out)."""
    ids = [f.id for f in fields(session, target)]
    if not ids:
        return {}
    wanted = set(keys) if keys is not None else None
    out: Dict[str, Dict[int, str]] = {}
    marks = ", ".join(["%s"] * len(ids))
    for v in CUSTOM_VALUES.find(session, "field_id IN (%s)" % marks, ids, order="id"):  # noqa: S608  (marks only)
        if wanted is None or v.target_key in wanted:
            out.setdefault(v.target_key, {})[v.field_id] = v.value
    return {k: {f: said for f, said in found.items() if said} for k, found in out.items()}


def _checked(field: CustomField, raw: str) -> str:
    said = raw.strip()[:VALUE_MAX]
    if not said:
        return ""
    if field.kind == "number":
        value, broken = number(said)
        if broken or value is None:
            raise EntryError("%s is a number." % field.label)
        return ("%f" % value).rstrip("0").rstrip(".")
    if field.kind == "date":
        try:
            return date.fromisoformat(said).isoformat()
        except ValueError:
            raise EntryError("%s is a day, written YYYY-MM-DD." % field.label) from None
    if field.kind == "choice" and said not in choices(field):
        raise EntryError("%s is one of %s." % (field.label, ", ".join(choices(field))))
    return said


def fill(session: Any, target: str, key: str, given: Mapping[str, str], *, by: str, at: datetime) -> int:
    """The values of the fields of one contract or one line (given: "f<id>" -> value); only those that change are written."""
    if not key:
        raise EntryError("This line or this contract is unknown.")
    now = values(session, target, [key]).get(key, {})
    written: Dict[str, List[str]] = {}
    for field in fields(session, target):
        name = PREFIX + str(field.id)
        if name not in given:
            continue
        raw = str(given[name]).strip()
        if raw == now.get(field.id, ""):
            continue  # unchanged, even a choice no longer offered
        said = _checked(field, raw)
        if said == now.get(field.id, ""):
            continue
        CUSTOM_VALUES.insert(session, CustomValue(field_id=field.id, target_key=key, value=said, by=by, at=at))
        written[field.label] = [now.get(field.id, ""), said]
    if not written:
        raise EntryError("Nothing changes: the fields already say this.")
    journal.record(
        session, at=at, actor=by, action="field.fill", entity=target, entity_id=key.replace("\t", " "), details={"changed": written}
    )
    return len(written)


def annotate(session: Any, target: str, rows: List[Dict[str, Any]], key_of: Any) -> List[Dict[str, Any]]:
    """The rows of a grid with the values of their fields, under f<id> (what a level of the grid reads)."""
    found = values(session, target)
    if found or fields(session, target):
        for row in rows:
            for field_id, said in found.get(key_of(row), {}).items():
                row[PREFIX + str(field_id)] = said
    return rows


def levels(session: Any, target: str) -> List[Any]:
    """The fields as levels of a grid (services/grids.Dim), after the columns of the files."""
    from ito_production_service_management.services import grids  # the grids lean on what this module annotates

    return [grids.Dim(PREFIX + str(f.id), f.label, grids.field_reader(PREFIX + str(f.id))) for f in fields(session, target)]
