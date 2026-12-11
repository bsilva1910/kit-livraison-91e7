"""Every file of the business kept in Data Platform first, as HC Monitoring does (its lot 92: « chargeables depuis
l'application, mais stockées dans Data Platform »).

A file is read and checked here, nothing written anywhere. When it is loaded:

1. its rows (the number of each in the file, its cells under the names of the columns) are sent to Data, into the source
   of its kind (Settings.source_of: psm_contracts, psm_services, psm_budget), all of them or nothing;
2. Data gives that load back: it must be exactly what was sent, otherwise the load is withdrawn from Data and refused;
3. what Data gave back is loaded here by the service of its kind; the load (psm_loads) keeps the source and the number
   of the load in Data. Should the load fail here, or its transaction not be kept, it is withdrawn from Data: nothing is
   kept anywhere.

Undoing a load withdraws it from Data: marked due (psm_loads.data_withdraw_due) in the same transaction, withdrawn right
after the request and, should Data not answer then, at each round of housekeeping. The sources, their objects and who
reads them are set up in Data like any other source: nothing of it is written here but their names.

Without DATA_URL no file is loaded, on a workstation too. The tests put a store of their own in place (use)."""

from __future__ import annotations

import json
import logging
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, Iterator, List, Optional, Protocol, Sequence, Tuple

from ito_production_service_management.models import LOADS, NEW, Load
from ito_production_service_management.settings import Settings

LOG = logging.getLogger("ito_production_service_management.data_platform")
KEPT = ("load", "row")  # what Data holds beside the cells of a row
Row = Tuple[int, Dict[str, Any]]  # a row of a file: its number there, its cells by the name of their column


class DataError(Exception):
    """Data could not keep or give back the file: nothing is loaded, the message says why."""


class Store(Protocol):
    """What the application asks of Data (bnp_data.client), or of a store of the tests."""

    def send(self, source: str, rows: Iterable[Tuple[str, Dict[str, Any]]], origin: str) -> int: ...

    def load_rows(self, source: str, load: int) -> Iterator[Tuple[str, Dict[str, Any]]]: ...

    def withdraw(self, source: str, load: int) -> Any: ...


@dataclass
class Sent:
    """A load kept in Data: its source and its number there."""

    source: str
    load: int


_given: List[Optional[Store]] = [None]  # a store put in place (the tests)


def use(store: Optional[Store]) -> None:
    """Put a store in place of Data (None: Data of the settings again)."""
    _given[0] = store


def store_of(settings: Settings) -> Store:
    """The store the loads go to: the one put in place, else Data of the settings; refused without DATA_URL."""
    if _given[0] is not None:
        return _given[0]
    if settings.data_url:
        return _client(settings)
    raise DataError("Data Platform is not set (DATA_URL, DATA_TOKEN): no file is loaded until it is.")


def _client(settings: Settings) -> Store:
    from bnp_data.client import DataWriter  # the client of Data, copied from bnp-data (libs/datalayer, bnp_data.sync)

    store: Store = DataWriter(settings.data_url, settings.data_token)
    return store


# ---------------------------------------------------------------- a row, as Data holds it


def wire(origin: str, number: int, cells: Dict[str, Any]) -> Tuple[str, Dict[str, Any]]:
    """The key and the values of a row in Data: its load, its number in the file, its cells."""
    values: Dict[str, Any] = {"load": origin, "row": number}
    values.update(cells)
    return "%s:%07d" % (origin, number), values


def unwire(values: Dict[str, Any]) -> Row:
    """A row given back by Data, as the file gave it (wire, the other way)."""
    return int(values["row"]), {name: raw for name, raw in values.items() if name not in KEPT}


def unique(origin: str) -> str:
    """The origin of a load, made unique for good: each load of a source holds its own keys in Data, and the numbers here
    start again on a base rebuilt or a copy put back."""
    return "%s-%s" % (origin, uuid.uuid4().hex[:12])


def plain_rows(rows: Sequence[Row]) -> List[Row]:
    """The rows as Data keeps them (JSON): a date becomes its text, a whole float stays a float."""
    return [(n, json.loads(json.dumps(cells, default=str))) for n, cells in rows]


# ---------------------------------------------------------------- a load


