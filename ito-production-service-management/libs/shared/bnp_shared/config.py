"""Settings common to every application, read from the environment (and an optional .env file).

Environments: dev (the workstation, and the development server of the bank, 28/09/2026), demo (a prototype shown with
fictive data), uat, prod. Sign-in: choose (View as: pick a declared person, no SSO) or sso (the SSO of the bank, OpenID
Connect, through its library sso_cib: see sso.py). Production accepts the SSO only, and a real SECRET_KEY; outside
production the SSO keeps View as, to look at the application as somebody else.

An application adds its own settings by extending CoreSettings:

    @dataclass(frozen=True)
    class Settings(CoreSettings):
        text_limit: int = 250

    def load_settings() -> Settings:
        values = read_values()
        return Settings(**core_values("govco", values), text_limit=int(values.get("TEXT_LIMIT") or 250))
"""

from __future__ import annotations

import hashlib
import hmac
import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Callable, Dict, Mapping, Optional, Tuple
from urllib.parse import quote, urlparse

ENVIRONMENTS = ("dev", "demo", "uat", "prod")
# ENVIRONMENT: the name the bank gives the environment on its servers (docker-compose of the integrator, 29/09/2026:
# ENVIRONMENT=DEV), the only one read since 0.4.0 (APP_ENV is gone, Bruno 29/09/2026); DEV when it is not given.
BANK_ENVIRONMENTS = {
    "DEV": "dev",
    "DEMO": "demo",
    "INT": "uat",
    "REC": "uat",
    "UAT": "uat",
    "QUAL": "uat",
    "PREPROD": "prod",
    "PPROD": "prod",
    "PRD": "prod",
    "PROD": "prod",
}
AUTH_MODES = ("choose", "sso")
SESSION_MODES = ("choose",)  # the mode where the application picks the person itself (View as + signed cookie)
# Gone: the shared password (24/09/2026), and the identity passed in a header by a web server in front (06/10/2026,
# Bruno: the SSO of the bank is OpenID Connect, done by the application itself). An old .env that still names one is
# read as choose outside production, and refused in production, where only the SSO is accepted.
RETIRED_AUTH_MODES = ("password", "header")
# The names of the team of the SSO (12/10/2026), the ones sso_cib reads, its OIDCConfig fields with the prefix OIDC_.
SSO_REQUIRED = ("OIDC_ISSUER_URL", "OIDC_CLIENT_ID", "OIDC_CLIENT_SECRET")  # given by whoever registers the application
# The names of 0.7.0: refused with the SSO, so that a setting is never silently ignored (SSO_LABEL stays, it is ours).
RETIRED_SSO = {
    "SSO_ISSUER_URL": "OIDC_ISSUER_URL",
    "SSO_CLIENT_ID": "OIDC_CLIENT_ID",
    "SSO_CLIENT_SECRET": "OIDC_CLIENT_SECRET",
    "SSO_REDIRECT_URI": "OIDC_REDIRECT_URI",
    "SSO_SCOPES": "OIDC_SCOPES",
    "SSO_PKCE": "OIDC_USE_PKCE",
}
SSO_SCOPES = "openid profile email"
CALLBACK_PATH = "/sso/callback"  # where the SSO sends the browser back: registered with the identity provider
NO_SECRET = "change-me"  # noqa: S105  the key of a workstation being set up: production refuses it
TOKEN_MIN = 24  # a shared monitoring token shorter than this is refused at start-up


def read_env_file(path: Path) -> Dict[str, str]:
    """Parse a KEY=VALUE file without executing it (comments and blank lines ignored)."""
    values: Dict[str, str] = {}
    if not path.is_file():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def read_values(environ: Optional[Mapping[str, str]] = None, env_file: Optional[Path] = None) -> Dict[str, str]:
    """Every setting available: the .env file, then the real environment variables, which win."""
    values: Dict[str, str] = {}
    values.update(read_env_file(env_file if env_file is not None else Path(".env")))
    values.update(dict(os.environ if environ is None else environ))
    return values


def value_or(value: str, default: str) -> str:
    """Empty or still a delivery placeholder (double underscores): the default applies."""
    return default if not value or value.startswith("__") else value


