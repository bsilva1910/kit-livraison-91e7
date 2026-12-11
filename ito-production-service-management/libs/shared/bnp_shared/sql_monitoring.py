"""The calls of the connectors written in the table of the application through the contract (interfaces), for an
application whose database is reached by the library of the bank (18/11/2026). The same recorder as
monitoring.Recorder, which stays for the applications on SQLAlchemy: the states it reads (monitoring.ConnectorState)
and the report (monitoring.report) do not change.

    CALLS = sql_monitoring.CallTable(database, table="bd_monitoring_calls", clock=clock)
    calls.install(CALLS)                     # at start-up: every call of a connector is now written down
    CALLS.states()                           # the monitoring screen

Each call is written in its own short transaction, so that a call recorded during a load that fails is kept and the
load is never rolled back by it; that write is never recorded itself (calls.unrecorded). The database given is the one
of the application, monitored=False (its own queries are not calls to a source). A recorder that cannot write logs it
and returns: monitoring never breaks the call it watches.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

from bnp_shared import calls, interfaces
from bnp_shared.clock import Clock
from bnp_shared.masking import hide
from bnp_shared.monitoring import KEEP, RANK, WINDOW, ConnectorState, Purges, _state
from bnp_shared.postgres import quoted

LOGGER = logging.getLogger("bnp_shared.monitoring")


@dataclass(frozen=True)
class CallRow:
    """One call as it is kept: what monitoring._state reads."""

    id: int
    at: datetime
    connector: str
    target: str
    ok: bool
    duration_ms: int
    rows: Optional[int]
    reference: str
    message: str


class CallTable:
    """A calls.Recorder over the table of the application, and the states of its connectors."""

    def __init__(
        self, database: interfaces.WritableDatabase, table: str = "monitoring_calls", clock: Optional[Clock] = None, keep: int = KEEP
    ) -> None:
        self.database = database
        self.table = quoted(table)
        self._index = quoted(table.split(".")[-1] + "_connector", 1)
        self.clock = clock or Clock()
        self.keep = keep
        self._purges = Purges()

    def ddl(self) -> str:
        """The statements that create the table, for the first migration of the application."""
        return (
            "CREATE TABLE %(t)s (\n    id bigserial PRIMARY KEY,\n    at timestamp NOT NULL,\n"
            "    connector varchar(30) NOT NULL,\n    target varchar(80) NOT NULL,\n    ok boolean NOT NULL,\n"
            "    duration_ms integer NOT NULL,\n    rows integer,\n    reference varchar(12) NOT NULL DEFAULT '',\n"
            "    message varchar(300) NOT NULL DEFAULT '');\n"
            "CREATE INDEX %(i)s ON %(t)s (connector, target, id);\n" % {"t": self.table, "i": self._index}
        )

    def record(
        self, connector: str, target: str, ok: bool, duration_ms: int, rows: Optional[int] = None, reference: str = "", message: str = ""
    ) -> None:
        kind, label = connector[:30], hide(target)[:80]
        try:
            with calls.unrecorded(), self.database.transaction() as work:
                work.execute(
                    "INSERT INTO %s (at, connector, target, ok, duration_ms, rows, reference, message) "
                    "VALUES (%%s, %%s, %%s, %%s, %%s, %%s, %%s, %%s)" % self.table,
                    [self.clock.now(), kind, label, ok, max(0, int(duration_ms)), rows, reference[:12], hide(message)[:300]],
                )
                if not self._purges.due(kind, label, self.keep):
                    return
                work.execute(
                    "DELETE FROM %s WHERE id IN (SELECT id FROM %s WHERE connector = %%s AND target = %%s "
                    "ORDER BY id DESC OFFSET %%s)" % (self.table, self.table),
                    [kind, label, self.keep],
                )
        except Exception as exc:  # noqa: BLE001 - monitoring never breaks the call it watches
            LOGGER.warning("monitoring: the call of %s could not be recorded: %s", connector, hide(str(exc))[:200])

    def states(self, now: Optional[datetime] = None, window: timedelta = WINDOW) -> List[ConnectorState]:
        """Every connector and target seen, the worst first, then by name."""
        moment = now or self.clock.now()
        with calls.unrecorded():
            rows = [
                CallRow(**r)
                for r in self.database.read(
                    "SELECT id, at, connector, target, ok, duration_ms, rows, reference, message FROM %s ORDER BY id" % self.table
                )
            ]
        grouped: Dict[Tuple[str, str], List[CallRow]] = {}
        for row in rows:
            grouped.setdefault((row.connector, row.target), []).append(row)
        found = [_state(connector, target, kept[-self.keep :], moment - window) for (connector, target), kept in grouped.items()]
        return sorted(found, key=lambda s: (-RANK[s.status], s.connector, s.target))
