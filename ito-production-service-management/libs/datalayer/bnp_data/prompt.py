"""Prompt for a language model of the bank: given the real format of a source (column names only, never the values),
it says what to change so that the collection layer reads it. Built from the code itself, so it never drifts.
file_prompt(): the generic prompt for any file attached to the message; profile_prompt(): the same from the profile of an
extract (when the file cannot be attached)."""

from __future__ import annotations

from typing import Dict, List, Optional, Sequence

from bnp_data.common import DATE, FLAG, Schema, norm
from bnp_data.profiling import Profile, shapes_text

TEMPLATE = """You are helping to plug a data source into an internal Python application (Python 3.14, SQLAlchemy 2, no new
dependency allowed). Answer with the smallest change that works.

## How the application reads its sources
- libs/datalayer/bnp_data/readers.py: one reader per storage format (Excel/CSV file, JSON API). A reader only returns
  raw rows {{column name: value}}. The reader is chosen by a setting: {setting}=file:<path>[#sheet] or api:<URL>; the
  technical administrator can also load a file by hand from the administration page.
- libs/datalayer/bnp_data/{module}.py: the get service turns raw rows into typed objects. Columns are recognised by
  name (case and spaces ignored), using the table below.
- A JSON file config/columns/{module}.json (or the file named by the setting {columns_setting}) gives the real column
  name of any field: {{"our field": "column name in the extract"}}. It needs no change of code and is the preferred answer.
- The key ({key}) is mandatory and unique in an extract; its expected form: {key_rule}. Other rows are rejected (listed
  to the administrator, not loaded).
- Dates are read in the forms 2026-03-15, 15/03/2026 or 15.03.2026 (function parse_date in common.py); yes/no flags
  accept true/yes/y/1/oui and false/no/n/0/non (function parse_bool).
{notes}- Nothing else may change: the loader, the staging tables and the screens stay as they are.

## Fields expected (our field -> column name known today -> meaning)
{fields}

## Real format of the source ({label})
Reader used: {reader}
Column names found in the extract ({count}):
{headers}

Already recognised with the current code: {recognised}
Not found with the current code: {missing}

## What to answer
Answer ONLY with the blocks below, in this exact format (a script applies them to the repository; any text outside
the blocks is ignored). Start each block marker at the beginning of a line.

1. Always: the mapping of the columns, for every field of the list above that has a matching column in the extract
   (use the exact column name of the extract; leave out a field only when no column matches):

=== COLUMNS {module} ===
{{"our field": "column name in the extract"}}
=== END ===

2. Only if the mapping is not enough (another date or yes/no format, another form of key, an API needing pagination
   or a token): the COMPLETE new content of each file to change (never a diff, never an excerpt), only under
   libs/datalayer/ or tests/datalayer/, and a pytest test for the new case in a new file tests/datalayer/test_bank_<name>.py:

=== FILE libs/datalayer/bnp_data/<file>.py ===
<complete content of the file>
=== END ===

3. Then, as plain text after the blocks: the columns of the extract you could not map but that look useful, with the
   field they might feed. Never write an address, password or token in a file: they go in the .env file.
"""


PASTE_HERE = "<paste here the header line of the file: the column names only, never the values>"


def source_prompt(schema: Schema, headers: Optional[Sequence[str]], reader: str, known: Optional[Dict[str, str]] = None) -> str:
    """The prompt for one source; headers = column names of the real extract (never its values). Without headers, the
    prompt keeps a place where the header line of the file is pasted by hand."""
    if headers is None:
        return _fill(schema, PASTE_HERE, "?", reader, "to be found from the header line above", "to be found from the header line above")
    found = {norm(h) for h in headers}
    overrides = known or {}
    recognised: List[str] = []
    missing: List[str] = []
    for f in schema.fields:
        candidates = ((overrides[f.name],) if f.name in overrides else ()) + (f.name,) + f.columns
        (recognised if any(norm(n) in found for n in candidates) else missing).append(f.name)
    return _fill(
        schema,
        "\n".join("- %s" % h for h in headers) or "- (none: the extract is empty)",
        str(len(headers)),
        reader,
        ", ".join(recognised) or "none",
        ", ".join(missing) or "none",
    )


