"""The schema of an application in SQL files, applied through the contract (interfaces.WritableDatabase), in place of
Alembic (18/11/2026: the database of an application on PostgreSQL through the library of the bank, nothing else).

The files are in one folder of the application, numbered from 0001 without a gap, a name after the number:

    migrations/0001_initial.sql
    migrations/0002_quality_scores.sql

upgrade() applies those the database has not seen, in their order, all in one transaction (PostgreSQL changes its
tables inside a transaction: a file that fails leaves the database as it was, nothing half done), under a lock, so
that two containers starting together never apply the same file twice. Each file applied is written in
schema_migrations, in the schema of the application, with its fingerprint:

    changed   a file applied once is never changed afterwards: its fingerprint differs, upgrade() refuses to start and
              says which file (write a new file instead).
    ahead     the database holds files this version does not have: a later version migrated it. Nothing is applied,
              a warning goes to the technical journal, and the application starts on it (going back a version keeps
              the data: bnp_shared.schema says why, 30/10/2026). This holds because a file only adds.

A file only adds (Bruno: « préserver l'intégrité des données »): additions() says what in a file drops, renames,
empties or narrows; each application has a test that calls it on its folder. Statements that PostgreSQL refuses inside
a transaction (CREATE INDEX CONCURRENTLY, VACUUM) are refused too.

    report = migrations.upgrade(database, ROOT / "migrations")
    report.applied   # ['0002_quality_scores']
"""

from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Protocol, Tuple

from bnp_shared import interfaces

LOG = logging.getLogger("bnp_shared.migrations")


class Reads(Protocol):
    """What applied() and standing() need: a database or the work of a transaction (a screen reads in its own)."""

    def read(self, query: str, params: interfaces.Params = None, limit: Optional[int] = None) -> List[Dict[str, Any]]: ...


FILE = re.compile(r"^(\d{4})_([a-z0-9_]{1,60})\.sql$")
TABLE = "schema_migrations"
CREATE = """CREATE TABLE IF NOT EXISTS schema_migrations (
    number integer PRIMARY KEY,
    name text NOT NULL,
    checksum char(64) NOT NULL,
    applied_at timestamptz NOT NULL DEFAULT now())"""
# one lock per schema: two applications on one server migrate at the same time, two containers of one never
LOCK = "SELECT pg_advisory_xact_lock(hashtext(current_schema() || '.schema_migrations'))"

# What a file must not hold: (pattern, why). The SQL is read without its comments and its quoted texts.
REFUSED: Tuple[Tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(pattern, re.IGNORECASE), why)
    for pattern, why in (
        (r"\bdrop\s+(table|column|schema|view|materialized\s+view|index|constraint|type|function|sequence|trigger)\b", "drops"),
        (r"\brename\b", "renames"),
        (r"\btruncate\b", "empties a table"),
        (r"\bdelete\s+from\b", "deletes rows"),
        (r"\balter\s+column\s+\S+\s+(set\s+data\s+)?type\b", "changes the type of a column"),
        (r"\balter\s+column\s+\S+\s+set\s+not\s+null\b", "makes a column required"),
        (
            r"\badd\s+(column\s+)?(if\s+not\s+exists\s+)?\S+\s+[^,;]*\bnot\s+null\b(?![^,;]*\bdefault\b)",
            "adds a required column without a default",
        ),
        (r"\bconcurrently\b", "cannot run inside the transaction of the migration"),
        (r"\bvacuum\b", "cannot run inside the transaction of the migration"),
        (r"\b(begin|commit|rollback)\s*;", "manages its own transaction"),
    )
)


class MigrationError(interfaces.DatabaseError):
    """The files or the database refuse an upgrade: a gap, a file changed after it was applied, a file that fails."""


@dataclass(frozen=True)
class Migration:
    number: int
    name: str  # 0002_quality_scores
    sql: str
    checksum: str  # sha256 of the file, its line ends made the same


@dataclass(frozen=True)
class Upgrade:
    applied: List[str]  # the files applied now, in their order
    ahead: List[int]  # the numbers the database holds and this version does not: nothing applied
    current: int  # the last number applied, after the upgrade


def checksum(sql: str) -> str:
    return hashlib.sha256(sql.replace("\r\n", "\n").encode("utf-8")).hexdigest()


def found(folder: Path) -> List[Migration]:
    """The files of the folder, by number; a name that does not follow the rule, a gap or a number twice is refused."""
    files: List[Migration] = []
    for path in sorted(folder.glob("*.sql")):
        match = FILE.match(path.name)
        if match is None:
            raise MigrationError("Migration %s: name it NNNN_words.sql (0003_quality_scores.sql)." % path.name, kind="setting")
        sql = path.read_text(encoding="utf-8")
        files.append(Migration(int(match.group(1)), path.stem, sql, checksum(sql)))
    numbers = [m.number for m in files]
    if numbers != list(range(1, len(files) + 1)):
        raise MigrationError(
            "Migrations of %s: numbered from 0001 without a gap or a repeat (found %s)."
            % (folder.name, ", ".join("%04d" % n for n in numbers) or "none"),
            kind="setting",
        )
    return files


