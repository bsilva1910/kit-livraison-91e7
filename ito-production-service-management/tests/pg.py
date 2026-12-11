"""The PostgreSQL of the tests (lot 80, 25/11/2026: the database of ITO Production Service Management on PostgreSQL through the contract,
nothing on SQLite), as in TPRM Platform and bnp-data.

The tests run on a real server given by BNP_TEST_POSTGRES, the address of an administrator of a test server (make
test-db starts one in Docker and the Makefile gives its address). Each test gets its own database, copied from a
template seeded once (CREATE DATABASE ... TEMPLATE): it starts from the same state as every other one and leaves nothing
behind. Their names carry when the run started and the number of the process, so that two runs on one server never
meet; a run that was stopped before its end leaves them, and the next run drops them (sweep): on the shared test server
of the bank as on the Mac (07/12/2026).
"""

from __future__ import annotations

import contextlib
import itertools
import os
import time
import urllib.parse
from pathlib import Path
from typing import Any, Optional

from bnp_shared import migrations, postgres
from ito_production_service_management.services.context import START
from ito_production_service_management.services.context import Unit as Work

# the server make test-db starts (the same address as the Makefile), when BNP_TEST_POSTGRES does not name another one:
# the delivery runs pytest without the Makefile
LOCAL = "postgresql://postgres:admin-test@127.0.0.1:55432/postgres"
ADMIN = os.environ.get("BNP_TEST_POSTGRES", "").strip() or LOCAL
SCHEMA = "ito_production_service_management"
MIGRATIONS = Path(__file__).resolve().parents[1] / "migrations"
STARTED = int(time.time())
RUN = "hct%d_%d" % (STARTED, os.getpid())  # hct<when the run started>_<process>: the sweep reads its age there
PREFIX = "hct"
OLD_AFTER = 12 * 3600  # a database of a run started longer ago is left over: no run of the tests lasts that long
_numbers = itertools.count(1)


def address(base: str) -> str:
    parts = urllib.parse.urlsplit(ADMIN)
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, "/" + base, "", ""))


def admin(statement: str, base: str = "postgres") -> None:
    """One statement of an administrator, tried again for ten seconds while the base is still held: on the shared test
    server of the bank, the account of the pipeline cannot end the connections an application left open (no
    pg_signal_backend), so DROP DATABASE ... WITH (FORCE) waits until they close (taken from bnp-data/tests/pg.py)."""
    import time

    import psycopg

    last: Optional[Exception] = None
    for _ in range(10):
        try:
            with psycopg.connect(postgres.for_psycopg(address(base)), autocommit=True) as link:
                link.execute(statement)  # type: ignore[arg-type]  (statements of the tests only)
            return
        except (psycopg.errors.InsufficientPrivilege, psycopg.errors.ObjectInUse) as exc:
            last = exc
            time.sleep(1)
    assert last is not None
    raise last


def left_over(base: str, now: int, held: set[str]) -> bool:
    """A database of the tests that no run still uses: hct<start>_<process>_... started more than OLD_AFTER ago, or
    hct<process>_... (the names of before 07/12/2026, which say no time) that nobody is connected to."""
    parts = base.split("_")
    if not parts[0].startswith(PREFIX):
        return False
    stamp = parts[0][len(PREFIX) :]
    if len(parts) > 2 and stamp.isdigit() and parts[1].isdigit():
        return int(stamp) < now - OLD_AFTER
    return stamp.isdigit() and base not in held


def sweep() -> list[str]:
    """Drops the databases of the tests that runs stopped before their end left on the server (pytest killed, Ctrl-C,
    the pipeline cancelled): only those of this account, never one still used. What cannot be dropped is left for a
    next run, the tests go on."""
    import psycopg

    dropped: list[str] = []
    with psycopg.connect(postgres.for_psycopg(ADMIN), autocommit=True) as link:
        owned = [
            r[0]
            for r in link.execute(
                "SELECT d.datname FROM pg_database d JOIN pg_roles r ON r.oid = d.datdba"
                " WHERE d.datname LIKE 'hct%%' AND r.rolname = current_user"
            )
        ]
        held = {r[0] for r in link.execute("SELECT DISTINCT datname FROM pg_stat_activity WHERE datname IS NOT NULL")}
        for base in owned:
            if left_over(base, int(time.time()), held):
                try:
                    link.execute('DROP DATABASE IF EXISTS "%s"' % base)  # type: ignore[arg-type]  (a name of the tests)
                    dropped.append(base)
                except psycopg.Error:
                    pass  # still held after all: the next run
    return dropped


def name(kind: str = "") -> str:
    return "%s_%s%d" % (RUN, kind, next(_numbers))


def create(base: str, template: Optional[str] = None) -> str:
    """A new database (empty, with the schema of ITO Production Service Management, or a copy of template): its address."""
    admin("DROP DATABASE IF EXISTS %s WITH (FORCE)" % base)
    admin("CREATE DATABASE %s%s" % (base, " TEMPLATE %s" % template if template else ""))
    if template is None:
        admin("CREATE SCHEMA %s" % SCHEMA, base)
    return address(base)


def drop(base: str) -> None:
    admin("DROP DATABASE IF EXISTS %s WITH (FORCE)" % base)


def database(base: str, pool: int = 2) -> postgres.Database:
    return postgres.Database(address(base), target="Database", schema=SCHEMA, pool=pool, monitored=False)


def migrated(base: str) -> postgres.Database:
    """A new empty database with every table of ITO Production Service Management (migrations/)."""
    create(base)
    found = database(base)
    migrations.upgrade(found, MIGRATIONS)
    return found


class Unit(Work):
    """The transaction of a test, which it can commit along the way (so that the screens, in their own transactions,
    see what the test wrote) and which is committed at the end: what the session of SQLAlchemy was to the tests. A Unit
    of the services itself (info, written), so that every service takes it."""

    def __init__(self, database: postgres.Database) -> None:
        self.database = database
        self._block: Any = None
        self._open()

    def _open(self) -> None:
        self._block = self.database.transaction()
        work = self._block.__enter__()
        work.execute("SAVEPOINT " + START)
        super().__init__(work)

    def commit(self) -> None:
        self._block.__exit__(None, None, None)
        self._open()

    def rollback(self) -> None:
        """What a failed request does: everything since the last commit is undone."""
        with contextlib.suppress(RuntimeError):
            self._block.__exit__(RuntimeError, RuntimeError("rolled back by the test"), None)
        self._open()

    def close(self) -> None:
        self._block.__exit__(None, None, None)