def _fill(schema: Schema, headers: str, count: str, reader: str, recognised: str, missing: str) -> str:
    kinds = {DATE: " (date)", FLAG: " (yes/no)"}
    return TEMPLATE.format(
        setting=schema.setting,
        columns_setting=schema.columns_setting,
        module=schema.source,
        key=schema.key,
        key_rule=schema.key_rule or "any non-empty value",
        label=schema.label,
        notes="".join("- %s\n" % n for n in schema.notes),
        fields="\n".join("- %s -> %s -> %s%s" % (f.name, f.columns[0], f.meaning, kinds.get(f.kind, "")) for f in schema.fields),
        reader=reader,
        count=count,
        headers=headers,
        recognised=recognised,
        missing=missing,
    )


EXAMPLES = 5  # fictive values given per column (one line per column: readable on a photo whatever the number of columns)

USES = """Your answer has two uses:
- the COLUMNS block stays inside the bank: it links our names to the real column names of the source;
- the SCHEMA block LEAVES THE BANK: it is given to a developer outside the bank who builds the screens. It must never
  contain a real column name, nor any real value (see the rules below)."""

RULES = """## Strict rules
- The {thing} is ONE source: one row of the {thing} is one row of the source. Never split it into several sources,
  never group, merge or normalise the columns.
- Keep EVERY column of the {thing}, in the order of the {thing}, including the technical or always empty ones: one line
  per column in each block, no column left out, none added. Two columns that look alike (e.g. a status and a
  validity) stay two fields.
  {count_rule}
- In the COLUMNS block, copy each real column name exactly as the {thing} writes it, character for character (case,
  accents, spaces, signs): the application finds the columns by this name.
- Write the whole answer, even when it is long: never stop in the middle, never write "..." or "and so on".

## For each column
- a normalised name: English, lower case, words joined by _ (e.g. application_code, supplier_name, contract_end_date),
  at most 30 characters, unique, understandable without the file: say what the column holds in plain words, never
  with an acronym or a name that is internal to the bank;
- its type: text, date, number, flag (yes/no), or a standard code when the column holds one, whatever the form
  of its values (name in English or French, code, symbol): country (ISO 3166), currency (ISO 4217), language
  (ISO 639-1), lei (ISO 17442 legal entity identifier, 20 characters);
- its role on a screen: key (only one column: always filled and unique{key_hint}), label (the name shown for a row),
  category (a short list of values, e.g. a status or a criticality), date, amount, person, reference (the code of an
  object of another source, e.g. an application code), flag (a yes/no), free_text, technical (of no use to a user);
- its meaning in a few words, with the unit when there is one (e.g. notice period in days, amount in the currency
  of the contract); for a reference, the object it points to (e.g. code of the supplier);
- {examples} fictive values invented by you (example 1 of every column makes fictive row 1, and so on):
  - same shape as the real values (e.g. APP-12345 gives APP-40213), same type, an empty value (write -) where the
    real column is often empty;
  - written as the application will keep them: dates as 2026-03-15, numbers without thousands separator (1200.5),
    flags as yes or no, standard codes as their code (FR, EUR, en);
  - for a category: real values may be reused only when they are generic vocabulary (status, criticality, country,
    yes/no, type); otherwise invent values of the same kind;
  - names of applications, companies, people, teams, servers, e-mail addresses, amounts and identifiers are always
    invented (plausible but fictive), never taken from the source;
  - never the name of the bank or of one of its entities, and never the real name or code of a team, department,
    business line, legal entity or site of the bank, even in part (e.g. no prefix or naming rule of the bank): write
    neutral invented ones instead (e.g. Procurement - IT, Finance, Entity A, Paris);
  - a reference uses codes of the same shape as the key of the source it refers to;
  - never the character | inside a value."""

ANSWER = """## What to answer
Answer ONLY with the two blocks below, in this exact format, each block marker at the beginning of a line.

=== COLUMNS {source} ===
<real column name> => <normalised name>
(one line per column of the {thing}, in the order of the {thing})
=== END ===

=== SCHEMA {source} ===
source: {source} | label: {label} | key: <normalised name of the key> | columns: <number of columns>
<normalised name> | <type> | <role> | <meaning> | {example_cells}
(one line per column, in the same order as the COLUMNS block)
=== END ===
"""

