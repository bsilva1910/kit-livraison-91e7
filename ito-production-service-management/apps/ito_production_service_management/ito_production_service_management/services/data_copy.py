"""A copy of the data of ITO Production Service Management, taken on one installation and put in place of the data of another, as in GovCo:
to load the development server or a workstation from production.

The copy holds every table of ITO Production Service Management (prefix psm_): People and their roles, the files
loaded, and with the next lots the contracts, the services and the budget. It is a file, compressed JSON, made by the technical
administrator. Loaded on another installation, it replaces what that one holds, every table at once, after a copy of
its database; never in production, which is where copies come from.

Two things are never copied: the audit trail, sealed (bnp-shared), which is never rewritten, and the technical
administrators of the settings (TECH_ADMINS), whose right comes from the setting alone (01/12/2026): a Tech Admin line
the copy holds is taken away once it is in, and whoever loaded it keeps the screen. The two installations must be at
the same version of the database: the file says which, and a copy made by another version is refused rather than half
read.
"""

from __future__ import annotations

import gzip
import io
import json
import typing
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Sequence, Tuple

from bnp_shared import migrations
from bnp_shared.postgres import quoted
from bnp_shared.sql_store import Table
from ito_production_service_management import models
from ito_production_service_management.models import PEOPLE, Person
from ito_production_service_management.services import admin, journal, snapshot
from ito_production_service_management.services.context import ServiceContext, Work

FORMAT = "ito_production_service_management-data-copy"
FORMAT_VERSION = 1
MIGRATIONS = Path(__file__).resolve().parents[4] / "migrations"  # the folder at the root of the repository (jobs.ROOT)
# A revision said by a copy that names the same schema as a migration of today (none yet: the schema starts at 0001)
SAME_SCHEMA: Dict[str, str] = {}
MAX_BYTES = 100 * 1024 * 1024  # what an upload of a copy may weigh, compressed
MAX_INFLATED = 512 * 1024 * 1024  # and once decompressed: read up to there, never the whole of a bomb (15/10/2026)
CONTENT_TYPE = "application/gzip"
# What each table holds, said on the screen that loads a copy
LABELS = {
    "psm_people": "People",
    "psm_roles": "Roles of the people",
    "psm_role_history": "History of the roles",
    "psm_settings": "Settings of the application",
    "psm_user_prefs": "Views kept by each person",
    "psm_loads": "Files loaded",
    "psm_load_notes": "What each load said of its rows",
    "psm_entities": "Entities",
    "psm_services": "Services of the catalogue",
    "psm_contract_versions": "Contracts (one row a version)",
    "psm_contract_services": "Services of the contracts",
    "psm_contract_chases": "Chases of the contracts",
    "psm_contract_reviews": "Annual reviews of the contracts",
    "psm_budget_lines": "Lines of budget",
    "psm_declarations": "Exercises declared",
    "psm_budget_changes": "Lines of budget changed in the tool",
    "psm_derogation_events": "Derogations and their steps",
    "psm_tool_contracts": "Contracts entered in the tool",
    "psm_tool_contract_services": "Services of the contracts entered in the tool",
    "psm_contract_changes": "Changes of the contracts entered in the tool",
    "psm_budget_batches": "Lines of budget changed at once",
    "psm_snapshots": "Snapshots of the Estimate",
    "psm_snapshot_lines": "Lines of the snapshots",
    "psm_recharges": "Recharges received",
    "psm_check_reviews": "Alerts of the checks looked at",
    "psm_perimeters": "Perimeters of the roles",
    "psm_service_reviews": "Service reviews of the contracts",
    "psm_common_documents": "Common documents",
    "psm_service_changes": "Services changed in the tool",
    "psm_custom_fields": "Fields added",
    "psm_custom_values": "Values of the fields added",
    "psm_recertifications": "Recertifications of the catalogue",
    "psm_recert_answers": "Answers of the Service Owners",
}


class CopyError(Exception):
    """A copy that cannot be read, or cannot be put in place here."""


# The order the screen lists the tables in
SHOWN = (
    "psm_people",
    "psm_roles",
    "psm_role_history",
    "psm_settings",
    "psm_user_prefs",
    "psm_loads",
    "psm_services",
    "psm_contract_versions",
    "psm_contract_services",
    "psm_budget_lines",
    "psm_budget_changes",
    "psm_tool_contracts",
    "psm_tool_contract_services",
    "psm_entities",
)


def _shown(name: str) -> int:
    return SHOWN.index(name) if name in SHOWN else len(SHOWN)


def tables() -> List[Table[Any]]:
    """The tables a copy holds, parents first (models.ORDERED: the sealed audit trail is not among them)."""
    return list(models.ORDERED)


def revision(session: Work) -> str:
    """The version of the database this installation is at: the name of the last migration applied (0001_initial)."""
    done = migrations.applied(session)
    return done[max(done)][0] if done else ""


def _same(said: str) -> str:
    """The revision a copy says, read as a migration of today: an Alembic one gives its migration (SAME_SCHEMA)."""
    return SAME_SCHEMA.get(said, said)


