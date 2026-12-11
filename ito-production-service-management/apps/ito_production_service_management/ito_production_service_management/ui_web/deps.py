"""Request helpers: the work of the transaction of the request, connected user, CSRF token, template rendering, flash messages."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from pathlib import Path
from typing import Any, Dict, Iterator, Optional, Sequence
from urllib.parse import quote

import anyio
import bnp_ui
import bnp_ui.env
import bnp_ui.season
from fastapi import Depends, Form, Request
from fastapi.datastructures import FormData
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException

from bnp_shared import sso, survey
from bnp_shared.auth import AuthenticationError, login_from_session, session_value
from ito_production_service_management import demo_data
from ito_production_service_management.domain import money, months
from ito_production_service_management.services import admin, data_platform, journal, page
from ito_production_service_management.services.access import (
    ROLE_LABELS,
    AccessDenied,
    Navigation,
    User,
    default_login,
    load_user,
    navigation,
    require,
    sign_in_choices,
)
from ito_production_service_management.services.admin import AdminError
from ito_production_service_management.services.context import ServiceContext, Work, database_of, roll_back, transaction
from ito_production_service_management.settings import Settings
from ito_production_service_management.version import delivery_label

# the screens of ITO Production Service Management, then the macros of the kit UI: {% import "bnp_ui/kit.html" as kit %}
templates = Jinja2Templates(directory=[str(Path(__file__).resolve().parent / "templates"), bnp_ui.templates_dir()])
FLASH_COOKIE = "flash"


DELIVERY = delivery_label()  # read once: a new delivery is only taken into account after a restart


def stamp() -> str:
    """What every address of a style sheet or a script carries, so that a delivery is never hidden by the cache of the
    browser: the newest of the static files. Without it the workstation keeps the screens of the previous delivery."""
    static = Path(__file__).resolve().parent / "static"
    newest = max((f.stat().st_mtime for f in static.rglob("*") if f.is_file()), default=0.0)
    return "%x" % int(newest)


APP_VERSION = bnp_ui.app_version(__file__)  # pyproject.toml: the delivery number since 12/10/2026
STAMP = stamp()  # read once, like the delivery: the files do not change while the application runs


def path_matches(path: str, prefixes: Sequence[str]) -> bool:
    """A prefix lights its pages under it; one ending with $ its own page alone (lot 74: Budget by month, not Variations)."""
    return any(path == p[:-1] if p.endswith("$") else path == p or path.startswith(p + "/") for p in prefixes)


def _date(value: Any) -> str:
    return value.strftime("%d/%m/%Y") if value else "-"


def _moment(value: Any) -> str:
    return value.strftime("%d/%m/%Y %H:%M") if value else "-"


templates.env.filters.update(date=_date, moment=_moment, fte=months.fte, signed=months.signed, figure=months.figure, delta=months.delta)
templates.env.filters.update(amount=money.amount, gap=money.gap, volume=money.volume, change=money.change)
templates.env.globals.update(path_matches=path_matches, ROLE_LABELS=ROLE_LABELS, MONTH_NAMES=months.NAMES, month_label=months.label)


def settings_of(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def context_of(request: Request) -> ServiceContext:
    ctx: ServiceContext = request.app.state.ctx
    return ctx


def get_session(request: Request) -> Iterator[Work]:
    """One transaction per request (lot 80, 25/11/2026: PostgreSQL through the contract of bnp-shared, as TPRM
    Platform): everything the request reads and writes is kept together when it ends normally, all rolled back
    otherwise. A refused change is undone at once by context.roll_back(session), and the request goes on (its answer
    still leaves, the journal of the refusal kept). A GET keeps what its page has read (page.one_page)."""
    refused: Optional[BaseException] = None
    with transaction(database_of(context_of(request))) as work:
        if request.method == "GET":
            settings = request.app.state.settings
            # lot 83: the slots also kept from page to page, under the database and the schema it reads
            page.one_page(work, "%s|%s" % (settings.database_url, settings.database_schema), settings.today)
        try:
            yield work
        except REFUSALS as exc:  # nothing the request wrote is kept, as before (the session rolled back)
            roll_back(work)
            refused = exc
        except BaseException:
            page.drop(work)  # a page that failed keeps nothing
            raise
    page.keep(work)  # once the transaction has ended
    if refused is None and work.info.get(data_platform.WITHDRAW_AFTER):  # a file undone: its load taken out of Data (lot 92)
        data_platform.withdraw_after(context_of(request))
    if refused is not None:
        # raised again once the transaction has ended cleanly: a refusal of the application (a form refused, a page
        # out of the perimeter, a sign-in needed) is no failure of the database, never logged as one with its trace
        raise refused


# scope="function": the commit happens before the answer leaves. By default (FastAPI 0.118 and later) it came after, so
# the page following a redirect could be read before the change was written, and a failed commit went unnoticed.
SESSION: Any = Depends(get_session, scope="function")


def chosen_user(request: Request, session: Work, settings: Settings) -> User:
    """AUTH_MODE=choose: there is no sign-in page. The person picked with View as, otherwise the first BPE.

    The arrival without a choice is written down like a sign-in, and remembered by the same cookie as View as
    (set by the middleware of app.py, which sees request.state.new_session): the identity then holds from one
    page to the next and the journal shows who the workstation opened as.
    """
    try:
        return load_user(
            session, login_from_session(settings, request.cookies.get(settings.session_cookie)), tech_admins=settings.tech_admins
        )
    except AuthenticationError:
        pass  # nobody chosen yet, the choice expired, or the person chosen has been removed since
    login = default_login(session, settings.tech_admins)
    if login is None:
        raise AuthenticationError("Nobody is declared yet: restart the application, it writes the people of the demonstration.")
    user = load_user(session, login, tech_admins=settings.tech_admins)
    journal.record(
        session,
        at=context_of(request).clock.now(),
        actor=user.login,
        action="session.sign_in",
        entity="person",
        entity_id=user.login,
        details={"mode": settings.auth_mode, "default": True},
    )
    request.state.new_session = session_value(settings, user.login)
    return user


class SignInNeeded(Exception):
    """AUTH_MODE=sso and nobody signed in on this browser, or the sign-in expired: app.py sends the browser to the SSO."""

    refusal = True  # an answer of the application, never a failure of the database (calls.watch of bnp-shared)


# The refusals of the application: each has its page or its message (app.py), none is a failure (lot 80)
BUSINESS_ERRORS: tuple[type[Exception], ...] = (AdminError, data_platform.DataError)
REFUSALS: tuple[type[BaseException], ...] = (*BUSINESS_ERRORS, AccessDenied, AuthenticationError, SignInNeeded, LookupError, HTTPException)


def signed_in_user(request: Request, session: Work, settings: Settings) -> User:
    """AUTH_MODE=sso: the person the SSO vouched for (routes/auth.py). Somebody removed since, or left without a role,
    keeps a valid cookie but is refused (AuthenticationError: the page No access, app.py).

    A session the SSO did not give, whose person is gone, goes back to the SSO instead (14/10/2026: ADMIN1 of the
    fictive data, kept by the browser from the days of View as, was refused as unknown and never reached the SSO):
    no identity cookie, or one for another login (the opening as the administrator of an undeclared login, before)."""
    try:
        login = login_from_session(settings, request.cookies.get(settings.session_cookie))
    except AuthenticationError as exc:
        raise SignInNeeded(str(exc)) from exc
    try:
        return load_user(session, login, tech_admins=settings.tech_admins)
    except AuthenticationError as exc:
        given = sso.identity_of(settings, request.cookies.get(sso.identity_cookie(settings)))
        if given is None or login not in (given.login, given.uid):  # the login of the SSO, or its UID (14/10/2026)
            raise SignInNeeded("This sign-in was not given by the SSO.") from exc
        raise


def current_user(request: Request, session: Work = SESSION) -> User:
    settings = settings_of(request)
    sign_in = chosen_user if settings.auth_mode == "choose" else signed_in_user
    user = sign_in(request, session, settings)
    request.state.user = user
    request.state.nav = navigation(user)
    request.state.db = session  # what is left behind the tabs is counted when the page is drawn (render)
    # Fictive data (the kit owner, 07/10/2026): the badge goes once real data is in, not only in production
    request.state.fictive = not settings.is_production and demo_data.only_fictive(session, settings.tech_admins)
    # Who the SSO said this browser is, shown in the badge so that a login that does not match can be fixed.
    request.state.sso = (
        sso.identity_of(settings, request.cookies.get(sso.identity_cookie(settings))) if settings.auth_mode == "sso" else None
    )
    # The View as control of the top bar: everybody with choose, the technical administrator only with the SSO.
    request.state.view_as = sign_in_choices(session, settings.tech_admins) if may_view_as(request, session, settings) else []
    return user


def may_view_as(request: Request, session: Work, settings: Settings) -> bool:
    """View as: for everybody with AUTH_MODE=choose (settings.view_as); with the SSO, for the technical administrator
    only, whatever the environment (as in GovCo: they cannot also be BPE, BOTH_ADMINS, and
    must see the application as the others). It is the person the SSO gave (the cookie of the SSO) who is checked, not the
    one looked as: they can come back to themself, and nobody else becomes able to."""
    if settings.view_as:
        return True
    given = getattr(request.state, "sso", None)
    if given is None:
        return False
    try:
        return load_user(session, admin.sso_login_of(session, given, settings.tech_admins), tech_admins=settings.tech_admins).is_tech_admin
    except AuthenticationError:
        return False


ADMINS_ONLY = "This screen is for the BPE and the technical administrator."
TECH_ONLY = "This screen is for the technical administrator."
READERS_ONLY = "This screen is for the people declared with a role."


def any_admin_user(user: User = Depends(current_user)) -> User:
    """The BPE or the technical administrator: what they share (People, Audit)."""
    require(user.is_bpe or user.is_tech_admin, ADMINS_ONLY)
    return user


def tech_user(user: User = Depends(current_user)) -> User:
    """The technical administrator alone: Logs, Data loading."""
    require(user.is_tech_admin, TECH_ONLY)
    return user


def reader_user(user: User = Depends(current_user)) -> User:
    """A person declared with a role: Contracts, Budget."""
    require(user.reads, READERS_ONLY)
    return user


def csrf_token(settings: Settings, user: User, session: str = "") -> str:
    """The token of the forms, bound to the sign-in cookie since the review of 15/10/2026: it dies with the session
    (before, one value per person for the life of SECRET_KEY)."""
    payload = "csrf:%s:%s" % (user.login, session)
    return hmac.new(settings.secret_key.encode(), payload.encode(), hashlib.sha256).hexdigest()[:32]


def session_of(request: Request) -> str:
    """The sign-in cookie of this request: the one just made for the workstation (chosen_user), else the browser's."""
    return getattr(request.state, "new_session", None) or request.cookies.get(settings_of(request).session_cookie, "")