def keep(settings: Settings, kind: str, rows: Sequence[Row], origin: str) -> Tuple[Sent, List[Row]]:
    """The rows sent to Data and given back: exactly what was sent, otherwise the load is withdrawn and refused."""
    store = store_of(settings)
    source = settings.source_of(kind)
    origin = unique(origin)
    sent_rows = plain_rows(rows)
    try:
        load = store.send(source, (wire(origin, n, cells) for n, cells in sent_rows), origin)
    except Exception as exc:  # noqa: BLE001  any failure of Data refuses the load, its reason said
        raise DataError("Data Platform did not keep the file (%s): nothing is loaded." % _said(exc)) from exc
    sent = Sent(source, load)
    try:
        back = sorted((unwire(values) for _, values in store.load_rows(source, load)), key=lambda r: r[0])
    except Exception as exc:  # noqa: BLE001
        withdraw(settings, sent)
        raise DataError("Data Platform did not give the file back (%s): nothing is loaded." % _said(exc)) from exc
    if back != sorted(sent_rows, key=lambda r: r[0]):
        withdraw(settings, sent)
        raise DataError("Data Platform did not give the file back as it was sent: nothing is loaded.")
    LOG.info("%s: %d row(s) kept in Data, source %s, load %d", origin, len(rows), source, load)
    return sent, back


def withdraw(settings: Settings, sent: Sent) -> bool:
    """The load taken out of Data; False when Data could not take it now (said in the technical journal)."""
    try:
        store_of(settings).withdraw(sent.source, sent.load)
        return True
    except Exception as exc:  # noqa: BLE001  said, tried again by the caller
        LOG.warning("The load %d of %s could not be withdrawn from Data now: %s", sent.load, sent.source, _said(exc))
        return False


def loaded[T](
    work: Any,
    settings: Settings,
    kind: str,
    rows: Sequence[Row],
    *,
    file_name: str,
    by: str,
    at: Any,
    load: Callable[[Load, List[Row]], T],
) -> T:
    """A file loaded through Data (keep), then here by load(the load written in psm_loads, the rows Data gave back).
    Should the load fail here, or the transaction not be kept (context.if_undone), the load is withdrawn from Data:
    nothing is kept anywhere."""
    from ito_production_service_management.services.context import if_undone

    store_of(settings)  # refused at once without Data
    if withdraw_due(work, settings):
        # Data takes out only the last load of a source: a load undone must leave it before the next one comes
        raise DataError("A file undone is still in Data Platform, which does not answer: load this file once it is withdrawn.")
    sent, back = keep(settings, kind, rows, kind)
    try:
        row = Load(id=NEW, kind=kind, file_name=file_name, loaded_at=at, loaded_by=by, rows=len(back))
        row.data_source, row.data_load = sent.source, sent.load
        LOADS.insert(work, row)
        out = load(row, back)
    except BaseException:
        withdraw(settings, sent)
        raise
    if_undone(work, lambda: _withdrawn(settings, sent))  # the base that does not keep the file: withdrawn too
    return out


def _withdrawn(settings: Settings, sent: Sent) -> None:
    if not withdraw(settings, sent):
        LOG.error("The load %d of %s stays in Data, the base did not keep its file: withdraw it there", sent.load, sent.source)


WITHDRAW_AFTER = "data_withdraw_after"  # in the info of a work: a load of Data to withdraw once it has ended


def undone(work: Any, load: Load, at: Any, by: str) -> None:
    """A file undone here: its load in Data marked to withdraw, written with the undo (neither kept without the other),
    then withdrawn once the request has ended (ui_web/deps.py) and at each round of housekeeping."""
    load.undone_at, load.undone_by = at, by
    load.data_withdraw_due = load.data_load is not None
    LOADS.update(work, load, "undone_at", "undone_by", "data_withdraw_due")
    if load.data_withdraw_due:
        work.info[WITHDRAW_AFTER] = True


def withdraw_due(work: Any, settings: Settings) -> int:
    """The withdrawals Data could not take when their load was undone, tried again (each round of housekeeping): how many
    are still due."""
    left = 0
    for row in LOADS.find(work, "data_withdraw_due", order="id"):
        if withdraw(settings, Sent(row.data_source or "", int(row.data_load or 0))):
            row.data_withdraw_due = False
            LOADS.update(work, row, "data_withdraw_due")
        else:
            left += 1
    return left


