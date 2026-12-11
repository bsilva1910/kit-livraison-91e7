"""Monitoring: what the connectors of an application did, and whether its data is fresh, the same way everywhere.

Two halves, one contract (01/10/2026):

- technical, generic: every call of a connector (SQL Server, PostgreSQL, S3, SharePoint, file share) is
  written down by the connector itself: when, how long, how many rows, success, or the reference of its error in the
  technical journal. The application writes nothing for it: it declares its table once (CallMixin, its own table name)
  and installs a Recorder at start-up; bnp_shared.sqlserver.read() then records itself. Without a recorder, nothing is
  written and nothing changes. The hook itself (watch, install, the shape of a recorder) lives in calls, which needs
  nothing but the standard library, so that a connector can live without this module (0.13.0).
- functional, per application: the application declares its sources and their rhythm; freshness() turns the date of
  the last refresh into a state.

A tool reads the report of an application without a role (02/10/2026): every application of a server shares one
MONITORING_TOKEN; the one that serves /health/details accepts a call that presents it in TOKEN_HEADER (token_ok),
and read_remote() is that call (IA Project Hub: the state of every application on one page).

Its card is open to anyone (28/10/2026, Bruno: « voir ce qui est up, les versions de library, sso / pas sso, via une API
qu'on pourrait appeler, dispo dans chaque projet »): /health/info serves info(), which says that the application is up,
its version and ENVIRONMENT, how people sign in and the versions of its libraries; no check, no connector, no address,
nothing to set on a server. read_remote() falls back to it when the details are refused or missing.

report() puts both, with the checks of the diagnostic, in one dictionary of the same shape in every application
(SCHEMA): the monitoring screen of the APS shows it, /health/details serves it, a view of all the applications can
read it. No secret ever enters it: a target is a label chosen by the application, never a connection string, and every
message goes through hide().

Monitoring never breaks the application: a recorder that cannot write logs a warning and lets the call go on.

    class MonitoringCall(CallMixin, Base):
        __tablename__ = "sc_monitoring_calls"

    monitoring.install(monitoring.Recorder(MonitoringCall, session_factory, clock))
    rows = sqlserver.read(connection, query, target="ServiceNow catalog")   # recorded

An application on the contract alone (PostgreSQL) installs sql_monitoring.CallTable instead: the same calls, the same
states.
"""

from __future__ import annotations

import contextlib
import functools
import hmac
import importlib
import json
import logging
import os
import platform
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta
from importlib import metadata
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, Dict, List, Mapping, Optional, Sequence, Set, Tuple

from bnp_shared import __version__, outgoing, usage
from bnp_shared.calls import Call, install, installed, watch  # noqa: F401 (their place until 0.12.0)
from bnp_shared.config import CoreSettings
from bnp_shared.diagnostics import ERROR, OK, WARNING, Check
from bnp_shared.masking import hide

SCHEMA = 1  # the shape of report(): a reader of several applications checks it before reading the rest
KEEP = 200  # calls kept per connector and target: enough for days of loads, small enough to read on every screen
PURGE_EVERY = 20  # the calls beyond KEEP are deleted once every this many writes (at most keep // 10), not at each
WINDOW = timedelta(hours=24)  # what the counts and the average speak of
RANK = {OK: 0, WARNING: 1, ERROR: 2}
LOGGER = logging.getLogger("bnp_shared.monitoring")
TOKEN_HEADER = "X-Monitoring-Token"  # noqa: S105 (a header name, not a secret)
REMOTE_TIMEOUT = 3.0  # seconds per application: a page that reads ten of them stays readable
STARTED = datetime.now()  # when this process loaded the module: the start of the application, near enough
# The libraries a card names when they are installed (distribution names); a stand-in says so in its version (+standin)
LIBRARIES = (
    "fastapi",
    "starlette",
    "uvicorn",
    "sqlalchemy",
    "alembic",
    "pydantic",
    "jinja2",
    "sso-cib",
    "cto-office",
    "mssql-python",
    "psycopg",
    "boto3",
    "requests-ntlm",
)


