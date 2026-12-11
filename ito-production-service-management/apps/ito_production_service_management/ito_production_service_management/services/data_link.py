"""The link with Data Platform as the technical administrator reads it (lot 94, 30/11/2026: « dans tech admin je devrais
pouvoir voir que le lien avec data-platform fonctionne et que les données sont mappées et synchronisées »).

Read only when the page Data Platform opens, never on another screen: does Data answer and accept the token of the
application (connection), does it know the source of each kind of file and how many loads each holds (sources), do the business objects
they feed hold every row of the loads in place (mapping), and is each file loaded here held by Data, its rows in the
object (synchronisation). Each call waits QUICK seconds at most and is never asked again: a Data that does not answer is
said at once, the page does not wait the minute a load would.

Nothing here writes to Data; the withdrawals due are tried again by data_platform.withdraw_due (Retry now)."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional, Protocol, Sequence, Set

from ito_production_service_management.models import LOADS
from ito_production_service_management.services import data_platform
from ito_production_service_management.services.context import Work
from ito_production_service_management.settings import KINDS, Settings

QUICK = 10  # seconds a call of the page waits for Data
OK, WARN, FAIL, NONE = "ok", "warning", "failed", "none"
RANK = {NONE: 0, OK: 1, WARN: 2, FAIL: 3}
KIND_LABELS = {"contracts": "Contracts", "services": "Services", "budget": "Budget", "recharges": "Recharges", "entities": "Entities"}


class Reached(Protocol):
    """What the page asks of Data (bnp_data.client, or the store of the tests)."""

    def loads(self, source: str) -> List[Dict[str, Any]]: ...

    def count(self, entity: str, where: Sequence[str] = ()) -> int: ...


@dataclass
class SourceState:
    """A source of ITO Production Service Management in Data, and the business object it feeds."""

    kind: str
    label: str
    name: str
    entity: str
    state: str = NONE
    said: str = ""
    loads: int = 0  # loads in place
    rows: int = 0  # their rows
    last: Optional[Dict[str, Any]] = None  # the newest load in place
    object_rows: Optional[int] = None
    object_state: str = NONE
    object_said: str = ""


@dataclass
class FileState:
    """A file loaded here, and where Data stands with it."""

    id: int
    name: str
    kind: str
    label: str  # Contracts, Services, Budget
    loaded_at: datetime
    rows: int  # rows read here
    source: str = ""
    load: Optional[int] = None
    data_rows: Optional[int] = None
    object_rows: Optional[int] = None
    state: str = NONE
    said: str = ""


@dataclass
class Link:
    """The page Data Platform: the connection, the sources and their objects, each file."""

    url: str
    env: str
    state: str = NONE
    said: str = ""
    ms: Optional[int] = None  # how long Data took to answer its first call
    sources: List[SourceState] = field(default_factory=list)
    files: List[FileState] = field(default_factory=list)
    due: int = 0  # files undone, their load still to withdraw from Data
    # what the server of the application reaches at DATA_URL (30/11/2026: a 404 of Data seen from the server, never from a
    # browser): each address asked and where it ended, the version of Data there, the application its token is
    hops: List[Hop] = field(default_factory=list)
    data_version: str = ""
    data_app: str = ""
    probe_said: str = ""

    @property
    def redirected(self) -> List[Hop]:
        return [h for h in self.hops if h.final != h.asked]

    @property
    def connected(self) -> bool:
        return self.state in (OK, WARN) and self.ms is not None

    @property
    def held(self) -> int:
        return sum(1 for f in self.files if f.state == OK)

    @property
    def problems(self) -> List[FileState]:
        return [f for f in self.files if f.state in (WARN, FAIL)]


@dataclass
class Hop:
    """One call of the page: the address asked, the one that answered (after redirections), its status."""

    asked: str
    final: str
    status: int


def loaded_kinds(session: Work) -> Set[str]:
    """The kinds of file loaded here at least once and not undone: what a business screen has to show."""
    return {r["kind"] for r in session.read("SELECT DISTINCT kind FROM psm_loads WHERE undone_at IS NULL")}


def worst(*states: str) -> str:
    return max(states, key=lambda s: RANK[s], default=NONE)


def reached(settings: Settings) -> Reached:
    """What the page asks: the store put in place (the tests), else Data with QUICK calls. data_platform.DataError
    without DATA_URL (lot 96: no file is loaded without Data, a workstation too)."""
    given = data_platform._given[0]
    if given is not None:
        return given  # type: ignore[return-value]  # the store of the tests answers both
    data_platform.store_of(settings)
    return _Quick(settings.data_url, settings.data_token)


class _Quick:
    """Data asked once, QUICK seconds at most: the loads of a source (DataWriter), the rows of an object (Client); each
    call kept in hops, where it was asked and where it ended."""

    def __init__(self, url: str, token: str) -> None:
        from bnp_data.client import Client, DataWriter

        self.url, self.token = url, token
        self.hops: List[Hop] = []
        self.writer = DataWriter(url, token, call=self.call, sleep=_no_wait)
        self.client = Client(url, token, fetch=lambda u, t, b: self.call("GET" if b is None else "POST", u, t, b), sleep=_no_wait)

    def call(self, method: str, url: str, token: str, body: Optional[bytes] = None) -> Any:
        return _call(method, url, token, body, self.hops)

    def loads(self, source: str) -> List[Dict[str, Any]]:
        return self.writer.loads(source)

    def count(self, entity: str, where: Sequence[str] = ()) -> int:
        return self.client.count(entity, where)

    def probe(self, found: Link) -> None:
        """What the server reaches at DATA_URL: the version of Data (/health/info, open to anyone), and the application
        its token is (/api/v1/objects); said, never raised."""
        base = self.url.rstrip("/")
        try:
            info = self.call("GET", base + "/health/info", "")
            found.data_version = "%s %s" % (info.get("app", "?"), info.get("version", "?")) if isinstance(info, dict) else "?"
        except Exception as exc:  # noqa: BLE001
            found.probe_said = "Its card (/health/info): %s" % _said(exc)
        try:
            objects = self.call("GET", base + "/api/v1/objects", self.token)
            found.data_app = str(objects.get("application", "")) if isinstance(objects, dict) else ""
        except Exception as exc:  # noqa: BLE001
            found.probe_said = (found.probe_said + "; " if found.probe_said else "") + "Its token (/api/v1/objects): %s" % _said(exc)
        found.hops = list(self.hops)


def _no_wait(_: float) -> None:
    """Never asked again: the page says what Data answered."""


def _call(method: str, url: str, token: str, body: Optional[bytes] = None, hops: Optional[List[Hop]] = None) -> Any:
    """One call of the interface of Data, QUICK seconds at most; any failure is a DataUnavailable (never asked again).
    hops: where it was asked and where it ended (a redirection followed on the way)."""
    from bnp_data.client import DataUnavailable

    if urllib.parse.urlparse(url).scheme not in ("http", "https"):
        raise DataUnavailable("DATA_URL must be an http or https address")
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    if body is not None:
        headers["Content-Type"] = "application/json; charset=utf-8"
    request = urllib.request.Request(url, data=body, headers=headers, method=method)  # noqa: S310 (scheme checked above)
    try:
        with urllib.request.urlopen(request, timeout=QUICK) as response:  # noqa: S310 (scheme checked above)
            _hop(hops, url, response.geturl(), response.status)
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        _hop(hops, url, exc.geturl() or url, exc.code)
        raise DataUnavailable("Data refused: %s %s" % (exc.code, _error_of(exc))) from exc
    except Exception as exc:  # noqa: BLE001  (network, timeout: said as it is)
        _hop(hops, url, url, 0)
        raise DataUnavailable("Data did not answer within %d s: %s" % (QUICK, exc)) from exc


def _hop(hops: Optional[List[Hop]], asked: str, final: str, status: int) -> None:
    if hops is not None:
        hops.append(Hop(_shown(asked), _shown(final), status))


def _shown(url: str) -> str:
    """An address as the page shows it: scheme, host and path, never a query (where = conditions on rows)."""
    parts = urllib.parse.urlsplit(url)
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc.rsplit("@", 1)[-1], parts.path, "", ""))


def _error_of(exc: urllib.error.HTTPError) -> str:
    try:
        return str(json.loads(exc.read().decode("utf-8")).get("error", "")) or str(exc.reason)
    except Exception:  # noqa: BLE001  (an answer that is not of Data: its reason only)
        return str(exc.reason)


def _said(exc: BaseException) -> str:
    return str(exc) or type(exc).__name__


# ---------------------------------------------------------------- the page


def link(session: Work, settings: Settings) -> Link:
    """Everything the page says, read now."""
    found = Link(settings.data_url, settings.env or "DEV")
    found.files = _files(session)
    found.due = sum(1 for f in found.files if f.state == "due")
    found.sources = [SourceState(kind, KIND_LABELS[kind], settings.source_of(kind), settings.object_of(kind)) for kind in KINDS]
    try:
        asked = reached(settings)
    except data_platform.DataError as exc:
        found.state, found.said = FAIL, str(exc)
        _here_only(found, FAIL, "Not in Data: Data Platform is not set")
        return found
    by_source: Dict[str, Dict[int, Dict[str, Any]]] = {}
    for source in found.sources:
        started = time.monotonic()
        try:
            loads = asked.loads(source.name)
        except Exception as exc:  # noqa: BLE001  whatever Data answered, said on the page
            source.state, source.said = FAIL, _said(exc)
            if found.ms is None and not _answered(exc):  # the very first call did not reach Data: nothing more to ask
                found.state, found.said = FAIL, _said(exc)
                if isinstance(asked, _Quick):
                    asked.probe(found)
                _here_only(found, FAIL, "Data does not answer: not checked")
                return found
            continue
        if found.ms is None:
            found.ms = int((time.monotonic() - started) * 1000)
        placed = [each for each in loads if each.get("in_place") and each.get("status") != "open"]
        by_source[source.name] = {int(each["load"]): each for each in placed}
        source.loads, source.rows = len(placed), sum(int(each.get("rows") or 0) for each in placed)
        source.last = placed[0] if placed else None
        source.state, source.said = OK, "%d load(s) in place, %d row(s)" % (source.loads, source.rows)
        _object(asked, source)
    if isinstance(asked, _Quick):
        asked.probe(found)
    if found.ms is None:  # every source refused: Data answered, the token or the set-up is wrong
        found.state = FAIL
        found.said = "Data answers but refuses the application: %s" % found.sources[0].said
        if all(" 404 " in source.said for source in found.sources):  # 30/11/2026, seen at the bank
            found.said = "This server reaches %s, which does not know the address of the loads of a source (404)%s." % (
                found.data_version or "something that does not say it is Data",
                ", after a redirection" if found.redirected else "",
            )
    else:
        found.state, found.said = OK, "Data answers and accepts the token of the application (%d ms)." % found.ms
    entities = {s.name: s.entity for s in found.sources}
    for file in found.files:
        _file(asked, file, by_source, entities)
    found.state = worst(found.state, *(s.state for s in found.sources), *(s.object_state for s in found.sources))
    found.state = worst(found.state, *(f.state for f in found.files))
    return found


def _answered(exc: BaseException) -> bool:
    """Data answered, refusing (a source it does not know, a token it does not take): not a connection that fails."""
    return str(exc).startswith("Data refused") or isinstance(exc, (LookupError, ValueError))


def _object(asked: Reached, source: SourceState) -> None:
    """The rows of the business object, against the rows of the loads in place of the source that feeds it."""
    try:
        source.object_rows = int(asked.count(source.entity))
    except Exception as exc:  # noqa: BLE001
        source.object_state, source.object_said = FAIL, "Not read: %s" % _said(exc)
        return
    if source.object_rows == source.rows:
        source.object_state, source.object_said = OK, "Every row of the loads in place"
    else:
        source.object_state = WARN
        source.object_said = "%d row(s) for %d in the loads in place: not built again yet, or its mapping changed in Data" % (
            source.object_rows,
            source.rows,
        )


def _files(session: Work) -> List[FileState]:
    """The files loaded here and not undone, the newest first, and those undone whose load is still in Data."""
    found = []
    for f in LOADS.find(session, "undone_at IS NULL OR data_withdraw_due", order="id DESC"):
        state = "due" if f.data_withdraw_due else NONE
        label = KIND_LABELS.get(f.kind, f.kind)
        found.append(FileState(f.id, f.file_name, f.kind, label, f.loaded_at, f.rows, f.data_source or "", f.data_load, state=state))
    return found


def _here_only(found: Link, state: str, said: str) -> None:
    for file in found.files:
        if file.state == "due":
            file.state, file.said = WARN, "Undone here, still to withdraw from Data"
        else:
            file.state, file.said = state, said


def _file(asked: Reached, file: FileState, by_source: Dict[str, Dict[int, Dict[str, Any]]], entities: Dict[str, str]) -> None:
    if file.state == "due":
        file.state, file.said = WARN, "Undone here, still to withdraw from Data (tried every hour)"
        return
    if file.load is None:
        file.state, file.said = FAIL, "Not in Data: loaded here without its load there"
        return
    held = by_source.get(file.source)
    if held is None:
        file.state, file.said = FAIL, "Not checked: Data did not give the loads of %s" % (file.source or "its source")
        return
    load = held.get(file.load)
    if load is None:
        file.state, file.said = FAIL, "No longer in Data: load %d of %s is not in place" % (file.load, file.source)
        return
    file.data_rows = int(load.get("rows") or 0)
    entity = entities.get(file.source, "")
    origin = str(load.get("origin") or "")
    if not origin or not entity:
        file.state, file.said = OK, "In Data"
        return
    try:
        file.object_rows = int(asked.count(entity, ["load = %s" % origin]))
    except Exception as exc:  # noqa: BLE001
        file.state, file.said = WARN, "In Data; its rows in %s not read: %s" % (entity, _said(exc))
        return
    if file.object_rows == file.data_rows:
        file.state, file.said = OK, "In Data and in %s" % entity
    else:
        file.state = WARN
        file.said = "In Data, %d row(s) of %d in %s: not built again yet, or its mapping changed" % (
            file.object_rows,
            file.data_rows,
            entity,
        )