def check_csrf(request: Request, user: User = Depends(current_user), csrf: str = Form("")) -> User:
    if not hmac.compare_digest(csrf, csrf_token(settings_of(request), user, session_of(request))):
        raise AccessDenied("The form has expired: reload the page and try again.")
    return user


def form_of(request: Request) -> FormData:
    """The fields of a form, from a route written as a plain function (review of 15/10/2026: an async route doing
    the work of a load or an import held every other request of the single worker; a plain function runs in the
    pool of threads, and reads the body through the loop)."""

    async def read() -> FormData:
        return await request.form()

    return anyio.from_thread.run(read)


def read_upload(upload: UploadFile, limit: int) -> bytes:
    """Up to limit bytes of an uploaded file, from a plain route (see form_of): the service refuses what is over."""

    async def read() -> bytes:
        return await upload.read(limit)

    return anyio.from_thread.run(read)


def set_cookie(response: Response, settings: Settings, name: str, value: str, seconds: int) -> None:
    """Every cookie of the application: never read by a script, never sent cross-site (review of 15/10/2026: the session cookie
    went without these flags on two paths). The Secure flag is not decided here: app.py adds it to every cookie of an
    answer to an HTTPS request, the flash and the cookies of bnp-shared included. Deciding it on APP_BASE_URL would
    lock out an installation reached over http with an https address written in .env (no cookie kept, no form taken)."""
    response.set_cookie(name, value, max_age=seconds, httponly=True, samesite="lax")