def _plain(sql: str) -> str:
    """The SQL without its comments and its quoted texts, where a word may be said without being a statement."""
    sql = re.sub(r"--[^\n]*", " ", sql)
    sql = re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)
    sql = re.sub(r"\$([A-Za-z_]*)\$.*?\$\1\$", " '' ", sql, flags=re.DOTALL)  # $$ ... $$ bodies
    return re.sub(r"'(?:[^']|'')*'", " '' ", sql)


def additions(folder: Path) -> List[str]:
    """What, in the files of the folder, is more than an addition: one line per file and reason (empty: all add)."""
    problems: List[str] = []
    for migration in found(folder):
        plain = _plain(migration.sql)
        for pattern, why in REFUSED:
            if pattern.search(plain):
                problems.append("%s %s" % (migration.name, why))
    return problems


def applied(database: Reads) -> Dict[int, Tuple[str, str]]:
    """number -> (name, checksum) of the files the database has seen; empty on a database never migrated."""
    exists = database.read("SELECT to_regclass('schema_migrations') IS NOT NULL AS found")
    if not exists or not exists[0]["found"]:
        return {}
    return {
        int(r["number"]): (r["name"], r["checksum"])
        for r in database.read("SELECT number, name, checksum FROM schema_migrations ORDER BY number")
    }


def own_schema(database: interfaces.WritableDatabase) -> bool:
    """The schema of the application (postgres.Database(schema=...)), created when it does not exist yet and the account
    may create it (18/11/2026: a workstation on the shared development server of the bank gets its own schema without
    waiting for the administrator of the base); refused otherwise with what to ask for. True when it was created."""
    schema = getattr(database, "schema", None)
    if not schema:
        return False
    here = database.read("SELECT current_schema() AS here")
    if here and here[0]["here"] is not None:
        return False
    try:
        with database.transaction() as work:
            work.execute('CREATE SCHEMA IF NOT EXISTS "%s"' % schema.replace('"', '""'))
    except interfaces.DatabaseError as exc:
        raise MigrationError(
            "Schema %s does not exist and this account may not create it: ask the administrator of "
            "the database for CREATE SCHEMA %s AUTHORIZATION <the account of the application>." % (schema, schema),
            kind=exc.kind,
            code=exc.code,
            reference=exc.reference,
        ) from exc
    LOG.info("migrations: schema %s created", schema)
    return True


def upgrade(database: interfaces.WritableDatabase, folder: Path) -> Upgrade:
    """Applies the files the database has not seen, all in one transaction under a lock (see the module), in the
    schema of the application, created first if it is missing and the account may (own_schema)."""
    files = found(folder)
    own_schema(database)
    by_number = {m.number: m for m in files}
    with database.transaction() as work:
        work.execute(LOCK)  # first: two containers creating schema_migrations at once would collide
        work.execute(CREATE)
        done = {
            int(r["number"]): (r["name"], r["checksum"])
            for r in work.read("SELECT number, name, checksum FROM schema_migrations ORDER BY number")
        }
        for number, (_, mark) in sorted(done.items()):
            known = by_number.get(number)
            if known is not None and known.checksum != mark.strip():
                raise MigrationError(
                    "Migration %s was changed after it was applied: put it back as it was and write the change in a new file." % known.name,
                    kind="setting",
                )
        ahead = sorted(n for n in done if n not in by_number)
        if ahead:
            LOG.warning(
                "migrations: the database is at %s, a later version than this one (%s): nothing migrated, nothing dropped",
                "%04d" % max(done),
                "%04d" % (files[-1].number if files else 0),
            )
            return Upgrade([], ahead, max(done))
        new: List[str] = []
        for migration in files:
            if migration.number in done:
                continue
            try:
                work.execute(migration.sql)
            except interfaces.DatabaseError as exc:
                raise MigrationError(
                    "Migration %s failed, nothing applied: %s" % (migration.name, exc),
                    kind=exc.kind,
                    code=exc.code,
                    table=exc.table,
                    column=exc.column,
                    constraint=exc.constraint,
                    reference=exc.reference,
                ) from exc
            work.execute(
                "INSERT INTO schema_migrations (number, name, checksum) VALUES (%s, %s, %s)",
                [migration.number, migration.name, migration.checksum],
            )
            new.append(migration.name)
    if new:
        LOG.info("migrations: %s applied", ", ".join(new))
    return Upgrade(new, [], files[-1].number if files else 0)


@dataclass(frozen=True)
class Standing:
    """Where a database stands against the files, for check: nothing to do, files to apply, or ahead."""

    current: int
    head: int
    pending: List[str]
    ahead: List[int]
    changed: List[str]


def standing(database: Reads, folder: Path) -> Standing:
    files = found(folder)
    done = applied(database)
    return Standing(
        current=max(done, default=0),
        head=files[-1].number if files else 0,
        pending=[m.name for m in files if m.number not in done],
        ahead=sorted(n for n in done if n not in {m.number for m in files}),
        changed=[m.name for m in files if m.number in done and done[m.number][1].strip() != m.checksum],
    )
