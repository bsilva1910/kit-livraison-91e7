"""Profile of any extract, before it is declared as a source: per column its type, fill rate, number of distinct values,
the shape of its values (letters -> A or a, digits -> 9, e.g. AAA-99999) and the columns that could be the key.

The profile is read on the bank's workstation. render() prints no value (it can be photographed); the lists of values
of the columns with few of them are kept for the prompt given to the bank's internal language model only.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, List, Optional, Sequence, Tuple

from bnp_data.common import DATE, FLAG, NUMBER, TEXT, parse_bool, parse_date, parse_number, shape, text
from bnp_data.readers import Reader, Row

EMPTY = "empty"
SHAPES_SHOWN = 3  # beyond, the column is described as free text
VALUES_MAX = 20  # a column with at most this number of distinct values gives their list (to the internal model only)
SOURCE_NAME = re.compile(r"^[a-z][a-z0-9_]{1,19}$")  # at most 20 characters (code of the source in the tables)


@dataclass(frozen=True)
class ColumnProfile:
    name: str
    kind: str  # text / date / number / flag (yes-no) / empty
    total: int
    filled: int
    distinct: int
    max_length: int
    shapes: Tuple[Tuple[str, int], ...]  # the most frequent shapes, with their number of rows
    shape_count: int
    values: Tuple[Tuple[str, int], ...] = ()  # only when there are few distinct values (internal model only)

    @property
    def fill_rate(self) -> int:
        return round(100 * self.filled / self.total) if self.total else 0

    @property
    def could_be_key(self) -> bool:
        """Always filled, never twice, of a regular form (neither free text nor a date or a yes/no)."""
        unique = self.total > 0 and self.filled == self.total and self.distinct == self.total
        return unique and self.kind in (TEXT, NUMBER) and self.shape_count <= SHAPES_SHOWN


@dataclass
class Profile:
    origin: str
    rows: int
    columns: List[ColumnProfile]
    warnings: List[str] = field(default_factory=list)

    @property
    def keys(self) -> List[str]:
        found = sorted((c for c in self.columns if c.could_be_key), key=lambda c: (c.shape_count, c.max_length))
        return [c.name for c in found]


def as_text(value: Any) -> str:
    if isinstance(value, datetime):
        return value.date().isoformat() if value.time() == datetime.min.time() else value.isoformat(sep=" ")
    if isinstance(value, date):
        return value.isoformat()
    return text(value)


def guess_kind(values: Sequence[Any]) -> str:
    """The type met on (almost) every filled value: a real date or bool of Excel counts as such, a text is tried too."""
    if not values:
        return EMPTY
    counts: Counter = Counter()
    for v in values:
        if isinstance(v, (datetime, date)):
            counts[DATE] += 1
        elif isinstance(v, bool):
            counts[FLAG] += 1
        elif isinstance(v, (int, float)):
            counts[NUMBER] += 1
        else:
            s = str(v).strip()
            if parse_bool(s) is not None and not s.isdigit():
                counts[FLAG] += 1
            elif parse_date(s) is not None and len(s) <= 10:
                counts[DATE] += 1
            elif parse_number(s) is not None:
                counts[NUMBER] += 1
    kind, count = counts.most_common(1)[0] if counts else (TEXT, 0)
    return kind if count >= 0.95 * len(values) else TEXT


def profile_column(name: str, raw: Sequence[Row]) -> ColumnProfile:
    filled = [row.get(name) for row in raw if as_text(row.get(name))]
    texts = [as_text(v) for v in filled]
    distinct = Counter(texts)
    shapes = Counter(shape(t) for t in texts)
    few = len(distinct) <= VALUES_MAX and len(distinct) < len(texts)
    return ColumnProfile(
        name=name,
        kind=guess_kind(filled),
        total=len(raw),
        filled=len(texts),
        distinct=len(distinct),
        max_length=max((len(t) for t in texts), default=0),
        shapes=tuple(shapes.most_common(SHAPES_SHOWN)),
        shape_count=len(shapes),
        values=tuple(distinct.most_common()) if few else (),
    )


def profile_rows(raw: Sequence[Row], origin: str) -> Profile:
    names = list(dict.fromkeys(k for row in raw for k in row))
    out = Profile(origin, len(raw), [profile_column(n, raw) for n in names])
    if not raw:
        out.warnings.append("The extract is empty (or its first line is not the header line)")
    if any(not str(n or "").strip() for n in names):
        out.warnings.append("Column(s) without a name: the first line of the sheet must be the header line")
    return out


def profile_reader(reader: Reader) -> Profile:
    return profile_rows(reader.rows(), reader.origin)


def _cut(value: str, width: int) -> str:
    return value if len(value) <= width else value[: width - 2] + ".."


def shapes_text(column: ColumnProfile) -> str:
    if column.kind == EMPTY:
        return "-"
    if column.shape_count > SHAPES_SHOWN:
        return "free text (%d shapes)" % column.shape_count
    return ", ".join("%s (%d%%)" % (s, round(100 * n / column.filled)) for s, n in column.shapes)


def render(profile: Profile, source: Optional[str] = None) -> str:
    """The profile as a compact table, with no value at all (safe to photograph)."""
    lines = [
        "Profile%s of %s: %d row(s), %d column(s)"
        % (" (%s)" % source if source else "", profile.origin, profile.rows, len(profile.columns)),
        "",
    ]
    lines.append("%3s  %-34s %-7s %6s %8s %4s  %s" % ("#", "Column", "Type", "Filled", "Distinct", "Max", "Shape"))
    for i, c in enumerate(profile.columns, start=1):
        lines.append(
            "%3d  %-34s %-7s %5d%% %8d %4d  %s"
            % (i, _cut(c.name or "(no name)", 34), c.kind, c.fill_rate, c.distinct, c.max_length, shapes_text(c))
        )
    lines += ["", "Possible key(s): %s" % (", ".join(profile.keys) or "none (no column always filled, unique and of a regular form)")]
    lines += ["Warning: %s" % w for w in profile.warnings]
    return "\n".join(lines)
