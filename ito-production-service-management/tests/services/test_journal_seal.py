"""The audit trail is sealed (bnp-shared): an event changed, deleted or slipped in afterwards shows."""

from __future__ import annotations

from datetime import datetime

import pytest

from ito_production_service_management.services import journal
from ito_production_service_management.services.context import transaction
from tests import pg
from tests.conftest import csrf_of

AT = datetime(2026, 9, 29, 9, 0)


def _write(session, count: int) -> None:
    for i in range(count):
        journal.record(
            session,
            at=AT,
            actor="BPE-LEAD",
            action="person.update",
            entity="person",
            entity_id="P%d" % i,
            details={"before": i, "after": i + 1},
        )


@pytest.mark.exigence("EX-024")
def test_every_event_is_sealed_and_a_change_afterwards_breaks_the_chain(session):
    _write(session, 3)
    check = journal.verify(session)
    assert check.intact and check.sealed == 3
    second = session.read("SELECT id FROM audit_events ORDER BY id")[1]["id"]
    session.execute("UPDATE audit_events SET details = %s WHERE id = %s", ['{"before": 1, "after": 99}', second])
    broken = journal.verify(session)
    assert not broken.intact and broken.broken_at == second and "changed" in broken.reason


@pytest.fixture()
def no_round(monkeypatch):
    """The round of the start checks the journal too, at its own pace: left out, so that the screen reads "not checked
    yet" whatever the speed of the machine."""
    monkeypatch.setattr("ito_production_service_management.ui_web.app._check_journal", lambda *args: None)


@pytest.mark.exigence("EX-024")
def test_the_audit_screen_says_whether_the_journal_is_intact(no_round, bpe_client, settings):
    """The screen shows the last check (of the hour, or of Check now) rather than recomputing the chain at every
    opening."""
    assert "Journal not checked yet" in bpe_client.get("/admin/audit").text
    answer = bpe_client.post("/admin/audit/check", data={"csrf": csrf_of(settings, "BPE-LEAD")}, follow_redirects=False)
    assert answer.status_code == 303
    body = bpe_client.get("/admin/audit").text
    assert "Journal intact" in body and "checked " in body and "Check now" in body
    assert "Journal intact: " in body and "line(s) sealed." in body  # the message of Check now
    assert "checked the journal" in bpe_client.get("/admin/audit?topic=database").text


@pytest.mark.exigence("EX-024")
def test_a_database_made_by_the_migrations_seals_from_its_first_event():
    """The tables of the journal and its seals come with the first migration: the chain starts with the first event,
    and an event of another application in the same table is never part of it."""
    name = pg.name("seal")
    database = pg.migrated(name)
    try:
        with transaction(database) as work:
            work.execute(
                "INSERT INTO audit_events (at, app_name, actor, action, entity, entity_id, details) "
                "VALUES (%s, 'tprm_platform', 'X', 'x.y', 'x', 'B', NULL)",
                [AT],
            )
        with transaction(database) as work:
            _write(work, 2)
            check = journal.verify(work)
            assert check.intact and check.sealed == 2
    finally:
        database.close()
        pg.drop(name)
