"""The audit journal over SQLAlchemy (bnp_shared.journal explains it): the table audit_events, the mixin of the seal
table of an application and Journal over a Session. Imported only through journal (journal.AuditEvent, journal.Journal):
an application on the contract alone never loads it."""

from __future__ import annotations

import json
from datetime import datetime
from types import SimpleNamespace
from typing import Any, Dict, List, Mapping, Optional, Sequence

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, func, insert, select, text
from sqlalchemy.orm import Mapped, Session, mapped_column

from bnp_shared.db import Base
from bnp_shared.journal import GENESIS, PAGE, VERIFIED_PACKET, WRITTEN_PACKET, ChainCheck, Entry, EventPage, _fingerprint


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime, index=True)
    app_name: Mapped[str] = mapped_column(String(40), index=True)
    actor: Mapped[str] = mapped_column(String(40), index=True)
    action: Mapped[str] = mapped_column(String(60), index=True)
    entity: Mapped[str] = mapped_column(String(40))
    entity_id: Mapped[str] = mapped_column(String(60), index=True)
    details: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    def details_dict(self) -> Dict[str, Any]:
        return json.loads(self.details) if self.details else {}


class SealMixin:
    """One link of the chain of fingerprints; the table name is the application's (__tablename__)."""

    event_id: Mapped[int] = mapped_column(ForeignKey("audit_events.id"), primary_key=True)
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64))


class Journal:
    """The journal of one application: writes, seals, checks and pages its events."""

    def __init__(
        self,
        app_name: str,
        seal_model: Any,
        lock_key: int,
        labels: Optional[Mapping[str, str]] = None,
        kinds: Optional[Mapping[str, str]] = None,
    ) -> None:
        self.app_name = app_name
        self.seal = seal_model
        self.lock_key = lock_key  # PostgreSQL advisory lock that serialises the writers of this journal
        self.labels = dict(labels or {})
        self.kinds = dict(kinds or {})  # first part of an action ("auth" of auth.signed_in) -> label of the filter

    def _serialise(self, session: Session) -> None:
        """One writer at a time until its transaction ends: without it, two requests close in time on PostgreSQL both
        read the same last fingerprint and the chain forks. (SQLite already serialises the writers.)"""
        if session.get_bind().dialect.name == "postgresql":
            session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": self.lock_key})

    def record(
        self,
        session: Session,
        *,
        at: datetime,
        actor: str,
        action: str,
        entity: str,
        entity_id: object,
        details: Optional[Mapping[str, Any]] = None,
    ) -> AuditEvent:
        self._serialise(session)  # before the event gets its number, so that numbers and fingerprints follow one order
        event = AuditEvent(
            at=at,
            app_name=self.app_name,
            actor=actor,
            action=action,
            entity=entity,
            entity_id=str(entity_id),
            details=json.dumps(dict(details), ensure_ascii=False, default=str) if details else None,
        )
        session.add(event)
        session.flush()
        last = session.scalars(select(self.seal).order_by(self.seal.event_id.desc()).limit(1)).first()
        prev = last.hash if last is not None else GENESIS
        session.add(self.seal(event_id=event.id, prev_hash=prev, hash=_fingerprint(prev, event)))
        session.flush()
        return event

    def record_many(self, session: Session, entries: Sequence[Entry]) -> List[int]:
        """Many events at once, sealed one after the other, in the transaction of the session: the lock taken once, the
        last seal read once, the events written WRITTEN_PACKET at a time and the seals in one go (0.26.0: e2e-mapping
        wrote one event per object of an Apply, 3 statements each, 30 000 for 10 000 objects). The same chain as
        record() called for each, in the order of their numbers. Gives the numbers of the events, in that order."""
        if not entries:
            return []
        self._serialise(session)
        session.flush()  # what the session holds is written first: its seals come before these
        last = session.scalars(select(self.seal.hash).order_by(self.seal.event_id.desc()).limit(1)).first()
        prev = last if last is not None else GENESIS
        event = AuditEvent
        columns = (event.id, event.at, event.app_name, event.actor, event.action, event.entity, event.entity_id, event.details)
        written: List[Any] = []
        for start in range(0, len(entries), WRITTEN_PACKET):
            rows = [
                {
                    "at": e.at,
                    "app_name": self.app_name,
                    "actor": e.actor,
                    "action": e.action,
                    "entity": e.entity,
                    "entity_id": str(e.entity_id),
                    "details": e.details_text(),
                }
                for e in entries[start : start + WRITTEN_PACKET]
            ]
            written += session.execute(insert(event).values(rows).returning(*columns)).all()
        seals: List[Dict[str, Any]] = []
        for row in sorted(written, key=lambda r: int(r.id)):  # the chain follows the numbers, as verify() reads it
            done = _fingerprint(prev, row)
            seals.append({"event_id": int(row.id), "prev_hash": prev, "hash": done})
            prev = done
        session.execute(insert(self.seal), seals)
        return [int(s["event_id"]) for s in seals]

    def verify(self, session: Session) -> ChainCheck:
        """Recomputes the whole chain: a changed, deleted or inserted event breaks it at that event. Read in the order
        of the seals, VERIFIED_PACKET at a time, each seal with its event, as plain rows: never the whole journal in
        memory (0.26.0, as sql_journal since 0.25.0: every event and every seal were loaded as objects)."""
        prev, count, after = GENESIS, 0, -1
        seal, event = self.seal, AuditEvent
        fields = (event.id, event.at, event.app_name, event.actor, event.action, event.entity, event.entity_id, event.details)
        while True:
            found = session.execute(
                select(seal.event_id, seal.prev_hash, seal.hash, *fields)
                .select_from(seal)
                .outerjoin(event, (event.id == seal.event_id) & (event.app_name == self.app_name))
                .where(seal.event_id > after)
                .order_by(seal.event_id)
                .limit(VERIFIED_PACKET)
            ).all()
            for row in found:
                values = row._mapping
                number = int(values["event_id"])
                if values["id"] is None:
                    return ChainCheck(False, count, number, "event %d deleted" % number)
                if values["prev_hash"] != prev:
                    return ChainCheck(False, count, number, "chain interrupted before event %d" % number)
                kept = SimpleNamespace(**{column.key: values[column.key] for column in fields})
                if _fingerprint(prev, kept) != values["hash"]:
                    return ChainCheck(False, count, number, "event %d changed after it was written" % number)
                prev = values["hash"]
                count += 1
            if len(found) < VERIFIED_PACKET:
                return ChainCheck(True, count, None, "")
            after = int(found[-1]._mapping["event_id"])

    def events(self, session: Session, kind: str = "", page: int = 1) -> EventPage:
        """The events, newest first, optionally one kind (the first part of the action)."""
        statement = select(AuditEvent).where(AuditEvent.app_name == self.app_name)
        kind = kind if kind in self.kinds else ""
        if kind:
            statement = statement.where(AuditEvent.action.like(kind + ".%"))
        total = session.scalar(select(func.count()).select_from(statement.subquery())) or 0
        pages = max(1, -(-total // PAGE))
        page = min(max(1, page), pages)
        rows = list(session.scalars(statement.order_by(AuditEvent.id.desc()).offset((page - 1) * PAGE).limit(PAGE)))
        return EventPage(rows, total, page, pages, kind)

    def label_of(self, action: str) -> str:
        return self.labels.get(action, action)
