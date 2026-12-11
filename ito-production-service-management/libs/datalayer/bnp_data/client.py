"""The client of the Data application, for the applications that read the business objects (16/11/2026), and since
0.18.0 (29/11/2026) for those that send the rows of a source of Data (DataWriter).

An application names what it reads in its manifest (config/donnees.txt: its fields, its rows, its mode), sends it once
per delivery (send_manifest), and reads each business object through the interface of Data with its own token (read).
It receives the fields and the rows its subscription accepted, nothing else. In copy mode, save() keeps the rows in its
own staging table (<prefix>_src_records, source "d_<object>"), so that its screens keep working when Data does not
answer; in direct mode it reads at each need.

Settings of the application (its .env): DATA_URL (the address of Data in its environment) and DATA_TOKEN (its token,
given by the technical administrator of Data). Nothing else.

A source the application already declares can also take its rows from its subscription (17/11/2026, TPRM Platform:
"l'application porte les abonnements, la plateforme intègre, qualifie et organise les sources"): its setting becomes
data:<object>[#<name>] (DataReader), and the collection layer loads it as it loads a file or a table.

0.15.0 (25/11/2026, Bruno, TPRM crashing as it read Data: "ça doit être fluide et résilient si toutes les applis
pointent sur data-platform", "dire que ça sort en erreur n'est pas une solution"): the rows come page after page by
the key of the last row read (after), a page of the object at a time, never the object whole on either side
(DataReader.stream, which the collection layer takes one row at a time). A page that fails on the way (network, Data
busy or restarting) is asked again where it stopped, waiting longer each time (RETRIES); only a refusal (token, no
subscription) or a Data that stays away fails the read. first_row() and sample() read one page only."""

from __future__ import annotations

import hashlib
import json
import logging
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from dataclasses import field as attribute
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, Iterator, List, Mapping, Optional, Sequence, Tuple

from bnp_data import app, loader
from bnp_data.common import Collected
from bnp_data.declared import Record
from bnp_data.readers import SourceUnavailable
from bnp_shared.interfaces import Writes

LOG = logging.getLogger(__name__)
MANIFEST = "donnees.txt"
PAGE = 1000  # rows asked a page when copying an object (0.16.0: what Data gives at most; 5 000 in 0.15.0)
RETRIES = (1.0, 2.0, 5.0, 10.0, 20.0, 30.0)  # seconds waited before asking a page again: about a minute in all
TIMEOUT = 120  # seconds for one page
SCREEN = 100  # rows of a page of a search (a screen): Data reads them before the copies of whole objects
KEYS = 200  # rows asked by their keys in one call
Fetch = Callable[[str, str, Optional[bytes]], Any]
URL_VARIABLE, TOKEN_VARIABLE = "DATA_URL", "DATA_TOKEN"


class DataUnavailable(SourceUnavailable):
    """Data did not answer, or refused: the copy kept stays as it is."""


class DataInterrupted(DataUnavailable):
    """A page that did not come for a reason that passes (network, timeout, Data busy or restarting: no answer, 429 or
    5xx): asked again (0.15.0). A refusal (4xx) is a DataUnavailable, never asked again."""


def _http(url: str, token: str, body: Optional[bytes] = None) -> Any:
    if urllib.parse.urlparse(url).scheme not in ("http", "https"):
        raise DataUnavailable("DATA_URL must be an http or https address")
    headers = {"Accept": "application/json", "Authorization": "Bearer " + token}
    if body is not None:
        headers["Content-Type"] = "text/plain; charset=utf-8"
    request = urllib.request.Request(url, data=body, headers=headers, method="POST" if body is not None else "GET")  # noqa: S310
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:  # noqa: S310 (scheme checked above)
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        why = "Data refused: %s %s" % (exc.code, _said(exc))
        raise (DataInterrupted(why) if exc.code == 429 or exc.code >= 500 else DataUnavailable(why)) from exc
    except Exception as exc:  # noqa: BLE001  (network, timeout, an answer cut: asked again)
        raise DataInterrupted("Data did not answer: %s" % exc) from exc


