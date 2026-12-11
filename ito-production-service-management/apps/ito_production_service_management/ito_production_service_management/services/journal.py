"""The audit trail: who changed what, when, from which value to which value.

A closed month must be provable, and a figure that surprises somebody must be traceable back to the person who wrote it.
Every write of the application passes through here.

The events land in the table audit_events of bnp-shared (column app_name), like the other applications of the kit, and
are sealed (psm_journal_seals, as in GovCo): each one carries the fingerprint of the previous one, so that a line changed,
deleted or slipped in afterwards shows on the audit screen.
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from datetime import datetime
from typing import Any, List, Mapping, Optional, Sequence

from bnp_shared.journal import ChainCheck
from bnp_shared.sql_access import Reader
from bnp_shared.sql_journal import COLUMNS, AuditLog, Event
from ito_production_service_management.models import SEALS_TABLE, SETTINGS, Setting
from ito_production_service_management.services.context import APP_NAME, ServiceContext, Work

PAGE = 100
JOURNAL = AuditLog(APP_NAME, SEALS_TABLE, lock_key=720020)  # its own key: never waits on the journal of another application
ENTITIES = ("person", "session", "database", "journal", "logs", "file")
CHECK_KEY = "journal.check"  # psm_settings: the last check of the chain, as the Audit screen shows it
# One check at a time, from the check to its commit (20/11/2026): the round of the start and « Check now » of the Audit
# screen both write the result under CHECK_KEY; run together on a database that had none yet, both inserted the line and
# the person read an unexpected error (UNIQUE constraint on psm_settings.key). One worker serves the application.
CHECKING = threading.Lock()
BY_APPLICATION = "application"  # who ran the check of the hour


def record(
    session: Work, *, at: datetime, actor: str, action: str, entity: str, entity_id: str, details: Optional[Mapping[str, Any]] = None
) -> Event:
    """One event of the journal, sealed, in the transaction of the work: given back (its id, for a load that leans on it)."""
    return JOURNAL.record(session, at=at, actor=actor, action=action, entity=entity, entity_id=entity_id, details=details)


def write(
    session: Work, ctx: ServiceContext, actor: str, action: str, entity: str, entity_id: str, details: Optional[Mapping[str, Any]] = None
) -> None:
    """record, at the time of the clock: what the services of the V2 call after each write."""
    record(session, at=ctx.clock.now(), actor=actor, action=action, entity=entity, entity_id=entity_id, details=details)


def verify(session: Reader) -> ChainCheck:
    """Recomputes the whole chain: intact, or the first event where it breaks and why."""
    return JOURNAL.verify(session)


@dataclass(frozen=True)
class Checked:
    """The last check of the chain, kept in psm_settings (review of 15/10/2026: the Audit screen recomputed the whole
    chain at every opening, which grows with every arrival on the workstation). The application checks every hour
    (app.py), the administrator whenever he asks (Check now)."""

    intact: bool
    sealed: int
    broken_at: Optional[int]
    reason: str
    at: datetime
    by: str


def check(session: Work, now: datetime, by: str = BY_APPLICATION) -> Checked:
    """Verifies the chain and keeps the result; the caller commits, and holds CHECKING from this call to its commit."""
    found = verify(session)
    value = json.dumps({"intact": found.intact, "sealed": found.sealed, "broken_at": found.broken_at, "reason": found.reason})
    SETTINGS.save(session, Setting(key=CHECK_KEY, value=value, updated_at=now, updated_by=by))
    return Checked(found.intact, found.sealed, found.broken_at, found.reason, now, by)


def record_check(session: Work, ctx: ServiceContext, actor: str) -> Checked:
    """Check now, on the Audit screen: the check, and its line in the journal (the chain then goes on from it)."""
    found = check(session, ctx.clock.now(), by=actor)
    record(
        session,
        at=ctx.clock.now(),
        actor=actor,
        action="journal.check",
        entity="journal",
        entity_id=APP_NAME,
        details={"intact": found.intact, "sealed": found.sealed, "reason": found.reason or None},
    )
    return found


def last_check(session: Reader) -> Optional[Checked]:
    """What the last check said, or None when none has run yet."""
    row = SETTINGS.get(session, CHECK_KEY)
    if row is None or row.updated_at is None:
        return None
    try:
        held = json.loads(row.value or "{}")
    except ValueError:
        return None
    return Checked(
        bool(held.get("intact")),
        int(held.get("sealed") or 0),
        held.get("broken_at"),
        str(held.get("reason") or ""),
        row.updated_at,
        row.updated_by or BY_APPLICATION,
    )


@dataclass(frozen=True)
class Entry:
    at: datetime
    actor: str
    action: str
    entity: str
    entity_id: str
    details: Mapping[str, Any]

    @property
    def on_behalf_of(self) -> str:
        """Filled in when somebody wrote on a line that was not theirs: the BPE writing for a team."""
        return str(self.details.get("on_behalf_of") or "")

    @property
    def extra(self) -> str:
        """Everything else worth reading on the line: the reason given, the phase, who it was done for.

        When the change itself is already the whole record, there is nothing to add and this stays empty rather
        than saying the same thing twice.
        """
        if self.details.get("before") is None and self.details.get("after") is None:
            return ""
        pieces = []
        for key in ("justification", "reason"):
            if self.details.get(key):
                pieces.append("reason: %s" % self.details[key])
        if self.on_behalf_of:
            pieces.append("on behalf of %s" % self.on_behalf_of)
        for key in ("phase", "scope", "period", "mode", "kind", "recipients", "lines", "computed", "cleared"):
            if self.details.get(key) is not None:
                pieces.append("%s: %s" % (key, self.details[key]))
        return " - ".join(pieces)

    @property
    def change(self) -> str:
        """The line the auditor reads: what the value was, what it became."""
        before, after = self.details.get("before"), self.details.get("after")
        if before is None and after is None:
            return ", ".join("%s: %s" % (k, v) for k, v in sorted(self.details.items())) or "-"
        return "%s -> %s" % ("(empty)" if before in (None, "") else before, "(empty)" if after in (None, "") else after)


def actions(session: Reader) -> List[str]:
    """Every kind of event already recorded: the list the filter of the screen offers."""
    return sorted(r["action"] for r in session.read("SELECT DISTINCT action FROM audit_events WHERE app_name = %s", [APP_NAME]))


def emptied_at(session: Reader) -> Optional[datetime]:
    """When the database was last emptied (Data copy): the journal, sealed, is kept, but what it says of the data before
    is no longer data (consigne du 05/11/2026: the moves of a test do not come back with the files loaded again)."""
    found = session.read(
        "SELECT at FROM audit_events WHERE app_name = %s AND action = 'database.empty' ORDER BY at DESC LIMIT 1", [APP_NAME]
    )
    return found[0]["at"] if found else None


def _like(text: str) -> str:
    """A text searched anywhere in a column, its % and _ taken as they are."""
    return "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def read(
    session: Reader,
    *,
    entity: str = "",
    entity_id: str = "",
    actor: str = "",
    action: str = "",
    period: str = "",
    limit: int = PAGE,
    actions: Sequence[str] = (),
    excluded: Sequence[str] = (),
    after: Optional[datetime] = None,
) -> List[Entry]:
    """The most recent events first, narrowed by what the screen asks for: one action, a set of them (a topic of the
    Audit), or everything but some (the automatic lines), in the query itself (15/10/2026)."""
    where: List[str] = ["app_name = %s"]
    params: List[Any] = [APP_NAME]
    if entity:
        where.append("entity = %s")
        params.append(entity)
    if entity_id:
        where.append("entity_id ILIKE %s")
        params.append(_like(entity_id.strip()))
    if actor:
        where.append("actor = %s")
        params.append(actor)
    if action:
        where.append("action = %s")
        params.append(action)
    if actions:
        where.append("action = ANY(%s)")
        params.append(list(actions))
    if excluded:
        where.append("NOT (action = ANY(%s))")
        params.append(list(excluded))
    if after is not None:
        where.append("at > %s")
        params.append(after)
    if period:
        where.append("(entity_id ILIKE %s OR details ILIKE %s)")
        params += [_like(period), _like(period)]
    rows = session.read(
        "SELECT %s FROM audit_events WHERE %s ORDER BY at DESC, id DESC LIMIT %d" % (COLUMNS, " AND ".join(where), int(limit)),  # noqa: S608 (the conditions are written here, their values in params)
        params,
    )
    events = [Event(**r) for r in rows]
    return [Entry(e.at, e.actor, e.action, e.entity, e.entity_id, e.details_dict()) for e in events]
