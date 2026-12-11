"""Who is looking at the application.

As in GovCo, there is no sign-in page and no sign-out. On a workstation (AUTH_MODE=choose) the application opens as
the BPE, and the View as control of the account menu is the only way to become somebody else. With the SSO of
the bank (AUTH_MODE=sso) the browser goes to the identity provider and comes back to the address registered with it
(OIDC_REDIRECT_URI, /sso/callback by default: settings.callback_path) with the person it vouches for; View as is then
the technical administrator's alone, whatever the environment (deps.may_view_as), and somebody ITO Production Service Management gives no
access to reads so.
"""

from __future__ import annotations

import logging
from typing import Dict, Optional

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse, Response

from bnp_shared import logs, sso
from bnp_shared.auth import AuthenticationError, normalise_login, session_value
from ito_production_service_management.services import admin, journal
from ito_production_service_management.services.access import User, load_user, navigation
from ito_production_service_management.services.context import Work
from ito_production_service_management.settings import Settings
from ito_production_service_management.ui_web import deps

router = APIRouter()
LOG = logging.getLogger("ito_production_service_management.web")
# A way back from the SSO that fails (GovCo, 15/10/2026: a person sent back "denied", most likely an expiry, whom opening
# /sso/login set right) starts the sign-in again by itself, once: this cookie, set on the way out, says it was tried;
# a second failure within the ten minutes of a sign-in shows the page that says why.
RETRY_SECONDS = sso.FLOW_SECONDS


def retry_cookie(settings: Settings) -> str:
    return sso.flow_cookie(settings).replace("_flow", "_retry")


@router.get("/", include_in_schema=False)
def home(request: Request, session: Work = deps.SESSION) -> Response:
    deps.current_user(request, session)
    return RedirectResponse(deps.settings_of(request).root_path + request.state.nav.home, status_code=303)


@router.post("/view-as", include_in_schema=False)
def view_as(request: Request, session: Work = deps.SESSION, user: User = Depends(deps.check_csrf), login: str = Form("")) -> Response:
    """Look at the application as somebody else, without signing in again.

    Everybody with AUTH_MODE=choose; with the SSO, the technical administrator the SSO gave only (deps.may_view_as),
    for anybody else this address answers 404, in every environment. The change is journalled like a sign-in, and
    says who was there before (and, with the SSO, who signed in), so the audit screen reads the whole chain.
    """
    settings = deps.settings_of(request)
    if not deps.may_view_as(request, session, settings):
        return deps.render_error(request, 404, "Not found", "This installation signs people in through the SSO.")
    try:
        target = load_user(session, normalise_login(login), tech_admins=settings.tech_admins)
    except AuthenticationError as exc:
        return deps.redirect(deps.settings_of(request).root_path + navigation(user).home, error=str(exc))
    journal.record(
        session,
        at=deps.context_of(request).clock.now(),
        actor=target.login,
        action="session.view_as",
        entity="person",
        entity_id=target.login,
        details=_handed_over(request, user),
    )
    response = RedirectResponse(settings.root_path + navigation(target).home, status_code=303)
    deps.set_cookie(response, settings, settings.session_cookie, session_value(settings, target.login), settings.session_hours * 3600)
    return response


def _handed_over(request: Request, user: User) -> Dict[str, str]:
    """Who was there before View as, and, with the SSO, who signed in: the technical administrator behind each change."""
    given = getattr(request.state, "sso", None)
    return {"from": user.login, "signed_in": given.login} if given is not None else {"from": user.login}


_cookie = deps.set_cookie  # the same flags for every cookie (15/10/2026)


@router.get(sso.START_PATH, include_in_schema=False)
def sso_start(request: Request, then: str = "/") -> Response:
    """Send the browser to the SSO of the bank. The flow is kept in a signed cookie until it comes back."""
    settings = deps.settings_of(request)
    if settings.auth_mode != "sso":
        return deps.render_error(request, 404, "Not found", "This installation does not sign people in through the SSO.")
    try:
        address, flow = sso.start(settings, then)
    except sso.SsoError as exc:
        return deps.render_error(request, 503, "SSO unavailable", str(exc))
    response = RedirectResponse(address, status_code=303)
    _cookie(response, settings, sso.flow_cookie(settings), flow, sso.FLOW_SECONDS)
    return response


