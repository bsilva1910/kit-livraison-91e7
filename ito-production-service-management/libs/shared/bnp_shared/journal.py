"""The audit journal: who did what, when, kept forever and sealed.

Every event lands in the shared table audit_events (column app_name), and carries the fingerprint of the previous event
of the same application in the application's seal table: changing, deleting or inserting an event afterwards breaks
the chain, and verify() says where. The application declares its seal table with SealMixin, keeping its own name:

    class JournalSeal(SealMixin, Base):
        __tablename__ = "tp_journal_seals"

    JOURNAL = Journal("tprm_platform", JournalSeal, lock_key=720002, labels={"source.synced": "Source loaded"})

An application on the contract alone (PostgreSQL) uses sql_journal.AuditLog: the same table, the same seals.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any, List, Mapping, Optional

GENESIS = "0" * 64
PAGE = 50
VERIFIED_PACKET = 5_000  # the seals and their events verify() reads at a time, in both journals
WRITTEN_PACKET = 1_000  # the events record_many() writes in one statement


@dataclass(frozen=True)
class Entry:
    """One event to write with record_many(): what record() takes, as one value."""

    at: datetime
    actor: str
    action: str
    entity: str
    entity_id: object
    details: Optional[Mapping[str, Any]] = None

    def details_text(self) -> Optional[str]:
        return json.dumps(dict(self.details), ensure_ascii=False, default=str) if self.details else None


@dataclass(frozen=True)
class ChainCheck:
    intact: bool
    sealed: int
    broken_at: Optional[int]
    reason: str


@dataclass(frozen=True)
class EventPage:
    events: List[AuditEvent]
    total: int
    page: int
    pages: int
    kind: str


def _canonical(event: Any) -> str:  # an AuditEvent, or the Event of sql_journal: the same seals
    return json.dumps(
        [event.id, event.at.isoformat(), event.app_name, event.actor, event.action, event.entity, event.entity_id, event.details or ""],
        ensure_ascii=True,
        separators=(",", ":"),
    )


def _fingerprint(prev: str, event: Any) -> str:
    return hashlib.sha256((prev + _canonical(event)).encode("utf-8")).hexdigest()


# END


# 0.20.0: the parts on SQLAlchemy live in journal_orm.py and are loaded only when an application asks for them, so
# that an application on the contract alone (sql_journal) runs without SQLAlchemy. Every import of before still works.
_ORM = (
    "AuditEvent",
    "SealMixin",
    "Journal",
)

if TYPE_CHECKING:
    from bnp_shared.journal_orm import AuditEvent, Journal, SealMixin  # noqa: F401


def __getattr__(name: str) -> Any:
    """The parts on SQLAlchemy, imported the first time an application asks for one of them (bnp_shared.journal_orm)."""
    if name in _ORM:
        from bnp_shared import journal_orm

        return getattr(journal_orm, name)
    raise AttributeError("module %r has no attribute %r" % (__name__, name))
