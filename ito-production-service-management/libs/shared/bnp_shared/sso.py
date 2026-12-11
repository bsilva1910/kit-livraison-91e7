"""The SSO of the bank: OpenID Connect, through sso_cib, the library of the CTO Office (06/10/2026).

Nothing here knows the web framework. start() gives the address of the identity provider to send the browser to, and
the value of a cookie that keeps the flow until the browser comes back; finish() reads the way back and gives the
identity the SSO vouches for. The application declares the two addresses (CALLBACK_PATH among them), decides whether
the person is declared, and keeps them signed in with its own session cookie.

What sso_cib keeps between the two steps (the state against forged returns, the PKCE verifier) travels in that signed
cookie for ten minutes, instead of the memory of the server its README shows: nothing to lose on a restart or with
several processes, nothing written on a read-only server. The tokens of the SSO are not kept: once the person is known,
the application's session takes over.

sso_cib is installed by the application (the extra that names it), from the Artifactory of the bank; outside the bank a
stand-in with the same interface stands for it (library() says which).
"""

from __future__ import annotations

import base64
import importlib
import inspect
import json
import logging
import re
from dataclasses import dataclass
from typing import Any, Dict, Mapping, Optional, Tuple
from urllib.parse import parse_qs, urljoin, urlparse

from bnp_shared.auth import AuthenticationError, normalise_login, sign, unsign
from bnp_shared.config import CoreSettings
from bnp_shared.masking import hide

LOG = logging.getLogger("bnp_shared.sso")

PACKAGE = "sso_cib"
START_PATH = "/sso/login"  # the application's address that sends the browser to the SSO
FLOW_SECONDS = 600  # a sign-in started and not finished within ten minutes starts again
FLOW, IDENTITY = "sso-flow", "sso-identity"  # purposes of the two signed cookies
DISCOVERY = ".well-known/openid-configuration"  # what sso_cib joins to the issuer to read its endpoints
REAL, STANDIN, ABSENT = "real", "stand-in", "absent"
OK, WARNING, ERROR = "ok", "warning", "error"


class SsoError(Exception):
    """The sign-in did not go through: the message says why, in words the person can act on."""


@dataclass(frozen=True)
class Identity:
    received: str  # the user name exactly as the SSO gave it: shown, so that a login that does not match can be fixed
    login: str  # the same, as the application stores people (normalise_login)
    name: str = ""
    email: str = ""  # the claims of the ID token (0.9.0): to find the person, and shown in the badge
    given_name: str = ""
    family_name: str = ""
    uid: str = ""  # 0.10.0: the identifier of the bank (a letter or a digit, then five digits), when the SSO gives it


def flow_cookie(settings: CoreSettings) -> str:
    return "%s_sso_flow" % settings.app.replace("-", "_")


def identity_cookie(settings: CoreSettings) -> str:
    return "%s_sso" % settings.app.replace("-", "_")


class _CookieStore:
    """The TokenStore port of sso_cib (get, set, clear_oidc), held in a dictionary that the flow cookie carries."""

    def __init__(self, values: Optional[Mapping[str, Any]] = None) -> None:
        self.values: Dict[str, Any] = dict(values or {})

    def get(self, key: str, default: Any = None) -> Any:
        return self.values.get(key, default)

    def set(self, key: str, value: Any) -> None:
        self.values[key] = value

    def clear_oidc(self) -> None:
        self.values.clear()


def _module() -> Any:
    return importlib.import_module(PACKAGE)


def library() -> str:
    """Which sso_cib this machine has: the real one, the stand-in of a development machine, or none."""
    try:
        package = _module()
    except ImportError:
        return ABSENT
    return STANDIN if getattr(package, "STANDIN", False) else REAL


def _accepts(config: Any, field: str) -> bool:
    try:
        parameters = inspect.signature(config).parameters
    except TypeError, ValueError:  # a signature Python cannot read: let sso_cib say it
        return True
    return field in parameters or any(p.kind is inspect.Parameter.VAR_KEYWORD for p in parameters.values())


