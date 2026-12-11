"""Server diagnostic (<application> check): what is ready and what is missing. Changes nothing, masks passwords.

The common checks are here (environment, sign-in, secret key, data folder, database); an application adds its own
(its sources, its connectors) to the list before rendering it, and database_schema() when it migrates with Alembic, or
migrations_standing() when it migrates with numbered SQL files (migrations.py).

18/11/2026: a PostgreSQL database is checked through the contract (sql_store.open_database: its schema, its pool, its
errors classified), never through SQLAlchemy; SQLAlchemy and Alembic are imported only for the applications that still
use them, so that an application on the contract alone does not need them.
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import TYPE_CHECKING, List, Sequence

from bnp_shared import interfaces, sso
from bnp_shared.config import NO_SECRET, CoreSettings
from bnp_shared.masking import hide

if TYPE_CHECKING:
    from alembic.config import Config

OK, WARNING, ERROR = "ok", "warning", "error"


@dataclass(frozen=True)
class Check:
    name: str
    status: str  # ok / warning / error
    detail: str


def writable(folder: Path) -> bool:
    """The folder exists (or can be made) and a file can be written in it: a platform that mounts nothing on the data
    folder leaves it read-only (unable to open database file, 28/09/2026)."""
    try:
        folder.mkdir(parents=True, exist_ok=True)
        handle, name = tempfile.mkstemp(dir=str(folder), prefix=".write-test-")
        os.close(handle)
        os.remove(name)
        return True
    except OSError:
        return False


def core_checks(settings: CoreSettings, expected_table: str = "") -> List[Check]:
    """The checks every application needs; expected_table = a table init-db creates (missing: init-db was not run)."""
    checks = [Check("Environment", OK, "%s, database %s" % (settings.env, hide(settings.database_url)))]
    if settings.auth_mode == "choose":
        # View as is normal outside production (Bruno, 01/12/2026): only production must use the SSO.
        if settings.is_production:
            checks.append(Check("Authentication", ERROR, "View as: not allowed in production, AUTH_MODE=sso is required"))
        else:
            checks.append(Check("Authentication", OK, "View as: allowed outside production, a person is picked in the list"))
    else:
        status, detail = sso.diagnose(settings)
        checks.append(Check("Authentication", status, "SSO: %s" % detail))
        checks.append(Check("SSO discovery", status, "sso_cib reads %s" % hide(sso.discovery_url(settings))))
    if settings.secret_key in ("", NO_SECRET):
        checks.append(Check("Secret key", ERROR if settings.is_production else WARNING, "SECRET_KEY is not set"))
    data = Path(settings.data_dir)
    checks.append(
        Check("Data folder", OK, str(data))
        if writable(data)
        else Check("Data folder", ERROR, "%s is not writable: mount a persistent writable volume on it" % data)
    )
    checks.append(database_check(settings, expected_table))
    return checks


def on_contract(settings: CoreSettings) -> bool:
    """A PostgreSQL database: read through the contract (postgres.py), not through SQLAlchemy."""
    return settings.database_url.split(":", 1)[0].split("+", 1)[0] in ("postgresql", "postgres")


SCHEMA_TABLES = (
    "SELECT current_schema() AS here, (SELECT count(*) FROM information_schema.tables t "
    "WHERE t.table_schema = current_schema()) AS tables, (SELECT count(*) FROM information_schema.tables "
    "t WHERE t.table_schema = current_schema() AND t.table_name = %(expected)s) AS expected"
)


def database_check(settings: CoreSettings, expected_table: str = "") -> Check:
    """Can the application reach its database, and did init-db create its tables? On PostgreSQL, in its own schema
    (DATABASE_SCHEMA): a schema that does not exist is an error, its tables are never looked for elsewhere."""
    name = "Database"
    if not on_contract(settings):
        return _sqlalchemy_check(settings, expected_table)
    from bnp_shared.sql_store import open_database

    try:
        database = open_database(settings)
        try:
            row = database.read(SCHEMA_TABLES, {"expected": expected_table})[0]
        finally:
            database.close()
    except interfaces.DatabaseError as exc:
        return Check(name, ERROR, failure(exc))
    except Exception as exc:  # noqa: BLE001 - the diagnostic reports any failure
        return Check(name, ERROR, hide(str(exc))[:300])
    if row["here"] is None:
        return Check(
            name, ERROR, "schema %s does not exist: create it for the account of the application" % (settings.database_schema or "public")
        )
    if expected_table and not row["expected"]:
        return Check(name, ERROR, "tables missing in schema %s: run init-db" % row["here"])
    return Check(name, OK, "%d tables in schema %s" % (row["tables"], row["here"]))


def failure(exc: interfaces.DatabaseError) -> str:
    """What a refusal of the database tells the person who runs check: its kind, its message, its reference. The message
    is cut at 300 characters, never the reference, which ties the refusal to its trace in the technical journal."""
    reference = getattr(exc, "reference", "")
    return hide("%s: %s" % (exc.kind, exc))[:300] + (" (%s)" % reference if reference else "")


def _sqlalchemy_check(settings: CoreSettings, expected_table: str) -> Check:
    from sqlalchemy import inspect, text

    from bnp_shared.db import make_engine

    try:
        engine = make_engine(settings.database_url)
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
            tables = inspect(connection).get_table_names()
        engine.dispose()
        missing = bool(expected_table) and expected_table not in tables
        return Check("Database", ERROR if missing else OK, "tables missing: run init-db" if missing else "%d tables" % len(tables))
    except Exception as exc:  # noqa: BLE001 - the diagnostic reports any failure
        return Check("Database", ERROR, hide(str(exc))[:300])


def migrations_standing(settings: CoreSettings, folder: Path) -> Check:
    """Where the database stands against the numbered SQL files of this version (migrations.py): up to date, behind
    (init-db not run), ahead (a later version migrated it: left as it is), or a file changed after it was applied (an
    error: what the database holds is no longer what the file says). Read only, never migrates."""
    from bnp_shared import migrations
    from bnp_shared.sql_store import open_database

    name = "Database schema"
    try:
        database = open_database(settings)
        try:
            found = migrations.standing(database, folder)
        finally:
            database.close()
    except interfaces.DatabaseError as exc:
        return Check(name, WARNING, "not read: %s" % failure(exc))
    except Exception as exc:  # noqa: BLE001 - the diagnostic reports any failure
        return Check(name, WARNING, "not read: %s" % hide(str(exc))[:300])
    if found.changed:
        return Check(
            name, ERROR, "changed after they were applied: %s (a migration is never edited, a new one is added)" % ", ".join(found.changed)
        )
    if found.ahead:
        return Check(
            name,
            WARNING,
            "at %04d, migrated by a later version (this one knows up to %04d): left as it is, "
            "nothing dropped" % (found.current, found.head),
        )
    if found.pending:
        return Check(
            name, WARNING, "at %04d, this version at %04d: run init-db (%s)" % (found.current, found.head, ", ".join(found.pending))
        )
    return Check(name, OK, "at %04d" % found.head)


def database_schema(config: Config, version_table: str) -> Check:
    """Where the database stands against this version (schema.py): up to date, behind (init-db not run), or ahead (a
    later version migrated it: this one started without migrating, 30/10/2026). Never an error: the application runs."""
    from bnp_shared import schema

    name = "Database schema"
    try:
        found, mine = schema.current(config, version_table), schema.known(config)
    except Exception as exc:  # noqa: BLE001 - the diagnostic reports any failure
        return Check(name, WARNING, "not read: %s" % hide(str(exc))[:300])
    head = mine[0] if mine else "nothing"
    later = [revision for revision in found if revision not in mine]
    if later:
        return Check(
            name,
            WARNING,
            "at %s, migrated by a later version (this one knows up to %s): left as it is, nothing dropped" % (", ".join(later), head),
        )
    if found != mine[:1]:
        return Check(name, WARNING, "at %s, this version at %s: run init-db" % (", ".join(found) or "nothing", head))
    return Check(name, OK, "at %s" % head)


def render(checks: Sequence[Check], as_json: bool = False) -> str:
    if as_json:
        return json.dumps([asdict(c) for c in checks], indent=1)
    return "\n".join("[%-7s] %-18s %s" % (c.status.upper(), c.name, c.detail) for c in checks)


def exit_code(checks: Sequence[Check]) -> int:
    return 1 if any(c.status == ERROR for c in checks) else 0
