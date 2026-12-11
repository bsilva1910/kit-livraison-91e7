"""Copies of the database (as in GovCo: never delete it, and back it up regularly). Since lot 80 (25/11/2026) the database
is PostgreSQL: a copy is every row of every table, the sealed journal with them, as compressed JSON in DATA_DIR/backups."""

from __future__ import annotations

import gzip
import json
import os
import subprocess  # noqa: S404  the start script of the server image, run as the server runs it
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from ito_production_service_management import diagnostics
from ito_production_service_management.models import PEOPLE
from ito_production_service_management.services import backup, journal, snapshot
from tests import pg

ROOT = Path(__file__).resolve().parents[2]
NOON = datetime(2026, 10, 6, 12, 0, 0)


def people(path: Path) -> list:
    with gzip.open(path, "rt", encoding="utf-8") as opened:
        document = json.load(opened)
    part = document["tables"]["psm_people"]
    return sorted(row[part["columns"].index("login")] for row in part["rows"])


@pytest.mark.exigence("EX-031")
def test_a_copy_is_taken_once_a_day_checked_and_readable(settings, seeded):
    first = backup.daily(settings, NOON)
    assert first is not None and first.reason == backup.DAILY and first.path.parent.name == "backups"
    assert "BPE-LEAD" in people(first.path)
    assert backup.daily(settings, NOON + timedelta(hours=5)) is None  # the day already has its copy
    assert backup.daily(settings, NOON + timedelta(days=1)) is not None
    assert [c.reason for c in backup.copies(settings)] == [backup.DAILY, backup.DAILY]
    assert not list(first.path.parent.glob("*.partial*"))


@pytest.mark.exigence("EX-031")
def test_old_copies_go_after_thirty_days_but_the_ten_last_always_stay(settings, seeded):
    start = NOON - timedelta(days=60)
    for day in range(15):  # a server stopped for a long time: fifteen copies, all of them two months old
        backup.take(settings, backup.DAILY, start + timedelta(days=day))
    assert len(backup.copies(settings)) == 15  # within thirty days of one another: none goes
    backup.take(settings, backup.MANUAL, NOON)
    kept = backup.copies(settings)
    assert len(kept) == backup.KEEP_AT_LEAST  # the old ones went, but the ten last stay whatever their age
    assert kept[0].taken_at == NOON and kept[-1].taken_at == start + timedelta(days=6)


def test_nothing_is_copied_from_a_database_that_holds_nothing(settings, session):
    assert backup.take(settings, backup.MANUAL) is None  # every table, nothing in them
    assert backup.copies(settings) == []
    with pytest.raises(backup.BackupError, match="Unknown reason"):
        backup.take(settings, "whenever")


def test_a_copy_that_does_not_read_back_is_not_kept(settings, seeded, monkeypatch):
    monkeypatch.setattr(backup, "_read", lambda path: {"tables": {}})
    with pytest.raises(KeyError):
        backup.take(settings, backup.MANUAL, NOON)
    assert backup.copies(settings) == [] and not list(backup.folder(settings).glob("*.partial"))


@pytest.mark.exigence("EX-031")
def test_a_copy_is_put_back_after_the_database_as_it_is_was_copied(settings, seeded, ctx):
    journal.write(seeded, ctx, "BPE-LEAD", "notice.seen", "notice", "1", {"text": "before the copy"})
    seeded.commit()
    whole = snapshot.read_all(seeded)
    taken = backup.take(settings, backup.MANUAL, NOON)
    person = PEOPLE.get(seeded, "SO-HOSTING")
    person.name = "Changed by mistake"
    PEOPLE.update(seeded, person, "name")
    seeded.commit()
    before = backup.restore(settings, taken.name, NOON + timedelta(minutes=1), database=ctx.database)
    assert before.reason == backup.BEFORE_RESTORE
    seeded.commit()
    assert PEOPLE.get(seeded, "SO-HOSTING").name == "Thomas BERNARD"
    assert snapshot.read_all(seeded) == whole  # every row as it was, the journal with them
    assert journal.verify(seeded).intact
    with pytest.raises(backup.BackupError, match="No copy named"):
        backup.restore(settings, "ito_production_service_management-20990101-000000-manual.json.gz")


def test_a_broken_copy_is_never_put_back(settings, seeded):
    taken = backup.take(settings, backup.MANUAL, NOON)
    taken.path.write_bytes(b"not a copy")
    with pytest.raises(backup.BackupError, match="does not read back"):
        backup.restore(settings, taken.name)
    seeded.commit()
    assert PEOPLE.get(seeded, "BPE-LEAD") is not None


def test_a_copy_of_another_version_of_the_database_is_never_put_back(settings, seeded):
    taken = backup.take(settings, backup.MANUAL, NOON)
    with gzip.open(taken.path, "rt", encoding="utf-8") as opened:
        document = json.load(opened)
    document["tables"]["psm_people"]["columns"].append("later")
    with gzip.open(taken.path, "wt", encoding="utf-8") as written:
        json.dump(document, written)
    with pytest.raises(backup.BackupError, match="another version"):
        backup.restore(settings, taken.name)