@dataclass(frozen=True)
class CoreSettings:
    app: str = "app"  # short name of the application: session cookie, journal, default database file
    env: str = "dev"
    database_url: str = "sqlite:///data/app.db"
    # the database of the application through the contract (postgres.Database, sql_store.open_database, 0.20.0)
    database_schema: str = ""  # DATABASE_SCHEMA: its own schema on the shared server (empty: the one of the login)
    database_pool: int = 5  # DATABASE_POOL: connections kept open for the next requests
    database_timeout: int = 30  # DATABASE_TIMEOUT: seconds a statement may run (0: the server's own limit)
    database_slow_ms: int = 1000  # DATABASE_SLOW_MS: a statement slower than this goes to the technical journal (0: never)
    today: Optional[date] = None  # fixed date (demonstration and tests); empty on a server
    auth_mode: str = "choose"
    session_hours: int = 8  # a sign-in (View as or SSO) lasts this long
    data_dir: str = "data"
    app_base_url: str = "http://localhost:8000"
    root_path: str = ""  # when served under a sub-path behind a proxy, e.g. /apps/govco (the proxy strips it)
    secret_key: str = NO_SECRET
    contact_mail: str = "contact-team@groupe.example"  # "Contact the team" button of the footer
    sso_label: str = "SSO"  # name of the identity provider shown to the administrator
    monitoring_token: str = ""  # shared by the applications: lets a tool read /health/details without a role
    sso_issuer_url: str = ""  # the identity provider; its /.well-known/openid-configuration says the rest
    sso_client_id: str = ""
    sso_client_secret: str = ""
    sso_redirect_uri: str = ""  # empty: APP_BASE_URL + /sso/callback
    sso_scopes: Tuple[str, ...] = tuple(SSO_SCOPES.split())
    sso_pkce: bool = True  # off only when the registration of the application expects no code challenge
    sso_authorization_endpoint: str = ""  # empty: read from the issuer (/.well-known/openid-configuration)
    sso_token_endpoint: str = ""  # empty: read from the issuer

    @property
    def is_production(self) -> bool:
        return self.env == "prod"

    @property
    def session_cookie(self) -> str:
        return "%s_session" % self.app.replace("-", "_")

    @property
    def view_as(self) -> bool:
        """Whether somebody may look at the application as another person: with choose only (workstation,
        demonstration). With the SSO nobody can, whatever the environment (Bruno, 14/10/2026: each person sees exactly
        what production will show them); until 0.9.0 it stayed open over the SSO outside production."""
        return self.auth_mode == "choose"

    @property
    def callback_url(self) -> str:
        """The address the SSO sends the browser back to, as the identity provider must have it registered."""
        return self.sso_redirect_uri or self.app_base_url + CALLBACK_PATH

    @property
    def callback_path(self) -> str:
        """The path of the application the SSO comes back to: the one of callback_url, whatever was registered (the team
        of the SSO may have written /callback), without the sub-path a proxy in front strips (APP_ROOT_PATH)."""
        path = urlparse(self.callback_url).path or CALLBACK_PATH
        if self.root_path and (path == self.root_path or path.startswith(self.root_path + "/")):
            path = path[len(self.root_path) :]
        return path if path.startswith("/") and path != "/" else CALLBACK_PATH


def scopes_of(raw: str) -> Tuple[str, ...]:
    """The scopes asked of the SSO, written with spaces (openid profile email), commas, or as a list
    (["openid","profile","email"], the way the team of the SSO writes them)."""
    for mark in "[]\"'":
        raw = raw.replace(mark, " ")
    return tuple(raw.replace(",", " ").split())


def _sso_values(get: Callable[[str, str], str], auth_mode: str) -> Dict[str, Any]:
    if auth_mode == "sso":
        renamed = ["%s is now %s" % (old, new) for old, new in RETIRED_SSO.items() if value_or(get(old, ""), "").strip()]
        if renamed:
            raise ValueError("The settings of the SSO were renamed (bnp-shared 0.8.0): %s" % "; ".join(renamed))
    sso = {key: value_or(get(key, ""), "").strip() for key in SSO_REQUIRED}
    if auth_mode == "sso" and not all(sso.values()):
        raise ValueError(
            "AUTH_MODE=sso needs %s (given when the application is registered with the SSO)"
            % ", ".join(key for key, value in sso.items() if not value)
        )
    scopes = scopes_of(get("OIDC_SCOPES", SSO_SCOPES))
    if auth_mode == "sso" and "openid" not in scopes:
        raise ValueError("OIDC_SCOPES must hold openid, or the SSO gives no identity (it reads: %s)" % " ".join(scopes))
    return {
        "sso_issuer_url": sso["OIDC_ISSUER_URL"].rstrip("/"),
        "sso_client_id": sso["OIDC_CLIENT_ID"],
        "sso_client_secret": sso["OIDC_CLIENT_SECRET"],
        "sso_redirect_uri": value_or(get("OIDC_REDIRECT_URI", ""), "").strip(),
        "sso_scopes": scopes,
        "sso_pkce": get("OIDC_USE_PKCE", "true").strip().lower() not in ("0", "false", "no", "off"),
        "sso_authorization_endpoint": value_or(get("OIDC_AUTHORIZATION_ENDPOINT", ""), "").strip(),
        "sso_token_endpoint": value_or(get("OIDC_TOKEN_ENDPOINT", ""), "").strip(),
    }


# The PostgreSQL of the bank as its team gives it (18/11/2026): five variables, the same on a server and in the .env of a
# workstation; the application builds its address from them. DATABASE_URL, when given, still wins.
BANK_POSTGRES = ("DB_POSTGRES_HOST", "DB_POSTGRES_PORT", "DB_POSTGRES_DATABASE", "DB_POSTGRES_USER", "DB_POSTGRES_PASSWORD")


