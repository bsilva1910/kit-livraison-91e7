"""The calls of the connectors over SQLAlchemy (bnp_shared.monitoring explains them): the mixin of the table of an
application and the Recorder over a session factory. Imported only through monitoring (monitoring.CallMixin,
monitoring.Recorder): an application on the contract alone never loads it."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import Boolean, DateTime, Integer, String, delete, select
from sqlalchemy.orm import Mapped, Session, mapped_column, sessionmaker

from bnp_shared.clock import Clock
from bnp_shared.db import session_scope
from bnp_shared.masking import hide
from bnp_shared.monitoring import KEEP, LOGGER, RANK, WINDOW, ConnectorState, Purges, _state


class CallMixin:
    """One call of a connector. The table name is the application's (__tablename__)."""

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime, index=True)
    connector: Mapped[str] = mapped_column(String(30), index=True)  # sqlserver, postgres, s3, sharepoint, fileshare
    target: Mapped[str] = mapped_column(String(80), index=True)  # a label chosen by the application, never an address
    ok: Mapped[bool] = mapped_column(Boolean)
    duration_ms: Mapped[int] = mapped_column(Integer)
    rows: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    reference: Mapped[str] = mapped_column(String(12), default="")  # the error in the technical journal
    message: Mapped[str] = mapped_column(String(300), default="")


class Recorder:
    """Writes the calls of the connectors in the application's table, each in its own short transaction, so that a
    call recorded during a load that fails is kept, and the load of the application is never rolled back by it."""

    def __init__(self, model: Any, factory: sessionmaker[Session], clock: Optional[Clock] = None, keep: int = KEEP) -> None:
        self.model = model
        self.factory = factory
        self.clock = clock or Clock()
        self.keep = keep
        self._purges = Purges()

    def record(
        self, connector: str, target: str, ok: bool, duration_ms: int, rows: Optional[int] = None, reference: str = "", message: str = ""
    ) -> None:
        model = self.model
        try:
            with session_scope(self.factory) as session:
                session.add(
                    model(
                        at=self.clock.now(),
                        connector=connector[:30],
                        target=hide(target)[:80],
                        ok=ok,
                        duration_ms=max(0, int(duration_ms)),
                        rows=rows,
                        reference=reference[:12],
                        message=hide(message)[:300],
                    )
                )
                if not self._purges.due(connector[:30], hide(target)[:80], self.keep):
                    return
                session.flush()
                old = (
                    select(model.id)
                    .where(model.connector == connector[:30], model.target == hide(target)[:80])
                    .order_by(model.id.desc())
                    .offset(self.keep)
                )
                session.execute(delete(model).where(model.id.in_(old.scalar_subquery())))
        except Exception as exc:  # noqa: BLE001 - monitoring never breaks the call it watches
            LOGGER.warning("monitoring: the call of %s could not be recorded: %s", connector, hide(str(exc))[:200])

    def states(self, now: Optional[datetime] = None, window: timedelta = WINDOW) -> List[ConnectorState]:
        """Every connector and target seen, the worst first, then by name."""
        model = self.model
        moment = now or self.clock.now()
        with session_scope(self.factory) as session:
            rows: List[Any] = list(session.scalars(select(model).order_by(model.id)))
        grouped: Dict[Tuple[str, str], List[Any]] = {}
        for row in rows:
            grouped.setdefault((row.connector, row.target), []).append(row)
        found = [_state(connector, target, calls[-self.keep :], moment - window) for (connector, target), calls in grouped.items()]
        return sorted(found, key=lambda s: (-RANK[s.status], s.connector, s.target))