def _said(exc: urllib.error.HTTPError) -> str:
    try:
        return str(json.loads(exc.read().decode("utf-8")).get("error", "")) or str(exc.reason)
    except Exception:  # noqa: BLE001  (an answer that is not ours: its reason only)
        return str(exc.reason)


@dataclass
class Page:
    """One page of an object: its rows, beside each one the entries of its referentials, and where the next starts."""

    items: List[Dict[str, Any]]
    entries: List[Dict[str, str]]
    fields: List[str]
    built_at: Optional[str]


@dataclass
class Found:
    """One page of a search: its rows, the `after` of the next page (None: the last), how many rows fit in all
    (first page only), when the object was last built."""

    items: List[Dict[str, Any]]
    next: Optional[str]
    total: Optional[int]
    built_at: Optional[str]
    expanded: Dict[str, Dict[str, Any]] = attribute(default_factory=dict)  # {field: {"object", "items": {key: row}}}

    def linked(self, name: str, value: Any) -> Optional[Dict[str, Any]]:
        """The row a value of a field followed (expand) points to, None when Data gives none."""
        key = "" if value is None else str(value).strip().upper()
        found: Optional[Dict[str, Any]] = self.expanded.get(name, {}).get("items", {}).get(key)
        return found


@dataclass
class Changes:
    """What changed in an object since a read: the rows new or changed by their key, the keys to take out of the
    copy, what to give as `since` next time, and whether the object is to be read whole again instead."""

    rows: Dict[str, Dict[str, Any]]
    removed: List[str]
    until: str
    resync: bool


