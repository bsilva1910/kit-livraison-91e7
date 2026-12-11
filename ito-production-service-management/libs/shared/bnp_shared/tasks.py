"""Tasks: what a person has to do in an application, said the same way in every one (17/11/2026).

Bruno: a manager has one application per thing to do, and a reminder in each; he wants one place that says what he has
to do today, this week, and the deadlines to come, « by design dans toutes les applications ». This module is the
contract; a concentrator reads it and keeps a copy; the application stays the only one that decides.

An application writes one function that returns its open tasks, and serves them at EXPORT_PATH:

    def open_tasks(session) -> list[tasks.Task]:
        return [tasks.Task(key="kpi-2026-11-team-12", title="Fill in your November KPIs", kind=tasks.FILL,
                           assignees=["a12345"], due=date(2026, 11, 17), count=4, path="/my-kpis")]

    @app.get(tasks.EXPORT_PATH)
    def export(request):
        if not tasks.allowed(settings, request.headers):
            raise HTTPException(status_code=403)
        return JSONResponse(tasks.snapshot(settings, open_tasks(session), clock.now()))

- a snapshot is the whole list of the open tasks, for everyone, every time: a task that is no longer in it is done.
  No event to send, nothing to keep in step;
- one task per thing to do, not per row: forty movements to validate are one task with count 40;
- assignees are the identifiers the sign-in gives (UID), never a role: the application resolves « the manager of this
  team » itself;
- no business data: a title says what to do, never an amount nor a name; the person reads the rest in the application;
- path is where to do it inside the application, never an address: the reader knows the address of the application in
  its environment;
- who has what to do is personal: EXPORT_PATH is read with the monitoring token every application of a server already
  shares (allowed), never open like /health/info.

The reader's side: read() checks a document received by any way (read at EXPORT_PATH, pushed, dropped as a file) and
refuses it whole with every reason; fetch() reads an application at its address and never raises; fingerprint() tells
whether anything changed since the last one. Nothing here but the standard library, the settings and the masking.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from bnp_shared import outgoing
from bnp_shared.config import CoreSettings
from bnp_shared.masking import hide

SCHEMA = 1  # the shape of a snapshot: a reader checks it before reading the rest
EXPORT_PATH = "/tasks/export"
TOKEN_HEADER = "X-Monitoring-Token"  # noqa: S105 (a header name, not a secret)
TIMEOUT = 3.0  # seconds per application: reading ten of them stays short

VALIDATION, FILL, CERTIFICATION, REVIEW, TRAINING, OTHER = "validation", "fill", "certification", "review", "training", "other"
KINDS = (VALIDATION, FILL, CERTIFICATION, REVIEW, TRAINING, OTHER)
NORMAL, HIGH = "normal", "high"
PRIORITIES = (NORMAL, HIGH)

MAX_KEY, MAX_TITLE, MAX_DETAIL, MAX_PATH, MAX_ASSIGNEE = 200, 200, 300, 500, 100
SHOWN = 5  # reasons said in a refusal: enough to fix the source, short enough to read


class Refused(ValueError):
    """A snapshot or a task that does not follow the contract; the message says every reason (the first SHOWN)."""


@dataclass(frozen=True)
class Task:
    """One thing a person has to do in the application."""

    key: str  # its identifier in the application, the same from one snapshot to the next
    title: str  # what to do, one sentence that starts with a verb
    assignees: Sequence[str]  # who has to do it: the identifiers the sign-in gives
    kind: str = OTHER
    detail: str = ""  # one line more, no business data
    due: Optional[date] = None  # to the day
    priority: str = NORMAL
    count: int = 1  # how many things the task groups
    path: str = ""  # where to do it inside the application: "/my-kpis"
    since: Optional[date] = None  # since when the task exists


@dataclass(frozen=True)
class Snapshot:
    """The open tasks of one application at one moment."""

    app: str
    at: datetime
    tasks: Tuple[Task, ...]


@dataclass(frozen=True)
class Fetched:
    """What one application answered at EXPORT_PATH: its snapshot, or why there is none."""

    name: str
    url: str
    snapshot: Optional[Snapshot]
    problem: str  # empty when the snapshot came back


def _text(value: Any, name: str, limit: int, needed: bool, found: List[str]) -> None:
    if not isinstance(value, str):
        found.append("%s is not a text" % name)
    elif needed and not value.strip():
        found.append("%s is empty" % name)
    elif len(value) > limit:
        found.append("%s is longer than %d characters" % (name, limit))


def problems(task: Task) -> List[str]:
    """Why a task does not follow the contract; empty when it does."""
    found: List[str] = []
    _text(task.key, "key", MAX_KEY, True, found)
    _text(task.title, "title", MAX_TITLE, True, found)
    _text(task.detail, "detail", MAX_DETAIL, False, found)
    _text(task.path, "path", MAX_PATH, False, found)
    if isinstance(task.assignees, str) or not isinstance(task.assignees, Sequence) or not task.assignees:
        found.append("assignees names nobody")
    elif any(not isinstance(a, str) or not a.strip() or len(a) > MAX_ASSIGNEE for a in task.assignees):
        found.append("an assignee is empty or too long")
    if task.kind not in KINDS:
        found.append("kind is not one of %s" % ", ".join(KINDS))
    if task.priority not in PRIORITIES:
        found.append("priority is not one of %s" % ", ".join(PRIORITIES))
    if isinstance(task.count, bool) or not isinstance(task.count, int) or task.count < 1:
        found.append("count is not a whole number of 1 or more")
    if isinstance(task.path, str) and task.path and (not task.path.startswith("/") or task.path.startswith("//") or "://" in task.path):
        found.append("path is a path inside the application (/screen), never an address")
    for name, day in (("due", task.due), ("since", task.since)):
        if day is not None and (isinstance(day, datetime) or not isinstance(day, date)):
            found.append("%s is not a date" % name)
    return found


def _checked(tasks: Sequence[Task]) -> Tuple[Task, ...]:
    """The tasks sorted by key, or Refused with every reason: a task off the contract, a key given twice."""
    found: List[str] = []
    seen: Dict[str, int] = {}
    for position, task in enumerate(tasks, start=1):
        label = "task %d (%s)" % (position, task.key if isinstance(task.key, str) and task.key.strip() else "no key")
        found.extend("%s: %s" % (label, problem) for problem in problems(task))
        if isinstance(task.key, str) and task.key.strip():
            if task.key in seen:
                found.append("%s: its key is also the key of task %d" % (label, seen[task.key]))
            seen.setdefault(task.key, position)
    if found:
        more = "" if len(found) <= SHOWN else " (and %d more)" % (len(found) - SHOWN)
        raise Refused("; ".join(found[:SHOWN]) + more)
    return tuple(sorted(tasks, key=lambda task: task.key))


def _plain(task: Task) -> Dict[str, Any]:
    return {
        "key": task.key,
        "title": task.title.strip(),
        "assignees": sorted({a.strip() for a in task.assignees}),
        "kind": task.kind,
        "detail": task.detail.strip(),
        "due": task.due.isoformat() if task.due else None,
        "priority": task.priority,
        "count": task.count,
        "path": task.path,
        "since": task.since.isoformat() if task.since else None,
    }


def snapshot(settings: CoreSettings, tasks: Sequence[Task], now: datetime) -> Dict[str, Any]:
    """The open tasks of the application, ready for JSON, the same shape in every one (SCHEMA). The whole list, every
    time. Refused when a task is off the contract: the mistake shows in the application, not in front of a manager."""
    return {
        "schema": SCHEMA,
        "kind": "tasks",
        "app": settings.app,
        "env": settings.env,
        "at": now.isoformat(),
        "tasks": [_plain(task) for task in _checked(tasks)],
    }


def _day(value: Any, name: str, label: str, found: List[str]) -> Optional[date]:
    if value is None or value == "":
        return None
    try:
        return date.fromisoformat(value)
    except TypeError, ValueError:
        found.append("%s: %s is not a date (YYYY-MM-DD)" % (label, name))
        return None


def read(document: Any) -> Snapshot:
    """A received document, checked: its application, its moment, its tasks. Refused whole, with every reason, when
    anything is off the contract. A field this version does not know is ignored: the contract only adds."""
    if not isinstance(document, Mapping) or document.get("schema") != SCHEMA or document.get("kind") != "tasks":
        raise Refused("not a snapshot of tasks of schema %d" % SCHEMA)
    app, rows = document.get("app"), document.get("tasks")
    if not isinstance(app, str) or not app.strip():
        raise Refused("the snapshot does not name its application")
    try:
        at = datetime.fromisoformat(str(document.get("at")))
    except ValueError:
        raise Refused("the snapshot does not say when it was made (at)") from None
    if not isinstance(rows, list):
        raise Refused("tasks is not a list")
    found: List[str] = []
    tasks: List[Task] = []
    for position, row in enumerate(rows, start=1):
        label = "task %d" % position
        if not isinstance(row, Mapping):
            found.append("%s: not an object" % label)
            continue
        tasks.append(
            Task(
                key=row.get("key", ""),
                title=row.get("title", ""),
                assignees=row.get("assignees") or (),
                kind=row.get("kind", OTHER),
                detail=row.get("detail") or "",
                due=_day(row.get("due"), "due", label, found),
                priority=row.get("priority", NORMAL),
                count=row.get("count", 1),
                path=row.get("path") or "",
                since=_day(row.get("since"), "since", label, found),
            )
        )
    if found:
        raise Refused("; ".join(found[:SHOWN]))
    return Snapshot(app.strip(), at, _checked(tasks))


def fingerprint(found: Snapshot) -> str:
    """The same for two snapshots that say the same tasks, whenever they were made: nothing to write when it did not
    change."""
    return hashlib.sha256(json.dumps([_plain(task) for task in found.tasks], sort_keys=True).encode("utf-8")).hexdigest()


def allowed(settings: CoreSettings, headers: Mapping[str, str]) -> bool:
    """The call presents the monitoring token the applications of this server share; no token set = nobody reads the
    tasks this way."""
    if not settings.monitoring_token:
        return False
    given = {k.lower(): v for k, v in headers.items()}.get(TOKEN_HEADER.lower(), "")
    return hmac.compare_digest(given.encode(), settings.monitoring_token.encode())


def fetch(name: str, base_url: str, token: str, timeout: float = TIMEOUT) -> Fetched:
    """GET <base_url>/tasks/export with the shared token: the snapshot of the application, or why there is none
    (unreachable, token refused, no tasks in this version, off the contract). Never raises, never shows the token."""
    url = base_url.rstrip("/") + EXPORT_PATH
    if urllib.parse.urlparse(url).scheme not in ("http", "https"):
        return Fetched(name, base_url, None, "the address must start with http:// or https://")
    request = urllib.request.Request(url, headers={TOKEN_HEADER: token, "Accept": "application/json"})  # noqa: S310
    try:
        with outgoing.urlopen(request, timeout=timeout) as answer:
            document = json.loads(outgoing.body(answer, seconds=3 * timeout).decode("utf-8"))
    except urllib.error.HTTPError as exc:
        why = (
            "does not publish its tasks in this version"
            if exc.code == 404
            else "answered %d%s" % (exc.code, ": the monitoring token is not the same" if exc.code in (401, 403) else "")
        )
        return Fetched(name, base_url, None, why)
    except ValueError:  # a page instead of JSON: a sign-in in front of the export
        return Fetched(name, base_url, None, "the answer is not a snapshot of tasks")
    except Exception as exc:  # noqa: BLE001 - unreachable, slow: said the same way
        return Fetched(name, base_url, None, "not reachable: %s" % hide(str(exc), token)[:200])
    try:
        return Fetched(name, base_url, read(document), "")
    except Refused as exc:
        return Fetched(name, base_url, None, "off the contract: %s" % exc)