def issuer(settings: CoreSettings) -> str:
    """The issuer as sso_cib receives it, always with a final slash (0.8.1). sso_cib reads its endpoints at
    urljoin(issuer, DISCOVERY): without that slash the last part of the path is lost (https://idp/realms/x gives
    https://idp/realms/.well-known/...), and the sign-in failed on any identity provider whose issuer has a path. The
    slash changes nothing else: sso_cib compares the issuer of the ID token without it."""
    return settings.sso_issuer_url.rstrip("/") + "/"


def discovery_url(settings: CoreSettings) -> str:
    """The address sso_cib asks for the endpoints and keys of the identity provider, computed as it does: for the check."""
    return urljoin(issuer(settings), DISCOVERY)


def _config(lib: Any, settings: CoreSettings) -> Any:
    """OIDCConfig of sso_cib: the names of its fields are the settings OIDC_<FIELD> (12/10/2026). The two addresses are
    given only when set: otherwise sso_cib reads them from the issuer, as before."""
    values: Dict[str, Any] = dict(
        issuer_url=issuer(settings),
        client_id=settings.sso_client_id,
        client_secret=settings.sso_client_secret,
        redirect_uri=settings.callback_url,
        scopes=list(settings.sso_scopes),
        use_pkce=settings.sso_pkce,
    )
    for field, value in (("authorization_endpoint", settings.sso_authorization_endpoint), ("token_endpoint", settings.sso_token_endpoint)):
        if value:
            if not _accepts(lib.OIDCConfig, field):
                raise SsoError("The sso_cib of this machine does not take OIDC_%s: leave it empty, the issuer gives it." % field.upper())
            values[field] = value
    return lib.OIDCConfig(**values)


def _provider(settings: CoreSettings, store: _CookieStore, query: Mapping[str, str]) -> Any:
    lib = _module()
    config = _config(lib, settings)
    return lib.OidcAuthProvider(
        config,
        user_store=lib.InMemoryUserStore(),
        session_store=lib.InMemorySessionStore(),
        token_store=store,
        query_params=lib.StaticQueryParams(dict(query)),
    )


def _claims(store: _CookieStore) -> Dict[str, Any]:
    """What the ID token says of the person (email, first name, last name). sso_cib has checked its signature, issuer,
    audience and expiry before login() returns, and keeps it in the token store: only its payload is read here. Its
    User carries the user name and the display name only. Anything unreadable gives nothing: the sign-in stands."""
    token = store.get("oidc_id_token")
    try:
        payload = str(token).split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    except IndexError, ValueError, UnicodeDecodeError:
        return {}
    return claims if isinstance(claims, dict) else {}


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


UID = re.compile(r"^[A-Za-z0-9][0-9]{5}$")
# Where the identifier of the bank may come, the claims of the ID token first, in this order (its exact name is not
# known yet). The last six characters of a value are read, whatever comes before them (the domain: Bruno, 14/10/2026,
# "les 6 derniers caractères, je me fiche du domaine"); an address is read before its @.
UID_CLAIMS = (
    "uid",
    "employee_id",
    "employeeId",
    "employeeid",
    "employeeNumber",
    "employee_number",
    "sub",
    "preferred_username",
    "upn",
    "unique_name",
    "cn",
    "sAMAccountName",
)


def _uid(claims: Mapping[str, Any], received: str) -> str:
    """The UID of the bank (six characters: a letter or a digit, then five digits), empty when the SSO gives none."""
    for value in [claims.get(key) for key in UID_CLAIMS] + [received]:
        word = _text(value).split("@")[0][-6:]
        if UID.match(word):
            return word.upper()
    return ""


def safe_path(then: str) -> str:
    """Where to go once signed in: a path of the application only, never another site."""
    return then if then.startswith("/") and not then.startswith("//") and "\\" not in then else "/"


def _failure(step: str, exc: Exception) -> str:
    LOG.warning("SSO %s: %s: %s", step, type(exc).__name__, hide(str(exc))[:300])
    return type(exc).__name__