@dataclass
class Client:
    url: str
    token: str
    fetch: Optional[Fetch] = None  # None: HTTP, looked up at each call
    sleep: Callable[[float], None] = time.sleep

    def _fetch(self, url: str, token: str, body: Optional[bytes]) -> Any:
        return (self.fetch or _http)(url, token, body)

    def _address(self, path: str) -> str:
        return self.url.rstrip("/") + path

    def _patient(self, url: str) -> Any:
        """A page, asked again while what stops it passes (DataInterrupted), longer each time; then it fails."""
        for wait in RETRIES + (None,):
            try:
                return self._fetch(url, self.token, None)
            except DataInterrupted as exc:
                if wait is None:
                    raise
                LOG.warning("Data, %s: %s; asked again in %.0f s", url.split("?")[0], exc, wait)
                self.sleep(wait)
        raise AssertionError("unreachable")  # pragma: no cover

    def pages(self, entity: str, size: Optional[int] = None) -> Iterator[Page]:
        """The pages of a business object, one at a time: each read on from the key of the last row of the one
        before (after), so that a page that failed is asked again where it stopped. A Data before 0.15.0 (no "next"
        in its answer) is read by page number, as before."""
        size = size or PAGE
        after: Optional[str] = None
        number, read, first_built = 1, 0, None
        while True:
            query = "size=%d&" % size + ("after=%s" % urllib.parse.quote(after, safe="") if after is not None else "page=%d" % number)
            answer = self._patient(self._address("/api/v1/objects/%s?%s" % (urllib.parse.quote(entity), query)))
            answer = answer if isinstance(answer, dict) else {}
            items = [dict(i) for i in answer.get("items", [])]
            given = answer.get("entries", [])
            built = answer.get("built_at")
            if number == 1:
                first_built = built
            elif built != first_built:
                LOG.warning("Data, object %s: built again while it was read; the rows after this page are the new ones", entity)
                first_built = built
            renamed = dict(answer.get("renames") or {})
            columns = [renamed.get(f, f) for f in answer.get("fields", [])]  # under the names the items carry
            yield Page(items, [dict(given[n]) if n < len(given) else {} for n in range(len(items))], columns, built)
            read += len(items)
            if "next" in answer:
                if not answer["next"] or not items:
                    return
                after = str(answer["next"])
            elif len(items) < size or read >= int(answer.get("total") or 0):
                return
            number += 1

    def read(self, entity: str) -> List[Dict[str, Any]]:
        """Every row of a business object the subscription of the application gives, page after page."""
        return self.read_with_entries(entity)[0]

    def read_with_entries(self, entity: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, str]]]:
        """The rows, and beside each one, in the same order, the entry of its referential each field holds once its
        value is mapped in Data ({field: code}, empty when none; 0.10.0, 20/11/2026). The rows keep the values read.
        All in memory: a source that loads them reads them with DataReader.stream instead."""
        rows: List[Dict[str, Any]] = []
        entries: List[Dict[str, str]] = []
        for page in self.pages(entity):
            rows.extend(page.items)
            entries.extend(page.entries)
        return rows, entries

    def first(self, entity: str, size: int) -> Page:
        """The first page only (size rows at most): to see the columns or check a source, never the whole object."""
        return next(self.pages(entity, max(1, size)))

    def _query(self, where: Sequence[str] = (), **said: Any) -> str:
        pairs = [("where", w) for w in where] + [(k, str(v)) for k, v in said.items() if v not in (None, "")]
        return urllib.parse.urlencode(pairs)

    def search(
        self,
        entity: str,
        where: Sequence[str] = (),
        sort: str = "",
        fields: Sequence[str] = (),
        size: int = SCREEN,
        after: Optional[str] = None,
        expand: Sequence[str] = (),
    ) -> Found:
        """One page of the rows that fit the conditions, sorted, for a screen (0.16.0): never the whole object.
        where: "field = value" (or != > >= < <=, ~ for contains, in for values separated by |), all true; sort: a
        field, "-field" from the largest; `after`: the `next` of the page before, read with the same where and sort.
        A sort or a condition Data refuses on a large object (the field is not searchable) is a DataUnavailable that
        says which field to ask for. expand: fields that point to another object the application reads too; the rows
        they point to come beside the page (Found.linked), crossed by Data, nothing copied."""
        query = self._query(where, sort=sort, fields=",".join(fields), size=size, after=after, expand=",".join(expand))
        answer = self._patient(self._address("/api/v1/objects/%s?%s" % (urllib.parse.quote(entity), query)))
        items = [dict(i) for i in answer.get("items", [])]
        return Found(items, answer.get("next"), answer.get("total"), answer.get("built_at"), dict(answer.get("expanded") or {}))

    def changes(self, entity: str, since: str) -> Changes:
        """What changed in an object since `since` (the `until` of the read before, or the built_at of the copy), page
        after page (0.16.0): an application that copies an object reads it whole once, then only this."""
        rows: Dict[str, Dict[str, Any]] = {}
        removed: List[str] = []
        after: Optional[str] = None
        while True:
            query = self._query(since=since, size=PAGE, after=after)
            answer = self._patient(self._address("/api/v1/objects/%s/changes?%s" % (urllib.parse.quote(entity), query)))
            rows.update(zip(answer.get("keys", []), (dict(i) for i in answer.get("items", [])), strict=False))
            removed.extend(answer.get("removed", []))
            after = answer.get("next")
            if not after:
                return Changes(rows, removed, str(answer.get("until") or since), bool(answer.get("resync")))

    def get(self, entity: str, key: str) -> Optional[Dict[str, Any]]:
        """The row of one key, None when the subscription does not give it (0.16.0)."""
        found = self.get_many(entity, [key])
        return found.get(key)

    def get_many(self, entity: str, keys: Sequence[str]) -> Dict[str, Dict[str, Any]]:
        """The rows of these keys, by key, KEYS at a time (0.16.0): following a link of an object to another one
        without copying it. A key the subscription does not give is not in the answer."""
        wanted = list(dict.fromkeys(k for k in keys if k))
        found: Dict[str, Dict[str, Any]] = {}
        address = self._address("/api/v1/objects/%s/rows" % urllib.parse.quote(entity))
        for start in range(0, len(wanted), KEYS):
            answer = self._fetch(address, self.token, "\n".join(wanted[start : start + KEYS]).encode("utf-8"))
            found.update(zip(answer.get("keys", []), (dict(i) for i in answer.get("items", [])), strict=False))
        return found

    def count(self, entity: str, where: Sequence[str] = ()) -> int:
        """How many rows fit the conditions: no row read (0.16.0)."""
        answer = self._patient(self._address("/api/v1/objects/%s/count?%s" % (urllib.parse.quote(entity), self._query(where))))
        return int(answer.get("total") or 0)

    def values(self, entity: str, field: str, where: Sequence[str] = ()) -> List[Tuple[Any, int]]:
        """The distinct values of a field and the rows of each, the most frequent first (the choices of a filter of a
        screen; 200 at most; 0.16.0)."""
        address = "/api/v1/objects/%s/values?%s" % (urllib.parse.quote(entity), self._query(where, field=field))
        return [(v.get("value"), int(v.get("rows") or 0)) for v in self._patient(self._address(address)).get("values", [])]

    def report_used(self, entity: str, columns: Sequence[str]) -> Dict[str, Any]:
        """The columns of an object a source of the application really mapped at its last load, under the names Data
        gave them (0.14.0, 24/11/2026, Bruno: "voir tous les champs qui sont mappés dans les applications"): Data then
        shows the fields published that nothing reads, to stop publishing them."""
        body = "\n".join(str(c) for c in columns)
        answer = self._fetch(self._address("/api/v1/objects/%s/used" % urllib.parse.quote(entity)), self.token, body.encode("utf-8"))
        return answer if isinstance(answer, dict) else {}

    def send_manifest(self, text: Optional[str] = None) -> Dict[str, Any]:
        """The manifest of the application (config/donnees.txt), sent to Data: each change becomes a request."""
        body = text if text is not None else manifest_text()
        answer = self._fetch(self._address("/api/v1/manifest"), self.token, body.encode("utf-8"))
        return answer if isinstance(answer, dict) else {}

    def save(self, work: Writes, entity: str, key: str, now: Callable[[], datetime] = datetime.now) -> int:
        """Copy mode: the rows read, kept in the staging table of the application under the source d_<object>."""
        started = now()
        code = ("d_" + entity)[:20]
        try:
            rows = self.read(entity)
        except DataUnavailable as exc:
            loader.record_failure(work, code, self.url, str(exc), started, now(), "data")
            raise
        collected = Collected(code, "Data %s" % self.url, [Record(str(r.get(key, "")), r) for r in rows if r.get(key)], read_rows=len(rows))
        del rows
        return loader.load(work, collected, started, now(), "data").rows_loaded


