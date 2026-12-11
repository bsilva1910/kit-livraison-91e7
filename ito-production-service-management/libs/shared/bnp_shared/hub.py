"""What IA Project Hub brings to every screen of an application, through one address (0.37.0, 03/12/2026).

Ask for help, what is new in the version, the preferences and the head of the person, all kept by the hub: the
application only passes them on, from server to server with the shared monitoring token (as survey.py). The browser never
sees the token and never talks to the hub, so nothing depends on cookies between hosts; it only ever receives what
belongs to the person signed in, named by the server, never by the page.

    GET PATH    page(settings, hub_url, cookies, version): what the kit draws (theme.js, bnp-ui 0.23.0), or {} when there
                is no hub, no token, nobody signed in or no answer. Counts the person of the day (usage.py), hub or not.
    POST PATH   receive(settings, hub_url, headers, cookies, body, version): what the person did (ACTIONS), sent to the hub

Both call another server: run them off the loop. The person is the one of survey.person: the one the SSO vouched for,
never whoever View as shows. A POST must carry survey.HEADER, which no page of another site can add without the browser
asking first. The hub answers POST HUB_PATH, behind token_ok, and decides alone what is open that day and for whom.
Nothing that was typed is logged.
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, Mapping, Optional, Tuple

from bnp_shared import outgoing, survey, usage
from bnp_shared.config import CoreSettings
from bnp_shared.masking import hide
from bnp_shared.monitoring import TOKEN_HEADER

PATH = "/hub"
HUB_PATH = "/health/espace"
TIMEOUT = 2.0  # seconds: asked by the page after it is drawn, a hub that is away shows nothing
MAX_BODY = 8192  # what a page may send
MAX_ANSWER = 65536  # what the hub may answer: a head is an SVG
MAX_FIELD = 300

# what a page may ask, and the fields it may send with it; anything else is dropped here
ACTIONS: Dict[str, Tuple[str, ...]] = {
    "help": ("kind", "word", "screen", "path"),
    "news-seen": ("version",),
    "preferences": ("theme", "language"),
}

LOGGER = logging.getLogger("bnp_shared.hub")


def call(settings: CoreSettings, hub_url: str, question: Mapping[str, Any]) -> Tuple[int, Optional[Dict[str, Any]]]:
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
            status, raw = response.status, outgoing.body(response, MAX_ANSWER, 3 * TIMEOUT)
    except Exception as exc:  # noqa: BLE001 - unreachable, slow: the page goes without it
        LOGGER.info("No answer from %s: %s", hub_url, hide(str(exc), settings.monitoring_token)[:200])
        return 0, None
    try:
        found = json.loads(raw.decode("utf-8"))
    except ValueError:
        return status, None
    return status, found if isinstance(found, dict) else None


def _question(settings: CoreSettings, who: survey.Person, version: str, action: str) -> Dict[str, Any]:
    return {"action": action, "app": settings.app, "env": settings.env, "version": version, "login": who.login, "name": who.name}


def page(settings: CoreSettings, hub_url: str, cookies: Mapping[str, str], version: str) -> Dict[str, Any]:
    """What the hub has for the person on this version, or {}; the person is counted once a day."""
    who = survey.person(settings, cookies)
    if who is None:
        return {}
    usage.note(settings, who.login)
    if not hub_url:
        return {}
    status, found = call(settings, hub_url, _question(settings, who, version, "open"))
    return found if status == 200 and found is not None else {}


def read(headers: Mapping[str, str], body: bytes) -> Tuple[int, Dict[str, str]]:
    """What a page sent: (200, {"action", and its fields}) or the status of the refusal (403, 400) and why."""
    given = {k.lower(): v for k, v in headers.items()}.get(survey.HEADER.lower(), "")
    if given != survey.HEADER_VALUE:
        return 403, {"detail": "Sign in again, then send it."}
    try:
        found = json.loads(body.decode("utf-8")) if len(body) <= MAX_BODY else None
    except ValueError:
        found = None
    action = found.get("action") if isinstance(found, dict) else None
    if not isinstance(found, dict) or not isinstance(action, str) or action not in ACTIONS:
        return 400, {"detail": "This could not be read."}
    sent = {name: found.get(name, "") for name in ACTIONS[action]}
    if not all(isinstance(value, str) for value in sent.values()):
        return 400, {"detail": "This could not be read."}
    return 200, {"action": action, **sent}


def receive(
    settings: CoreSettings, hub_url: str, headers: Mapping[str, str], cookies: Mapping[str, str], body: bytes, version: str
) -> Tuple[int, Dict[str, Any]]:
    """(HTTP status, JSON content) for the page: 200 once the hub kept it, 400 with the reason when it refused it, 403
    without the header or nobody signed in, 502 when the hub did not answer."""
    status, sent = read(headers, body)
    if status != 200:
        return status, dict(sent)
    who = survey.person(settings, cookies) if hub_url else None
    if who is None:
        return 403, {"detail": "Sign in again, then send it."}
    # what the page sent never writes over who it is nor where it comes from
    fields = {k: v for k, v in sent.items() if k not in ("action", "version")}
    if "version" in sent:
        fields["seen"] = sent["version"]
    status, said = call(settings, hub_url, {**_question(settings, who, version, sent["action"]), **fields})
    if status == 200:
        return 200, {"ok": True}
    detail = said.get("detail") if said is not None else None
    if status == 400 and isinstance(detail, str):
        return 400, {"detail": detail[:MAX_FIELD]}
    return 502, {"detail": "The hub did not answer. Try again later."}
