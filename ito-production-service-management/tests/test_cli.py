"""The command line: what the installer and the scheduler run on the workstation."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import replace
from types import SimpleNamespace
from typing import Iterator

import pytest

from ito_production_service_management import diagnostics, jobs
from ito_production_service_management.models import PEOPLE, ROLES, Person
from ito_production_service_management.services import admin, backup, journal
from ito_production_service_management.services.access import BPE, SERVICE_OWNER, TECH_ADMIN
from ito_production_service_management.services.admin import AdminError
from ito_production_service_management.services.context import Unit, build_context, transaction
from ito_production_service_management.settings import Settings
from tests import pg


@pytest.fixture()
def workstation(server_base, tmp_path, monkeypatch):
    """A fresh workstation: an empty folder, an empty database (PostgreSQL since lot 80), and the settings pointing at
    them."""
    monkeypatch.setenv("AUTH_MODE", "choose")
    monkeypatch.setenv("APP_TODAY", "2026-09-29")
    return server_base


@contextmanager
def opened(base: str) -> Iterator[Unit]:
    """The database the commands wrote, read in a transaction of its own."""
    database = pg.database(base)
    try:
        with transaction(database) as work:
            yield work
    finally:
        database.close()


def logins(work: Unit) -> list:
    return [p.login for p in PEOPLE.find(work, order="login")]


@pytest.mark.exigence("EX-038")
def test_a_new_secret_is_printed_without_touching_the_database(capsys):
    assert jobs.main(["new-secret"]) == 0
    assert len(capsys.readouterr().out.strip()) == 64


@pytest.mark.exigence("EX-036")
def test_the_database_is_created_then_filled_with_fictive_data(workstation, capsys):
    assert jobs.main(["init-db"]) == 0
    assert jobs.main(["seed-demo"]) == 0
    assert "Fictive people written" in capsys.readouterr().out
    assert jobs.main(["check"]) == 0
    printed = capsys.readouterr().out
    assert "Database" in printed and "5 declared" in printed


@pytest.mark.exigence("EX-036")
def test_the_fictive_data_is_written_on_a_workstation_where_nothing_exists_yet(workstation, capsys):
    """First launch: seed-demo is the only command the launcher runs, so it has to create the tables it empties."""
    assert jobs.main(["seed-demo"]) == 0
    assert "Fictive people written" in capsys.readouterr().out
    with opened(workstation) as session:
        assert PEOPLE.get(session, "BPE-LEAD") is not None


@pytest.mark.exigence("EX-036")
def test_an_existing_base_where_nobody_is_declared_gets_the_people_of_the_demonstration(workstation, capsys):
    """An empty base left by a start cut short: the sign-in list was empty and nobody could get in."""
    assert jobs.main(["init-db"]) == 0  # the base exists, with nobody in it
    assert jobs.main(["seed-demo", "--if-empty"]) == 0
    assert "Fictive people written" in capsys.readouterr().out
    with opened(workstation) as session:
        assert PEOPLE.get(session, "BPE-LEAD") is not None


@pytest.mark.exigence("EX-036")
def test_a_base_where_somebody_is_declared_is_never_emptied_by_the_launcher(workstation, capsys):
    """The fictive data empties the tables first: --if-empty must leave a real base alone."""
    jobs.main(["init-db"])
    jobs.main(["first-admin", "USER1", "--name", "Alex MOREAU"])
    capsys.readouterr()
    assert jobs.main(["seed-demo", "--if-empty"]) == 0
    assert "nothing written" in capsys.readouterr().out
    with opened(workstation) as session:
        assert logins(session) == ["USER1"]


@pytest.mark.exigence("EX-036")
def test_the_fictive_data_is_refused_in_production(workstation, monkeypatch, capsys):
    monkeypatch.setenv("ENVIRONMENT", "PROD")
    monkeypatch.setenv("AUTH_MODE", "sso")
    for key, value in (
        ("OIDC_ISSUER_URL", "https://idp.example"),
        ("OIDC_CLIENT_ID", "ito_production_service_management"),
        ("OIDC_CLIENT_SECRET", "s"),
    ):
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("SECRET_KEY", "a-real-key")
    jobs.main(["init-db"])
    assert jobs.main(["seed-demo"]) == 1
    assert "refused in production" in capsys.readouterr().out


@pytest.mark.exigence("EX-037")
def test_the_first_administrator_is_declared_from_the_command_line(workstation, capsys):
    jobs.main(["init-db"])
    assert jobs.main(["first-admin", "domain\\user1", "--name", "Alex MOREAU"]) == 0
    assert "USER1" in capsys.readouterr().out
    with opened(workstation) as session:
        person = PEOPLE.get(session, "USER1")
        assert person is not None and person.name == "Alex MOREAU"
        assert [r.role for r in ROLES.find(session, "login = %s", ["USER1"])] == [BPE]


@pytest.mark.exigence("EX-032")
def test_the_check_says_what_is_missing_on_a_workstation_being_set_up(workstation, capsys):
    jobs.main(["init-db"])
    assert jobs.main(["check"]) == 1  # nobody declared yet
    assert "first-admin" in capsys.readouterr().out
    assert jobs.main(["check", "--json"]) == 1
    assert '"state"' in capsys.readouterr().out


@pytest.mark.exigence("EX-032")
def test_the_check_reports_a_database_it_cannot_reach(tmp_path):
    checks = diagnostics.run_checks(Settings(database_url="postgresql://nobody@127.0.0.1:1/none"))
    assert diagnostics.exit_code(checks) == 1
    assert any(c.name == "Database" and c.state == diagnostics.FAIL for c in checks)


@pytest.mark.exigence("EX-032")
def test_the_check_names_the_schema_it_really_reads_and_never_the_password(workstation, capsys):
    """Nothing on screen said which database the application read, so a filled database and an empty sign-in page
    looked the same: the check names the schema, never the address (it carries the password)."""
    jobs.main(["seed-demo"])
    capsys.readouterr()
    assert jobs.main(["check"]) == 0
    printed = capsys.readouterr().out
    assert "tables in schema ito_production_service_management" in printed and "5 declared" in printed
    assert "admin-test" not in printed


@pytest.mark.exigence("EX-032")
def test_the_check_is_hard_on_production(tmp_path):
    settings = Settings(env="prod", database_url="postgresql://nobody@127.0.0.1:1/none")
    names = {c.name: c for c in diagnostics.run_checks(settings)}
    assert names["Secret key"].state == diagnostics.FAIL


@pytest.mark.exigence("EX-037")
def test_a_person_is_declared_once_and_gains_roles(session, ctx):
    admin.declare(session, ctx, "user1", "Alex MOREAU", "alex@example.invalid", (BPE,))
    admin.declare(session, ctx, "USER1", roles=(SERVICE_OWNER,))
    roles = {r.role for r in ROLES.find(session, "login = %s", ["USER1"])}
    assert roles == {BPE, SERVICE_OWNER}
    assert PEOPLE.get(session, "USER1").name == "Alex MOREAU"  # not wiped by the second call
    assert len(admin.people(session)) == 1


@pytest.mark.exigence("EX-037")
def test_a_person_needs_a_login_and_a_known_role(session, ctx):
    with pytest.raises(AdminError):
        admin.declare(session, ctx, "  ")
    with pytest.raises(AdminError):
        admin.declare(session, ctx, "user1", roles=("wizard",))
    with pytest.raises(AdminError, match="TECH_ADMINS"):  # the setting alone makes a technical administrator
        admin.declare(session, ctx, "user1", roles=(TECH_ADMIN,))


@pytest.mark.exigence("EX-037")
def test_the_command_line_never_declares_a_technical_administrator(capsys):
    with pytest.raises(SystemExit):  # refused by the command line itself, before the database is opened
        jobs.main(["first-admin", "USER2", "--role", TECH_ADMIN])
    assert "invalid choice" in capsys.readouterr().err


def test_the_fictive_data_can_be_written_twice_over_itself(session):
    from ito_production_service_management import demo_data

    demo_data.seed(session)
    demo_data.seed(session)
    assert len(logins(session)) == len(demo_data.PEOPLE)


def _settings(workstation) -> Settings:
    return jobs.load_settings()


@pytest.mark.exigence("EX-036")
def test_the_fictive_data_replaces_only_fictive_data_and_copies_it_first(workstation, capsys):
    jobs.main(["seed-demo"])
    capsys.readouterr()
    assert jobs.main(["seed-demo"]) == 1  # people are declared: never emptied without being asked
    assert "--replace" in capsys.readouterr().out
    assert jobs.main(["seed-demo", "--replace"]) == 0
    assert "Copy of the database before the fictive data" in capsys.readouterr().out
    assert [c.reason for c in backup.copies(_settings(workstation))] == [backup.BEFORE_DEMO]


@pytest.mark.exigence("EX-036")
def test_the_fictive_data_never_replaces_a_database_where_a_real_person_is_declared(workstation, capsys):
    jobs.main(["seed-demo"])
    jobs.main(["first-admin", "USER1", "--name", "Alex MOREAU"])  # a real person: no fictive mail
    capsys.readouterr()
    assert jobs.main(["seed-demo", "--replace"]) == 1
    assert "never replaces it" in capsys.readouterr().out
    with opened(workstation) as session:
        assert PEOPLE.get(session, "USER1") is not None
    assert backup.copies(_settings(workstation)) == []


@pytest.mark.exigence("EX-031")
def test_the_database_is_copied_before_a_migration_and_on_demand(workstation, monkeypatch, capsys):
    assert jobs.main(["init-db"]) == 0  # no table yet: nothing to copy
    jobs.main(["seed-demo"])
    assert jobs.main(["init-db"]) == 0  # up to date: no copy for nothing
    assert backup.copies(_settings(workstation)) == []
    behind = SimpleNamespace(current=1, pending=[2], ahead=[])
    with monkeypatch.context() as patched:  # a database left by an earlier delivery, behind the last migration
        patched.setattr(jobs.migrations, "standing", lambda database, folder: behind)
        assert jobs.main(["init-db"]) == 0
    assert "before the migration" in capsys.readouterr().out
    assert jobs.main(["backup"]) == 0
    assert "Copy of the database:" in capsys.readouterr().out
    assert sorted(c.reason for c in backup.copies(_settings(workstation))) == [backup.BEFORE_MIGRATION, backup.MANUAL]


@pytest.mark.exigence("EX-031")
def test_a_copy_is_put_back_from_the_command_line_and_journaled(workstation, capsys):
    jobs.main(["seed-demo"])
    jobs.main(["backup"])
    name = backup.copies(_settings(workstation))[0].name
    capsys.readouterr()
    assert jobs.main(["restore"]) == 0
    assert name in capsys.readouterr().out
    assert jobs.main(["restore", name]) == 1  # not without --yes
    assert "Stop the application" in capsys.readouterr().out
    assert jobs.main(["restore", name, "--yes"]) == 0
    assert "The one replaced is kept in" in capsys.readouterr().out
    with opened(workstation) as session:
        done = [e for e in journal.read(session) if e.action == "database.restore"]
        assert done[0].entity_id == name and done[0].details["replaced_kept_in"].endswith("-before-restore.json.gz")
        assert journal.verify(session).intact
    assert jobs.main(["restore", "ito_production_service_management-20990101-000000-manual.json.gz", "--yes"]) == 1
    assert "No copy named" in capsys.readouterr().out


def test_no_copy_to_restore_before_the_first_one(workstation, capsys):
    jobs.main(["init-db"])
    capsys.readouterr()
    assert jobs.main(["restore"]) == 0
    assert "No copy" in capsys.readouterr().out
    assert jobs.main(["backup"]) == 0  # init-db writes no row: a database that holds nothing is not copied
    assert "Nothing to copy: the database holds nothing yet." in capsys.readouterr().out
    assert backup.copies(_settings(workstation)) == []


def test_the_check_names_the_variables_of_the_example_this_machine_does_not_set(tmp_path):
    """A delivery that brings a variable tells the server through ito-production-service-management check (as in GovCo)."""
    example = tmp_path / ".env.example"
    example.write_text(
        "# Some text, KEY=value said in a sentence\nENVIRONMENT=DEV\nSECRET_KEY=change-me\n"
        "# SSO_CLIENT_ID=   (si AUTH_MODE=sso)\nCONTACT_MAIL=\nAUTH_MODE=choose\n"
        "# BACKUP_HOUR=   (si BACKUPS=on)\n",
        encoding="utf-8",
    )
    assert set(diagnostics.example_variables(example)) == {
        "ENVIRONMENT",
        "SECRET_KEY",
        "SSO_CLIENT_ID",
        "CONTACT_MAIL",
        "AUTH_MODE",
        "BACKUP_HOUR",
    }
    none = tmp_path / "none.env"
    check = diagnostics.variables({"ENVIRONMENT": "DEV", "AUTH_MODE": "choose"}, none, example)
    assert check.state == diagnostics.WARN
    assert "CONTACT_MAIL (.env.example: empty)" in check.detail and "SECRET_KEY (.env.example: a value)" in check.detail
    assert "change-me" not in check.detail and "SSO_CLIENT_ID" not in check.detail and "BACKUP_HOUR" not in check.detail
    sso = diagnostics.variables({"AUTH_MODE": "sso", "SECRET_KEY": "x", "ENVIRONMENT": "DEV"}, none, example)
    assert "SSO_CLIENT_ID" in sso.detail
    written = tmp_path / ".env"
    written.write_text("CONTACT_MAIL=\nSECRET_KEY=x\n", encoding="utf-8")  # set, even empty, is set
    assert diagnostics.variables({"ENVIRONMENT": "PROD", "AUTH_MODE": "choose"}, written, example).state == diagnostics.OK
    assert diagnostics.variables({}, none, tmp_path / "missing").state == diagnostics.WARN
    assert diagnostics.EXAMPLE.is_file() and "TECH_ADMINS" in diagnostics.example_variables()


@pytest.mark.exigence("EX-034")
def test_an_explicit_reset_empties_the_database_and_starts_again_from_a_new_one(workstation, capsys):
    """As in GovCo: "une option qui force le reset de l'install", "en cas de reset explicite on supprime la base". On
    PostgreSQL (lot 80) the schema stays, every table is emptied, the journal with them, after a copy."""
    jobs.main(["seed-demo"])
    with opened(workstation) as session:
        PEOPLE.insert(session, Person(login="REAL1", name="Somebody Real", email="real@bank.example"))
    capsys.readouterr()
    assert jobs.main(["reset"]) == 1 and "EMPTIES every table" in capsys.readouterr().out
    assert jobs.main(["reset", "--yes"]) == 0
    printed = capsys.readouterr().out
    assert "Copy of the database before the reset" in printed and "Database emptied (" in printed and "Fictive people written" in printed
    with opened(workstation) as session:
        assert PEOPLE.get(session, "REAL1") is None  # a new database
        resets = [e for e in journal.read(session) if e.action == "database.reset"]
        assert journal.verify(session).intact
    assert resets[0].entity_id == "ito_production_service_management" and resets[0].details["deleted"] > 0
    kept = {c.name: c.reason for c in backup.copies(_settings(workstation))}
    assert kept[resets[0].details["before"]] == backup.BEFORE_RESET


@pytest.mark.exigence("EX-034")
def test_a_reset_is_refused_in_production(workstation, capsys):
    jobs.main(["seed-demo"])
    settings = jobs.load_settings()
    assert jobs.reset(build_context(replace(settings, env="prod")), True) == 1  # refused before the database is opened
    assert "refused in production" in capsys.readouterr().out
    with opened(workstation) as session:
        assert PEOPLE.get(session, "BPE-LEAD") is not None


@pytest.mark.exigence("EX-048")
def test_a_base_with_no_fictive_data_holds_the_technical_administrator_alone(workstation, capsys):
    """On the workstation of the bank, 29/10/2026: once real people were declared, the fictive data could no longer be
    emptied. A new base starts empty, the technical administrator alone; reset --empty starts again so, after a copy,
    even when real people are declared."""
    assert jobs.main(["seed-demo", "--empty"]) == 0
    assert "No fictive person: TECHADMIN (Tech ADMIN) alone" in capsys.readouterr().out
    with opened(workstation) as session:
        assert [(p.login, p.name) for p in PEOPLE.find(session)] == [("TECHADMIN", "Tech ADMIN")]
        assert not ROLES.find(session)  # Tech Admin comes from TECH_ADMINS alone (01/12/2026)
    assert jobs.main(["first-admin", "USER1", "--name", "Alex MOREAU"]) == 0  # a real person: no fictive mail
    assert jobs.main(["seed-demo", "--if-empty", "--empty"]) == 0  # somebody is declared: nothing written
    assert jobs.main(["seed-demo", "--replace", "--empty"]) == 1  # a real person: never emptied so
    capsys.readouterr()
    assert jobs.main(["reset", "--yes", "--empty"]) == 0
    assert "Copy of the database before the reset" in capsys.readouterr().out
    assert backup.BEFORE_RESET in {c.reason for c in backup.copies(_settings(workstation))}
    with opened(workstation) as session:
        assert logins(session) == ["TECHADMIN"]


@pytest.mark.exigence("EX-075")
def test_a_file_of_the_business_is_tried_then_loaded_then_undone_from_the_command_line(workstation, capsys, tmp_path, data_store):
    from tests import business_files as make

    jobs.main(["init-db"])
    catalogue = make.catalogue(tmp_path / "catalogue.xlsx")
    assert jobs.main(["load-file", "services", str(catalogue)]) == 0
    printed = capsys.readouterr().out
    assert "Catalogue of the services: catalogue.xlsx, 4 row(s) read." in printed
    assert "Tried, nothing written" in printed and data_store.held == {}
    assert jobs.main(["load-file", "services", str(catalogue), "--yes"]) == 0
    assert "Loaded: load 1, 4 row(s), kept in Data Platform (psm_services, load 1)." in capsys.readouterr().out
    assert jobs.main(["undo-load", "services"]) == 1
    assert "Run again with --yes" in capsys.readouterr().out
    assert jobs.main(["undo-load", "services", "--yes"]) == 0
    printed = capsys.readouterr().out
    assert "Load 1 (catalogue.xlsx) undone" in printed and printed.strip().endswith("withdrawn from Data Platform.")
    assert jobs.main(["undo-load", "services", "--yes"]) == 1
    assert "nothing to undo" in capsys.readouterr().out


def test_a_file_with_a_row_refused_or_wrong_is_not_loaded_from_the_command_line(workstation, capsys, tmp_path):
    from tests import business_files as make

    jobs.main(["init-db"])
    twice = make.catalogue(tmp_path / "c.xlsx", [make.service("SC901", "A"), make.service("SC901", "B")])
    assert jobs.main(["load-file", "services", str(twice), "--yes"]) == 1
    printed = capsys.readouterr().out
    assert "REFUSED, row 4: The code SC901 is already on row 3" in printed and "1 row(s) refused, nothing is loaded." in printed
    assert jobs.main(["load-file", "budget", str(twice)]) == 1
    assert "Error: This is not the budget file" in capsys.readouterr().out
