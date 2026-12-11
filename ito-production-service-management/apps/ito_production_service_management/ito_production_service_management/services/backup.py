"""Copies of the database, so that it is never lost (the kit owner, 06/10/2026: never delete it, and back it up regularly).

The database is PostgreSQL (lot 80, 25/11/2026), in the schema of ITO Production Service Management; the team of the database backs the
server up on its side. The application keeps its own copies too, as it did of its SQLite file, so that a mistake is
undone without asking anybody. A copy is taken:
- once a day, by the running application (daily()), and at its start;
- before anything that rewrites a lot at once: a load, an undo, a copy from another installation, the database emptied,
  the fictive data put back, a restore;
- by hand, with ito-production-service-management backup.

A copy is every row of every table, the sealed journal with them (services/snapshot.py), read in one transaction (a
consistent picture, even while the application writes), written as compressed JSON in DATA_DIR/backups, then read back
before being kept. Restored, it replaces every row of the database in one transaction: nothing half put back.

A copy is kept for KEEP_DAYS days, and the KEEP_AT_LEAST most recent are kept whatever their age, so that a server
stopped for a long time does not wake up without any.
"""

from __future__ import annotations

import gzip
import json
import logging
import os
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

from bnp_shared import interfaces, postgres
from ito_production_service_management.services import journal, page, snapshot
from ito_production_service_management.settings import Settings

LOG = logging.getLogger("ito_production_service_management.backup")

FOLDER = "backups"
KEEP_DAYS = 30
KEEP_AT_LEAST = 10
DAILY, MANUAL = "daily", "manual"
BEFORE_MIGRATION, BEFORE_DEMO, BEFORE_RESTORE = "before-migration", "before-demo", "before-restore"
BEFORE_LOAD = "before-load"  # before the data of the file of the bank is written for good (lot 4)
BEFORE_COPY = "before-copy"  # services/data_copy.py, before the data of another installation replaces this one's
BEFORE_UNDO = "before-undo"  # before the load of a file is undone
BEFORE_EMPTY = "before-empty"  # before the database is emptied from Data copy (29/10/2026)
BEFORE_RESET = "before-reset"  # before ito-production-service-management reset empties it (lot 80)
REASONS = (DAILY, MANUAL, BEFORE_MIGRATION, BEFORE_DEMO, BEFORE_RESTORE, BEFORE_LOAD, BEFORE_COPY, BEFORE_UNDO, BEFORE_EMPTY, BEFORE_RESET)
NAME = re.compile(r"^ito_production_service_management-(\d{8}-\d{6})-([a-z-]+)\.json\.gz$")
STAMP = "%Y%m%d-%H%M%S"
FORMAT = "ito_production_service_management-backup"
FORMAT_VERSION = 1


class BackupError(Exception):
    """The copy could not be made or read: the message says why."""


@dataclass(frozen=True)
class Copy:
    path: Path
    taken_at: datetime
    reason: str

    @property
    def name(self) -> str:
        return self.path.name

    @property
    def size(self) -> int:
        return self.path.stat().st_size


def folder(settings: Settings) -> Path:
    return Path(settings.data_dir) / FOLDER


def copies(settings: Settings) -> List[Copy]:
    """The copies kept, the most recent first."""
    where = folder(settings)
    if not where.is_dir():
        return []
    found = []
    for path in where.iterdir():
        match = NAME.match(path.name)
        if match and path.is_file():
            found.append(Copy(path, datetime.strptime(match.group(1), STAMP), match.group(2)))
    return sorted(found, key=lambda c: (c.taken_at, c.name), reverse=True)


def _opened(settings: Settings, database: Optional[interfaces.WritableDatabase]) -> tuple[interfaces.WritableDatabase, bool]:
    if database is not None:
        return database, False
    from ito_production_service_management.services.context import build_database

    return build_database(settings), True


def _read(path: Path) -> Dict[str, Any]:
    try:
        with gzip.open(path, "rt", encoding="utf-8") as opened:
            document = json.load(opened)
    except (OSError, ValueError, EOFError) as exc:
        raise BackupError("The copy %s does not read back (%s)." % (path.name, type(exc).__name__)) from exc
    if not isinstance(document, dict) or document.get("format") != FORMAT or not isinstance(document.get("tables"), dict):
        raise BackupError("%s is not a copy of the database of ITO Production Service Management." % path.name)
    return document