def _select(table: Table[Any], columns: Sequence[str]) -> str:
    """The columns as they are held: a name of a person is kept as it was typed, not as the screens write it."""
    return "SELECT %s FROM %s" % (", ".join(quoted(c, 1) for c in columns), quoted(table.name))  # noqa: S608  (names of models)


def _out(value: Any) -> Any:
    return value.isoformat() if isinstance(value, (date, datetime)) else value


def _readers(table: Table[Any]) -> Dict[str, Callable[[Any], Any]]:
    """How a value of the copy is read back, column by column: a date or a time from its text, anything else as it is."""
    hints = typing.get_type_hints(table.row)
    out: Dict[str, Callable[[Any], Any]] = {}
    for name in table.columns:
        hint = hints.get(name)
        args = typing.get_args(hint) or (hint,)
        if datetime in args:
            out[name] = datetime.fromisoformat
        elif date in args:
            out[name] = date.fromisoformat
    return out


def _in(reader: Callable[[Any], Any] | None, value: Any) -> Any:
    if value is None or reader is None:
        return value
    return reader(value)


@dataclass
class Made:
    data: bytes
    name: str
    rows: int


def export(session: Work, ctx: ServiceContext, actor: str) -> Made:
    """The copy of the data of this installation, as a file; the export is in the journal."""
    now = ctx.clock.now()
    held: Dict[str, Any] = {}
    total = 0
    for table in tables():
        columns = list(table.columns)
        rows = [[_out(row[c]) for c in columns] for row in session.read(_select(table, columns))]
        held[table.name] = {"columns": columns, "rows": rows}
        total += len(rows)
    settings = ctx.settings
    document = {
        "format": FORMAT,
        "format_version": FORMAT_VERSION,
        "revision": revision(session),
        "environment": settings.env,
        "made_at": now.isoformat(timespec="seconds"),
        "made_by": actor,
        "tables": held,
    }
    journal.record(
        session,
        at=now,
        actor=actor,
        action="database.export",
        entity="database",
        entity_id=settings.env,
        details={"rows": total, "tables": len(held)},
    )
    name = "ito-production-service-management-data-%s-%s.json.gz" % (settings.env.upper(), now.strftime("%Y%m%d-%H%M"))
    return Made(gzip.compress(json.dumps(document, ensure_ascii=False).encode("utf-8")), name, total)


@dataclass
class Count:
    table: str
    label: str
    now: int
    coming: int


@dataclass
class Copy:
    """A copy read and checked, what it would put in place of what."""

    environment: str
    made_at: str
    made_by: str
    counts: List[Count] = field(default_factory=list)
    document: Mapping[str, Any] = field(default_factory=dict, repr=False)

    @property
    def people(self) -> int:
        return next((c.coming for c in self.counts if c.table == "psm_people"), 0)