def start(settings: CoreSettings, then: str = "/", now: Optional[float] = None) -> Tuple[str, str]:
    """The address of the identity provider, and the value of the flow cookie to set before sending the browser there."""
    store = _CookieStore()
    try:
        address = str(_provider(settings, store, {}).build_auth_url())
    except SsoError:
        raise
    except Exception as exc:  # noqa: BLE001  discovery, network, certificate or settings: the screen says it plainly
        raise SsoError("The SSO cannot be reached (%s): try again later, or tell the support." % _failure("start", exc)) from exc
    state = parse_qs(urlparse(address).query).get("state", [""])[0]
    if not state:
        raise SsoError("The SSO gave an address without a state: the sign-in cannot be checked.")
    store.set("oidc_state", state)  # sso_cib leaves it to the caller (its README): checked by login() on the way back
    return address, sign(settings, FLOW, {"store": store.values, "then": safe_path(then)}, now)


def finish(settings: CoreSettings, query: Mapping[str, str], flow: Optional[str], now: Optional[float] = None) -> Tuple[Identity, str]:
    """The identity the SSO sends back, and the path to go to; SsoError when anything is wrong."""
    if query.get("error"):
        # written by anyone in the address: a code of OpenID Connect (access_denied...), never a sentence nor a line break
        error = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(query.get("error"))[:60])
        LOG.warning("SSO refused: %s", hide(error))
        raise SsoError("The SSO refused the sign-in (%s)." % error)
    if not query.get("code") or not query.get("state"):
        raise SsoError("The SSO came back without a code: sign in again.")
    try:
        kept = unsign(settings, FLOW, flow, FLOW_SECONDS, now)
    except AuthenticationError as exc:
        raise SsoError("The sign-in took more than ten minutes, or was started in another browser: sign in again.") from exc
    store = _CookieStore(kept.get("store") if isinstance(kept.get("store"), dict) else {})
    try:
        result = _provider(settings, store, query).login()
    except SsoError:
        raise
    except Exception as exc:  # noqa: BLE001  state, token exchange or ID token refused: the person signs in again
        raise SsoError("The SSO sign-in was not accepted (%s): sign in again." % _failure("finish", exc)) from exc
    if not result:
        raise SsoError("The SSO sign-in was not accepted: sign in again.")
    user = result[0]
    received = str(getattr(user, "username", "") or "").strip()
    if not received:
        raise SsoError("The SSO gave no user name.")
    name = str(getattr(user, "display_name", "") or "").strip()
    claims = _claims(store)
    email = _text(claims.get("email")) or (received if "@" in received and "\\" not in received else "")
    identity = Identity(
        received,
        normalise_login(received),
        name,
        email,
        _text(claims.get("given_name")),
        _text(claims.get("family_name")),
        _uid(claims, received),
    )
    return identity, safe_path(str(kept.get("then") or "/"))


def identity_value(settings: CoreSettings, identity: Identity, now: Optional[float] = None) -> str:
    """The identity the SSO gave, kept for as long as the session: shown in the badge, even under View as."""
    return sign(
        settings,
        IDENTITY,
        {
            "received": identity.received,
            "login": identity.login,
            "name": identity.name,
            "email": identity.email,
            "given_name": identity.given_name,
            "family_name": identity.family_name,
            "uid": identity.uid,
        },
        now,
    )


def identity_of(settings: CoreSettings, value: Optional[str], now: Optional[float] = None) -> Optional[Identity]:
    try:
        data = unsign(settings, IDENTITY, value, settings.session_hours * 3600, now)
    except AuthenticationError:
        return None
    return Identity(*(str(data.get(field, "")) for field in ("received", "login", "name", "email", "given_name", "family_name", "uid")))


def diagnose(settings: CoreSettings) -> Tuple[str, str]:
    """For the check command: whether the SSO can sign somebody in, and the address to register with it."""
    found = library()
    if found == ABSENT:
        return ERROR, "AUTH_MODE=sso but sso_cib is not installed (extra sso of the application)"
    if found == STANDIN:
        return WARNING, "sso_cib stand-in of the development machine: nobody can sign in through it"
    try:
        start(settings)
    except SsoError as exc:
        return ERROR, str(exc)
    return OK, "identity provider reached; address to register with it: %s" % settings.callback_url