def render(request: Request, template: str, context: Dict[str, Any], status_code: int = 200) -> HTMLResponse:
    settings = settings_of(request)
    user: Optional[User] = getattr(request.state, "user", None)
    nav: Optional[Navigation] = getattr(request.state, "nav", None)
    base = {
        "request": request,
        "user": user,
        "csrf": csrf_token(settings, user, session_of(request)) if user else "",
        "today": context_of(request).clock.today(),
        "env": settings.env,
        "env_mark": bnp_ui.env.mark("app", settings.env),  # tab icon, title, band and badge (kit 0.12.0)
        "season_source": bnp_ui.season.source(settings.hub_url),  # where theme.js reads the season (kit 0.13.0)
        # where theme.js asks for the survey of the month (kit 0.22.0): nowhere without a hub or the monitoring token
        "survey_source": settings.root_path + survey.PATH if settings.hub_url and settings.monitoring_token else "",
        "path": request.url.path,
        "base": settings.root_path,
        "menu": _menu(request, user, nav, context, status_code),
        "nav": nav,
        "view_as_choices": getattr(request.state, "view_as", []),
        "sso_identity": getattr(request.state, "sso", None),
        "contact_mail": settings.contact_mail,
        "fictive": getattr(request.state, "fictive", not settings.is_production),
        "installation_contact": settings.contact_mail,
        "delivery": DELIVERY,
        "ui_version": bnp_ui.__version__,
        "app_version": APP_VERSION,
        "stamp": STAMP,
    }
    # the end of a window in a frame keeps the message for the screen behind, which reads itself again (14/10/2026)
    flash = {} if context.get("keep_flash") else _read_flash(request)
    base.update(flash=flash.get("ok", ""), flash_error=flash.get("error", ""))
    base.update(context)
    response = templates.TemplateResponse(request, template, base, status_code=status_code)
    if flash:
        response.delete_cookie(FLASH_COOKIE)
    return response


