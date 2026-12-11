"""Back to an older version (30/10/2026: IA Project Hub taken from the delivery 262 back to 257 on the server of the
bank stopped on « Can't locate revision »). An older version starts on a database a later one migrated, without
migrating nor dropping anything; and a migration only adds, or the older version could no longer read the database.
Since lot 80 (25/11/2026) the schema is the SQL files of migrations/ (bnp_shared.migrations), on PostgreSQL."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from bnp_shared import interfaces, migrations
from ito_production_service_management import diagnostics, jobs, models
from ito_production_service_management.services.context import build_context, build_database
from ito_production_service_management.settings import Settings, load_settings
from ito_production_service_management.ui_web.app import create_app
from tests import pg


@pytest.mark.exigence("EX-047")
def test_an_older_version_starts_on_a_database_at_an_unknown_revision(server_base: str, capsys) -> None:
    assert jobs.main(["init-db"]) == 0
    database = pg.database(server_base)
    with database.transaction() as work:  # a later version than all, with its column
        work.execute("INSERT INTO schema_migrations (number, name, checksum) VALUES (9999, '9999_later', %s)", ["0" * 64])
        work.execute("ALTER TABLE psm_people ADD COLUMN later VARCHAR(20)")
    capsys.readouterr()
    assert jobs.main(["init-db"]) == 0  # before 30/10/2026: « Can't locate revision », the container stopped
    assert "Database at 9999, migrated by a later version: left as it is." in capsys.readouterr().out
    assert 9999 in migrations.applied(database)  # nothing migrated, nothing dropped
    found = database.read(
        "SELECT count(*) AS n FROM information_schema.columns WHERE table_schema = current_schema() "
        "AND table_name = 'psm_people' AND column_name = 'later'"
    )
    assert found[0]["n"] == 1
    database.close()
    check = {c.name: c for c in diagnostics.run_checks(load_settings())}["Database schema"]
    assert check.state == diagnostics.WARN and "later version" in check.detail
    settings = load_settings()
    app = create_app(settings, build_context(settings))
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200


def test_init_db_makes_every_table_and_the_check_says_so(server_base: str) -> None:
    """A new base: every table of the models in 0001_initial, and check up to date."""
    assert jobs.main(["init-db"]) == 0
    database = pg.database(server_base)
    assert migrations.standing(database, jobs.MIGRATIONS).pending == []
    found = {
        r["table_name"] for r in database.read("SELECT table_name FROM information_schema.tables WHERE table_schema = current_schema()")
    }
    assert {table.name for table in models.ORDERED} | {models.SEALS_TABLE, "audit_events"} <= found
    database.close()
    check = {c.name: c for c in diagnostics.run_checks(load_settings())}["Database schema"]
    assert check.state == diagnostics.OK


@pytest.mark.exigence("EX-047")
def test_a_migration_only_adds() -> None:
    """No column nor table dropped, renamed or altered, and a column added empty or with its default: the previous
    version reads and writes the database without knowing it. Dropping is done in two steps, once no version in
    service reads what goes, by a migration decided with the kit owner."""
    assert migrations.additions(jobs.MIGRATIONS) == []


def test_the_image_keeps_exactly_the_migrations_of_this_version() -> None:
    """The Dockerfile keeps in the image only the files named in migrations/LIVREES.txt (as TPRM Platform and the Data
    application: an old file left in the unzipped folder stopped the start)."""
    listed = [
        line.strip()
        for line in (jobs.MIGRATIONS / "LIVREES.txt").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    ]
    assert listed == sorted(p.name for p in jobs.MIGRATIONS.glob("*.sql"))
    assert "migrations/LIVREES.txt" in (jobs.ROOT / "Dockerfile").read_text(encoding="utf-8")


def test_the_application_refuses_a_database_that_is_not_postgresql(tmp_path: Path) -> None:
    """Settings without PostgreSQL are refused before anything is sent, saying what to set: an empty address as a
    DATABASE_URL=sqlite left in an old .env."""
    with pytest.raises(interfaces.DatabaseError, match="DB_POSTGRES_HOST"):
        build_database(Settings(database_url="", data_dir=str(tmp_path)))
    old = load_settings({"DATABASE_URL": "sqlite:///data/old.db", "DATA_DIR": str(tmp_path)}, tmp_path / "none.env")
    with pytest.raises(interfaces.DatabaseError, match="PostgreSQL only"):
        build_database(old)
    bank = {"DB_POSTGRES_HOST": "db", "DB_POSTGRES_DATABASE": "hc", "DB_POSTGRES_USER": "u", "DB_POSTGRES_PASSWORD": "p"}
    given = load_settings(bank, tmp_path / "none.env")
    assert given.database_url == "postgresql://u:p@db:5432/hc" and given.database_schema == pg.SCHEMA
