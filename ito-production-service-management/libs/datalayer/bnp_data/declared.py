"""Sources declared by a file, with no code: config/sources/<source>.txt holds the SCHEMA block given by the bank's
internal model (normalised names and fictive values only), checked and cleaned on the development workstation:

    source: crm_accounts | label: CRM accounts | key: account_id | columns: 12 | used for: <a few words>
    account_id | text | key | unique identifier of the account | AC0001 | AC0002 | ...
    (one line per column of the file, in the order of the file)

A source can feed a functional model (config/models/<model>.txt, bnp_data.models): "model: accounts" in its header,
and each column fills the field of the same name in the model, or the one written after an arrow
("user_id -> owner_login"). Two sources that write the same thing differently are read the same way above them.

The real column names stay on the workstation, in config/columns/<source>.txt (lines "real column => our field"). Every
row is kept in one staging table for all the declared sources (<prefix>_src_records): its key and its typed values.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Dict, Iterator, List, Mapping, Optional, Sequence, Tuple

from bnp_data import app, standards
from bnp_data.common import DATE, FLAG, NUMBER, STANDARD_KINDS, TEXT, Collected, Field, Reject, Schema, mapped, sample_rows, write_rows
from bnp_data.readers import Reader, Row

DIR = app.config("sources")
KINDS = {"text": TEXT, "date": DATE, "flag": FLAG, "number": NUMBER, **{k: k for k in STANDARD_KINDS}}
ROLES = ("key", "label", "category", "date", "amount", "person", "reference", "free_text", "technical", "flag")
NAME = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
CODE = re.compile(r"^[a-z][a-z0-9_]{1,19}$")  # code of the source in the tables: at most 20 characters
KEY_MAX = 200  # length of <prefix>_src_records.record_key


@dataclass(frozen=True)
class Column:
    name: str
    kind: str
    role: str
    meaning: str
    examples: Tuple[str, ...]
    model_field: str = ""  # the field of the model it fills, when its name there is another one

    @property
    def target(self) -> str:
        """The field of the model this column fills."""
        return self.model_field or self.name


@dataclass(frozen=True)
class Record:
    """One row of a declared source: its key and its typed values (key included)."""

    key: str
    values: Dict[str, Any]


@dataclass(frozen=True)
class Declared:
    schema: Schema
    columns: Tuple[Column, ...]
    used_for: str = ""
    model: str = ""  # the functional model the source feeds (config/models/<model>.txt), empty when none

    @property
    def code(self) -> str:
        return self.schema.source

    @property
    def label(self) -> str:
        return self.schema.label

    def demo_rows(self) -> List[Row]:
        """The fictive values of the declaration as rows (example 1 of every column makes row 1, and so on)."""
        count = max((len(c.examples) for c in self.columns), default=0)
        return [
            {c.name: (c.examples[i] if i < len(c.examples) and c.examples[i] != "-" else "") for c in self.columns} for i in range(count)
        ]

    def get(self, reader: Reader, column_names: Optional[Mapping[str, str]] = None, rules: Optional[standards.Rules] = None) -> Collected:
        """Rows of any reader -> records; a key longer than the staging table allows is rejected."""
        out, records = self.collect(reader, column_names, rules)
        out.items.extend(records)
        return out

    def collect(
        self, reader: Reader, column_names: Optional[Mapping[str, str]] = None, rules: Optional[standards.Rules] = None
    ) -> Tuple[Collected, Iterator[Record]]:
        """get, without the list (0.11.0): what is collected, and the records one at a time, for who writes them as
        they come (loader.stage). The source is opened here; what is reported (rows read, rejects, warnings, columns)
        is complete once the last record is taken, and items stays empty. Once the last one is taken, a reader that has
        used(columns) is told the columns of its rows that fed a field (0.14.0: Data learns what an application maps)."""
        stream = getattr(reader, "stream", None)  # 0.9.0: a reader that gives its rows one at a time is never held whole
        names, raw = stream() if stream is not None else (None, reader.rows())
        out = Collected(self.code, reader.origin, [], read_rows=0 if names is not None else len(raw))

        def records() -> Iterator[Record]:
            for item in mapped(self.schema, raw, out, column_names, rules, names):
                key = item.values[self.schema.key]
                if len(key) > KEY_MAX:
                    out.rejects.append(Reject(item.line, key[:40], "%s longer than %d characters" % (self.schema.key, KEY_MAX)))
                    continue
                yield Record(key, item.values)
            used = getattr(reader, "used", None)  # 0.14.0: a reader that wants to know which columns the source mapped
            if used is not None and out.key_column:
                used(out.used_columns)

        return out, records()

    def write_extract(self, path: Path, items: Sequence[Mapping[str, Any]], exported: date) -> Path:
        return write_rows(path, sample_rows(self.schema, items))


def _header(line: str) -> Dict[str, str]:
    parts = {}
    for cell in line.split("|"):
        name, sep, value = cell.partition(":")
        if not sep:
            raise ValueError("Header: expected name: value, got %r" % cell.strip())
        parts[name.strip().lower()] = value.strip()
    return parts


def parse(content: str, origin: str = "declaration") -> Declared:
    """The declaration of a source; every problem is reported with its line (a declaration is fixed, never guessed)."""
    lines = [(n, raw.strip()) for n, raw in enumerate(content.splitlines(), start=1)]
    lines = [(n, line) for n, line in lines if line and not line.startswith(("#", "(", "==="))]
    if not lines:
        raise ValueError("%s: empty" % origin)
    head = _header(lines[0][1])
    for part in ("source", "label", "key"):
        if not head.get(part):
            raise ValueError("%s, line %d: %s missing in the header" % (origin, lines[0][0], part))
    code = head["source"]
    if not CODE.match(code):
        raise ValueError("%s: source name %s: lower case letters, digits and _, at most 20 characters" % (origin, code))
    columns = parse_columns(lines[1:], origin)
    if "columns" in head and head["columns"] != str(len(columns)):
        raise ValueError("%s: %s columns announced, %d described" % (origin, head["columns"], len(columns)))
    if not any(c.name == head["key"] for c in columns):
        raise ValueError("%s: key %s is not one of the fields" % (origin, head["key"]))
    model = head.get("model", "")
    if model and not CODE.match(model):
        raise ValueError("%s: model name %s: lower case letters, digits and _" % (origin, model))
    if not model and any(c.model_field for c in columns):
        raise ValueError("%s: a field written with -> needs a model in the header" % origin)
    fields = tuple(Field(c.name, (c.name,), c.meaning, c.kind) for c in columns)
    schema = Schema(
        source=code, label=head["label"], key=head["key"], fields=fields, key_rule="any value, unique in the extract", expected=()
    )
    return Declared(schema, tuple(columns), head.get("used for", ""), model)


def parse_columns(lines: Sequence[Tuple[int, str]], origin: str) -> List[Column]:
    """The lines "name | type | role | meaning | examples", the name possibly followed by "-> field of the model"."""
    columns: List[Column] = []
    for number, line in lines:
        cells = [c.strip() for c in line.split("|")]
        if len(cells) < 4:
            raise ValueError("%s, line %d: expected name | type | role | meaning | examples" % (origin, number))
        written, kind, role, meaning = cells[0], cells[1].lower(), cells[2].lower(), cells[3]
        name, _arrow, target = (part.strip() for part in written.partition("->"))
        for one in (name, target) if target else (name,):
            if not NAME.match(one):
                raise ValueError("%s, line %d: field name %s: lower case letters, digits and _" % (origin, number, one))
        if target and any(c.target == target for c in columns):
            raise ValueError("%s, line %d: field %s of the model filled twice" % (origin, number, target))
        if kind not in KINDS:
            raise ValueError("%s, line %d: type %s unknown (%s)" % (origin, number, kind, ", ".join(KINDS)))
        if role not in ROLES:
            raise ValueError("%s, line %d: role %s unknown (%s)" % (origin, number, role, ", ".join(ROLES)))
        if any(c.name == name for c in columns):
            raise ValueError("%s, line %d: field %s given twice" % (origin, number, name))
        columns.append(Column(name, KINDS[kind], role, meaning, tuple(cells[4:]), target if target != name else ""))
    return columns


def load_dir(directory: Path = DIR) -> Dict[str, Declared]:
    """Every declaration of the folder, by source code (the name of the file must be the code of the source)."""
    found: Dict[str, Declared] = {}
    for path in sorted(directory.glob("*.txt")) if directory.is_dir() else []:
        declared = parse(path.read_text(encoding="utf-8-sig"), path.name)
        if declared.code != path.stem:
            raise ValueError("%s: the file must be named %s.txt" % (path.name, declared.code))
        found[declared.code] = declared
    return found
