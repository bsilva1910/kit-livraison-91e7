"""What every get_* service shares: the description of a source (its fields and the column names that feed them), the
mapping of raw rows to typed values with the rejected rows and their reason, and the fictive extracts of the right form.

The column names of the bank's extracts are never assumed to be fixed: a small JSON file named by a setting
(<SOURCE>_COLUMNS_FILE, {"our field": "column name"}) gives the real name of any field without any change of code.
"""

from __future__ import annotations

import csv
import io
import itertools
import json
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Mapping, Optional, Pattern, Sequence, Tuple

from bnp_data import standards
from bnp_data.readers import Row

TEXT, DATE, FLAG, NUMBER = "text", "date", "flag", "number"
STANDARD_KINDS = tuple(standards.TYPES)  # country, currency, language, lei: the value becomes its standard code


@dataclass(frozen=True)
class Field:
    name: str
    columns: Tuple[str, ...]  # column names met in the extracts, the name of the export first
    meaning: str
    kind: str = TEXT  # text / date / flag (yes-no) / number / a standard code (country, currency, language, lei)


@dataclass(frozen=True)
class Schema:
    source: str  # code of the source (config/sources/<code>.txt)
    label: str
    key: str  # field that identifies a row (mandatory, unique in an extract)
    fields: Tuple[Field, ...]
    key_pattern: Optional[Pattern[str]] = None
    key_rule: str = ""  # the expected form of the key, in words
    expected: Tuple[str, ...] = ()  # fields announced as missing when no column feeds them
    notes: Tuple[str, ...] = ()  # rules specific to the source, repeated in the prompt for the language model

    @property
    def setting(self) -> str:
        return "%s_SOURCE" % self.source.upper()

    @property
    def columns_setting(self) -> str:
        return "%s_COLUMNS_FILE" % self.source.upper()

    def field(self, name: str) -> Field:
        return next(f for f in self.fields if f.name == name)

    def export_name(self, name: str) -> str:
        return self.field(name).columns[0]


@dataclass(frozen=True)
class Reject:
    line: int  # line of the extract (1 = header)
    key: str
    reason: str


@dataclass
class Collected:
    """Result of a get_* service: the typed objects, the rejected rows and what was read."""

    source: str
    origin: str
    items: List[Any]
    rejects: List[Reject] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    read_rows: int = 0
    exported_at: Optional[datetime] = None
    columns: List[str] = field(default_factory=list)  # the column names the extract really gives, as it writes them
    key_column: str = ""  # the column that fed the key, empty when none was found
    columns_file: str = ""  # the file of correspondences used, when there is one
    used_columns: List[str] = field(default_factory=list)  # 0.14.0: the columns that fed a field, as the extract names them


@dataclass
class Mapped:
    line: int
    values: Dict[str, Any]  # typed values of the fields, key included
    raw: Row


def norm(name: Any) -> str:
    return " ".join(str(name or "").replace("﻿", "").strip().lower().split())


QUOTES = (("[", "]"), ("`", "`"), ('"', '"'))  # [i_uid] in SQL Server, `i_uid` in MySQL, "i_uid" in the standard


def column_key(name: Any) -> str:
    """A column name reduced to what identifies it. A dialect quotes its columns ([i_uid], `i_uid`, "i_uid") and a
    file of correspondences copied from that dialect keeps the quotes, while the extract gives the plain name: the two
    sides must meet all the same, so a pair of quotes around the whole name is taken off before comparing. A name that
    holds quotes further in is left alone: nobody can tell what it means."""
    plain = norm(name)
    for left, right in QUOTES:
        inside = plain[1:-1]
        if len(plain) > 2 and plain.startswith(left) and plain.endswith(right) and left not in inside and right not in inside:
            return inside.strip()
    return plain


_DATES: Dict[str, Optional[date]] = {}  # the dates already read, by how they were written: a column repeats them
DATES_KEPT = 20000


def parse_date(value: Any) -> Optional[date]:
    if type(value) is str:
        try:
            return _DATES[value]
        except KeyError:
            if len(_DATES) >= DATES_KEPT:
                _DATES.clear()
            found = _DATES[value] = _parse_date(value)
            return found
    return _parse_date(value)


