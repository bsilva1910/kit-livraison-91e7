"""What a page reads once (lot 33, 05/11/2026, then 10/11/2026): the work of a request that only reads one page keeps
what it has already read of the base (the organisation, the reference, the slots built, a view), so that the services of
a page do not each ask for it again. Asked by the screens for a GET (deps.get_session); anything written in the same
transaction forgets everything (context.Unit counts the writes), and a work that did not ask keeps nothing: every call
reads the base.

Lot 83 (consigne du 25/11/2026): the slots built and the views (KEPT) also stay from one page to the next, and for each
team unfolded, as long as nothing is written. A page reads first a stamp: the seal of the last line of the journal
(every write puts one there, a file loaded from the command line too; a seal carries the one before it, so the same
seal is the same history), the day, the database. Any statement of this server that is not a read (context.WRITES,
counted by context.Unit), a backup put back or the base emptied (forget) throws away what is kept. What a page built is
kept only once its transaction has ended (keep), and only if nothing was written in the meantime. The rows of the
contract are plain dataclasses, tied to no connection. PAGE_CACHE=0 in the environment turns it off."""

from __future__ import annotations

import os
import threading
from collections import OrderedDict
from datetime import date
from typing import Any, Callable, Dict, Hashable, Optional, Tuple

from ito_production_service_management.services import context
from ito_production_service_management.services.context import Unit

ONE_PAGE = "slots_built"  # in the info of a work that reads one page
AT = "slots_built_at"  # the count of writes of the work when it was last kept
STAMP = "page_stamp"  # in the info of a work that reads one page: (stamp, writes of the server counted when it began)
BUILT = "page_built"  # what this page built that may be kept for the next ones
# the first word of the keys kept from one page to the next: the costly reads, then (lot 93) what every page asks the
# base again, a round trip each: values no page changes in place (a bool, a frozenset, tuples copied by their reader)
KEPT = ("slots", "view", "budget lines", "described", "units", "countries", "heads", "fictive")
MAX_KEPT = 30  # reads kept at most, the oldest goes first

_lock = threading.Lock()
_kept: OrderedDict[Tuple[Hashable, Hashable], Any] = OrderedDict()
_kept_at = [-1]  # the writes of the server counted when what is kept was kept: any write since throws it all away


def enabled() -> bool:
    return (os.environ.get("PAGE_CACHE") or "1").strip().lower() not in ("0", "false", "no", "off")


def forget() -> None:
    """Nothing kept any more (a backup put back, the base emptied, a test that starts)."""
    with _lock:
        context.wrote()
        _kept.clear()


def _stamp(work: Unit, database: str, today: date) -> Hashable:
    last = work.read("SELECT event_id, hash FROM psm_journal_seals ORDER BY event_id DESC LIMIT 1")
    return (database, today, (last[0]["event_id"], last[0]["hash"]) if last else None)


def one_page(work: Unit, database: str = "", today: Optional[date] = None) -> None:
    work.info[ONE_PAGE] = {}
    work.info[AT] = work.written
    if database and enabled():
        writes = context.WRITES[0]
        work.info[STAMP] = (_stamp(work, database, today or date.today()), writes)
        work.info[BUILT] = {}


def once[T](work: Unit, key: Hashable, make: Callable[[], T]) -> T:
    """What make() gives, read once for the page under this key."""
    kept = work.info.get(ONE_PAGE)
    if kept is None:
        return make()
    if work.info.get(AT) != work.written:  # something was written: nothing read before it holds
        kept.clear()
        work.info[AT] = work.written
        work.info.pop(STAMP, None)  # written: nothing of this page is kept, nor taken from what is kept
    if key not in kept:
        kept[key] = _between_pages(work, key, make)
    found: T = kept[key]
    return found


def _between_pages[T](work: Unit, key: Hashable, make: Callable[[], T]) -> T:
    began = work.info.get(STAMP)
    if began is None or not isinstance(key, tuple) or not key or key[0] not in KEPT:
        return make()
    stamp, writes = began
    with _lock:
        if _kept_at[0] != context.WRITES[0]:
            _kept.clear()  # written since: nothing kept holds
        if writes == context.WRITES[0] and (stamp, key) in _kept:
            _kept.move_to_end((stamp, key))
            found: T = _kept[(stamp, key)]
            return found
    made = make()
    built: Dict[Hashable, Any] = work.info[BUILT]
    built[key] = made
    return made


def drop(work: Unit) -> None:
    """A page that failed keeps nothing."""
    work.info.pop(STAMP, None)


def keep(work: Unit) -> None:
    """Once the transaction of a page has ended: what it built kept for the next pages, if nothing was written since it
    began (by this page or by any other request of the server)."""
    began, built = work.info.pop(STAMP, None), work.info.pop(BUILT, None)
    if began is None or not built or work.written != work.info.get(AT):
        return
    stamp, writes = began
    with _lock:
        if writes != context.WRITES[0]:
            return
        if _kept_at[0] != writes or any(old != stamp for old, _ in _kept):
            _kept.clear()  # the base has moved on: what was read before goes
        _kept_at[0] = writes
        for key, value in built.items():
            _kept[(stamp, key)] = value
            _kept.move_to_end((stamp, key))
        while len(_kept) > MAX_KEPT:
            _kept.popitem(last=False)


def kept_count() -> int:
    with _lock:
        if _kept_at[0] != context.WRITES[0]:
            _kept.clear()
        return len(_kept)