@pytest.mark.exigence("EX-032")
def test_the_check_says_how_old_the_last_copy_is(settings, seeded):
    assert diagnostics.backups(settings).state == diagnostics.WARN  # none yet
    backup.take(settings, backup.MANUAL, NOON)
    fresh = diagnostics.backups(settings, NOON + timedelta(hours=3))
    assert fresh.state == diagnostics.OK and "1 kept" in fresh.detail and "06/10/2026 12:00 (manual)" in fresh.detail
    assert diagnostics.backups(settings, NOON + timedelta(days=3)).state == diagnostics.WARN


@pytest.mark.exigence("EX-036")
@pytest.mark.skipif(os.access("/app", os.W_OK), reason="a machine with a writable /app/data is not the case tried here")
def test_in_production_the_image_refuses_to_start_without_a_volume_for_the_data():
    script = ROOT / "deploy" / "docker" / "entrypoint.sh"
    env = dict(os.environ, ENVIRONMENT="PROD")
    answer = subprocess.run(["/bin/sh", str(script), "check"], env=env, capture_output=True, text=True, timeout=30)  # noqa: S603
    assert answer.returncode == 1 and "monter un volume persistant" in answer.stderr


@pytest.mark.exigence("EX-031")
def test_the_running_application_takes_the_copy_of_the_day(settings, client):
    assert client.get("/health").status_code == 200
    for _ in range(200):  # the copy is made beside the requests, in a thread of its own
        if backup.copies(settings):
            break
        time.sleep(0.02)
    assert [c.reason for c in backup.copies(settings)] == [backup.DAILY]


def test_two_copies_within_the_same_second_are_two_copies(settings, seeded):
    first = backup.take(settings, backup.BEFORE_LOAD, NOON)
    second = backup.take(settings, backup.BEFORE_LOAD, NOON)
    assert first.name != second.name and len(backup.copies(settings)) == 2


def test_a_shell_stays_possible_to_look_at_the_volume():
    script = ROOT / "deploy" / "docker" / "entrypoint.sh"
    env = dict(os.environ, ENVIRONMENT="DEV", UNDER_RESCUE="1")
    shell = subprocess.run(["/bin/sh", str(script), "sh", "-c", "echo open"], env=env, capture_output=True, text=True, timeout=30)  # noqa: S603
    assert shell.stdout.strip() == "open"


def test_the_copy_names_every_table_of_the_schema(settings, seeded):
    """Nothing of the database left out of its copy: every table of migrations/0001_initial.sql is in it."""
    taken = backup.take(settings, backup.MANUAL, NOON)
    with gzip.open(taken.path, "rt", encoding="utf-8") as opened:
        held = set(json.load(opened)["tables"])
    found = {r["table_name"] for r in seeded.read("SELECT table_name FROM information_schema.tables WHERE table_schema = %s", [pg.SCHEMA])}
    assert held == found - {"schema_migrations"}


def test_a_restore_crossed_by_another_transaction_is_played_again(settings, seeded, ctx, caplog):
    """Pipeline of the bank, 09/12/2026: the check of the journal of the application (it reads audit_events, then writes
    psm_settings) ran beside a restore, whose TRUNCATE held psm_settings and waited for audit_events; PostgreSQL gave up the
    restore (deadlock detected). Played here with a real crossing: the restore is played again and puts the copy back."""
    import threading

    taken = backup.take(settings, backup.MANUAL, NOON)
    person = PEOPLE.get(seeded, "SO-HOSTING")
    person.name = "Changed by mistake"
    PEOPLE.update(seeded, person, "name")
    seeded.commit()
    has_read, go = threading.Event(), threading.Event()
    failed: list = []

    def check_of_the_journal() -> None:
        try:
            with ctx.database.transaction() as work:
                work.read("SELECT count(*) AS n FROM audit_events")
                has_read.set()
                go.wait(10)
                work.execute("UPDATE psm_settings SET value = value WHERE key = %s", ["nothing"])
        except Exception as exc:  # noqa: BLE001  the database may give this one up instead: said below
            failed.append(exc)

    beside = threading.Thread(target=check_of_the_journal)
    beside.start()
    assert has_read.wait(10)
    restoring = threading.Thread(target=lambda: failed.append(backup.restore(settings, taken.name, NOON, database=ctx.database)))
    with caplog.at_level("WARNING", logger="bnp_shared.postgres"):
        restoring.start()
        time.sleep(0.5)  # the TRUNCATE now holds psm_settings and waits for audit_events
        go.set()
        beside.join(20)
        restoring.join(20)
    restored = [r for r in failed if isinstance(r, backup.Copy)]
    assert len(restored) == 1, failed  # the restore went through, whichever of the two PostgreSQL gave up
    seeded.commit()
    assert PEOPLE.get(seeded, "SO-HOSTING").name == "Thomas BERNARD"
    assert len(failed) == 1 or "played again" in caplog.text
