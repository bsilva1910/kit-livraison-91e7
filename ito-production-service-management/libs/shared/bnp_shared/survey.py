"""The survey of the month of IA Project Hub, offered inside an application (0.36.0).

Bruno, 03/12/2026: « une fois par mois, sur les 5 premiers jours du mois, à chaque connexion, un petit sondage très
rapide », then « ajoute aussi le sondage dans les autres applications ». The hub keeps the survey (its days, its
questions, who answered); the application only passes it on, from server to server with the shared monitoring token, so
that the browser never sees the token and an answer given anywhere counts everywhere.

    GET PATH    page(settings, hub_url, cookies): what the window of the kit draws (theme.js, bnp-ui 0.22.0), or
                {"open": false}: closed, already answered, nobody signed in, no hub, no token, no answer
    POST PATH   receive(settings, hub_url, headers, cookies, body): the answer of the person, sent to the hub, or what they
                chose instead: {"choice": "later"} (offered again the next day) or "closed" (not again this month)

Both call another server: run them off the loop. The person is the one the SSO vouched for (its identity cookie, never
whoever View as shows), or the one picked with View as without the SSO. A POST must carry HEADER, which no page of
another site can add without the browser asking first. The hub answers POST HUB_PATH, behind token_ok.
Nothing of an answer is logged.
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Dict, Mapping, Optional, Tuple

from bnp_shared import outgoing, sso
from bnp_shared.auth import AuthenticationError, login_from_session
from bnp_shared.config import CoreSettings
from bnp_shared.masking import hide
from bnp_shared.monitoring import TOKEN_HEADER

PATH = "/survey"
HUB_PATH = "/health/sondage"
HEADER = "X-Requested-With"
HEADER_VALUE = "bnp-ui"
TIMEOUT = 2.0  # seconds: asked by the page after it is drawn, a hub that is away shows nothing
MAX_BODY = 8192
MAX_FIELD = 200
CHOICES = ("later", "closed")
CLOSED: Dict[str, Any] = {"open": False}

LOGGER = logging.getLogger("bnp_shared.survey")


@dataclass(frozen=True)
class Person:
    login: str  # the UID of the bank, or the login when the SSO gives none
    name: str = ""


def person(settings: CoreSettings, cookies: Mapping[str, str]) -> Optional[Person]:
    """Who answers: the person the SSO vouched for, or the one picked with View as without the SSO; None for nobody."""
    if settings.auth_mode == "sso":
        identity = sso.identity_of(settings, cookies.get(sso.identity_cookie(settings)))
        if identity is None:
            return None
        full = ("%s %s" % (identity.given_name, identity.family_name)).strip()
        return Person(identity.uid or identity.login, full or identity.name)
    try:
        return Person(login_from_session(settings, cookies.get(settings.session_cookie)))
    except AuthenticationError:
        return None


def _call(settings: CoreSettings, hub_url: str, question: Mapping[str, Any]) -> Tuple[int, Optional[Dict[str, Any]]]:
    """(HTTP status, JSON object) of the hub; (0, None) when it did not answer. Never raises, never logs the person."""
    url = hub_url.rstrip("/") + HUB_PATH
    if not settings.monitoring_token or urllib.parse.urlparse(url).scheme not in ("http", "https"):
        return 0, None
    request = urllib.request.Request(  # noqa: S310 (scheme checked above)
        url,
        data=json.dumps(question).encode("utf-8"),
        method="POST",
        headers={TOKEN_HEADER: settings.monitoring_token, "Content-Type": "application/json", "Accept": "application/json"},
    )
    try:
        try:
            response = outgoing.urlopen(request, timeout=TIMEOUT)
        except urllib.error.HTTPError as refused:
            response = refused
        with response:
            status, raw = response.status, outgoing.body(response, MAX_BODY, 3 * TIMEOUT)
    except Exception as exc:  # noqa: BLE001 - unreachable, slow: the window does not open
        LOGGER.info("No survey answer from %s: %s", hub_url, hide(str(exc), settings.monitoring_token)[:200])
        return 0, None
    try:
        found = json.loads(raw.decode("utf-8"))
    except ValueError:
        return status, None
    return status, found if isinstance(found, dict) else None


def _question(settings: CoreSettings, who: Person, action: str) -> Dict[str, Any]:
    return {"action": action, "app": settings.app, "login": who.login, "name": who.name}


def page(settings: CoreSettings, hub_url: str, cookies: Mapping[str, str]) -> Dict[str, Any]:
    """The survey for the person, as the hub gave it, or CLOSED."""
    who = person(settings, cookies) if hub_url else None
    if who is None:
        return dict(CLOSED)
    status, found = _call(settings, hub_url, _question(settings, who, "status"))
    return found if status == 200 and found is not None and found.get("open") is True else dict(CLOSED)


def receive(
    settings: CoreSettings, hub_url: str, headers: Mapping[str, str], cookies: Mapping[str, str], body: bytes
) -> Tuple[int, Dict[str, Any]]:
    """(HTTP status, JSON content) for the page: 200 once the hub kept the answer, 400 with the reason when it refused
    it, 403 without HEADER or nobody signed in, 502 when the hub did not answer."""
    given = {k.lower(): v for k, v in headers.items()}.get(HEADER.lower(), "")
    who = person(settings, cookies) if given == HEADER_VALUE and hub_url else None
    if who is None:
        return 403, {"detail": "Sign in again, then answer the survey."}
    try:
        found = json.loads(body.decode("utf-8")) if len(body) <= MAX_BODY else None
    except ValueError:
        found = None
    if isinstance(found, dict) and found.get("choice") in CHOICES:
        status, _said = _call(settings, hub_url, _question(settings, who, found["choice"]))
        return (200, {"ok": True}) if status == 200 else (502, {"detail": "The survey did not answer. Try again later."})
    if not isinstance(found, dict) or not isinstance(found.get("stars"), dict) or not isinstance(found.get("word", ""), str):
        return 400, {"detail": "This answer could not be read."}
    question = dict(_question(settings, who, "answer"), stars=found["stars"], word=found.get("word", ""))
    status, said = _call(settings, hub_url, question)
    if status == 200:
        return 200, {"ok": True}
    detail = said.get("detail") if said is not None else None
    if status == 400 and isinstance(detail, str):
        return 400, {"detail": detail[:MAX_FIELD]}
    return 502, {"detail": "The survey did not answer. Try again later."}