@dataclass(frozen=True)
class ConnectorState:
    """One connector and target, over the calls kept."""

    connector: str
    target: str
    status: str  # ok: the last call worked and none failed in the window; warning: one failed since; error: the last one
    calls: int  # in the window
    failures: int  # in the window
    average_ms: int  # in the window, successful calls
    last_ok: Optional[datetime]
    last_error: Optional[datetime]
    reference: str  # of the last error
    message: str  # of the last error, without any secret


@dataclass(frozen=True)
class SourceFreshness:
    """One source of the application: when it was last refreshed, against the rhythm it is expected to keep."""

    name: str
    status: str  # ok: within its rhythm; warning: late; error: more than twice late, or never refreshed
    last: Optional[datetime]
    expected_hours: int
    late_hours: int  # beyond the rhythm, 0 when on time


class Purges:
    """When a recorder deletes the calls beyond keep: at the first write of a connector and target, then once every
    PURGE_EVERY writes, at most keep // 10 (0.26.0, audit of performance of the shared layer, P4: the DELETE ran at each
    call of a connector). The table holds a few calls more than keep in between; the states read the last keep only."""

    def __init__(self) -> None:
        self._written: Dict[Tuple[str, str], int] = {}
        self._lock = threading.Lock()

    def due(self, connector: str, target: str, keep: int) -> bool:
        every = max(1, min(PURGE_EVERY, keep // 10))
        with self._lock:
            written = self._written.get((connector, target), 0)
            self._written[(connector, target)] = written + 1
        return written % every == 0


def _state(connector: str, target: str, calls: Sequence[Any], since: datetime) -> ConnectorState:
    recent = [c for c in calls if c.at >= since]
    good = [c for c in recent if c.ok]
    failed = [c for c in recent if not c.ok]
    last_ok = max((c.at for c in calls if c.ok), default=None)
    errors = [c for c in calls if not c.ok]
    last_error = errors[-1] if errors else None
    status = ERROR if not calls[-1].ok else WARNING if failed else OK
    return ConnectorState(
        connector=connector,
        target=target,
        status=status,
        calls=len(recent),
        failures=len(failed),
        average_ms=int(sum(c.duration_ms for c in good) / len(good)) if good else 0,
        last_ok=last_ok,
        last_error=last_error.at if last_error else None,
        reference=last_error.reference if last_error else "",
        message=last_error.message if last_error else "",
    )


def freshness(name: str, last: Optional[datetime], expected_hours: int, now: datetime) -> SourceFreshness:
    """A source on time, late (up to twice its rhythm) or too late; never refreshed counts as too late."""
    if last is None:
        return SourceFreshness(name, ERROR, None, expected_hours, 0)
    age = (now - last).total_seconds() / 3600
    late = max(0, int(age - expected_hours))
    status = OK if age <= expected_hours else WARNING if age <= 2 * expected_hours else ERROR
    return SourceFreshness(name, status, last, expected_hours, late)


def worst(statuses: Sequence[str]) -> str:
    return max(statuses, key=lambda s: RANK.get(s, 0), default=OK)


def _plain(value: Any) -> Any:
    return value.isoformat() if isinstance(value, datetime) else value


def libraries() -> Dict[str, str]:
    """Python, the shared library, the UI kit when the application has one, then each of LIBRARIES installed. Read
    once per process (0.26.0, P11: 13 reads of the installed packages at each /health/info)."""
    return dict(_libraries())


@functools.cache
def _libraries() -> Dict[str, str]:
    found = {"python": platform.python_version(), "bnp_shared": __version__}
    with contextlib.suppress(Exception):  # an application without the kit, or a kit without a version: not named
        found["bnp_ui"] = str(importlib.import_module("bnp_ui").__version__)
    for name in LIBRARIES:
        try:
            found[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            continue
    return found


BUILT_FILE = "built-at"  # written in the image by its Dockerfile, in the folder of the application (0.30.0)


def built_at(folder: Optional[Any] = None) -> str:
    """When the image was built, as its Dockerfile wrote it (0.30.0, Bruno, 01/12/2026: see at once whether the server
    runs an image rebuilt or an old one); empty when the image does not say."""
    try:
        return (Path(folder) if folder else Path.cwd()).joinpath(BUILT_FILE).read_text(encoding="utf-8").strip()[:40]
    except OSError:
        return ""


ERRORS_WINDOW = timedelta(hours=24)


def errors_of(settings: CoreSettings, now: datetime) -> Dict[str, Any]:
    """The errors of the technical journal in the last 24 hours (0.30.0): how many, and the latest one, its time and
    its text (through hide() when written); in the details only, never on the open card."""
    from bnp_shared import logs

    found = []
    for line in logs.read(settings, 500, only_errors=True):
        try:
            when = datetime.strptime(line.when, logs.WHEN)
        except ValueError:
            continue
        if when >= now - ERRORS_WINDOW:
            found.append((when, line.text))
    latest = max(found, default=None)
    return {
        "errors_24h": len(found),
        "last_error": {"at": latest[0].isoformat(timespec="seconds"), "text": hide(latest[1])[:300]} if latest else None,
    }


BASE = (
    "SELECT current_database() AS name, pg_database_size(current_database()) AS size,"
    " (SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()) AS connections,"
    " (SELECT 100.0 * blks_hit / NULLIF(blks_hit + blks_read, 0) FROM pg_stat_database WHERE datname = current_database()) AS cache"
)
SCHEMAS = (
    "SELECT n.nspname AS name, SUM(pg_total_relation_size(c.oid)) AS size FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
    " WHERE c.relkind IN ('r', 'm') AND n.nspname NOT IN ('pg_catalog', 'information_schema')"
    " AND n.nspname !~ '^pg_(toast|temp)' GROUP BY n.nspname"
)


WEIGHT_KEPT = 240.0  # seconds a PostgreSQL weight is kept: the details are read by several screens
_weights: Dict[str, Tuple[float, Optional[Dict[str, Any]]]] = {}
_unweighed: Set[str] = set()  # the bases whose schemas could not be weighed


def _postgres_weight(settings: CoreSettings) -> Optional[Dict[str, Any]]:
    """Asked at most once every WEIGHT_KEPT, two seconds at most per query, so that the details answer in time; the
    schemas too long to weigh are left out, the base stays. A failure is kept too."""
    from bnp_shared import interfaces
    from bnp_shared.sql_store import open_database

    key, now = settings.database_url, time.monotonic()
    kept = _weights.get(key)
    if kept and now - kept[0] < WEIGHT_KEPT:
        return kept[1]
    _weights[key] = (now, kept[1] if kept else None)
    database = open_database(replace(settings, database_timeout=2, database_slow_ms=0))
    try:
        row = database.read(BASE)[0]
        schemas: Dict[str, int] = {}
        if key not in _unweighed:
            try:
                schemas = {str(x["name"]): int(x["size"] or 0) for x in database.read(SCHEMAS)}
            except interfaces.DatabaseError:  # not asked again: an error of the journal every few minutes
                _unweighed.add(key)
    finally:
        database.close()
    found = {
        "kind": "postgresql",
        "name": str(row["name"]),
        "size": int(row["size"]),
        "connections": int(row["connections"]),
        "cache": round(float(row["cache"]), 1) if row["cache"] is not None else None,
        "schemas": schemas,
    }
    _weights[key] = (now, found)
    return found


def database_of(settings: CoreSettings) -> Optional[Dict[str, Any]]:
    """What the database of the application weighs (0.32.0, Bruno, 03/12/2026: the size of every database, PostgreSQL and
    SQLite, on the weather page of the hub), in bytes: the PostgreSQL its settings name, with each of its schemas, or
    its SQLite file. In the details only; no host, no account. None when it cannot be read."""
    from bnp_shared import diagnostics

    try:
        if diagnostics.on_contract(settings):
            return _postgres_weight(settings)
        kind, _, path = settings.database_url.partition(":///")
        if kind.split("+", 1)[0] != "sqlite":
            return None
        file = Path(path.split("?", 1)[0])
        return {"kind": "sqlite", "name": file.name, "size": file.stat().st_size, "schemas": {}}
    except Exception as exc:  # noqa: BLE001 - the weight of the database never breaks the details
        LOGGER.warning("Weight of the database not read: %s", hide(str(exc))[:300])
        return None


def info(settings: CoreSettings, version: str, now: Optional[datetime] = None, started: Optional[datetime] = None) -> Dict[str, Any]:
    """The card of the application, the same in every one and open to anyone (/health/info): up, its version and
    ENVIRONMENT, how people sign in, its libraries, since when it runs. The real time, never the clock of a demonstration.
    No check, no connector, no address, no secret."""
    moment, begun = now or datetime.now(), started or STARTED
    return {
        "schema": SCHEMA,
        "kind": "info",
        "app": settings.app,
        "version": version,
        "shared": __version__,
        "env": settings.env,
        "at": moment.isoformat(),
        "status": OK,
        "auth": settings.auth_mode,
        "sso": settings.auth_mode == "sso",
        "started_at": begun.isoformat(),
        "uptime_seconds": max(0, int((moment - begun).total_seconds())),
        "built_at": built_at(),
        "libraries": libraries(),
    }


def models_of(settings: CoreSettings, models: Optional[Callable[[], Sequence[Tuple[str, str]]]] = None) -> Optional[List[Dict[str, str]]]:
    """The language models this application uses, as [{"name", "usage"}]: the LLM_CIB_MODEL one first (usage "default"),
    then those of models() (name, usage), without a duplicate, names cut at 200. None when its language model is off. A
    models() that fails costs only its own lines (one warning, the class of the error)."""
    if not getattr(settings, "llm_enabled", False):
        return None
    pairs: List[Tuple[str, str]] = []
    main = os.environ.get("LLM_CIB_MODEL", "").strip()
    if main:
        pairs.append((main, "default"))
    if models is not None:
        try:
            pairs.extend((str(n), str(u)) for n, u in models())
        except Exception as exc:  # noqa: BLE001 - the report must come out whatever the list does
            LOGGER.warning("List of language models not read (%s)", type(exc).__name__)
    found: List[Dict[str, str]] = []
    for name, use in pairs:
        item = {"name": hide(name.strip())[:200], "usage": hide(use.strip())[:200]}
        if item["name"] and item not in found:
            found.append(item)
    return found


def report(
    settings: CoreSettings,
    version: str,
    checks: Sequence[Check],
    connectors: Sequence[ConnectorState],
    sources: Sequence[SourceFreshness],
    now: datetime,
    models: Optional[Callable[[], Sequence[Tuple[str, str]]]] = None,
) -> Dict[str, Any]:
    """The same dictionary in every application (SCHEMA 1), ready for JSON: the card of info(), then the state as a
    whole, the checks of the diagnostic, the connectors, the sources, how many people came (usage.py, figures only; nothing
    counted, no "usage"), the language models it uses (models_of, only when its language model is on). Dates in ISO, no
    secret."""
    used = usage.report(settings)
    used_models = models_of(settings, models)
    every = [c.status for c in checks] + [c.status for c in connectors] + [s.status for s in sources]
    return {
        **info(settings, version),
        "kind": "details",
        "at": now.isoformat(),
        "status": worst(every),
        "checks": [{"name": c.name, "status": c.status, "detail": hide(c.detail)} for c in checks],
        "connectors": [{k: _plain(v) for k, v in asdict(c).items()} for c in connectors],
        "sources": [{k: _plain(v) for k, v in asdict(s).items()} for s in sources],
        **errors_of(settings, now),
        "database": database_of(settings),
        **({"usage": used} if used is not None else {}),
        **({"models": used_models} if used_models is not None else {}),
    }


def token_ok(settings: CoreSettings, headers: Mapping[str, str]) -> bool:
    """The call presents the shared monitoring token of this server; no token set = no call is let in this way."""
    if not settings.monitoring_token:
        return False
    given = {k.lower(): v for k, v in headers.items()}.get(TOKEN_HEADER.lower(), "")
    return hmac.compare_digest(given.encode(), settings.monitoring_token.encode())


@dataclass(frozen=True)
class Remote:
    """What one application answered: its report, or why there is none."""

    name: str
    url: str
    status: str  # the status of its report; error when unreachable or refused; unknown when it has no monitoring yet
    report: Optional[Dict[str, Any]]  # its details, or only its card (detailed false)
    problem: str  # empty when the report came back
    detailed: bool = True  # false when only the card came back
    note: str = ""  # why only the card came back: the details refused, missing, or no token given


def _get(url: str, headers: Mapping[str, str], timeout: float) -> Any:
    request = urllib.request.Request(url, headers={**headers, "Accept": "application/json"})  # noqa: S310
    with outgoing.urlopen(request, timeout=timeout) as answer:
        return json.loads(outgoing.body(answer, seconds=3 * timeout).decode("utf-8"))


def _card(name: str, base_url: str, timeout: float, note: str) -> Remote:
    """GET <base_url>/health/info: the card, or why there is none (problem)."""
    try:
        found = _get(base_url.rstrip("/") + "/health/info", {}, timeout)
    except urllib.error.HTTPError as exc:
        return Remote(name, base_url, "unknown" if exc.code == 404 else ERROR, None, "no /health/info (answered %d)" % exc.code)
    except ValueError:
        found = None
    except Exception as exc:  # noqa: BLE001 - unreachable, slow
        return Remote(name, base_url, ERROR, None, "not reachable: %s" % hide(str(exc))[:200])
    if not isinstance(found, dict) or found.get("schema") != SCHEMA:
        return Remote(name, base_url, ERROR, None, "the answer is not a monitoring card of schema %d" % SCHEMA)
    return Remote(name, base_url, str(found.get("status", ERROR)), found, "", detailed=False, note=note)


def read_card(name: str, base_url: str, timeout: float = REMOTE_TIMEOUT, note: str = "") -> Optional[Remote]:
    """GET <base_url>/health/info, the card open to anyone; None when the application has none (or did not answer)."""
    found = _card(name, base_url, timeout, note)
    return found if found.report else None


def read_remote(name: str, base_url: str, token: str, timeout: float = REMOTE_TIMEOUT) -> Remote:
    """GET <base_url>/health/details with the shared token; refused, missing or without a token, its card
    (/health/info, detailed false, note = why). Never raises, never shows the token."""
    url = base_url.rstrip("/") + "/health/details"
    if urllib.parse.urlparse(url).scheme not in ("http", "https"):
        return Remote(name, base_url, ERROR, None, "the address must start with http:// or https://")
    if not token:
        card = _card(name, base_url, timeout, "no token given")
        return card if card.report or card.status == ERROR else replace(card, problem="no token given, and no /health/info")
    try:
        found = _get(url, {TOKEN_HEADER: token}, timeout)
    except urllib.error.HTTPError as exc:
        why = (
            "no monitoring in this version of the application"
            if exc.code == 404
            else "answered %d%s" % (exc.code, ": the monitoring token is not the same" if exc.code in (401, 403) else "")
        )
        return read_card(name, base_url, timeout, why) or Remote(name, base_url, "unknown" if exc.code == 404 else ERROR, None, why)
    except ValueError:  # a page instead of JSON (a sign-in in front of the details): its card, if it has one
        found = None
    except Exception as exc:  # noqa: BLE001 - unreachable, slow: said the same way
        return Remote(name, base_url, ERROR, None, "not reachable: %s" % hide(str(exc), token)[:200])
    if not isinstance(found, dict) or found.get("schema") != SCHEMA:
        why = "the answer is not a monitoring report of schema %d" % SCHEMA
        return read_card(name, base_url, timeout, why) or Remote(name, base_url, ERROR, None, why)
    return Remote(name, base_url, str(found.get("status", ERROR)), found, "")


@dataclass(frozen=True)
class RemoteLogs:
    """The logs of an application read at its address: the output of its start and the end of its technical journal,
    oldest first; problem says why there are none. running false: its rescue page answered, it did not start."""

    url: str
    running: Optional[bool] = None
    startup: Sequence[str] = ()
    journal: Sequence[str] = ()
    problem: str = ""
    exit: Optional[int] = None
    at: str = ""  # when it stopped, when it did not start
    startup_at: str = ""  # when its last start began (0.29.0; empty before)
    version: str = ""  # of the process answering (0.29.0, when the application gives it)
    started_at: str = ""
    variables: Sequence[Mapping[str, Any]] = ()  # its declared settings, secrets never given (0.29.0)


def _lines(found: Any) -> Sequence[str]:
    return tuple(str(x) for x in found) if isinstance(found, list) else ()


def read_logs(base_url: str, token: str, timeout: float = REMOTE_TIMEOUT) -> RemoteLogs:
    """GET <base_url>/health/logs with the shared token (20/11/2026): what logs.report() of a running application or
    the rescue page of one that did not start (bnp_shared.rescue) answers. Never raises, never shows the token."""
    url = base_url.rstrip("/") + "/health/logs"
    if urllib.parse.urlparse(url).scheme not in ("http", "https"):
        return RemoteLogs(base_url, problem="the address must start with http:// or https://")
    if not token:
        return RemoteLogs(base_url, problem="no token given")
    try:
        found = _get(url, {TOKEN_HEADER: token}, timeout)
    except urllib.error.HTTPError as exc:
        return RemoteLogs(
            base_url,
            problem="no logs in this version of the application"
            if exc.code == 404
            else "answered %d%s" % (exc.code, ": the monitoring token is not the same" if exc.code in (401, 403) else ""),
        )
    except ValueError:
        found = None
    except Exception as exc:  # noqa: BLE001 - unreachable, slow: said the same way
        return RemoteLogs(base_url, problem="not reachable: %s" % hide(str(exc), token)[:200])
    if not isinstance(found, dict) or found.get("schema") != 1 or not isinstance(found.get("running"), bool):
        return RemoteLogs(base_url, problem="the answer is not the logs of an application")
    code = found.get("exit")
    return RemoteLogs(
        base_url,
        found["running"],
        _lines(found.get("startup")),
        _lines(found.get("journal")),
        "",
        code if isinstance(code, int) else None,
        str(found.get("at") or ""),
        str(found.get("startup_at") or "")[:40],
        str(found.get("version") or "")[:60],
        str(found.get("started_at") or "")[:40],
        _variables(found.get("variables")),
    )


def _variables(found: Any) -> Sequence[Mapping[str, Any]]:
    if not isinstance(found, list):
        return ()
    return tuple(
        {
            "name": str(x.get("name", ""))[:100],
            "set": bool(x.get("set")),
            "secret": bool(x.get("secret")),
            "value": str(x.get("value") or "")[:300],
        }
        for x in found
        if isinstance(x, dict) and x.get("name")
    )


# 0.20.0: the parts on SQLAlchemy live in monitoring_orm.py and are loaded only when an application asks for them, so
# that an application on the contract alone (sql_monitoring) runs without SQLAlchemy. Every import of before still works.
_ORM = (
    "CallMixin",
    "Recorder",
)

if TYPE_CHECKING:
    from bnp_shared.monitoring_orm import CallMixin, Recorder  # noqa: F401


def __getattr__(name: str) -> Any:
    """The parts on SQLAlchemy, imported the first time an application asks for one of them (bnp_shared.monitoring_orm)."""
    if name in _ORM:
        from bnp_shared import monitoring_orm

        return getattr(monitoring_orm, name)
    raise AttributeError("module %r has no attribute %r" % (__name__, name))