def read(session: Work, data: bytes) -> Copy:
    """The copy checked before anything is written: its format, its version against this one, its tables and columns."""
    if len(data) > MAX_BYTES:
        raise CopyError(
            "The file weighs more than %d MB: it is not a copy of ITO Production Service Management." % (MAX_BYTES // (1024 * 1024))
        )
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(data)) as packed:
            inflated = packed.read(MAX_INFLATED + 1)
    except (OSError, EOFError) as exc:
        raise CopyError("This file is not a copy of the data of ITO Production Service Management (made by Export the data).") from exc
    if len(inflated) > MAX_INFLATED:
        raise CopyError(
            "The file holds more than %d MB once decompressed: it is not a copy of ITO Production Service Management."
            % (MAX_INFLATED // (1024 * 1024))
        )
    try:
        document = json.loads(inflated.decode("utf-8"))
    except ValueError as exc:
        raise CopyError("This file is not a copy of the data of ITO Production Service Management (made by Export the data).") from exc
    if not isinstance(document, dict) or document.get("format") != FORMAT:
        raise CopyError("This file is not a copy of the data of ITO Production Service Management (made by Export the data).")
    if document.get("format_version") != FORMAT_VERSION:
        raise CopyError(
            "This copy was written by another version of ITO Production Service Management: export it again from an"
            " installation of the same delivery."
        )
    here = revision(session)
    # lot 81: a copy of before a migration that only added columns is read with them empty
    later = snapshot.added_since(_same(str(document.get("revision") or "")), here)
    if later is None:
        raise CopyError(
            "This copy comes from a database at version %s, this one is at %s: bring both installations "
            "to the same delivery, export again, then load." % (document.get("revision") or "unknown", here or "unknown")
        )
    held = document.get("tables")
    if not isinstance(held, dict):
        raise CopyError("This copy holds no table.")
    counts = []
    for table in tables():
        part = held.get(table.name)
        if part is None and set(table.columns) <= set(later.get(table.name, ())):  # a table added since the copy: empty
            part = held[table.name] = {"columns": list(table.columns), "rows": []}
        if not isinstance(part, dict) or not isinstance(part.get("rows"), list):
            raise CopyError("This copy lacks the table %s (%s)." % (table.name, LABELS.get(table.name, "")))
        # the same columns, in any order (a copy made before lot 80 wrote them in the order of SQLAlchemy)
        said = list(part.get("columns") or [])
        if len(said) != len(set(said)) or not set(table.columns) - set(later.get(table.name, ())) <= set(said) <= set(table.columns):
            raise CopyError("The table %s of this copy does not have the columns of this installation." % table.name)
        now = table.count(session)
        counts.append(Count(table.name, LABELS.get(table.name, table.name), now, len(part["rows"])))
    unknown = sorted(set(held) - {t.name for t in tables()})
    if unknown:
        raise CopyError("This copy holds tables this installation does not know: %s." % ", ".join(unknown))
    return Copy(
        str(document.get("environment") or ""), str(document.get("made_at") or ""), str(document.get("made_by") or ""), counts, document
    )


def replace(session: Work, ctx: ServiceContext, actor: str, copy: Copy, before: str = "") -> Tuple[int, List[str]]:
    """Put the copy in place of every table it holds: what is here is deleted, what the copy holds is written. Never in
    production. The technical administrators of the settings are declared again. Gives the rows written and the
    technical administrators declared again."""
    if ctx.settings.is_production:
        raise CopyError("A copy is never loaded in production: it is where copies are taken.")
    ordered = tables()
    for table in reversed(ordered):
        session.execute("DELETE FROM %s" % quoted(table.name))  # noqa: S608  (the names of models.ORDERED)
    written = 0
    for table in ordered:
        part = copy.document["tables"][table.name]
        columns = list(part["columns"])
        readers = _readers(table)
        rows = [[_in(readers.get(c), v) for c, v in zip(columns, row, strict=True)] for row in part["rows"]]
        if rows:
            session.load(table.name, columns, rows)
            written += len(rows)
    _sequences_after(session, ordered)
    admin.retire_tech_admin_lines(session, ctx)  # a copy of before may hold Tech Admin lines: TECH_ADMINS alone gives it
    again = list(ctx.settings.tech_admins)  # who still opens it as Tech Admin, whatever the copy holds (01/12/2026)
    journal.record(
        session,
        at=ctx.clock.now(),
        actor=actor,
        action="database.copy",
        entity="database",
        entity_id=copy.environment or "copy",
        details={
            "made_at": copy.made_at,
            "made_by": copy.made_by,
            "rows": written,
            "counts": {c.table: c.coming for c in copy.counts},
            "before": before,
            "tech_admins": list(again),
        },
    )
    return written, list(again)


def _sequences_after(session: Work, ordered: Sequence[Table[Any]]) -> None:
    """The numbering of each table goes on after the rows of the copy: otherwise the next line created would take a
    number the copy already uses."""
    for table in ordered:
        if table.serial is None:
            continue
        # the names are those of the tables of ITO Production Service Management (models.ORDERED), never typed by anybody
        query = "SELECT setval(pg_get_serial_sequence(%%s, %%s), COALESCE((SELECT MAX(%s) FROM %s), 0) + 1, false) AS n"
        session.read(query % (quoted(table.serial, 1), quoted(table.name)), [table.name, table.serial])  # noqa: S608


def counts_said(counts: Sequence[Count]) -> List[Tuple[str, int, int]]:
    """The lines of the screen: what each part holds here, and in the copy."""
    return [(c.label, c.now, c.coming) for c in sorted(counts, key=lambda c: _shown(c.table))]


# ---------------------------------------------------------------- the database emptied (consigne du 29/10/2026)

EMPTY_WORD = "EMPTY"  # what the technical administrator types to empty the database: no click empties it by mistake


def held(session: Work) -> List[Tuple[str, int]]:
    """What the database holds now, part by part: what emptying it deletes."""
    out = []
    for table in sorted(tables(), key=lambda t: _shown(t.name)):
        n = table.count(session)
        if n:
            out.append((LABELS.get(table.name, table.name), n))
    return out


def empty(session: Work, ctx: ServiceContext, login: str, name: str, email: str, word: str, before: str = "") -> int:
    """Delete the people and every data of ITO Production Service Management (on the bank's server, where no launcher empties the base):
    the technical administrator who empties it stays, alone with the technical administrators of the settings. The
    audit trail, sealed, is kept. Gives the rows deleted. In production too, for
    the first delivery only (consigne du 29/10/2026): to take away once production is set up."""
    if word.strip() != EMPTY_WORD:
        raise CopyError("Type %s to empty the database: nothing is deleted." % EMPTY_WORD)
    deleted = sum(n for _label, n in held(session))
    for table in reversed(tables()):
        session.execute("DELETE FROM %s" % quoted(table.name))  # noqa: S608  (the names of models.ORDERED)
    # The one who empties it stays declared, without any role (Tech Admin comes from TECH_ADMINS alone, 01/12/2026):
    # a declared person keeps seed-demo --if-empty of the start of a server from writing the fictive data back.
    PEOPLE.insert(session, Person(login=login, name=name or login, email=email or "", active=True))
    again = list(ctx.settings.tech_admins)
    journal.record(
        session,
        at=ctx.clock.now(),
        actor=login,
        action="database.empty",
        entity="database",
        entity_id=ctx.settings.env,
        details={"rows": deleted, "before": before, "tech_admins": list(again)},
    )
    return deleted
