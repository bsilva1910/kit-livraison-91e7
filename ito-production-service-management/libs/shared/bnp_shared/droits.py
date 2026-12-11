"""The rights contract shared by every application: the catalogue of roles and perimeters, and the common referential.

An application describes in its RoleCatalog what each role is limited to (dimensions) and which roles manage the rights of
the others (admin_roles). The common referential (countries, regions) is the same in every application, so that a perimeter
given in one place means the same thing everywhere.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, Iterator, List, Literal, Mapping, Optional, Protocol, Sequence, Tuple

from bnp_shared import outgoing
from bnp_shared.access import AccessError, RoleCatalog
from bnp_shared.config import CoreSettings
from bnp_shared.masking import hide
from bnp_shared.monitoring import TOKEN_HEADER, token_ok

SCHEMA = 1


@dataclass(frozen=True)
class Dimension:
    """One thing a role is limited to: a code, its label, whether its values come from the common referential (common) or
    from the application (own), how they are picked (a list or a search), and whether a person must have at least one."""

    code: str
    label: str
    kind: Literal["common", "own"]
    choose: Literal["list", "search"]
    required: bool = True


def _load(path: Path = Path(__file__).with_name("referentiel.json")) -> Mapping[str, Mapping[str, str]]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    for key in ("country", "region"):
        if not isinstance(raw, dict) or not isinstance(raw.get(key), dict):
            raise ValueError("referentiel.json has no %r list" % key)
    return {name: dict(values) for name, values in raw.items()}


# "country": ISO 3166-1 alpha-2 code -> English short name; "region": code -> label
COMMON: Mapping[str, Mapping[str, str]] = _load()

# The tech admin role under its names in the applications: never shown nor given through these routes, whatever the caller says.
TECH_ADMIN_CODES: Tuple[str, ...] = ("tech_admin", "technical_admin")


def catalogue(catalog: RoleCatalog, app: str, hidden: Iterable[str]) -> Dict[str, Any]:
    """The roles of an application and their perimeters, as the hub reads them; the hidden roles and the tech admin are left out."""
    skipped = set(hidden) | set(TECH_ADMIN_CODES)
    roles = []
    for code in catalog.order:
        if code in skipped:
            continue
        roles.append(
            {
                "code": code,
                "label": catalog.labels[code],
                "admin": code in catalog.admin_roles,
                "dimensions": [
                    {"code": d.code, "label": d.label, "kind": d.kind, "choose": d.choose, "required": d.required}
                    for d in catalog.dimensions.get(code, ())
                ],
            }
        )
    return {"schema": SCHEMA, "app": app, "roles": roles}


# --- the signature of writes: the monitoring token proves who writes, and never travels ---
WINDOW = 120  # seconds of clock difference let in
NONCE_KEEP = 240  # seconds a nonce is remembered (twice the window: a replay is caught on both sides of the clock)
_NONCE_FORM = re.compile(r"[0-9a-f]{32}")
_TIME_FORM = re.compile(r"[0-9]{1,12}", re.ASCII)
H_ENV, H_TIME, H_NONCE, H_SIGNATURE = "X-Hub-Env", "X-Hub-Time", "X-Hub-Nonce", "X-Hub-Signature"


def _mac(token: str, method: str, path: str, env: str, when: str, nonce: str, body: bytes) -> str:
    text = "\n".join((method.upper(), path, env, when, nonce, hashlib.sha256(body).hexdigest()))
    return hmac.new(token.encode(), text.encode(), hashlib.sha256).hexdigest()


def sign(token: str, method: str, path: str, env: str, body: bytes, now: float, nonce: str) -> Dict[str, str]:
    """The headers of a signed write: HMAC-SHA256 of method, path, environment, time, nonce and the hash of the body."""
    when = str(int(now))
    return {H_ENV: env, H_TIME: when, H_NONCE: nonce, H_SIGNATURE: _mac(token, method, path, env, when, nonce, body)}


class Nonces:
    """The nonces already used, in the memory of the process, forgotten after NONCE_KEEP seconds."""

    def __init__(self) -> None:
        self._seen: Dict[str, float] = {}
        self._lock = threading.Lock()

    def seen(self, nonce: str, now: float) -> bool:
        """True when this nonce was already used; otherwise it is noted."""
        with self._lock:
            for old in [n for n, at in self._seen.items() if now - at > NONCE_KEEP]:
                del self._seen[old]
            if nonce in self._seen:
                return True
            self._seen[nonce] = now
            return False


def verify(
    settings: CoreSettings,
    method: str,
    path: str,
    headers: Mapping[str, str],
    body: bytes,
    now: float,
    nonces: Nonces,
) -> Optional[Tuple[int, str]]:
    """None when the write is good; else (status, reason): 404 no token set, 401 signature, time or nonce, 403 other environment.

    The signature is checked first, so that a wrong one learns nothing about the environment of this server."""
    if not settings.monitoring_token:
        return 404, "not found"
    given = {k.lower(): v for k, v in headers.items()}
    env, when, nonce, signature = (given.get(h.lower(), "") for h in (H_ENV, H_TIME, H_NONCE, H_SIGNATURE))
    if not (env and when and nonce and signature):
        return 401, "signature missing"
    if not (_NONCE_FORM.fullmatch(nonce) and _TIME_FORM.fullmatch(when)):
        return 401, "signature refused"
    expected = _mac(settings.monitoring_token, method, path, env, when, nonce, body)
    if not hmac.compare_digest(signature.encode(), expected.encode()):
        return 401, "signature refused"
    if abs(now - int(when)) > WINDOW:
        return 401, "signature too old"
    if env.upper() != settings.env.upper():
        return 403, "not for this server"
    if nonces.seen(nonce, now):
        return 401, "signature already used"
    return None


# --- the routes: what the application answers to IA Project Hub ---
LOGGER = logging.getLogger("bnp_shared.droits")
PATHS: Mapping[str, str] = {
    name: "/health/droits/" + name for name in ("catalogue", "valeurs", "personnes", "personne", "attribuer", "retirer")
}
_METHODS = {"catalogue": "GET", "valeurs": "GET", "personnes": "GET", "personne": "POST", "attribuer": "POST", "retirer": "POST"}
_WRITES = ("attribuer", "retirer")
MAX_BODY = 8192
MAX_FIELD = 200  # uid, name, email
MAX_CODE = 80  # a role or a value of a perimeter
MAX_PICKED = 200  # values of one dimension given at once
LIST_LIMIT, SEARCH_LIMIT, SEARCH_MIN = 300, 30, 2
ENDED_KEPT_DAYS = 90
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_AS_LABEL = {"tech_admin": "tech admin", "po": "PO"}


@dataclass(frozen=True)
class Holding:
    """One role of one person in the application, with its perimeter: active, or ended (ended_at) and kept."""

    uid: str
    name: str
    email: str
    active: bool
    role: str
    perimeter: Dict[str, List[str]]
    granted_by: str
    granted_at: Optional[datetime]
    ended_at: Optional[datetime]


@dataclass(frozen=True)
class By:
    """Who changes the rights from the hub, and as what: a tech admin of the application, or the PO of the project."""

    uid: str
    name: str
    as_: Literal["tech_admin", "po"]


class Store(Protocol):
    """What the application gives to the routes: its own values, who holds what, and its rules (AccessError to refuse)."""

    def values(self, dimension: str, q: str) -> List[Tuple[str, str]]: ...

    def holders(self) -> List[Holding]: ...

    def holding(self, uid: str) -> List[Holding]: ...

    def grant(self, uid: str, name: str, email: str, role: str, perimeter: Dict[str, List[str]], by: By) -> Holding: ...

    def revoke(self, uid: str, role: str, by: By) -> None: ...


class RoleStore:
    """The default Store, for an application whose roles have no perimeter, over its people directory:

        RoleStore(access.Directory(Person, Role, ROLES, history=History), session_factory, clock.now)   # SQLAlchemy
        RoleStore(sql_access.People(ROLES, ..., ended=True, history="xx_role_history"), database, clock.now)  # contract

    database is what opens a Session (the session factory, each write committed) for a Directory, the database of the
    contract (read, transaction) for People. The directory must keep ended roles (EndedRoleMixin, or ended=True).
    at gives the moment written as granted_at, ended_at and the at of the history: a naive datetime, like granted_at (the
    clock of the application). Revoking a role already ended does nothing. An application with perimeters writes its own
    Store."""

    def __init__(self, people: Any, database: Any, at: Callable[[], datetime]) -> None:
        from bnp_shared.sql_access import People  # no SQLAlchemy there: an application on the contract alone loads it

        self.people, self.database, self.at = people, database, at
        self._contract = isinstance(people, People)

    @contextmanager
    def _work(self, write: bool) -> Iterator[Any]:
        if self._contract:
            if write:
                with self.database.transaction() as work:
                    yield work
            else:
                yield self.database
            return
        with self.database() as session:
            yield session
            if write:
                session.commit()

    @staticmethod
    def _holding(row: Mapping[str, Any]) -> Holding:
        ended = row["ended_at"]
        return Holding(
            row["login"],
            row["name"],
            row["email"],
            bool(row["active"]) and ended is None,
            row["role"],
            {},
            row["granted_by"],
            row["granted_at"],
            ended,
        )

    def values(self, dimension: str, q: str) -> List[Tuple[str, str]]:
        raise AccessError("This application has no values of its own")

    def holders(self) -> List[Holding]:
        with self._work(False) as reader:
            return [self._holding(r) for r in self.people.roles_held(reader)]

    def holding(self, uid: str) -> List[Holding]:
        with self._work(False) as reader:
            return [self._holding(r) for r in self.people.roles_held(reader, uid)]

    def grant(self, uid: str, name: str, email: str, role: str, perimeter: Dict[str, List[str]], by: By) -> Holding:
        if any(perimeter.values()):
            raise AccessError("This role has no perimeter")
        with self._work(True) as work:
            self.people.declare(work, uid, role, at=self.at(), name=name, email=email, by=by.uid, by_as=by.as_)
            return next(self._holding(r) for r in self.people.roles_held(work, uid) if r["role"] == role)

    def revoke(self, uid: str, role: str, by: By) -> None:
        with self._work(True) as work:
            self.people.revoke(work, uid, role, at=self.at(), by=by.uid, by_as=by.as_)


class _Refused(Exception):
    def __init__(self, status: int, reason: str) -> None:
        super().__init__(reason)
        self.status, self.reason, self.logged = status, reason, False


def _iso(when: Optional[datetime]) -> Optional[str]:
    return when.isoformat() if when is not None else None


def _as_json(h: Holding) -> Dict[str, Any]:
    return {
        "uid": h.uid,
        "name": h.name,
        "email": h.email,
        "active": h.active,
        "role": h.role,
        "perimeter": {k: list(v) for k, v in h.perimeter.items()},
        "granted_by": h.granted_by,
        "granted_at": _iso(h.granted_at),
        "ended_at": _iso(h.ended_at),
    }


def _kept(holdings: Iterable[Holding], hidden: Iterable[str], now: float) -> List[Dict[str, Any]]:
    """Active holdings first, then those ended within ENDED_KEPT_DAYS; never a hidden role."""
    skipped, since = set(hidden), now - ENDED_KEPT_DAYS * 86400
    active, ended = [], []
    for h in holdings:
        if h.role in skipped:
            continue
        if h.active:
            active.append(_as_json(h))
        elif h.ended_at is not None:
            at = h.ended_at if h.ended_at.tzinfo is not None else h.ended_at.replace(tzinfo=UTC)
            if at.timestamp() >= since:
                ended.append(_as_json(h))
    return active + ended


def _text(found: Mapping[str, Any], name: str, limit: int = MAX_FIELD, needed: bool = True) -> str:
    value = found.get(name, "")
    if not isinstance(value, str) or len(value) > limit or _CONTROL.search(value):
        raise _Refused(400, "%s must be a short text on one line" % name)
    value = value.strip()
    if needed and not value:
        raise _Refused(400, "%s is missing" % name)
    return value


def _parsed(body: bytes) -> Dict[str, Any]:
    if len(body) > MAX_BODY:
        raise _Refused(400, "body too large")
    try:
        found = json.loads(body.decode("utf-8"))
    except ValueError:
        raise _Refused(400, "body is not JSON") from None
    if not isinstance(found, dict):
        raise _Refused(400, "body is not a JSON object")
    return found


def _by(found: Mapping[str, Any]) -> By:
    raw = found.get("by")
    if not isinstance(raw, dict):
        raise _Refused(400, "by is missing")
    as_ = raw.get("as")
    if as_ not in ("tech_admin", "po"):
        raise _Refused(400, "by.as must be tech_admin or po")
    return By(_text(raw, "uid"), _text(raw, "name", needed=False), as_)


def _perimeter(found: Mapping[str, Any]) -> Dict[str, List[str]]:
    raw = found.get("perimeter", {})
    if not isinstance(raw, dict):
        raise _Refused(400, "perimeter must be an object")
    out: Dict[str, List[str]] = {}
    for dim, values in raw.items():
        if (
            not isinstance(dim, str)
            or len(dim) > MAX_CODE
            or _CONTROL.search(dim)
            or not isinstance(values, list)
            or len(values) > MAX_PICKED
        ):
            raise _Refused(400, "perimeter must give a list of codes for each dimension")
        codes: List[str] = []
        for value in values:
            if not isinstance(value, str) or not value.strip() or len(value) > MAX_CODE or _CONTROL.search(value):
                raise _Refused(400, "perimeter must give a list of codes for each dimension")
            if value.strip() not in codes:
                codes.append(value.strip())
        out[dim] = codes
    return out


def _checked(catalog: RoleCatalog, hidden: Iterable[str], tech_admins: Iterable[str], role: str, by: By) -> None:
    if role not in catalog.labels or role in set(hidden):
        raise _Refused(409, "unknown role")
    if by.as_ == "tech_admin" and by.uid not in {t.strip() for t in tech_admins if t.strip()}:
        raise _Refused(403, "not a tech admin of this application")
    if by.as_ == "po" and role in catalog.admin_roles:
        raise _Refused(403, "a PO cannot give or take this role")


def _within(catalog: RoleCatalog, role: str, perimeter: Dict[str, List[str]]) -> Dict[str, List[str]]:
    """The perimeter limited to the dimensions of the role, required ones filled, common values known; empty lists dropped."""
    dims = {d.code: d for d in catalog.dimensions.get(role, ())}
    for code in perimeter:
        if code not in dims:
            raise _Refused(409, "%s is not a perimeter of this role" % code)
    for code, dim in dims.items():
        given = perimeter.get(code, [])
        if dim.required and not given:
            raise _Refused(409, "%s needs at least one value" % code)
        if dim.kind == "common":
            unknown = [v for v in given if v not in COMMON[code]]
            if unknown:
                raise _Refused(409, "unknown %s: %s" % (code, ", ".join(unknown[:5])))
    return {code: values for code, values in perimeter.items() if values}


def _one_line(text: str) -> str:
    return " ".join(hide(text).split())[:300]


def _values(catalog: RoleCatalog, hidden: Iterable[str], store: Store, query: Mapping[str, str]) -> Dict[str, Any]:
    code, q = str(query.get("dimension", "")), str(query.get("q", "")).strip()
    if len(q) > MAX_CODE:
        raise _Refused(400, "q too long")
    skipped = set(hidden)
    dims = [d for role, ds in catalog.dimensions.items() if role not in skipped for d in ds if d.code == code]
    if not dims:
        raise _Refused(400, "unknown dimension")
    dim = dims[0]
    if dim.choose == "search" and len(q) < SEARCH_MIN:
        return {"values": []}
    limit = SEARCH_LIMIT if dim.choose == "search" else LIST_LIMIT
    if dim.kind == "common":
        wanted = q.lower() if dim.choose == "search" else ""
        pairs: Sequence[Tuple[str, str]] = [
            (c, label) for c, label in COMMON[code].items() if wanted in c.lower() or wanted in label.lower()
        ]
    else:
        pairs = store.values(code, q if dim.choose == "search" else "")
    return {"values": [{"code": c, "label": label} for c, label in list(pairs)[:limit]]}


def _write(
    catalog: RoleCatalog, hidden: Iterable[str], store: Store, tech_admins: Iterable[str], name: str, found: Mapping[str, Any]
) -> Tuple[int, Dict[str, Any]]:
    by = _by(found)
    uid, role = _text(found, "uid"), _text(found, "role", MAX_CODE)
    who = "by %s (%s, as %s)" % (by.name or "?", by.uid, _AS_LABEL[by.as_])
    try:
        if name == "attribuer":
            person, email, perimeter = _text(found, "name", needed=False), _text(found, "email", needed=False), _perimeter(found)
            _checked(catalog, hidden, tech_admins, role, by)
            perimeter = _within(catalog, role, perimeter)
            held = store.grant(uid, person, email, role, perimeter, by)
            LOGGER.info("Rights changed via IA Project Hub %s: granted %s %s for %s", who, role, json.dumps(perimeter), uid)
            return 200, {"ok": True, "holding": _as_json(held)}
        _checked(catalog, hidden, tech_admins, role, by)
        store.revoke(uid, role, by)
        LOGGER.info("Rights changed via IA Project Hub %s: revoked %s for %s", who, role, uid)
        return 200, {"ok": True}
    except _Refused as refused:
        LOGGER.info("Rights change refused via IA Project Hub %s: %s", who, refused.reason)
        refused.logged = True
        raise
    except AccessError as exc:
        LOGGER.info("Rights change refused via IA Project Hub %s: %s", who, _one_line(str(exc)))
        return 409, {"ok": False, "reason": str(exc)}


def answer(
    settings: CoreSettings,
    catalog: RoleCatalog,
    app: str,
    hidden: Iterable[str],
    store: Store,
    tech_admins: Iterable[str],
    method: str,
    path: str,
    query: Mapping[str, str],
    headers: Mapping[str, str],
    body: bytes,
    now: float,
    nonces: Nonces,
) -> Tuple[int, Dict[str, Any]]:
    """(HTTP status, JSON content) of a route under /health/droits. Reads need the monitoring token, writes its signature
    (verify); no token set on the server: 404 everywhere. Everything is checked before the store is asked; an AccessError
    of the store is a 409 with its reason, any other failure a 503 without detail. Never raises."""
    hidden = tuple(hidden) + TECH_ADMIN_CODES
    name = next((n for n, p in PATHS.items() if p == path), None)
    if name is None or not settings.monitoring_token:
        return 404, {"detail": "Not Found"}
    if method.upper() != _METHODS[name]:
        return 405, {"detail": "Method Not Allowed"}
    write = name in _WRITES
    try:
        if write:
            if len(body) > MAX_BODY:
                raise _Refused(400, "body too large")
            refused = verify(settings, method, PATHS[name], headers, body, now, nonces)
            if refused is not None:
                LOGGER.info("Rights change refused: %s", refused[1])
                return refused[0], {"ok": False, "reason": refused[1]}
            return _write(catalog, hidden, store, tech_admins, name, _parsed(body))
        if not token_ok(settings, headers):
            return 401, {"detail": "The monitoring token is missing or not the same."}
        if name == "catalogue":
            return 200, catalogue(catalog, app, hidden)
        if name == "valeurs":
            return 200, _values(catalog, hidden, store, query)
        if name == "personnes":
            return 200, {"schema": SCHEMA, "holdings": _kept(store.holders(), hidden, now)}
        uid = _text(_parsed(body), "uid")
        return 200, {"schema": SCHEMA, "holdings": _kept(store.holding(uid), hidden, now)}
    except _Refused as refused:
        if write:
            if not refused.logged:
                LOGGER.info("Rights change refused: %s", refused.reason)
            return refused.status, {"ok": False, "reason": refused.reason}
        return refused.status, {"detail": refused.reason}
    except Exception as exc:  # noqa: BLE001 - a store that does not answer: said without detail
        # the type only: the text of a database error can carry row values (an email)
        LOGGER.warning("Rights %s failed: %s", "change" if write else "read", type(exc).__name__)
        if write:
            return 503, {"ok": False, "reason": "The rights of this application could not be changed."}
        return 503, {"detail": "The rights of this application could not be read."}


# --- the call of IA Project Hub: reads with the monitoring token, writes signed ---
READ_TIMEOUT, WRITE_TIMEOUT = 3.0, 10.0
MAX_ANSWER = 2_000_000  # bytes: the people of an application with their perimeters


@dataclass(frozen=True)
class Reply:
    """What the application answered: reached false when it could not be asked or did not answer JSON (unreachable, slow,
    a login page); otherwise its HTTP status (200, 401, 403, 404, 409, 503...) and its JSON object."""

    status: int
    content: Optional[Dict[str, Any]]
    reached: bool


NOT_REACHED = Reply(0, None, False)


def call(
    base_url: str,
    token: str,
    env: str,
    method: str,
    route: str,
    payload: Optional[Mapping[str, Any]] = None,
    by: Optional[By] = None,
    timeout: Optional[float] = None,
) -> Reply:
    """Ask the application at base_url (APP_ROOT_PATH included) one route of PATHS, as IA Project Hub does.

    valeurs: payload {dimension, q} goes in the query string; personne: payload {uid} in the body, never in the address;
    attribuer and retirer: payload plus by ({uid, name, as}) in the body, signed for env (sign, on the path of PATHS alone),
    the token never sent, and never sent on by a redirect (a 3xx comes back as it is). Reads take READ_TIMEOUT seconds
    in all, writes WRITE_TIMEOUT. An HTTP error is reached, its content None when it is not JSON (404 of an application
    without the routes). Never raises; logs neither the token, nor
    the payload, nor the person."""
    if route not in PATHS or not token or method.upper() != _METHODS[route]:
        return NOT_REACHED
    write = route in _WRITES
    if write and by is None:
        return NOT_REACHED
    url = base_url.rstrip("/") + PATHS[route]
    if urllib.parse.urlparse(url).scheme not in ("http", "https"):
        return NOT_REACHED
    given = dict(payload or {})
    headers = {"Accept": "application/json"}
    data: Optional[bytes] = None
    if route == "valeurs":
        url += "?" + urllib.parse.urlencode({"dimension": str(given.get("dimension", "")), "q": str(given.get("q", ""))})
    elif method.upper() == "POST":
        if write and by is not None:
            given["by"] = {"uid": by.uid, "name": by.name, "as": by.as_}
        data = json.dumps(given).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if write:
        headers.update(sign(token, "POST", PATHS[route], env, data or b"", time.time(), secrets.token_hex(16)))
    else:
        headers[TOKEN_HEADER] = token
    wait = timeout if timeout is not None else (WRITE_TIMEOUT if write else READ_TIMEOUT)
    end = time.monotonic() + wait  # the whole call, connection and answer, within wait seconds

    def left() -> float:
        return max(0.001, end - time.monotonic())

    request = urllib.request.Request(url, data=data, method=method.upper(), headers=headers)  # noqa: S310 (scheme checked above)
    try:
        try:
            opened = _no_redirect(request, wait) if write else outgoing.urlopen(request, timeout=wait)
            with opened as response:
                status, raw = response.status, outgoing.body(response, MAX_ANSWER, left())
        except urllib.error.HTTPError as refused:  # a refusal (or a redirect of a write): its status, its JSON when there is one
            return Reply(int(refused.code), _object(refused, left()), True)
        found = json.loads(raw.decode("utf-8"))
    except Exception as exc:  # noqa: BLE001 - unreachable, slow, not JSON: the hub says it could not ask
        LOGGER.info("No rights answer (%s) from %s: %s", route, hide(base_url, token), _one_line(hide(str(exc), token)))
        return NOT_REACHED
    if not isinstance(found, dict):
        LOGGER.info("No rights answer (%s) from %s: not a JSON object", route, hide(base_url, token))
        return NOT_REACHED
    return Reply(int(status), found, True)


class _Refuse(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> None:
        return None  # the 3xx comes back as an HTTPError: a signed write never goes anywhere else, not even on the same server


def _no_redirect(request: urllib.request.Request, timeout: float) -> Any:
    return urllib.request.build_opener(_Refuse).open(request, timeout=timeout)


def _object(refused: urllib.error.HTTPError, seconds: float) -> Optional[Dict[str, Any]]:
    """The JSON object of a refusal, or None (an HTML page of a server without the routes, an empty body)."""
    try:
        found = json.loads(outgoing.body(refused, MAX_ANSWER, seconds).decode("utf-8"))
    except Exception:  # noqa: BLE001 - a page that is not JSON: the status alone says what happened
        return None
    finally:
        refused.close()
    return found if isinstance(found, dict) else None
