"""The audit journal through the contract (interfaces): who did what, when, kept forever and sealed, for an application
whose database is reached by the library of the bank (18/11/2026). The same rules and the same seals as
journal.Journal, which stays for the applications on SQLAlchemy: a journal copied from one to the other keeps its chain
(the fingerprint of an event is computed the same way, from the same fields).

Every event of the application lands in its audit_events (in its own schema, so no column says which application
wrote it: app_name is still written, so that an event read anywhere says where it comes from), and carries the
fingerprint of the previous one in its seal table: changing, deleting or inserting an event afterwards breaks the
chain, and verify() says where. The writers of one journal take turns (a lock of the transaction), so that two
requests close in time never fork the chain.

    JOURNAL = sql_journal.AuditLog("bnp_data_app", seals="bd_journal_seals", lock_key=720009, labels={...})
    with database.transaction() as work:
        JOURNAL.record(work, at=clock.now(), actor=user.login, action="source.loaded", entity="source", entity_id=12)
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, List, Mapping, Optional, Sequence

from bnp_shared import interfaces
from bnp_shared.journal import GENESIS, PAGE, VERIFIED_PACKET, WRITTEN_PACKET, ChainCheck, Entry, _fingerprint
from bnp_shared.postgres import quoted
from bnp_shared.sql_access import Reader


@dataclass(frozen=True)
class Event:
    id: int
    at: datetime
    app_name: str
    actor: str
    action: str
    entity: str
    entity_id: str
    details: Optional[str]

    def details_dict(self) -> Dict[str, Any]:
        return json.loads(self.details) if self.details else {}


@dataclass(frozen=True)
class EventPage:
    events: List[Event]
    total: int
    page: int
    pages: int
    kind: str


COLUMNS = "id, at, app_name, actor, action, entity, entity_id, details"
__all__ = ["VERIFIED_PACKET", "AuditLog", "Entry", "Event", "EventPage"]


class AuditLog:
    """The journal of one application: writes, seals, checks and pages its events."""

    def __init__(
        self,
        app_name: str,
        seals: str,
        lock_key: int,
        labels: Optional[Mapping[str, str]] = None,
        kinds: Optional[Mapping[str, str]] = None,
        events: str = "audit_events",
    ) -> None:
        self.app_name = app_name
        self.seals, self.table = quoted(seals), quoted(events)
        self._seals_name = seals  # as given: what load() quotes itself
        self._index = quoted(events.split(".")[-1] + "_action", 1)
        self.lock_key = lock_key  # the lock of the transaction that serialises the writers of this journal
        self.labels = dict(labels or {})
        self.kinds = dict(kinds or {})  # first part of an action ("auth" of auth.signed_in) -> label of the filter

    def ddl(self) -> str:
        """The statements that create the two tables, for the first migration of the application."""
        return (
            "CREATE TABLE %(e)s (\n    id bigserial PRIMARY KEY,\n    at timestamp NOT NULL,\n"
            "    app_name varchar(40) NOT NULL,\n    actor varchar(40) NOT NULL,\n    action varchar(60) NOT NULL,\n"
            "    entity varchar(40) NOT NULL,\n    entity_id varchar(60) NOT NULL,\n    details text);\n"
            "CREATE INDEX %(i)s ON %(e)s (action);\n"
            "CREATE TABLE %(s)s (\n    event_id bigint PRIMARY KEY REFERENCES %(e)s (id),\n"
            "    prev_hash char(64) NOT NULL,\n    hash char(64) NOT NULL);\n" % {"e": self.table, "s": self.seals, "i": self._index}
        )

    def record(
        self,
        work: interfaces.Writes,
        *,
        at: datetime,
        actor: str,
        action: str,
        entity: str,
        entity_id: object,
        details: Optional[Mapping[str, Any]] = None,
    ) -> Event:
        """One event, sealed after the last one, in the transaction of the work (written with it, or not at all).

        The lock that orders the writers of the journal is held until the transaction ends: record the event at the end
        of a long transaction (a load), so that the other writers of the journal do not wait for all of it. The event
        and the last seal come back from one statement, sent after the lock (0.26.0, P9: one round trip less); never in
        the statement that takes the lock, whose view of the seals would be the one from before the wait."""
        work.execute("SELECT pg_advisory_xact_lock(%s)", [self.lock_key])  # before the number: one order for both
        text = json.dumps(dict(details), ensure_ascii=False, default=str) if details else None
        row = work.read(
            "INSERT INTO %s (at, app_name, actor, action, entity, entity_id, details) "
            "VALUES (%%s, %%s, %%s, %%s, %%s, %%s, %%s) RETURNING %s, "
            "(SELECT hash FROM %s ORDER BY event_id DESC LIMIT 1) AS last_seal" % (self.table, COLUMNS, self.seals),
            [at, self.app_name, actor, action, entity, str(entity_id), text],
        )[0]
        last = row.pop("last_seal")
        event = Event(**row)  # as the database keeps it: the fingerprint is the one verify() will compute
        prev = last.strip() if last else GENESIS
        work.execute(
            "INSERT INTO %s (event_id, prev_hash, hash) VALUES (%%s, %%s, %%s)" % self.seals, [event.id, prev, _fingerprint(prev, event)]
        )
        return event

    def record_many(self, work: interfaces.Writes, entries: Sequence[Entry]) -> List[Event]:
        """Many events at once, sealed one after the other, in the transaction of the work: the lock taken once, the
        last seal read once, the events written WRITTEN_PACKET at a time, the seals in one COPY (0.26.0). The same chain
        as record() called for each, in the order of their numbers; gives the events in that order."""
        if not entries:
            return []
        work.execute("SELECT pg_advisory_xact_lock(%s)", [self.lock_key])
        last = work.read("SELECT hash FROM %s ORDER BY event_id DESC LIMIT 1" % self.seals)  # after the lock: its view
        prev = last[0]["hash"].strip() if last else GENESIS
        written: List[Event] = []
        for start in range(0, len(entries), WRITTEN_PACKET):
            packet = entries[start : start + WRITTEN_PACKET]
            values: List[Any] = []
            for e in packet:
                values += [e.at, self.app_name, e.actor, e.action, e.entity, str(e.entity_id), e.details_text()]
            rows = work.read(
                "INSERT INTO %s (at, app_name, actor, action, entity, entity_id, details) VALUES %s RETURNING %s"
                % (self.table, ", ".join(["(%s, %s, %s, %s, %s, %s, %s)"] * len(packet)), COLUMNS),
                values,
            )
            written += [Event(**row) for row in rows]
        written.sort(key=lambda event: event.id)  # the chain follows the numbers, as verify() reads it
        seals = []
        for event in written:
            done = _fingerprint(prev, event)
            seals.append((event.id, prev, done))
            prev = done
        work.load(self._seals_name, ["event_id", "prev_hash", "hash"], seals)
        return written

    def verify(self, reader: Reader) -> ChainCheck:
        """Recomputes the whole chain: a changed, deleted or inserted event breaks it at that event. Read in the order
        of the seals, VERIFIED_PACKET at a time, each seal with its event: never the whole journal in memory (0.25.0;
        the page of the audit of Data loaded every event at each display)."""
        prev, count, after = GENESIS, 0, -1
        columns = ", ".join("e.%s" % c.strip() for c in COLUMNS.split(","))
        while True:
            found = reader.read(
                "SELECT s.event_id, s.prev_hash, s.hash, %s FROM %s s LEFT JOIN %s e ON e.id = s.event_id AND e.app_name = %%s "
                "WHERE s.event_id > %%s ORDER BY s.event_id LIMIT %d" % (columns, self.seals, self.table, VERIFIED_PACKET),
                [self.app_name, after],
            )
            for row in found:
                number = int(row["event_id"])
                if row["id"] is None:
                    return ChainCheck(False, count, number, "event %d deleted" % number)
                if row["prev_hash"].strip() != prev:
                    return ChainCheck(False, count, number, "chain interrupted before event %d" % number)
                event = Event(**{c.strip(): row[c.strip()] for c in COLUMNS.split(",")})
                if _fingerprint(prev, event) != row["hash"].strip():
                    return ChainCheck(False, count, number, "event %d changed after it was written" % number)
                prev = row["hash"].strip()
                count += 1
            if len(found) < VERIFIED_PACKET:
                return ChainCheck(True, count, None, "")
            after = int(found[-1]["event_id"])

    def events(self, reader: Reader, kind: str = "", page: int = 1) -> EventPage:
        """The events, newest first, optionally one kind (the first part of the action)."""
        kind = kind if kind in self.kinds else ""
        where, params = "app_name = %s", [self.app_name]
        if kind:
            where += " AND action LIKE %s"
            params.append(kind.replace("%", r"\%").replace("_", r"\_") + ".%")
        total = int(reader.read("SELECT count(*) AS n FROM %s WHERE %s" % (self.table, where), params)[0]["n"])
        pages = max(1, -(-total // PAGE))
        page = min(max(1, page), pages)
        rows = reader.read(
            "SELECT %s FROM %s WHERE %s ORDER BY id DESC LIMIT %d OFFSET %d" % (COLUMNS, self.table, where, PAGE, (page - 1) * PAGE), params
        )
        return EventPage([Event(**r) for r in rows], total, page, pages, kind)

    def label_of(self, action: str) -> str:
        return self.labels.get(action, action)
