"""Filters of rows, written once and run at the source of the data (0.17.0, 25/11/2026).

Bruno, 25/11/2026: "on ne doit jamais charger un référentiel de données entier si on ne connaît pas sa taille [...]
tous les searchs doivent être faits à la source", "le mieux est d'avoir un json qui embarque tous les filtres". A list of
filters travels as JSON ([{"field": ..., "op": ..., "value": ...}, ...]); every filter must hold (AND). An application
turns it into SQL on its own copies (sql), keeps it on rows it computes (keep), and sends it to Data as the conditions
of the interface (conditions -> where of GET /api/v1/objects/<object>, Client.search), which Data runs by
services/querying.py with its indexes and its guard: one way to filter in Data, never "read everything, then filter".

    contains   the text of the field holds the value, whatever the case ("*" = any field given)
    equals     the field is the value (case and spaces around ignored)
    in         the field is one of the values (a list)
    empty      the field has no value; not_empty the opposite
    between    [low, high], either may be missing: numbers when both bounds are numbers, otherwise texts
               (ISO dates compare as texts)

Only the standard library: the expression that gives the text of a field is the caller's (a JSON column, a typed
column), its names checked against what the caller allows, the values always in parameters."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Callable, List, Optional, Sequence, Tuple

ANY = "*"
OPS = ("contains", "equals", "in", "empty", "not_empty", "between")
WITHOUT_VALUE = ("empty", "not_empty")
MAX_FILTERS = 20
MAX_VALUES = 200  # of an "in"
MAX_TEXT = 200  # characters of a value
SIZES = (20, 50, 100)  # the rows of a page a screen asks for
MAX_SIZE = SIZES[-1]
NUMBER = re.compile(r"^-?[0-9]+(\.[0-9]+)?$")
SQL_NUMBER = "^-?[0-9]+(\\.[0-9]+)?$"

# Given an allowed field name: (SQL expression of its text, its parameters).
Expression = Callable[[str], Tuple[str, List[Any]]]


class FilterError(ValueError):
    """A list of filters that cannot be run, and why (said to the caller, never ignored)."""


@dataclass(frozen=True)
class Filter:
    field: str
    op: str
    value: Any = None

    def as_json(self) -> dict[str, Any]:
        found: dict[str, Any] = {"field": self.field, "op": self.op}
        if self.op not in WITHOUT_VALUE:
            found["value"] = list(self.value) if isinstance(self.value, tuple) else self.value
        return found


def size_of(asked: Any) -> int:
    """The size of a page a screen may ask: one of SIZES, the first otherwise."""
    try:
        size = int(asked)
    except (TypeError, ValueError):
        return SIZES[0]
    return size if size in SIZES else SIZES[0]


def _text(value: Any, what: str) -> str:
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise FilterError("%s: a text or a number is expected." % what)
    text = str(value).strip()
    if len(text) > MAX_TEXT:
        raise FilterError("%s: %d characters at most." % (what, MAX_TEXT))
    return text


def _one(item: Any, number: int) -> Optional[Filter]:
    if not isinstance(item, dict):
        raise FilterError("Filter %d: an object {field, op, value} is expected." % number)
    field = item.get("field")
    op = item.get("op", "contains")
    if not isinstance(field, str) or not field.strip():
        raise FilterError("Filter %d: the field is missing." % number)
    field = field.strip()
    if op not in OPS:
        raise FilterError("Filter %d: unknown operation %r (%s)." % (number, op, ", ".join(OPS)))
    what = "Filter %d (%s %s)" % (number, field, op)
    if field == ANY and op != "contains":
        raise FilterError("%s: any field (*) only takes contains." % what)
    value = item.get("value")
    if op in WITHOUT_VALUE:
        return Filter(field, op)
    if op == "in":
        if not isinstance(value, list) or not value:
            raise FilterError("%s: a list of values is expected." % what)
        if len(value) > MAX_VALUES:
            raise FilterError("%s: %d values at most." % (what, MAX_VALUES))
        return Filter(field, op, tuple(_text(v, what) for v in value))
    if op == "between":
        if not isinstance(value, list) or len(value) != 2:
            raise FilterError("%s: [low, high] is expected." % what)
        low, high = (None if v is None or v == "" else _text(v, what) for v in value)
        if low is None and high is None:
            return None  # no bound: no filter
        return Filter(field, op, (low, high))
    text = _text(value, what)
    return Filter(field, op, text) if text else None  # an empty search filters nothing


def parse(data: Any) -> List[Filter]:
    """The filters of a JSON list already decoded (None = none); FilterError says what is wrong. A filter that filters
    nothing (an empty search, a between without bound) is dropped."""
    if data is None:
        return []
    if not isinstance(data, list):
        raise FilterError("The filters are a list.")
    if len(data) > MAX_FILTERS:
        raise FilterError("%d filters at most." % MAX_FILTERS)
    return [f for f in (_one(item, n) for n, item in enumerate(data, 1)) if f is not None]


def decode(text: Optional[str]) -> List[Filter]:
    """The filters of a JSON text (the address of a screen, the body of a call); empty = none."""
    if not text or not text.strip():
        return []
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise FilterError("The filters are not JSON: %s." % exc) from exc
    return parse(data)


def encode(filters: Sequence[Filter]) -> str:
    """The JSON text of the filters, compact (empty when none)."""
    return json.dumps([f.as_json() for f in filters], ensure_ascii=False, separators=(",", ":")) if filters else ""


def check(filters: Sequence[Filter], allowed: Sequence[str]) -> None:
    """Each field is one the caller gives (or *): never a field outside of what may be read."""
    known = set(allowed)
    for f in filters:
        if f.field != ANY and f.field not in known:
            raise FilterError("Unknown field %r: it is not given here." % f.field)


def conditions(filters: Sequence[Filter]) -> List[str]:
    """The filters as the conditions of the interface of Data (where, "field op value"): contains ~, equals =, in with
    the values separated by |, empty "= " and not_empty "!= ", between >= and <=, * ~ for any field. Data compares the
    texts whatever their case, and a number field as a number."""
    found: List[str] = []
    for f in filters:
        if f.op == "contains":
            found.append("%s ~ %s" % (f.field, f.value))
        elif f.op == "equals":
            found.append("%s = %s" % (f.field, f.value))
        elif f.op == "in":
            if any("|" in v for v in f.value):
                raise FilterError("%s is one of: a value cannot hold |." % f.field)
            found.append("%s in %s" % (f.field, "|".join(f.value)))
        elif f.op == "empty":
            found.append("%s = " % f.field)
        elif f.op == "not_empty":
            found.append("%s != " % f.field)
        else:
            low, high = f.value
            words = not all(v is None or NUMBER.match(v) for v in (low, high))
            found += ["%s != " % f.field] if words and low is None else []  # an empty text is never in a range
            found += ["%s >= %s" % (f.field, low)] if low is not None else []
            found += ["%s <= %s" % (f.field, high)] if high is not None else []
    return found


def escaped(text: str) -> str:
    """A text searched by LIKE: its own % _ and backslash taken as letters."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _condition(f: Filter, expression: Expression) -> Tuple[str, List[Any]]:
    expr, params = expression(f.field)
    text = "coalesce(%s, '')" % expr
    if f.op == "contains":
        return "%s ILIKE %%s" % text, params + ["%" + escaped(str(f.value)) + "%"]
    if f.op == "equals":
        return "lower(btrim(%s)) = %%s" % text, params + [str(f.value).strip().lower()]
    if f.op == "in":
        return "lower(btrim(%s)) = ANY(%%s)" % text, params + [[v.lower() for v in f.value]]
    if f.op == "empty":
        return "btrim(%s) = ''" % text, params
    if f.op == "not_empty":
        return "btrim(%s) <> ''" % text, params
    low, high = f.value
    numbers = all(v is None or NUMBER.match(v) for v in (low, high))
    if numbers:
        value = "(CASE WHEN btrim(%s) ~ '%s' THEN btrim(%s)::numeric END)" % (text, SQL_NUMBER, text)
        doubled = params + params
        parts, args = [], []
        if low is not None:
            parts.append("%s >= %%s" % value)
            args += doubled + [float(low)]
        if high is not None:
            parts.append("%s <= %%s" % value)
            args += doubled + [float(high)]
        return " AND ".join(parts), args
    parts, args = ["btrim(%s) <> ''" % text], list(params)  # texts whatever their case, as Data compares them
    if low is not None:
        parts.append("lower(btrim(%s)) >= %%s" % text)
        args += params + [low.lower()]
    if high is not None:
        parts.append("lower(btrim(%s)) <= %%s" % text)
        args += params + [high.lower()]
    return " AND ".join(parts), args