def take(
    settings: Settings, reason: str, now: Optional[datetime] = None, database: Optional[interfaces.WritableDatabase] = None
) -> Optional[Copy]:
    """A copy of the database now, read back, then the old ones pruned. None when the database holds nothing yet (a
    first start)."""
    if reason not in REASONS:
        raise BackupError("Unknown reason %r." % reason)
    base, mine = _opened(settings, database)
    try:
        with base.transaction() as work:
            work.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            if not work.read("SELECT to_regclass('psm_people') IS NOT NULL AS found")[0]["found"]:
                return None
            picture = snapshot.read_all(work)
    except interfaces.DatabaseError as exc:
        raise BackupError("The database could not be read for its copy (%s)." % exc) from exc
    finally:
        if mine:
            base.close()
    if not any(picture.values()):
        return None
    moment = (now or datetime.now()).replace(microsecond=0)
    where = folder(settings)
    where.mkdir(parents=True, exist_ok=True)
    target = where / ("ito_production_service_management-%s-%s.json.gz" % (moment.strftime(STAMP), reason))
    while target.exists():  # two copies within the same second (a load right after another): the next second
        moment += timedelta(seconds=1)
        target = where / ("ito_production_service_management-%s-%s.json.gz" % (moment.strftime(STAMP), reason))
    partial = target.with_name(target.name + ".partial")
    document = {
        "format": FORMAT,
        "version": FORMAT_VERSION,
        "taken_at": moment.isoformat(),
        "reason": reason,
        "tables": {p.name: {"columns": list(p.columns), "rows": snapshot.to_text(p, picture[p.name])} for p in snapshot.PARTS},
    }
    try:
        with gzip.open(partial, "wt", encoding="utf-8") as written:
            json.dump(document, written, ensure_ascii=False, separators=(",", ":"))
        held = _read(partial)
        if any(len(held["tables"][p.name]["rows"]) != len(picture[p.name]) for p in snapshot.PARTS):
            raise BackupError("The copy of the database does not read back: nothing kept.")
        partial.replace(target)
    except OSError as exc:
        raise BackupError("The database could not be copied (%s)." % type(exc).__name__) from exc
    finally:
        partial.unlink(missing_ok=True)
    taken = Copy(target, moment, reason)
    LOG.info("Database copied (%s): %s, %d bytes", reason, target.name, taken.size)
    prune(settings, moment)
    return taken


def prune(settings: Settings, now: Optional[datetime] = None) -> List[str]:
    """Removes the copies older than KEEP_DAYS, always keeping the KEEP_AT_LEAST most recent. Only ever copies:
    the database itself is never touched here."""
    limit = (now or datetime.now()) - timedelta(days=KEEP_DAYS)
    removed = []
    for kept in copies(settings)[KEEP_AT_LEAST:]:
        if kept.taken_at < limit:
            kept.path.unlink()
            removed.append(kept.name)
    if removed:
        LOG.info("Old copies of the database removed: %s", ", ".join(removed))
    return removed


def latest(settings: Settings) -> Optional[Copy]:
    found = copies(settings)
    return found[0] if found else None


def daily(settings: Settings, now: Optional[datetime] = None, database: Optional[interfaces.WritableDatabase] = None) -> Optional[Copy]:
    """The copy of the day, if none was taken today yet: called at start and every hour by the application."""
    moment = now or datetime.now()
    last = latest(settings)
    if last is not None and last.taken_at.date() == moment.date():
        return None
    return take(settings, DAILY, moment, database)


def find(settings: Settings, name: str) -> Copy:
    for kept in copies(settings):
        if kept.name == name:
            return kept
    raise BackupError("No copy named %s in %s." % (name, folder(settings)))


def restore(settings: Settings, name: str, now: Optional[datetime] = None, database: Optional[interfaces.WritableDatabase] = None) -> Copy:
    """Puts a copy back in place of the database, every row in one transaction. The database as it is goes first into a
    copy of its own (before-restore), so that a restore is itself undone by another. Gives that copy."""
    chosen = find(settings, name)
    document = _read(chosen.path)
    base, mine = _opened(settings, database)
    try:
        before = take(settings, BEFORE_RESTORE, now, base)
        if before is None:
            raise BackupError("The database as it is could not be copied first: nothing restored.")
        picture = {}
        for part in snapshot.PARTS:
            held = document["tables"].get(part.name) or {"columns": list(part.columns), "rows": []}
            if list(held["columns"]) != list(part.columns):
                raise BackupError("The copy %s was taken by another version of the database: nothing restored." % name)
            picture[part.name] = snapshot.from_text(part, held["rows"])

        def put_back() -> None:
            # the check of the journal of the application reads audit_events, then writes psm_settings: run beside the
            # TRUNCATE (which holds psm_settings and waits for audit_events), PostgreSQL gave up one of the two (deadlock,
            # pipeline of the bank, 09/12/2026). CHECKING keeps the round of this process away; retried() plays the
            # restore again when another process crossed it (bnp-shared 0.40.0): rolled back whole, it starts afresh.
            with journal.CHECKING, base.transaction() as work:
                snapshot.write_all(work, picture)

        try:
            postgres.retried(put_back)
        except interfaces.DatabaseError as exc:
            raise BackupError("The copy could not be put back (%s): the database as it was is in %s." % (exc, before.name)) from exc
    finally:
        if mine:
            base.close()
    page.forget()  # lot 83: what the pages kept was read in the database replaced
    LOG.warning("Database restored from %s; the one replaced is kept in %s", name, before.name)
    return before


def runs_as_root() -> bool:
    """Root, on a server: what it creates (the technical journal) the application could not open. The workstation
    (Windows) never is."""
    return getattr(os, "geteuid", lambda: 1)() == 0


def describe(kept: Copy) -> str:
    return "%s  %s  %-16s  %d KB" % (kept.name, kept.taken_at.strftime("%d/%m/%Y %H:%M"), kept.reason, max(1, kept.size // 1024))