def _menu(request: Request, user: Optional[User], nav: Optional[Navigation], context: Dict[str, Any], status_code: int) -> list:
    """The tabs of the person."""
    if nav is None or user is None:
        return []
    return nav.menu


def render_error(request: Request, status_code: int, title: str, message: str) -> HTMLResponse:
    return render(request, "error.html", {"title": title, "message": message}, status_code=status_code)


def redirect(
    path: str, message: str = "", error: str = "", settings: Optional[Settings] = None, shown_on: Optional[str] = None
) -> RedirectResponse:
    """Redirect after a form; the message is shown once on the next page, and on that page only (its path travels
    with the message, 15/10/2026: a second tab or a download showed it elsewhere). shown_on names another page, or
    "" for whichever comes next (the list behind a window in a frame)."""
    response = RedirectResponse(path, status_code=303)
    if message or error:
        meant = path.split("?", 1)[0] if shown_on is None else shown_on
        payload = json.dumps({"ok": message, "error": error, "path": meant}).encode("utf-8")
        value = base64.urlsafe_b64encode(payload).decode("ascii")
        if settings is None:
            response.set_cookie(FLASH_COOKIE, value, max_age=60, httponly=True, samesite="lax")
        else:
            set_cookie(response, settings, FLASH_COOKIE, value, 60)
    return response


FRAME_DONE = "/admin/embedded"  # the end of a window opened in a frame over its list (14/10/2026)


def framed_done(request: Request, message: str = "", deleted: str = "") -> RedirectResponse:
    """A window opened in a frame over its list is saved (or its line deleted): the frame tells the list, which reads
    itself again and shows the message."""
    query = "?deleted=" + quote(deleted) if deleted else "?changed=1"
    return redirect(settings_of(request).root_path + FRAME_DONE + query, message=message, shown_on="")


def framed_again(request: Request, address: str, again: str, error: str) -> RedirectResponse:
    """A window opened in a frame is refused: it opens again in its frame, the reason on top."""
    return redirect("%s%s?edit=%s&embed=1" % (settings_of(request).root_path, address, quote(again)), error=error)


def _read_flash(request: Request) -> Dict[str, str]:
    raw = request.cookies.get(FLASH_COOKIE)
    if not raw:
        return {}
    try:
        data = json.loads(base64.urlsafe_b64decode(raw.encode("ascii")).decode("utf-8"))
    except ValueError, UnicodeDecodeError:
        return {}
    if not isinstance(data, dict):
        return {}
    meant = data.pop("path", "")
    if meant and _without_root(request, meant) != _without_root(request, request.url.path):
        return {}  # written for another page (a second tab, a download in between): shown there, or forgotten
    return {k: str(v) for k, v in data.items() if v}


def _without_root(request: Request, path: str) -> str:
    root = settings_of(request).root_path
    return path[len(root) :] if root and path.startswith(root) else path


__all__ = ["AuthenticationError"]