def _parse_date(value: Any) -> Optional[date]:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value or "").strip()[:10]
    if not text:
        return None
    if len(text) == 10:  # 0.12.0: the three forms written in full are read without strptime, ten times slower
        try:
            if text[4] == "-" and text[7] == "-":
                digits = text[:4] + text[5:7] + text[8:]
                if digits.isascii() and digits.isdigit():
                    return date(int(digits[:4]), int(digits[4:6]), int(digits[6:]))
            elif text[2] == text[5] and text[2] in "/.":
                digits = text[:2] + text[3:5] + text[6:]
                if digits.isascii() and digits.isdigit():
                    return date(int(digits[4:]), int(digits[2:4]), int(digits[:2]))
        except ValueError:  # a day or a month that does not exist: left to strptime, which says the same
            pass
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d.%m.%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def parse_bool(value: Any) -> Optional[bool]:
    if isinstance(value, bool):
        return value
    text = norm(value)
    if text in ("true", "yes", "y", "1", "oui"):
        return True
    if text in ("false", "no", "n", "0", "non"):
        return False
    return None


SHAPE_MAX = 30
_SPACES = re.compile(r"[\s']")  # spaces of every kind (Excel puts narrow no-break spaces) and the ' of 1'200
CURRENCIES = "EUR|USD|GBP|CHF|JPY|CAD|AUD|SEK|NOK|DKK|PLN|CZK|HUF|CNY|HKD|SGD|INR|BRL|MXN|ZAR|TRY|AED|SAR"
_CURRENCY = re.compile(r"^(?:%s|[€$£¥])|(?:%s|[€$£¥%%])$" % (CURRENCIES, CURRENCIES))
_PLAIN = re.compile(r"^[-+]?\d+(\.\d+)?([eE][-+]?\d+)?$")
_DIGITS = re.compile(r"[-+]?[0-9]+(\.[0-9]+)?")  # 1200 or -12.5: no space, separator, currency nor exponent
_THOUSANDS_COMMA = re.compile(r"^[-+]?\d{1,3}(,\d{3})+$")
_THOUSANDS_DOT = re.compile(r"^[-+]?\d{1,3}(\.\d{3}){2,}$")


def shape(value: str) -> str:
    """AAA-99999 for APP-12345: upper-case letter -> A, lower-case -> a, digit -> 9, a space other than the plain one
    -> _, the rest kept. Tells the form of a value without the value itself."""
    out = "".join(
        "9" if c.isdigit() else ("A" if c.isupper() else "a") if c.isalpha() else "_" if c.isspace() and c != " " else c for c in value
    )
    return out if len(out) <= SHAPE_MAX else out[:SHAPE_MAX] + "..."