def no_access(request: Request, session: Work, identity: sso.Identity) -> Response:
    """Somebody the SSO vouches for and ITO Production Service Management gives no access to: unknown, removed, or without a role. What the
    SSO said, so that the administrator can declare them, and whom to ask."""
    return deps.render(
        request,
        "no_access.html",
        {"title": "No access to ITO Production Service Management", "identity": identity, "fictive": False},
        status_code=403,
    )


def _sign_in_failed(request: Request, settings: Settings, exc: sso.SsoError) -> Response:
    """The SSO did not vouch for anybody: started again once (an expired round trip), then said."""
    response: Response
    if request.cookies.get(retry_cookie(settings)):
        LOG.warning("SSO sign-in failed again, shown: %s", exc)
        response = deps.render_error(request, 401, "SSO sign-in failed", "%s Open %s to try again." % (exc, sso.START_PATH))
        response.delete_cookie(retry_cookie(settings))
    else:
        LOG.warning("SSO sign-in failed, started again: %s", exc)
        response = RedirectResponse(sso.START_PATH, status_code=303)  # the sub-path added by the middleware
        _cookie(response, settings, retry_cookie(settings), "1", RETRY_SECONDS)
    response.delete_cookie(sso.flow_cookie(settings))
    return response


def _without_access(
    request: Request, session: Work, settings: Settings, identity: sso.Identity, login: Optional[str], exc: AuthenticationError
) -> Response:
    """Vouched for, but not declared in ITO Production Service Management or without a role: the page No access, and the journal says so."""
    logs.no_rights(LOG, identity.uid, identity.login, identity.name, str(exc))
    journal.record(
        session,
        at=deps.context_of(request).clock.now(),
        actor=login or identity.login or identity.received,
        action="session.refused",
        entity="session",
        entity_id="",
        details={"received": identity.received, "email": identity.email, "login": login or ""},
    )
    response = no_access(request, session, identity)
    response.delete_cookie(sso.flow_cookie(settings))
    response.delete_cookie(retry_cookie(settings))
    response.delete_cookie(settings.session_cookie)
    return response


def sso_callback(request: Request, session: Work = deps.SESSION) -> Response:
    """The way back from the SSO: the person it vouches for, if ITO Production Service Management gives them an access.

    Served at settings.callback_path (declared by create_app): the path of the address registered with the SSO.

    The person is found by admin.sso_person: the UID of the bank declared on People, then the login of the SSO
    (PRENOM.NOM), otherwise the email, otherwise the same words in a declared login or name, whose login then becomes
    the UID (the login of the SSO when it gives none). Nobody, a person removed or
    without a role: the page No access, in every environment, with the team to contact (session.refused).
    """
    settings = deps.settings_of(request)
    if settings.auth_mode != "sso":
        return deps.render_error(request, 404, "Not found", "This installation does not sign people in through the SSO.")
    try:
        identity, then = sso.finish(settings, dict(request.query_params), request.cookies.get(sso.flow_cookie(settings)))
    except sso.SsoError as exc:
        return _sign_in_failed(request, settings, exc)
    at = deps.context_of(request).clock.now()
    login = admin.sso_person(session, deps.context_of(request), identity, settings.tech_admins)
    try:
        if not login:
            raise AuthenticationError("%s is not declared in ITO Production Service Management." % identity.login)
        user = load_user(session, login, tech_admins=settings.tech_admins)
    except AuthenticationError as exc:
        return _without_access(request, session, settings, identity, login, exc)
    journal.record(
        session,
        at=at,
        actor=user.login,
        action="session.sign_in",
        entity="person",
        entity_id=user.login,
        details={"mode": "sso", "received": identity.received},
    )
    response = RedirectResponse(then, status_code=303)
    _cookie(response, settings, settings.session_cookie, session_value(settings, user.login), settings.session_hours * 3600)
    _cookie(response, settings, sso.identity_cookie(settings), sso.identity_value(settings, identity), settings.session_hours * 3600)
    response.delete_cookie(sso.flow_cookie(settings))
    response.delete_cookie(retry_cookie(settings))
    return response