# ------------------------------------------------------------------ an application that sends a source (0.18.0)
#
# 29/11/2026: an application sends rows to a source of Data, the technical administrator of Data having said on the page
# of the source that this application sends it (and whether each load replaces the one before or adds to the others).
# A load goes in three calls or more: opened with the number of its rows and their print, the rows sent PACKET_SENT at a
# time (a packet that fails is sent again from where Data says it stopped), then committed: all or nothing, Data
# refusing when the count or the print differ. The print (print_of) is the sha256, in hexadecimal, of the rows in the
# order sent, each written json.dumps({"key": key, "values": values}, sort_keys=True, ensure_ascii=False,
# separators=(",", ":")), joined by "\n". Data gives the rows of a load back exactly as sent (load_rows).

PACKET_SENT = 1000  # rows of one call: what Data takes at most
Call = Callable[[str, str, str, Optional[bytes]], Any]  # method, url, token, JSON body -> the answer read as JSON


def print_of(rows: Iterable[Tuple[str, Mapping[str, Any]]]) -> str:
    """The print Data checks before it commits a load: the rows in the order they are sent."""
    digest = hashlib.sha256()
    for number, (key, values) in enumerate(rows):
        line = json.dumps({"key": key, "values": values}, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        digest.update((("\n" if number else "") + line).encode("utf-8"))
    return digest.hexdigest()


def _http_call(method: str, url: str, token: str, body: Optional[bytes] = None) -> Any:
    """One call of the interface of Data, its body and its answer in JSON (the errors as _http)."""
    if urllib.parse.urlparse(url).scheme not in ("http", "https"):
        raise DataUnavailable("DATA_URL must be an http or https address")
    headers = {"Accept": "application/json", "Authorization": "Bearer " + token}
    if body is not None:
        headers["Content-Type"] = "application/json; charset=utf-8"
    request = urllib.request.Request(url, data=body, headers=headers, method=method)  # noqa: S310 (scheme checked above)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:  # noqa: S310 (scheme checked above)
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        why = "Data refused: %s %s" % (exc.code, _said(exc))
        raise (DataInterrupted(why) if exc.code == 429 or exc.code >= 500 else DataUnavailable(why)) from exc
    except Exception as exc:  # noqa: BLE001  (network, timeout, an answer cut: asked again)
        raise DataInterrupted("Data did not answer: %s" % exc) from exc


@dataclass
class DataWriter:
    """What an application sends to a source of Data, with its own token (DATA_URL, DATA_TOKEN). call: a stand-in for
    the HTTP calls in the tests, (method, url, token, body) -> the answer read as JSON."""

    url: str
    token: str
    call: Optional[Call] = None
    sleep: Callable[[float], None] = time.sleep

    def _address(self, source: str, rest: str = "") -> str:
        return self.url.rstrip("/") + "/api/v1/sources/%s/loads%s" % (urllib.parse.quote(source), rest)

    def _once(self, method: str, url: str, body: Optional[Mapping[str, Any]] = None) -> Any:
        data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
        return (self.call or _http_call)(method, url, self.token, data)

    def _patient(self, method: str, url: str, body: Optional[Mapping[str, Any]] = None) -> Any:
        """A call asked again while what stops it passes (DataInterrupted), longer each time (RETRIES); then it fails."""
        for wait in RETRIES + (None,):
            try:
                return self._once(method, url, body)
            except DataInterrupted as exc:
                if wait is None:
                    raise
                LOG.warning("Data, %s %s: %s; asked again in %.0f s", method, url.split("?")[0], exc, wait)
                self.sleep(wait)
        raise AssertionError("unreachable")  # pragma: no cover

    def open(self, source: str, rows: int, print_: str, origin: str = "") -> int:
        """A load opened on the source: its number, the one it keeps in Data once committed."""
        answer = self._patient("POST", self._address(source), {"rows": rows, "print": print_, "origin": origin[:300]})
        return int(answer["load"])

    def send_rows(self, source: str, load: int, rows: Sequence[Tuple[str, Mapping[str, Any]]], offset: int) -> int:
        """One packet of rows after the offset first ones; how many Data holds in all. Asked again when it fails on
        the way: Data never takes a packet twice."""
        body = {"rows": [{"key": key, "values": dict(values)} for key, values in rows], "offset": offset}
        return int(self._patient("POST", self._address(source, "/%d/rows" % load), body)["received"])

    def commit(self, source: str, load: int) -> Dict[str, Any]:
        """All or nothing. A commit whose answer did not come is looked for in the loads of the source before it is
        asked again: committed already, it is not committed twice."""
        address = self._address(source, "/%d/commit" % load)
        try:
            return dict(self._once("POST", address))
        except DataInterrupted as exc:
            LOG.warning("Data, commit of load %d of %s: %s; looked for in its loads", load, source, exc)
        for wait in RETRIES:
            self.sleep(wait)
            try:
                found = next((each for each in self.loads(source) if each.get("load") == load), None)
                if found is None:
                    raise DataUnavailable("Load %d of %s is not known to Data any more: send it again." % (load, source))
                if found.get("status") != "open":
                    return {"load": load, "rows": int(found.get("rows") or 0), "objects": []}
                return dict(self._once("POST", address))
            except DataInterrupted as exc:
                LOG.warning("Data, commit of load %d of %s: %s", load, source, exc)
        raise DataInterrupted("Data did not answer the commit of load %d of %s." % (load, source))

    def send(self, source: str, rows: Iterable[Tuple[str, Mapping[str, Any]]], origin: str = "") -> int:
        """Every row (key, values) sent as one load of the source, committed whole: the number of the load. The rows
        are held once in memory, to count them and write their print before the first call."""
        held = [(str(key), dict(values)) for key, values in rows]
        load = self.open(source, len(held), print_of(held), origin)
        received = 0
        while received < len(held):
            packet = held[received : received + PACKET_SENT]
            received = self.send_rows(source, load, packet, received)
        self.commit(source, load)
        return load

    def withdraw(self, source: str, load: int) -> Dict[str, Any]:
        """A load taken out of the source (when each load adds to the others, the last one in place only)."""
        return dict(self._patient("DELETE", self._address(source, "/%d" % load)))

    def loads(self, source: str) -> List[Dict[str, Any]]:
        """The loads of the source, the newest first: load, status, rows, origin, started, finished, in_place."""
        return [dict(each) for each in self._patient("GET", self._address(source)).get("loads", [])]

    def load_rows(self, source: str, load: int) -> Iterator[Tuple[str, Dict[str, Any]]]:
        """The rows of one load, (key, values) exactly as sent, page after page in the order of their key."""
        after: Optional[str] = None
        while True:
            query = "?size=%d" % PAGE + ("&after=%s" % urllib.parse.quote(after, safe="") if after is not None else "")
            answer = self._patient("GET", self._address(source, "/%d/rows%s" % (load, query)))
            for item in answer.get("items", []):
                yield str(item["key"]), dict(item["values"])
            if not answer.get("next"):
                return
            after = str(answer["next"])


def data_writer(settings: Mapping[str, str], call: Optional[Call] = None) -> DataWriter:
    """The writer of an application, DATA_URL and DATA_TOKEN read in its .env (given as settings)."""
    url, token = str(settings.get(URL_VARIABLE, "") or "").strip(), str(settings.get(TOKEN_VARIABLE, "") or "").strip()
    if not url or not token:
        raise DataUnavailable("Sending to Data needs %s and %s in the .env file of the application." % (URL_VARIABLE, TOKEN_VARIABLE))
    return DataWriter(url, token, call)


RENAMES = "subscriptions"  # config/subscriptions/<name>.txt: "field of the object => column of the source"


@dataclass
class DataReader:
    """A source of the application fed by its subscription to a business object of Data (setting data:<object>, or
    data:<object>#<name> to rename the fields of the object as the source names them, from
    config/subscriptions/<name>.txt). The source keeps its declaration, its staging table and its screens: only where
    its rows come from changes. Data has already collected, qualified and organised them."""

    entity: str
    client: Client
    renames: Dict[str, str]
    _entries: Optional[List[Dict[str, str]]] = attribute(default=None, init=False, repr=False)

    @property
    def origin(self) -> str:
        return "Data %s, object %s" % (self.client.url, self.entity)

    def _renamed(self, row: Mapping[str, Any]) -> Dict[str, Any]:
        return {self.renames.get(k, k): v for k, v in row.items()}

    def rows(self) -> List[Dict[str, Any]]:
        """Every row in memory, and their entries kept for entries() (0.15.0: not read a second time)."""
        from bnp_shared import calls

        with calls.watch("api", self.origin) as call:
            rows, given = self.client.read_with_entries(self.entity)
            found = [self._renamed(row) for row in rows]
            self._entries = [self._renamed(entry) for entry in given]
            call.rows = len(found)
        return found

    def stream(self) -> Tuple[List[str], Iterator[Dict[str, Any]]]:
        """0.15.0: the column names, from the first page asked now (a refusal raised now), then the rows as the pages
        come, one page in memory at a time, as a file since 0.9.0 or a table since 0.13.0. The collection layer takes
        them so (Declared.collect)."""
        pages = self.client.pages(self.entity)
        first = next(pages)
        names = [self.renames.get(f, f) for f in first.fields] or list(dict.fromkeys(k for i in first.items[:1] for k in self._renamed(i)))
        return names, self._watched(first, pages)

    def _watched(self, first: Page, pages: Iterator[Page]) -> Iterator[Dict[str, Any]]:
        from bnp_shared import calls

        with calls.watch("api", self.origin) as call:
            call.rows = 0
            for page in _chain(first, pages):
                for item in page.items:
                    call.rows += 1
                    yield self._renamed(item)

    def first_row(self) -> Optional[Dict[str, Any]]:
        """The first row only, to see the columns without bringing the whole object back."""
        found = self.sample(1)
        return found[0] if found else None

    def sample(self, limit: int) -> List[Dict[str, Any]]:
        """The first rows only (one page): enough to check a source or see its columns."""
        return [self._renamed(i) for i in self.client.first(self.entity, limit).items]

    def used(self, columns: Sequence[str]) -> None:
        """Told by the collection layer once the rows are mapped (Declared.collect): the columns the source took, sent
        back to Data under the names Data gave them. An application that maps the fields itself (TPRM, its Map screen)
        calls it with the fields its correspondence takes. A report that fails never stops the load."""
        back = {column: name for name, column in self.renames.items()}
        try:
            self.client.report_used(self.entity, [back.get(c, c) for c in columns])
        except Exception as exc:  # noqa: BLE001  (whatever happens, the load goes on)
            LOG.warning("%s: the columns used could not be told to Data: %s", self.origin, exc)

    def entries(self) -> List[Dict[str, str]]:
        """Beside rows(), in the same order: the entry of its referential each field holds, under the source's names
        (those of the last rows() when there was one, else read now)."""
        if self._entries is None:
            self._entries = [self._renamed(entry) for entry in self.client.read_with_entries(self.entity)[1]]
        return self._entries


def _chain(first: Page, pages: Iterator[Page]) -> Iterator[Page]:
    yield first
    yield from pages


def renames_of(name: str, folder: Optional[Path] = None) -> Dict[str, str]:
    """{field of the object: column of the source} from config/subscriptions/<name>.txt, lines "field => column"."""
    if not name:
        return {}
    if not re.match(r"^[a-z][a-z0-9_]{0,59}$", name):
        raise DataUnavailable("data:<object>#<name>: the name of a file of config/%s/, lower case letters, digits and _" % RENAMES)
    path = app.config(RENAMES, folder) / ("%s.txt" % name)
    if not path.is_file():
        raise DataUnavailable("File not found: config/%s/%s.txt" % (RENAMES, name))
    found: Dict[str, str] = {}
    for number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), start=1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        field, sep, column = line.partition("=>")
        if not sep or not field.strip() or not column.strip():
            raise DataUnavailable(
                "config/%s/%s.txt, line %d: expected <field of the object> => <column of the source>" % (RENAMES, name, number)
            )
        found[field.strip()] = column.strip()
    return found


