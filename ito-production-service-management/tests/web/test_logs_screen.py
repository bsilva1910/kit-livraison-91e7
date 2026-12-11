"""The Logs screen of the technical administrator (as in GovCo): the technical journal read on a screen, by feature, and
downloaded with a line in the audit journal."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from bnp_shared import logs
from ito_production_service_management.services import journal, techlog
from tests.conftest import sign_in

SAMPLE = """15/10/2026 09:00:00 INFO ito_production_service_management.web Application started: environment dev, sign-in choose, journal x
15/10/2026 09:00:01 INFO bnp_shared.migrations Applied 0001_initial.sql, the schema
of lot 1.
15/10/2026 09:01:00 WARNING bnp_shared.sso The identity server answered denied
15/10/2026 09:02:00 INFO ito_production_service_management.backup Database copied (daily), 707 bytes
15/10/2026 09:03:00 ERROR ito_production_service_management.web GET /x - reference AB12CD - RuntimeError: boom
Traceback (most recent call last):
  File "x.py", line 1, in <module>
RuntimeError: boom
15/10/2026 09:04:00 INFO ito_production_service_management.people Person declared: X
"""


def _write(settings, text: str = SAMPLE, name: str = techlog.CURRENT) -> Path:
    path = logs.file_of(settings).parent / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.mark.exigence("EX-028")
def test_the_journal_is_cut_into_entries_with_their_feature_and_their_trace():
    entries = techlog.parse(SAMPLE)
    assert [e.feature for e in entries] == ["Web", "Migrations", "SSO", "Backups", "Web", "People"]
    assert entries[1].trace == ["of lot 1."]  # a message on two lines stays one entry
    error = entries[4]
    assert error.level == "ERROR" and error.tone == "danger" and "reference AB12CD" in error.message
    assert error.trace[0].startswith("Traceback") and error.trace[-1] == "RuntimeError: boom"
    assert techlog.feature_of("ito_production_service_management.web.something") == "Web" and techlog.feature_of("httpx") == techlog.OTHER
    assert techlog.feature_of("uvicorn.error") == "Server"
    # lot 80: PostgreSQL through the contract of bnp-shared, the loggers of the old migrations are gone
    assert techlog.feature_of("bnp_shared.postgres") == "Database" and techlog.feature_of("alembic.runtime.migration") == techlog.OTHER
    assert techlog.feature_of("ito_production_service_management.carry_over") == "Carry-over from SQLite"


@pytest.mark.exigence("EX-028")
def test_the_last_lines_are_read_newest_first_from_the_file_asked_for(settings):
    _write(settings)
    _write(settings, "14/10/2026 09:00:00 INFO ito_production_service_management.backup older\n", techlog.CURRENT + ".1")
    assert [f.name for f in techlog.files(settings)] == ["app.log", "app.log.1"]
    newest = techlog.read(settings)
    assert newest[0].feature == "People" and newest[-1].message.startswith("Application started")
    assert [e.feature for e in techlog.read(settings, count=2)] == ["People", "Web"]
    assert [e.message for e in techlog.read(settings, "app.log.1")] == ["older"]
    assert techlog.count_of("1000") == 1000 and techlog.count_of("7") == techlog.DEFAULT_LINES
    assert techlog.count_of("") == techlog.DEFAULT_LINES
    with pytest.raises(techlog.TechLogError):
        techlog.file_named(settings, "../ito_production_service_management.db")
    with pytest.raises(techlog.TechLogError):
        techlog.file_named(settings, "app.log.9")


@pytest.mark.exigence("EX-028")
def test_the_technical_administrator_reads_the_journal_from_a_menu_of_his_own(tech_client, settings):
    _write(settings)
    page = tech_client.get("/admin/logs")
    assert page.status_code == 200
    menu = page.text.split('aria-label="Main"')[1].split("</nav>")[0]
    assert 'class="active">Logs</a>' in menu
    body = page.text
    assert body.count("data-datagrid-row") >= 6 and "app.log, " in body  # the application writes there too
    assert 'data-datagrid-filter="logs-grid" data-col="2" aria-label="Feature"' in body  # the list of the features
    assert 'data-datagrid-filter="logs-grid" data-col="1" aria-label="Level"' in body
    assert '<td class="small" data-sort="SSO">SSO</td>' in body and '<td class="small" data-sort="Backups">' in body
    assert "3 more line(s)" in body and "RuntimeError: boom" in body  # the trace, folded under its error
    assert body.index("Person declared") < body.index("Application started")  # newest first
    assert 'href="/admin/logs/download/app.log"' in body
    assert tech_client.get("/admin/logs?lines=200&file=app.log").status_code == 200
    assert tech_client.get("/admin/logs?file=nope").status_code == 404


@pytest.mark.exigence("EX-028")
def test_the_logs_are_the_technical_administrators_alone(client, settings, app):
    _write(settings)
    for login in ("BPE-LEAD", "SO-HOSTING"):
        sign_in(client, settings, login)
        assert client.get("/admin/logs").status_code == 403
        assert client.get("/admin/logs/download/app.log").status_code == 403
    sign_in(client, settings, "BPE-LEAD")
    page = client.get("/admin/audit").text
    assert ">Logs<" not in page.split('aria-label="Main"')[1].split("</nav>")[0]


@pytest.mark.exigence("EX-028")
def test_a_download_gives_the_file_as_it_is_and_is_in_the_audit_journal(tech_client, settings, session):
    _write(settings)
    answer = tech_client.get("/admin/logs/download/app.log")
    assert answer.status_code == 200 and answer.text.startswith(SAMPLE)  # the file as it is, as far as written
    assert answer.headers["content-disposition"] == 'attachment; filename="ito-production-service-management-app.log"'
    assert tech_client.get("/admin/logs/download/app.log.2").status_code == 404
    lines = [e for e in journal.read(session, entity="logs") if e.action == "logs.download"]
    assert len(lines) == 1 and lines[0].actor == "TECHADMIN" and lines[0].entity_id == "app.log"
    assert lines[0].details["bytes"] >= len(SAMPLE.encode("utf-8"))
    audit = tech_client.get("/admin/audit?topic=database").text
    assert "downloaded the technical journal" in audit and "app.log" in audit


@pytest.mark.exigence("EX-028")
def test_what_the_application_writes_reaches_the_screen(tech_client, settings):
    """The real journal, not a sample: a line written by a logger of the application is on the screen under its
    feature, with the passwords hidden by bnp-shared before it was written."""
    logging.getLogger("ito_production_service_management.people").info("A line written by People for the screen, password=secret123")
    page = tech_client.get("/admin/logs").text
    assert "A line written by People for the screen" in page and "secret123" not in page


@pytest.mark.exigence("EX-029")
def test_the_levels_are_one_click_away_and_somebody_without_rights_is_an_information(tech_client, settings):
    _write(settings)
    logs.no_rights(logging.getLogger("bnp_shared.sso"), "Z98765", "JANE.DOE", "Jane Doe", "not declared")
    everything = tech_client.get("/admin/logs").text
    assert "Came without rights: Jane Doe (UID Z98765" in everything and "Errors (1)" in everything
    assert "Warnings (1)" in everything and 'data-search="Traceback' in everything  # the trace is searched too
    errors = tech_client.get("/admin/logs?level=error").text
    assert "reference AB12CD" in errors and "Jane Doe" not in errors and 'value="error"' in errors
    assert "Jane Doe" in tech_client.get("/admin/logs?level=info").text
