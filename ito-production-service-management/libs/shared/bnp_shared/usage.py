"""How many people use the application each day, kept by the application and by nobody else (0.37.0).

The smallest that answers « is it used, and do people come back »: for each day, one mark per person, a keyed hash of
the login (SECRET_KEY) cut short, never the login, the name or what was done. Marks older than KEPT days are dropped, only
the number of people of that day stays. What leaves the application (monitoring.report, key "usage", at the monitoring
token) is figures only: the people of each day, of the last DAYS days, and how many of them came on two days or more.

    note(settings, login)      somebody came today; never raises, never slows a page for a file that cannot be written
    report(settings)           {"days", "users", "returning", "daily": [{"day", "users"}]}, or None when nothing was counted

A small SQLite file of its own (DATA_DIR/usage.db): no table and no migration in the application. The day is the one of
the clock of the server (Paris time in the images of the kit).
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import sqlite3
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, Optional, Set, Tuple

from bnp_shared.config import CoreSettings

FILE = "usage.db"
DAYS = 30  # the window of the report
KEPT = 35  # days a mark is kept, then only the number
WAIT = 1.0  # seconds: another worker writing

LOGGER = logging.getLogger("bnp_shared.usage")
_seen: Set[Tuple[str, str, str]] = set()  # (file, day, mark) written by this process: one write per person and per day


def path(settings: CoreSettings) -> Path:
    return Path(settings.data_dir) / FILE


def mark(settings: CoreSettings, login: str) -> str:
    """The mark of a person: the same every day so that coming back is seen, nothing to read without SECRET_KEY."""
    text = ("usage:%s:%s" % (settings.app, login.strip().upper())).encode("utf-8")
    return hmac.new(settings.secret_key.encode("utf-8"), text, hashlib.sha256).hexdigest()[:24]


def note(settings: CoreSettings, login: str, today: Optional[date] = None) -> bool:
    """True when it was the first time that person came that day."""
    if not login.strip():
        return False
    day = (today or date.today()).isoformat()
    file, who = path(settings), mark(settings, login)
    key = (str(file), day, who)
    if key in _seen:
        return False
    try:
        file.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(str(file), timeout=WAIT)) as base, base:
            base.execute("CREATE TABLE IF NOT EXISTS seen (day TEXT, who TEXT, PRIMARY KEY (day, who))")
            base.execute("CREATE TABLE IF NOT EXISTS daily (day TEXT PRIMARY KEY, users INTEGER)")
            new = base.execute("INSERT OR IGNORE INTO seen VALUES (?, ?)", (day, who)).rowcount == 1
            limit = ((today or date.today()) - timedelta(days=KEPT)).isoformat()
            base.execute("INSERT OR IGNORE INTO daily SELECT day, COUNT(*) FROM seen WHERE day < ? GROUP BY day", (limit,))
            base.execute("DELETE FROM seen WHERE day < ?", (limit,))
    except (OSError, sqlite3.Error) as exc:
        LOGGER.info("Use of the application not counted: %s", type(exc).__name__)
        return False
    for old in [k for k in _seen if k[1] != day]:
        _seen.discard(old)
    _seen.add(key)
    return new


def report(settings: CoreSettings, today: Optional[date] = None) -> Optional[Dict[str, Any]]:
    """The figures of the last DAYS days, today included; a day nobody came is 0."""
    file, day = path(settings), today or date.today()
    if not file.is_file():
        return None
    first = day - timedelta(days=DAYS - 1)
    span = (first.isoformat(), day.isoformat())
    try:
        with closing(sqlite3.connect(str(file), timeout=WAIT)) as base:
            counts = dict(base.execute("SELECT day, COUNT(*) FROM seen WHERE day BETWEEN ? AND ? GROUP BY day", span))
            people = base.execute("SELECT COUNT(*) FROM seen WHERE day BETWEEN ? AND ? GROUP BY who", span).fetchall()
    except sqlite3.Error as exc:
        LOGGER.info("Use of the application not read: %s", type(exc).__name__)
        return None
    days = [first + timedelta(days=n) for n in range(DAYS)]
    return {
        "days": DAYS,
        "users": len(people),
        "returning": sum(1 for (times,) in people if times > 1),
        "daily": [{"day": d.isoformat(), "users": int(counts.get(d.isoformat(), 0))} for d in days],
    }