def parse_number(value: Any) -> Optional[float]:
    """150000, 1 200,50, 1,234,567.89, 1.234.567,89, EUR 150000, 150 000 €, 12%, (500) or 1.5E+05; None when empty or not
    a number. With both separators, the last one is the decimal one; 1,234 alone is read as a thousand."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if type(value) is str and _DIGITS.fullmatch(value):  # 0.12.0: a number written plainly needs none of what follows
        return float(value)
    raw = _CURRENCY.sub("", _SPACES.sub("", str(value or "")).upper()).strip()
    negative = raw.startswith("(") and raw.endswith(")")
    raw = raw[1:-1] if negative else raw
    if "," in raw and "." in raw:
        decimal = "," if raw.rfind(",") > raw.rfind(".") else "."
        raw = raw.replace("." if decimal == "," else ",", "").replace(",", ".")
    elif "," in raw:
        raw = raw.replace(",", "") if _THOUSANDS_COMMA.match(raw) else raw.replace(",", ".")
    elif _THOUSANDS_DOT.match(raw):
        raw = raw.replace(".", "")
    if not _PLAIN.match(raw):
        return None
    number = float(raw.upper())
    return -number if negative else number


BLANKS = {"-", "--", "n/a", "na", "none", "null", "#n/a", "nan"}  # written for "no value": left empty, not an error


def is_blank(value: Any) -> bool:
    return not text(value) or norm(value) in BLANKS


def not_understood(count: int, what: str, expected: str, shapes: Dict[str, Counter]) -> str:
    """The warning for values not understood, with the columns and the shapes of the values (never the values)."""
    detail = "; ".join(
        "%s %d (%s)" % (name, sum(c.values()), ", ".join(s for s, _n in c.most_common(3)))
        for name, c in sorted(shapes.items(), key=lambda item: -sum(item[1].values()))
    )
    return "%d %s(s) not understood, left empty (expected %s): %s" % (count, what, expected, detail)


def text(value: Any) -> str:
    if type(value) is str:
        return value.strip()
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value).strip()


def parse_arrows(content: str) -> Dict[str, str]:
    """Lines "real column name => our field" (the COLUMNS block of the internal model) -> {"our field": "column name"}."""
    out: Dict[str, str] = {}
    for number, line in enumerate(content.splitlines(), start=1):
        line = line.strip()
        if not line or line.startswith(("#", "(")):
            continue
        column, sep, name = line.rpartition("=>")
        if not sep or not column.strip() or not name.strip():
            raise ValueError("Line %d: expected <real column name> => <our field>" % number)
        if name.strip() in out:
            raise ValueError("Line %d: field %s given twice" % (number, name.strip()))
        out[name.strip()] = column.strip()
    return out


def load_column_names(schema: Schema, path: str) -> Dict[str, str]:
    """Real column names of the bank's extract, when they differ from the known ones: {"our field": "column name"} in
    JSON, or the lines "column name => our field" of the COLUMNS block."""
    if not path:
        return {}
    content = Path(path).read_text(encoding="utf-8-sig")
    data = json.loads(content) if content.lstrip().startswith("{") else parse_arrows(content)
    unknown = sorted(set(data) - {f.name for f in schema.fields})
    if unknown:
        raise ValueError("Unknown field(s) in %s: %s" % (path, ", ".join(unknown)))
    return {str(k): str(v) for k, v in data.items()}


def headers_of(raw: Sequence[Row]) -> Dict[str, str]:
    """Normalised column name -> column name, over every row (an API may omit empty fields)."""
    headers: Dict[str, str] = {}
    for row in raw:
        for name in row:
            headers.setdefault(column_key(name), name)
    return headers


def loose_key(name: Any) -> str:
    """A column name with its _ and - read as spaces: the label of an export ("Item ID") meets the field (item_id)."""
    return " ".join(column_key(name).replace("_", " ").replace("-", " ").split())


def chosen_columns(schema: Schema, headers: Mapping[str, str], overrides: Mapping[str, str]) -> Dict[str, Optional[str]]:
    """The column of the extract that feeds each field: the name given by the correspondences, else the name of the
    field, else one of its known names; the same names read loosely when none is found as written."""
    loose: Dict[str, str] = {}
    for key, name in headers.items():
        loose.setdefault(loose_key(key), name)
    out: Dict[str, Optional[str]] = {}
    for f in schema.fields:
        names = ((overrides[f.name],) if f.name in overrides else ()) + (f.name,) + f.columns
        out[f.name] = next(
            (headers[column_key(n)] for n in names if column_key(n) in headers),
            next((loose[loose_key(n)] for n in names if loose_key(n) in loose), None),
        )
    return out


def map_rows(
    schema: Schema,
    raw: Sequence[Row],
    out: Collected,
    overrides: Optional[Mapping[str, str]] = None,
    rules: Optional[standards.Rules] = None,
) -> List[Mapped]:
    """Raw rows -> typed values; rows without key, with a key of the wrong form or met twice are rejected. The rules of
    the Data quality screen give the code of the writings of a standard type that are not recognised by themselves."""
    return list(mapped(schema, raw, out, overrides, rules))


def mapped(
    schema: Schema,
    raw: Iterable[Row],
    out: Collected,
    overrides: Optional[Mapping[str, str]] = None,
    rules: Optional[standards.Rules] = None,
    names: Optional[Sequence[Any]] = None,
) -> Iterator[Mapped]:
    """map_rows, one row at a time (0.9.0): with the column names given (a file read as a stream, FileReader.stream),
    the rows are taken as they come and none is kept; out.read_rows counts them. Without the names, the rows are a
    list and the names are those met in them, as before. What is reported is complete once the last row is taken."""
    rows = iter(raw)
    first = next(rows, None)
    if first is None:
        out.warnings.append("The extract is empty")
        return
    if names is None:
        raw = [first, *rows]
        headers = headers_of(raw)
    else:
        raw = itertools.chain([first], rows)
        headers = {}
        for name in names:
            headers.setdefault(column_key(name), name)
    yield from _mapped(schema, raw, out, headers, overrides, rules, count=names is not None)


def _mapped(
    schema: Schema,
    raw: Iterable[Row],
    out: Collected,
    headers: Dict[str, str],
    overrides: Optional[Mapping[str, str]],
    rules: Optional[standards.Rules],
    count: bool,
) -> Iterator[Mapped]:
    chosen = chosen_columns(schema, headers, overrides or {})
    out.columns = list(headers.values())  # kept for the screens: what the extract gives, whatever happens next
    out.key_column = chosen[schema.key] or ""
    out.used_columns = list(dict.fromkeys(c for c in chosen.values() if c))
    if chosen[schema.key] is None:
        out.warnings.append("Column %s not found: check the column names of the extract" % schema.export_name(schema.key))
        if count:
            out.read_rows = sum(1 for _row in raw)
        return
    missing = [f for f in schema.expected if chosen[f] is None]
    if missing:
        out.warnings.append("Column(s) not found, left empty: %s" % ", ".join(missing))
    key_column = chosen[schema.key] or ""
    plan = [(f.name, chosen[f.name], f.kind) for f in schema.fields if f.name != schema.key]  # 0.12.0: decided once
    seen: set = set()
    known = set(headers.values())  # the names given: a row with cells past the last one adds its column without a name
    bad_dates: Dict[str, Counter] = {}
    bad_numbers: Dict[str, Counter] = {}
    not_standard: Dict[str, Counter] = {}
    for line, row in enumerate(raw, start=2):
        if count:
            out.read_rows = line - 1
            if len(row) > len(known):
                for name in row:
                    if name not in known:
                        known.add(name)
                        out.columns.append(name)
        key = text(row.get(key_column)).upper()
        if not key:
            if any(text(v) for v in row.values()):
                out.rejects.append(Reject(line, "", "No %s" % schema.export_name(schema.key)))
            continue
        if schema.key_pattern is not None and not schema.key_pattern.match(key):
            out.rejects.append(Reject(line, key, "%s not in the expected form (%s)" % (schema.export_name(schema.key), schema.key_rule)))
            continue
        if key in seen:
            out.rejects.append(Reject(line, key, "%s already met earlier in the extract" % schema.export_name(schema.key)))
            continue
        seen.add(key)
        values: Dict[str, Any] = {schema.key: key}
        for name, column, kind in plan:
            value = row.get(column) if column else None
            if kind == TEXT:
                values[name] = value.strip() if type(value) is str else text(value)
            elif kind == DATE:
                found = values[name] = parse_date(value)
                if found is None and not is_blank(value):
                    bad_dates.setdefault(name, Counter())[shape(text(value))] += 1
            elif kind == FLAG:
                values[name] = parse_bool(value)
            elif kind == NUMBER:
                number = values[name] = parse_number(value)
                if number is None and not is_blank(value):
                    bad_numbers.setdefault(name, Counter())[shape(text(value))] += 1
            elif kind in STANDARD_KINDS:
                raw_text = text(value)
                rule = (rules or {}).get((kind, standards.simplify(raw_text))) if raw_text else None
                code = rule or (standards.normalise(kind, raw_text) if not is_blank(value) else None)
                values[name] = code or ("" if is_blank(value) else raw_text)  # not recognised: kept as given
                if code is None and not is_blank(value) and rule is None:
                    not_standard.setdefault("%s (%s)" % (name, kind), Counter())[shape(raw_text)] += 1
            else:
                values[name] = text(value)
        yield Mapped(line, values, row)
    if bad_dates:
        out.warnings.append(not_understood(sum(sum(c.values()) for c in bad_dates.values()), "date", "2026-03-15 or 15/03/2026", bad_dates))
    if bad_numbers:
        out.warnings.append(not_understood(sum(sum(c.values()) for c in bad_numbers.values()), "number", "1200 or 1 200,50", bad_numbers))
    if not_standard:
        total = sum(sum(c.values()) for c in not_standard.values())
        detail = "; ".join(
            "%s %d (%s)" % (name, sum(c.values()), ", ".join(s for s, _n in c.most_common(3)))
            for name, c in sorted(not_standard.items(), key=lambda item: -sum(item[1].values()))
        )
        out.warnings.append("%d value(s) not recognised as a standard code, kept as given: %s" % (total, detail))


def sample_rows(schema: Schema, items: Sequence[Mapping[str, Any]]) -> List[Row]:
    """Rows written with the column names of the export (to produce a fictive extract of the right form)."""
    rows = []
    for item in items:
        row: Row = {}
        for f in schema.fields:
            if f.name in item:
                value = item[f.name]
                row[f.columns[0]] = ("Yes" if value else "No") if isinstance(value, bool) else value
        rows.append(row)
    return rows


def write_rows(path: Path, rows: Sequence[Row]) -> Path:
    """Writes rows as .xlsx, or as .csv with ; and a BOM like the extracts of the bank."""
    header = list(dict.fromkeys(k for row in rows for k in row))
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix.lower() == ".xlsx":
        from openpyxl import Workbook

        book = Workbook()
        sheet = book.active
        sheet.append(header)
        for row in rows:
            sheet.append([row.get(h, "") for h in header])
        book.save(path)
        return path
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=header, delimiter=";")
    writer.writeheader()
    writer.writerows(rows)
    path.write_text("﻿" + buffer.getvalue(), encoding="utf-8")
    return path


KEY_CHARS = re.compile(r"^[A-Z0-9][A-Z0-9_./-]*$")  # a key made of letters, digits and - _ . / only
