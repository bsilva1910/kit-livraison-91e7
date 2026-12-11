"""Who is the connected person.

Two ways in, and only two (06/10/2026). With the SSO of the bank (AUTH_MODE=sso, sso.py), the application sends the
browser to the identity provider and reads the person it sends back. Without it (AUTH_MODE=choose, View as), the
application opens as a declared person and lets another one be picked. Either way the person is then kept in a signed
cookie for a few hours, and outside production View as can still change it.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Any, Dict, Optional

from bnp_shared.config import CoreSettings


class AuthenticationError(Exception):
    refusal = True  # an answer of the application, never a failure of a connector (calls.watch, 0.33.0)


def normalise_login(raw: str) -> str:
    """Kerberos gives 'login@REALM' or 'DOMAIN\\login': keep the login only, upper case."""
    value = raw.strip()
    if "\\" in value:
        value = value.split("\\", 1)[1]
    if "@" in value:
        value = value.split("@", 1)[0]
    return value.upper()


def _signature(settings: CoreSettings, purpose: str, payload: str) -> str:
    return hmac.new(settings.secret_key.encode(), ("%s:%s" % (purpose, payload)).encode(), hashlib.sha256).hexdigest()


def session_value(settings: CoreSettings, login: str, now: Optional[float] = None) -> str:
    """Signed cookie of the connected person: login and time of the sign-in."""
    payload = "%s|%d" % (normalise_login(login), int(now if now is not None else time.time()))
    return base64.urlsafe_b64encode(("%s|%s" % (payload, _signature(settings, "session", payload))).encode()).decode()


def login_from_session(settings: CoreSettings, value: Optional[str], now: Optional[float] = None) -> str:
    if not value:
        raise AuthenticationError("Not signed in")
    try:
        login, issued, signature = base64.urlsafe_b64decode(value.encode()).decode().split("|")
        payload = "%s|%s" % (login, issued)
        valid = hmac.compare_digest(signature, _signature(settings, "session", payload))
        age = (now if now is not None else time.time()) - int(issued)
    except (ValueError, UnicodeDecodeError) as exc:
        raise AuthenticationError("Not signed in") from exc
    if not valid:
        raise AuthenticationError("Not signed in")
    if age > settings.session_hours * 3600:
        raise AuthenticationError("The sign-in has expired: sign in again")
    return login


def sign(settings: CoreSettings, purpose: str, data: Dict[str, Any], now: Optional[float] = None) -> str:
    """Any small piece of data the browser keeps for the application (the SSO on its way, the identity it gave), signed
    so that it cannot be made up, and dated so that it expires. The purpose is part of the signature: a value signed
    for one cookie is worth nothing in another."""
    payload = base64.urlsafe_b64encode(
        json.dumps({"at": int(now if now is not None else time.time()), "data": data}, separators=(",", ":"), default=str).encode()
    ).decode()
    return "%s.%s" % (payload, _signature(settings, purpose, payload))


def unsign(settings: CoreSettings, purpose: str, value: Optional[str], max_seconds: int, now: Optional[float] = None) -> Dict[str, Any]:
    """What sign() wrapped, or AuthenticationError when it is missing, made up, signed for another purpose or too old."""
    if not value or "." not in value:
        raise AuthenticationError("Not signed in")
    payload, _, signature = value.rpartition(".")
    if not hmac.compare_digest(signature, _signature(settings, purpose, payload)):
        raise AuthenticationError("Not signed in")
    try:
        content = json.loads(base64.urlsafe_b64decode(payload.encode()).decode())
        at, data = int(content["at"]), content["data"]
    except (ValueError, KeyError, TypeError, UnicodeDecodeError) as exc:
        raise AuthenticationError("Not signed in") from exc
    if (now if now is not None else time.time()) - at > max_seconds or not isinstance(data, dict):
        raise AuthenticationError("The sign-in has expired: sign in again")
    return data
