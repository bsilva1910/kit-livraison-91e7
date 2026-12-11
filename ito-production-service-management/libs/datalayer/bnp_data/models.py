"""The functional models: one way to read a kind of data, whatever the sources that bring it (the business layer of
the data architecture, above the sources). config/models/<model>.txt describes the fields the application reads:

    model: catalogue | label: User catalogue | key: item_id | used for: <a few words>
    item_id | text | key | identifier of the item in its source | ITEM000001 | ...
    (one line per field, as a declared source: name | type | role | meaning | fictive examples)

A source says it feeds a model ("model: catalogue" in its header) and which field of the model each of its columns
fills (bnp_data.declared). The application reads the model (rows()), never the sources one by one: a source added,
replaced or switched to another storage changes nothing above. Every problem between a model and its sources is
reported when the folder is read, never guessed.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from bnp_data import app
from bnp_data.declared import CODE, Column, Declared, _header, parse_columns
from bnp_data.staging import RECORDS
from bnp_shared.sql_access import Reader

DIR = app.config("models")


@dataclass(frozen=True)
class Model:
    code: str
    label: str
    key: str
    columns: Tuple[Column, ...]
    used_for: str = ""

    @property
    def fields(self) -> List[str]:
        return [c.name for c in self.columns]


@dataclass(frozen=True)
class Row:
    """One row of a model: the source it comes from, its key there, and its values under the names of the model."""

    source: str
    key: str
    values: Dict[str, Any]


def parse(content: str, origin: str = "model") -> Model:
    lines = [(n, raw.strip()) for n, raw in enumerate(content.splitlines(), start=1)]
    lines = [(n, line) for n, line in lines if line and not line.startswith(("#", "(", "==="))]
    if not lines:
        raise ValueError("%s: empty" % origin)
    head = _header(lines[0][1])
    for part in ("model", "label", "key"):
        if not head.get(part):
            raise ValueError("%s, line %d: %s missing in the header" % (origin, lines[0][0], part))
    if not CODE.match(head["model"]):
        raise ValueError("%s: model name %s: lower case letters, digits and _, at most 20 characters" % (origin, head["model"]))
    columns = parse_columns(lines[1:], origin)
    if any(c.model_field for c in columns):
        raise ValueError("%s: a model names its fields once, without ->" % origin)
    if not any(c.name == head["key"] for c in columns):
        raise ValueError("%s: key %s is not one of the fields" % (origin, head["key"]))
    return Model(head["model"], head["label"], head["key"], tuple(columns), head.get("used for", ""))


def load_dir(directory: Path = DIR) -> Dict[str, Model]:
    """Every model of the folder, by code (the name of the file must be the code of the model)."""
    found: Dict[str, Model] = {}
    for path in sorted(directory.glob("*.txt")) if directory.is_dir() else []:
        model = parse(path.read_text(encoding="utf-8-sig"), path.name)
        if model.code != path.stem:
            raise ValueError("%s: the file must be named %s.txt" % (path.name, model.code))
        found[model.code] = model
    return found


def problems(models: Mapping[str, Model], sources: Mapping[str, Declared]) -> List[str]:
    """What does not hold between the models and the sources that say they feed them."""
    found: List[str] = []
    for source in sources.values():
        if not source.model:
            continue
        model = models.get(source.model)
        if model is None:
            found.append("%s: model %s unknown (config/models/%s.txt)" % (source.code, source.model, source.model))
            continue
        unknown = [c.target for c in source.columns if c.target not in model.fields]
        if unknown:
            found.append("%s: field(s) not in the model %s: %s" % (source.code, model.code, ", ".join(unknown)))
        key = next(c for c in source.columns if c.name == source.schema.key)
        if key.target != model.key:
            found.append("%s: its key %s must fill the key %s of the model %s" % (source.code, key.name, model.key, model.code))
    return found


def sources_of(model: str, sources: Mapping[str, Declared]) -> List[str]:
    """The sources that feed a model, in the order of their files."""
    return [code for code, source in sources.items() if source.model == model]


def rows(reader: Reader, model: Model, sources: Mapping[str, Declared], only: Optional[Sequence[str]] = None) -> List[Row]:
    """Every row of the model, source after source (in the order of their files), each value under the name of the
    model; a field the source does not give is left out. only = some of its sources."""
    found: List[Row] = []
    for code in sources_of(model.code, sources):
        if only is not None and code not in only:
            continue
        names = {c.name: c.target for c in sources[code].columns}
        for record in RECORDS.find(reader, "source = %s", [code], order="record_key"):
            values = json.loads(record.values_json or "{}")
            found.append(Row(code, record.record_key, {names[k]: v for k, v in values.items() if k in names}))
    return found