def withdraw_after(ctx: Any) -> None:
    """The withdrawals due, in a transaction of their own once the request that undid a load has ended."""
    from ito_production_service_management.services.context import database_session

    try:
        with database_session(ctx) as work:
            withdraw_due(work, ctx.settings)
    except Exception:  # noqa: BLE001  tried again at the next round of housekeeping
        LOG.exception("The withdrawals due from Data could not be tried now")


def missing(store: Any, kept: Sequence[Tuple[str, int]]) -> List[Tuple[str, int]]:
    """Of the loads kept here (source, load), those Data no longer holds in place (the check of the installation)."""
    held: Dict[str, set] = {}
    for source in sorted({source for source, _ in kept}):
        held[source] = {int(each["load"]) for each in store.loads(source) if each.get("in_place", True)}
    return [(source, load) for source, load in kept if load not in held[source]]


def _said(exc: BaseException) -> str:
    return str(exc) or type(exc).__name__


# ---------------------------------------------------------------- a store of the tests


@dataclass
class MemoryStore:
    """Data as the tests see it: each source its loads (held), each load its rows as sent (values copied through JSON, as
    Data keeps them). failing: the next call of that name fails."""

    held: Dict[str, Dict[int, List[Tuple[str, Dict[str, Any]]]]] = field(default_factory=dict)
    withdrawn: List[Tuple[str, int]] = field(default_factory=list)
    failing: List[str] = field(default_factory=list)
    changed: Optional[Callable[[Dict[str, Any]], Dict[str, Any]]] = None  # a row Data would give back otherwise
    # the object each source feeds, as the set-up of Data does, and rows it lacks
    feeds: Dict[str, str] = field(
        default_factory=lambda: {"psm_" + kind: "psm_" + kind for kind in ("contracts", "services", "budget", "recharges", "entities")}
    )
    unbuilt: int = 0
    origins: Dict[int, str] = field(default_factory=dict)
    _next: int = 0

    def _fail(self, name: str) -> None:
        if name in self.failing:
            self.failing.remove(name)
            raise ConnectionError("Data Platform does not answer")

    def send(self, source: str, rows: Iterable[Tuple[str, Dict[str, Any]]], origin: str) -> int:
        self._fail("send")
        taken = [(k, json.loads(json.dumps(v))) for k, v in rows]
        held = {key for load in self.held.get(source, {}).values() for key, _ in load}
        if held & {key for key, _ in taken}:  # as Data: each load adds to the others, a key belongs to one
            raise ValueError("Data refused: 409 a key is already held by another load of %s" % source)
        self._next += 1
        self.held.setdefault(source, {})[self._next] = taken
        self.origins[self._next] = origin
        return self._next

    def load_rows(self, source: str, load: int) -> Iterator[Tuple[str, Dict[str, Any]]]:
        self._fail("load_rows")
        for key, values in sorted(self.held.get(source, {}).get(load, [])):
            yield key, (self.changed(dict(values)) if self.changed else dict(values))

    def withdraw(self, source: str, load: int) -> None:
        self._fail("withdraw")
        self.held.get(source, {}).pop(load, None)
        self.withdrawn.append((source, load))

    def loads(self, source: str) -> List[Dict[str, Any]]:
        self._fail("loads")
        if source not in self.feeds:
            raise LookupError("Data refused: 403 Source %s is not sent by ito-production-service-management." % source)
        held = self.held.get(source, {})
        return [
            {"load": n, "status": "loaded", "rows": len(held[n]), "origin": self.origins.get(n, ""), "in_place": True}
            for n in sorted(held, reverse=True)
        ]

    def count(self, entity: str, where: Sequence[str] = ()) -> int:
        """The rows of a business object: those of the loads of the source that feeds it, less unbuilt."""
        self._fail("count")
        sources = [source for source, fed in self.feeds.items() if fed == entity]
        if not sources:
            raise LookupError("Data refused: 404 No object %s." % entity)
        wanted = [w.split(" = ", 1)[1] for w in where if w.startswith("load = ")]
        rows = [v for load in self.held.get(sources[0], {}).values() for _, v in load if not wanted or v.get("load") == wanted[0]]
        return max(0, len(rows) - self.unbuilt)
