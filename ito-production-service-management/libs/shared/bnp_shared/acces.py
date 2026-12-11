"""Whether a person has access to an application, asked by a tool (0.28.0).

Bruno, 30/11/2026: the CTO Office Portal of IA Project Hub is the door to the applications in production, « et si on
peut dire sur le portail s'ils ont accès à l'appli ». The applications keep their own rights; this module is the one
question every application answers the same way, and the call that asks it.

The application serves POST /health/acces (PATH) behind the shared monitoring token, like /health/details:

    @app.post(acces.PATH, include_in_schema=False)
    async def _acces(request: Request) -> JSONResponse:
        status, content = acces.answer(settings, request.headers, await request.body(), CATALOG, lookup)
        return JSONResponse(content, status_code=status, headers={"Cache-Control": "no-store"})

with lookup(who) the role codes of the person in the application, read only (no renaming, no declaring), None or
nothing when it does not know them. The question travels in the body, never in the address: a UID in an address ends
up in the logs of every proxy. The answer says whether the person is known and their roles, nothing else (no name, no
email, no perimeter). No token set on the server: the route does not exist (404), as /health/details.

The caller (IA Project Hub) uses read(): None on any failure, so that a portal never says « no access » because an
application did not answer.
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable, Dict, Iterable, Mapping, Optional, Tuple

from bnp_shared import outgoing
from bnp_shared.access import RoleCatalog
from bnp_shared.config import CoreSettings
from bnp_shared.masking import hide
from bnp_shared.monitoring import REMOTE_TIMEOUT, TOKEN_HEADER, token_ok

SCHEMA = 1
PATH = "/health/acces"
MAX_BODY = 4096  # three short fields; anything bigger is not a question of this route
MAX_FIELD = 200

LOGGER = logging.getLogger("bnp_shared.acces")


@dataclass(frozen=True)
class Who:
    """The person asked about, as the SSO gave them to the caller: the UID of the bank, the login (PRENOM.NOM), the
    email. Any of them may be empty, not the UID and the login both."""

    uid: str = ""
    login: str = ""
    email: str = ""


@dataclass(frozen=True)
class Access:
    """What the application answered: known false = no role there (not declared, removed, or without a role)."""

    known: bool
    roles: Tuple[str, ...] = ()
    labels: Tuple[str, ...] = ()


Lookup = Callable[[Who], Optional[Iterable[str]]]


def _who(body: bytes) -> Optional[Who]:
    if len(body) > MAX_BODY:
        return None
    try:
        found = json.loads(body.decode("utf-8"))
    except ValueError:
        return None
    if not isinstance(found, dict):
        return None
    values = []
    for name in ("uid", "login", "email"):
        value = found.get(name, "")
        if not isinstance(value, str) or len(value) > MAX_FIELD:
            return None
        values.append(value.strip())
    who = Who(*values)
    return who if who.uid or who.login else None


def answer(
    settings: CoreSettings, headers: Mapping[str, str], body: bytes, catalog: RoleCatalog, lookup: Lookup
) -> Tuple[int, Dict[str, Any]]:
    """(HTTP status, JSON content) of POST /health/acces. 404 without a monitoring token on the server, 401 with a wrong
    one, 400 for a question it cannot read, 503 when the lookup fails (said without the person), else 200 with
    {schema, known, roles, labels}: the roles the catalog knows, in its order. Never raises."""
    if not settings.monitoring_token:
        return 404, {"detail": "Not Found"}
    if not token_ok(settings, headers):
        return 401, {"detail": "The monitoring token is missing or not the same."}
    who = _who(body)
    if who is None:
        return 400, {"detail": "Expected a JSON object with uid, login and email (strings, uid or login given)."}
    try:
        held = frozenset(lookup(who) or ())
    except Exception as exc:  # noqa: BLE001 - a base that does not answer: said, never the person
        LOGGER.warning("Access lookup failed: %s", hide(str(exc))[:200])
        return 503, {"detail": "The rights of this application could not be read."}
    roles = tuple(r for r in catalog.order if r in held)
    return 200, {"schema": SCHEMA, "known": bool(roles), "roles": list(roles), "labels": [catalog.labels[r] for r in roles]}


def _strings(value: Any) -> Optional[Tuple[str, ...]]:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        return None
    return tuple(value)


def read(base_url: str, token: str, who: Who, timeout: float = REMOTE_TIMEOUT) -> Optional[Access]:
    """POST <base_url>/health/acces with the shared token: the access of the person, or None when the application did
    not say (no token, unreachable, slow, refused, not yet on this version, an answer of another shape). Never raises,
    never shows the token, never logs the person."""
    url = base_url.rstrip("/") + PATH
    if not token or urllib.parse.urlparse(url).scheme not in ("http", "https") or not (who.uid or who.login):
        return None
    data = json.dumps({"uid": who.uid, "login": who.login, "email": who.email}).encode("utf-8")
    request = urllib.request.Request(  # noqa: S310 (scheme checked above)
        url, data=data, method="POST", headers={TOKEN_HEADER: token, "Content-Type": "application/json", "Accept": "application/json"}
    )
    try:
        with outgoing.urlopen(request, timeout=timeout) as response:
            found = json.loads(outgoing.body(response, MAX_BODY * 4, 3 * timeout).decode("utf-8"))
    except Exception as exc:  # noqa: BLE001 - unreachable, slow, refused, not JSON: the caller shows nothing
        LOGGER.info("No access answer from %s: %s", base_url, hide(str(exc), token)[:200])
        return None
    if not isinstance(found, dict) or found.get("schema") != SCHEMA or not isinstance(found.get("known"), bool):
        return None
    roles, labels = _strings(found.get("roles", [])), _strings(found.get("labels", []))
    if roles is None or labels is None or len(roles) != len(labels):
        return None
    return Access(found["known"] and bool(roles), roles, labels)