def sql(filters: Sequence[Filter], expression: Expression, every: Sequence[str]) -> Tuple[str, List[Any]]:
    """The SQL condition of the filters (empty when none), its parameters in order. `every` = the fields "*" looks
    in. The caller has checked the fields (check)."""
    where: List[str] = []
    params: List[Any] = []
    for f in filters:
        if f.field == ANY:
            if not every:
                where.append("FALSE")
                continue
            ors: List[str] = []
            for name in every:
                cond, args = _condition(Filter(name, f.op, f.value), expression)
                ors.append(cond)
                params += args
            where.append("(" + " OR ".join(ors) + ")")
            continue
        cond, args = _condition(f, expression)
        where.append("(" + cond + ")")
        params += args
    return " AND ".join(where), params


def holds(f: Filter, value: Any) -> bool:
    """The same filter on a value already in memory (rows an application computes itself): same rules as sql."""
    text = "" if value is None else str(value)
    if f.op == "contains":
        return str(f.value).lower() in text.lower()
    if f.op == "equals":
        return text.strip().lower() == str(f.value).strip().lower()
    if f.op == "in":
        return text.strip().lower() in {v.lower() for v in f.value}
    if f.op == "empty":
        return not text.strip()
    if f.op == "not_empty":
        return bool(text.strip())
    low, high = f.value
    text = text.strip()
    if not text:
        return False
    if all(v is None or NUMBER.match(v) for v in (low, high)):
        if not NUMBER.match(text):
            return False
        number = float(text)
        return (low is None or number >= float(low)) and (high is None or number <= float(high))
    text = text.lower()
    return (low is None or text >= low.lower()) and (high is None or text <= high.lower())


def keep(filters: Sequence[Filter], value_of: Callable[[str], Any], every: Sequence[str]) -> bool:
    """Whether a row in memory passes every filter (value_of gives the value of a field)."""
    for f in filters:
        if f.field == ANY:
            if not any(holds(Filter(name, f.op, f.value), value_of(name)) for name in every):
                return False
        elif not holds(f, value_of(f.field)):
            return False
    return True
