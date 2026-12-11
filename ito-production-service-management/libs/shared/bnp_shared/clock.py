"""Clock: the only place that knows today's date.

A fixed date (APP_TODAY) lets a demonstration show the middle of a campaign and makes the tests reproducible.
"""

from __future__ import annotations

from datetime import date, datetime, time
from typing import Optional


class Clock:
    def __init__(self, fixed_today: Optional[date] = None) -> None:
        self._fixed = fixed_today

    def set_today(self, day: Optional[date]) -> None:
        """Move the fixed date (fictive data generation and tests)."""
        self._fixed = day

    def today(self) -> date:
        return self._fixed if self._fixed is not None else date.today()

    def now(self) -> datetime:
        if self._fixed is None:
            return datetime.now().replace(microsecond=0)
        # Keep the real time of day so that events of the same day stay ordered.
        return datetime.combine(self._fixed, datetime.now().time().replace(microsecond=0))

    def at(self, day: date, hour: int = 9) -> datetime:
        return datetime.combine(day, time(hour, 0))