def data_reader(what: str, settings: Mapping[str, str], fetch: Optional[Fetch] = None, folder: Optional[Path] = None) -> DataReader:
    """The reader of a setting data:<object>[#<name>]. DATA_URL and DATA_TOKEN are read in the .env of the application
    (given as settings), never in the setting itself: the token is never shown."""
    entity, _sep, name = what.partition("#")
    entity = entity.strip()
    if not re.match(r"^[a-z][a-z0-9_]{1,29}$", entity):
        raise DataUnavailable("Data setting: data:<business object>[#<file of config/%s/>]" % RENAMES)
    url, token = str(settings.get(URL_VARIABLE, "") or "").strip(), str(settings.get(TOKEN_VARIABLE, "") or "").strip()
    if not url or not token:
        raise DataUnavailable(
            "A data: source needs %s and %s in the .env file of the workstation (the address of Data and "
            "the token of the application, given by its technical administrator)." % (URL_VARIABLE, TOKEN_VARIABLE)
        )
    return DataReader(entity, Client(url, token, fetch), renames_of(name.strip(), folder))


def manifest_text(folder: Optional[Path] = None) -> str:
    path = app.config(MANIFEST, folder)
    if not path.is_file():
        raise FileNotFoundError("No manifest: config/%s" % MANIFEST)
    return path.read_text(encoding="utf-8")