def postgres_url(values: Mapping[str, str]) -> str:
    """The address of the PostgreSQL of the bank from its five variables, empty when DB_POSTGRES_HOST is not given. The
    account, its password and the base are written for an address (a password holding @, : or / stays itself); the port
    is 5432 unless said. A host without its base, account or password is refused, naming what is missing."""
    found = {name: value_or(values.get(name, ""), "") for name in BANK_POSTGRES}
    host = found["DB_POSTGRES_HOST"].strip()
    if not host:
        return ""
    missing = [n for n in ("DB_POSTGRES_DATABASE", "DB_POSTGRES_USER", "DB_POSTGRES_PASSWORD") if not found[n].strip()]
    if missing:
        raise ValueError("DB_POSTGRES_HOST is given, %s missing: the five come together" % ", ".join(missing))
    port = found["DB_POSTGRES_PORT"].strip() or "5432"
    if not port.isdigit():
        raise ValueError("DB_POSTGRES_PORT must be a number (found %r)" % port)
    return "postgresql://%s:%s@%s:%s/%s" % (
        quote(found["DB_POSTGRES_USER"].strip(), safe=""),
        quote(found["DB_POSTGRES_PASSWORD"], safe=""),
        host,
        port,
        quote(found["DB_POSTGRES_DATABASE"].strip(), safe=""),
    )


def core_values(app: str, values: Mapping[str, str]) -> Dict[str, Any]:
    """The common settings, checked, as keyword arguments of CoreSettings (or of the Settings of an application)."""

    def get(key: str, default: str) -> str:
        return values.get(key, default) or default

    bank = (values.get("ENVIRONMENT", "") or "DEV").strip().upper()
    if bank not in BANK_ENVIRONMENTS:
        raise ValueError("ENVIRONMENT must be one of %s" % ", ".join(BANK_ENVIRONMENTS))
    env = BANK_ENVIRONMENTS[bank]
    auth_mode = get("AUTH_MODE", "sso" if env == "prod" else "choose")
    if auth_mode in RETIRED_AUTH_MODES:
        if env == "prod":
            raise ValueError("AUTH_MODE=%s no longer exists: production signs people in through the SSO (AUTH_MODE=sso)" % auth_mode)
        auth_mode = "choose"
    if auth_mode not in AUTH_MODES:
        raise ValueError("AUTH_MODE must be one of %s" % ", ".join(AUTH_MODES))
    if env == "prod" and auth_mode == "choose":
        raise ValueError("AUTH_MODE=choose signs anybody in without a password: it is refused in production")
    secret = value_or(get("SECRET_KEY", ""), NO_SECRET)
    if env == "prod" and secret == NO_SECRET:
        raise ValueError("SECRET_KEY is mandatory in production: it signs the sign-in cookie")
    sso = _sso_values(get, auth_mode)
    if auth_mode == "sso" and secret == NO_SECRET:
        # no key given: the one written here is public, and it signs who is signed in. Taken from the secret of the SSO,
        # which every process of the application holds and nobody else (audit of 02/12/2026)
        secret = hmac.new(sso["sso_client_secret"].encode(), b"bnp-shared session key", hashlib.sha256).hexdigest()
    token = value_or(get("MONITORING_TOKEN", ""), "")
    if token and len(token) < TOKEN_MIN:
        raise ValueError("MONITORING_TOKEN must hold at least %d characters (generate one with new-secret)" % TOKEN_MIN)
    today_raw = values.get("APP_TODAY", "").strip()
    return {
        "app": app,
        "env": env,
        "database_url": (
            value_or(values.get("DATABASE_URL", ""), "") or postgres_url(values) or "sqlite:///data/%s.db" % app.replace("-", "_")
        ),
        "database_schema": get("DATABASE_SCHEMA", "").strip(),
        "database_pool": _whole(get, "DATABASE_POOL", 5),
        "database_timeout": _whole(get, "DATABASE_TIMEOUT", 30),
        "database_slow_ms": _whole(get, "DATABASE_SLOW_MS", 1000),
        "today": date.fromisoformat(today_raw) if today_raw else None,
        "auth_mode": auth_mode,
        "session_hours": int(get("SESSION_HOURS", "8")),
        "data_dir": get("DATA_DIR", "data"),
        "app_base_url": get("APP_BASE_URL", "http://localhost:8000").rstrip("/"),
        "root_path": get("APP_ROOT_PATH", "").rstrip("/"),
        "secret_key": secret,
        "contact_mail": value_or(get("CONTACT_MAIL", ""), "contact-team@groupe.example"),
        "sso_label": get("SSO_LABEL", "SSO"),
        "monitoring_token": token,
        **sso,
    }


def _whole(get: Any, name: str, default: int) -> int:
    raw = str(get(name, "") or "").strip()
    try:
        value = int(raw) if raw else default
    except ValueError:
        raise ValueError("%s must be a whole number (found %r)" % (name, raw)) from None
    if value < 0:
        raise ValueError("%s cannot be negative" % name)
    return value


def load_core(app: str, environ: Optional[Mapping[str, str]] = None, env_file: Optional[Path] = None) -> CoreSettings:
    """The common settings alone, for an application that has none of its own."""
    return CoreSettings(**core_values(app, read_values(environ, env_file)))