FILE_TEMPLATE = """You are helping to describe a data source of an internal application of the bank. The file attached to this
message is a real extract (Excel or CSV). {uses}

## What to look at
- The file has a single sheet (or is a CSV file). The header line is the line of the column names; it may not be
  the first line of the sheet.
- Name the source: lower case letters, digits and _, starting with a letter, at most 20 characters: the application
  it comes from, then what a row is (e.g. crm_accounts, hr_people, itsm_requests). Its label: the
  same in words (e.g. "CRM accounts").
- Count the columns of the header line before answering.

{rules}

{answer}"""

PROFILE_TEMPLATE = """You are helping to describe a data source, "{source}" ({label}), of an internal application of the bank.
You see a profile of a real extract of this source. {uses}

## Profile of the extract
Read: {origin}, {rows} row(s), {count} column(s).
Possible key(s) (always filled and unique): {keys}

{columns}

{rules}

{answer}"""


def _common(source: str, label: str, key_hint: str, count_rule: str, thing: str = "file") -> Dict[str, str]:
    cells = " | ".join("<example %d>" % i for i in range(1, EXAMPLES + 1))
    return {
        "uses": USES,
        "rules": RULES.format(key_hint=key_hint, count_rule=count_rule, examples=EXAMPLES, thing=thing),
        "answer": ANSWER.format(source=source, label=label, example_cells=cells, thing=thing),
    }


TABLE_STRUCTURE = "<paste here the structure of the table: the column names and their types, never any row of data>"

TABLE_TEMPLATE = """You are helping to describe a data source of an internal application of the bank. This source is a TABLE of a
database (not a file): its structure is pasted below. {uses}

## Structure of the table
{structure}

## What to look at
- One row of the table is one row of the source. Read the structure only: never run a query, never copy a row.
- Name the source: lower case letters, digits and _, starting with a letter, at most 20 characters: the application
  it comes from, then what a row is (e.g. hr_people, itsm_groups). Its label: the same in words.
- Keep the technical columns of the table (creation date, flags, internal identifiers): they are part of the source.
- The data will reach the application as an extract of this table (CSV or Excel), whose header line carries the column
  names of the table: that is why the COLUMNS block gives the real column names.
- A column that holds the identifier of another row (the manager of a user, the team of a person) has the role
  reference, and its meaning says which row it points to (e.g. identifier of the manager, in this same table).

{people}
{rules}

{answer}"""

PEOPLE = """## If the table holds people
This source describes people (users, managers, contacts). The block that leaves the bank must not carry a single real
person: every name, login, e-mail address, telephone number, team and site in the fictive values is invented by you,
plausible but false (e.g. login U40701, name Camille Durand, mail camille.durand@groupe.example). Keep the shape of the
real values (length, prefix, separators) so that the application reads the real extract, never their content."""


def table_prompt(structure: str = "") -> str:
    """The prompt for a table of a database (a copied reference): the structure is pasted, no row of data ever leaves it."""
    return TABLE_TEMPLATE.format(
        structure=structure.strip() or TABLE_STRUCTURE,
        people=PEOPLE,
        **_common("<source name>", "<label>", "", "The number of lines of each block is the number of columns of the table.", "table"),
    )


def file_prompt() -> str:
    """The generic prompt: the real file is attached to the message given to the bank's internal model, which names the
    source and describes every column of it."""
    return FILE_TEMPLATE.format(
        **_common("<source name>", "<label>", "", "The number of lines of each block is the number of columns of the file.")
    )


def profile_prompt(source: str, label: str, profile: Profile) -> str:
    """Prompt for the bank's internal model: from the profile of an extract, the description of the source and fictive
    values that may leave the bank. The lists of values of the columns with few of them are given to the internal model."""
    columns = []
    for i, c in enumerate(profile.columns, start=1):
        line = "%d. %s | type %s | filled %d%% | %d distinct | max length %d | shape %s" % (
            i,
            c.name or "(no name)",
            c.kind,
            c.fill_rate,
            c.distinct,
            c.max_length,
            shapes_text(c),
        )
        if c.values:
            line += "\n   values: " + ", ".join("%s (%d)" % (v[:60], n) for v, n in c.values)
        columns.append(line)
    count = "Exactly %d lines in each block, one per column of the profile." % len(profile.columns)
    return PROFILE_TEMPLATE.format(
        source=source,
        label=label or source,
        origin=profile.origin,
        rows=profile.rows,
        count=len(profile.columns),
        keys=", ".join(profile.keys) or "none",
        columns="\n".join(columns) or "(no column)",
        **_common(source, label or source, "; take it among the possible keys when there is one", count),
    )
