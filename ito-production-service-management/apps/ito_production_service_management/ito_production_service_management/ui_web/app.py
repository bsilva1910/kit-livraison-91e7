"""Web application (FastAPI + Jinja; the pieces of a page read on a click by fetch, app.js)."""

from __future__ import annotations

import asyncio
import gc
import logging
import os
import time
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import AsyncIterator, Awaitable, Callable, FrozenSet, Optional
from urllib.parse import urlencode

import bnp_ui
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.middleware.gzip import GZipMiddleware

from bnp_shared import acces, droits, hub, interfaces, logs, monitoring, sso, survey, tasks
from bnp_shared.auth import AuthenticationError, login_from_session, normalise_login
from bnp_shared.config import SESSION_MODES
from bnp_shared.diagnostics import Check as SharedCheck
from ito_production_service_management import branding, diagnostics
from ito_production_service_management.services import admin as admin_service
from ito_production_service_management.services import backup, counters, data_platform, housekeeping, journal, rights
from ito_production_service_management.services.access import CATALOG, AccessDenied, load_user
from ito_production_service_management.services.context import ServiceContext, build_context, database_of, transaction
from ito_production_service_management.settings import Settings, load_settings
from ito_production_service_management.ui_web import deps, timing
from ito_production_service_management.ui_web.routes import (
    admin,
    auth,
    budget_views,
    business,
    catalogue,
    documents,
    entries,
    fields,
    files,
)

HERE = Path(__file__).resolve().parent
# A refusal of a business rule: said on the page, never an "Unexpected error"; a new error of a service enters here
BUSINESS_ERRORS = deps.BUSINESS_ERRORS
LOG = logging.getLogger("ito_production_service_management.web")
EVERY_HOUR = 3600  # seconds between two rounds of housekeeping
STATIC_CACHE = "public, max-age=31536000, immutable"  # a file whose address carries the stamp of the delivery
LOGO_CACHE = "public, max-age=3600"  # the logo of the bank, dropped by hand once: an hour before a change shows


def _check_journal(ctx: ServiceContext) -> None:
    """The chain of the journal verified and its result kept for the Audit screen (services/journal.py)."""
    with journal.CHECKING, transaction(database_of(ctx)) as session:  # kept before the lock is let go
        found = journal.check(session, ctx.clock.now())
    if not found.intact:
        LOG.error("The journal is altered: %s", found.reason)


async def _every_hour(settings: Settings, ctx: ServiceContext) -> None:
    """At start, then every hour: the copy of the day of the database (services/backup.py), the files tried and
    never validated swept away (services/housekeeping.py), the chain of the journal checked (15/10/2026: the Audit
    screen recomputed it at every opening). A round that fails is written in the technical journal, the
    application keeps serving."""
    rounds = (
        (backup.daily, (settings,), "The copy of the day of the database failed"),
        (housekeeping.sweep_pending, (settings,), "The files left waiting could not be swept"),
        (data_platform.withdraw_after, (ctx,), "The withdrawals due from Data could not be tried"),  # lot 92
        (_check_journal, (ctx,), "The journal could not be checked"),  # last: the tests wait for it (screens.settled)
    )
    while True:
        for work, args, failure in rounds:
            try:
                await asyncio.to_thread(work, *args)
            except Exception:  # noqa: BLE001  said in the technical journal, the next round tries again
                LOG.exception(failure)
        await asyncio.sleep(EVERY_HOUR)


def retire_tech_admin_lines(started: FastAPI) -> None:
    """Tech Admin comes from the setting TECH_ADMINS alone (consigne du 01/12/2026): nothing is declared at start, the
    UIDs of the list open the application with nothing in the base. A Tech Admin line left in the base from before is
    taken away here (admin.retire_tech_admin_lines; init-db does it too)."""
    try:
        with transaction(database_of(started.state.ctx)) as session:
            done = admin_service.retire_tech_admin_lines(session, started.state.ctx)
        if done:
            LOG.info("Tech Admin taken away from the base (it comes from TECH_ADMINS only): %s", ", ".join(done))
    except interfaces.DatabaseError:  # a database not created yet (init-db not run): said, the application still starts
        LOG.exception("The Tech Admin lines of the base could not be taken away")


def set_counters_right(started: FastAPI) -> None:
    """Lot 99: a counter left behind by a copy of the data made elsewhere, set after the rows it numbers."""
    try:
        with transaction(database_of(started.state.ctx)) as session:
            done = counters.set_right(session)
        if done:
            LOG.warning("Counters set after the rows they number: %s", ", ".join(done))
    except interfaces.DatabaseError:
        LOG.exception("The counters of the base could not be looked at")


def _middlewares(app: FastAPI, settings: Settings) -> None:
    """What every answer goes through: the sub-path kept in redirects, the cookie of the default person, the headers."""
    if settings.root_path:
        prefix = settings.root_path

        @app.middleware("http")
        async def _prefix_redirects(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
            """Behind a proxy that serves the application under a sub-path, redirects keep that sub-path."""
            response = await call_next(request)
            location = response.headers.get("location", "")
            if location.startswith("/") and not location.startswith("//") and not location.startswith(prefix + "/"):
                response.headers["location"] = prefix + location
            return response

    timing.install()

    @app.middleware("http")
    async def _timed(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        """Lot 89: the time of the server and of the base, and the statements sent, in Server-Timing (timing.py)."""
        spent, began = timing.begin(), time.perf_counter()
        response = await call_next(request)
        response.headers["Server-Timing"] = timing.header(spent, time.perf_counter() - began)
        return response

    @app.middleware("http")
    async def _remember_the_default_person(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        """AUTH_MODE=choose: the workstation opened as the first person (deps.chosen_user); keep that choice."""
        response = await call_next(request)
        value = getattr(request.state, "new_session", None)
        if value:
            deps.set_cookie(response, settings, settings.session_cookie, value, settings.session_hours * 3600)
        return response

    @app.middleware("http")
    async def _headers(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        """The security headers of every answer; a static file asked for with the stamp of the delivery (?v=) is
        kept by the browser for good, the next delivery changes the stamp (15/10/2026: nine revalidations a page)."""
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        if "/static/" in request.url.path and request.query_params.get("v") and response.status_code == 200:
            response.headers["Cache-Control"] = STATIC_CACHE
        if request.url.scheme == "https":
            _secure_cookies(response)
        return response


def _secure_cookies(response: Response) -> None:
    """Every cookie of an answer to an HTTPS request carries Secure: the session, the view, the flash, the ones of
    bnp-shared (SSO). Decided on the request the server sees (the proxy headers, deploy/zip/PROXY.txt), never on a
    setting: an address written wrong in .env must not lock the application (deps.set_cookie says why)."""
    response.raw_headers = [
        (name, value if name != b"set-cookie" or b"secure" in value.lower() else value + b"; Secure")
        for name, value in response.raw_headers
    ]


def _signed_in_tech_admin(request: Request) -> bool:
    """The browser holds the session of a technical administrator (the one looked as, with View as). Nobody is opened
    as the default person and nobody is sent to the SSO here: a tool that calls without a session is simply refused."""
    settings: Settings = request.app.state.settings
    try:
        with transaction(database_of(request.app.state.ctx)) as session:
            return load_user(
                session, login_from_session(settings, request.cookies.get(settings.session_cookie)), tech_admins=settings.tech_admins
            ).is_tech_admin
    except AuthenticationError:
        return False


def _routes(app: FastAPI) -> None:
    """The handful of addresses outside the route modules: health, the card and the report of bnp-shared, the logos."""
    settings: Settings = app.state.settings

    @app.get("/health", include_in_schema=False)
    def health() -> dict:
        return {"status": "ok"}

    @app.get("/health/info", include_in_schema=False)
    def health_info() -> dict:
        """The card of bnp-shared, open to anyone, without a token or a sign-in (28/10/2026): up, version, ENVIRONMENT,
        SSO or not, the versions of the libraries."""
        return monitoring.info(settings, deps.APP_VERSION)

    @app.get("/health/details", include_in_schema=False)
    def health_details(request: Request) -> Response:
        """The report of bnp-shared: for a tool that presents the monitoring token of the server (MONITORING_TOKEN), or
        the technical administrator; anybody else gets a 403 in JSON, never the way to the SSO."""
        if not monitoring.token_ok(settings, request.headers) and not _signed_in_tech_admin(request):
            return JSONResponse({"detail": "monitoring token or technical administrator"}, status_code=403)
        checks = [
            SharedCheck(c.name, monitoring.ERROR if c.state == diagnostics.FAIL else c.state, c.detail)
            for c in diagnostics.run_checks(settings)
        ]  # failed is the word of ito-production-service-management check for error
        return JSONResponse(monitoring.report(settings, deps.APP_VERSION, checks, [], [], datetime.now()))

    @app.get("/health/logs", include_in_schema=False)
    def health_logs(request: Request) -> Response:
        """The output of the start and the end of the technical journal (bnp-shared 0.22.0, 20/11/2026), to the same
        callers as the details; when the application does not start, its rescue page answers at this address."""
        if not monitoring.token_ok(settings, request.headers) and not _signed_in_tech_admin(request):
            return JSONResponse({"detail": "monitoring token or technical administrator"}, status_code=403)
        return JSONResponse(logs.report(settings, deps.APP_VERSION))

    @app.post(acces.PATH, include_in_schema=False)
    async def health_acces(request: Request) -> Response:
        """Whether a person has a role in ITO Production Service Management, and which (bnp-shared 0.28.0, 30/11/2026: the CTO Office Portal
        of IA Project Hub tells each person the applications they may open). The monitoring token only; read only."""

        def roles_of(who: acces.Who) -> Optional[FrozenSet[str]]:
            identity = sso.Identity(who.login, normalise_login(who.login), email=who.email, uid=normalise_login(who.uid))
            try:
                with transaction(database_of(request.app.state.ctx)) as session:
                    return load_user(
                        session, admin_service.sso_login_of(session, identity, settings.tech_admins), tech_admins=settings.tech_admins
                    ).roles
            except AuthenticationError:
                return None

        body = await request.body()  # the base is read off the loop, as any page
        status, content = await run_in_threadpool(acces.answer, settings, request.headers, body, CATALOG, roles_of)
        return JSONResponse(content, status_code=status, headers={"Cache-Control": "no-store"})

    rights_nonces = droits.Nonces()  # one process (a single uvicorn): a signature is never played twice

    def rights_route(path: str) -> Callable[[Request], Awaitable[Response]]:
        async def answered(request: Request) -> Response:
            """The rights of ITO Production Service Management for IA Project Hub (droits partagés, 10/12/2026, bnp_shared.droits.answer):
            reads at the monitoring token, writes signed for this ENVIRONMENT; 404 without a token set. Nothing of a body
            is logged here."""
            body = await request.body() if request.method == "POST" else b""
            store = rights.Rights(request.app.state.ctx, settings.tech_admins)
            status, content = await run_in_threadpool(
                droits.answer,
                settings,
                CATALOG,
                rights.APP,
                (),
                store,
                settings.tech_admins,
                request.method,
                path,
                dict(request.query_params),
                dict(request.headers),
                body,
                time.time(),
                rights_nonces,
            )
            return JSONResponse(content, status_code=status, headers={"Cache-Control": "no-store"})

        return answered

    for name, rights_path in droits.PATHS.items():  # the reads in GET, the person and the writes in POST
        method = "GET" if name in ("catalogue", "valeurs", "personnes") else "POST"
        app.add_api_route(rights_path, rights_route(rights_path), methods=[method], include_in_schema=False)

    @app.get(survey.PATH, include_in_schema=False)
    def survey_page(request: Request) -> Response:
        """The survey of the month of IA Project Hub for the person signed in (bnp-shared 0.36.0, 03/12/2026), asked by
        the kit (theme.js); closed, answered or no hub: {"open": false}."""
        found = survey.page(settings, settings.hub_url, request.cookies)
        return JSONResponse(found, headers={"Cache-Control": "no-store"})

    @app.post(survey.PATH, include_in_schema=False)
    async def survey_answer(request: Request) -> Response:
        """The answer of the person, passed on to the hub; nothing of it stays here."""
        body = await request.body()
        status, content = await run_in_threadpool(survey.receive, settings, settings.hub_url, request.headers, request.cookies, body)
        return JSONResponse(content, status_code=status, headers={"Cache-Control": "no-store"})

    @app.get(hub.PATH, include_in_schema=False)
    def hub_page(request: Request) -> Response:
        """What IA Project Hub brings to the person signed in (bnp-shared 0.37.0, 03/12/2026): help, what is new, the
        preferences, the head of the badge, asked by the kit (theme.js); {} without a hub. Counts the person of the day."""
        found = hub.page(settings, settings.hub_url, request.cookies, deps.APP_VERSION)
        return JSONResponse(found, headers={"Cache-Control": "no-store"})

    @app.post(hub.PATH, include_in_schema=False)
    async def hub_action(request: Request) -> Response:
        """What the person did, passed on to the hub; nothing of it stays here."""
        body = await request.body()
        status, content = await run_in_threadpool(
            hub.receive, settings, settings.hub_url, request.headers, request.cookies, body, deps.APP_VERSION
        )
        return JSONResponse(content, status_code=status, headers={"Cache-Control": "no-store"})

    @app.get(tasks.EXPORT_PATH, include_in_schema=False)
    def tasks_export(request: Request) -> Response:
        """What each person has to do here, for the Manager Portal (bnp-shared 0.19.0): the whole list of the open
        tasks, to a call that presents the monitoring token of the server and to nobody else; who has what to do is
        personal, so no session opens it, not even the one of the technical administrator."""
        if not tasks.allowed(settings, request.headers):
            return JSONResponse({"detail": "monitoring token"}, status_code=403)
        # nothing to do yet: the tasks of the contracts and the budget come with their screens
        return JSONResponse(tasks.snapshot(settings, [], request.app.state.ctx.clock.now()))

    @app.get("/brand/logo", include_in_schema=False)
    def brand_logo() -> Response:
        """The bank's logo dropped by hand in config/branding/, otherwise the fictive logo of the repository."""
        return FileResponse(branding.logo_file() or HERE / "static" / "logo.svg", headers={"Cache-Control": LOGO_CACHE})

    @app.get("/brand/logo-dark", include_in_schema=False)
    def brand_logo_dark() -> Response:
        """The same for the dark mode: logo-dark in config/branding/, otherwise the fictive logo drawn for a dark background."""
        path = branding.dark_logo_file() or HERE / "static" / "logo-dark.svg"
        return FileResponse(path, headers={"Cache-Control": LOGO_CACHE})


def _error_handlers(app: FastAPI, settings: Settings) -> None:
    """What a refusal or a failure shows: the SSO, No access, Access denied, a business rule, 404, the unexpected."""

    @app.exception_handler(deps.SignInNeeded)
    def _sign_in(request: Request, exc: deps.SignInNeeded) -> Response:
        """AUTH_MODE=sso, nobody signed in on this browser: a page goes to the SSO and comes back to itself. A form
        or a part of a page cannot be replayed after the round trip: it says so instead."""
        if request.method == "GET" and not request.headers.get("HX-Request"):
            then = request.url.path + ("?" + request.url.query if request.url.query else "")
            return RedirectResponse("%s?%s" % (sso.START_PATH, urlencode({"then": then})), status_code=303)
        return deps.render_error(request, 401, "Signed out", "Your sign-in has expired: reload the page to sign in again.")

    @app.exception_handler(AuthenticationError)
    def _auth_error(request: Request, exc: AuthenticationError) -> Response:
        # There is no sign-in page to send anybody to: on a workstation nobody is declared yet, with the SSO the
        # person has been removed since, or lost their roles: the page No access, as at the sign-in (14/10/2026).
        if settings.auth_mode == "sso" and request.method == "GET" and not request.headers.get("HX-Request"):
            identity = sso.identity_of(settings, request.cookies.get(sso.identity_cookie(settings)))
            with transaction(database_of(request.app.state.ctx)) as session:
                return auth.no_access(request, session, identity or sso.Identity("", ""))
        title = "Nobody declared" if settings.auth_mode in SESSION_MODES else "Not signed in"
        return deps.render_error(request, 401, title, str(exc))

    @app.exception_handler(AccessDenied)
    def _denied(request: Request, exc: AccessDenied) -> HTMLResponse:
        return deps.render_error(request, 403, "Access denied", str(exc))

    for error in BUSINESS_ERRORS:

        @app.exception_handler(error)
        def _business(request: Request, exc: Exception) -> Response:
            """A refused form goes back to the page it came from, with the reason on top (a page of the application
            only); otherwise the page Action refused."""
            back = request.headers.get("referer", "")
            home = str(request.base_url)
            if request.method == "POST" and back.startswith(home):
                return deps.redirect("/" + back[len(home) :], error=str(exc))
            return deps.render_error(request, 409, "Action refused", str(exc))

    @app.exception_handler(LookupError)
    def _missing(request: Request, exc: LookupError) -> HTMLResponse:
        """A thing a service looked for and did not find: this page does not exist."""
        return deps.render_error(request, 404, "Not found", str(exc).strip("'\"") or "This page does not exist.")

    @app.exception_handler(404)
    def _not_found(request: Request, exc: Exception) -> HTMLResponse:
        return deps.render_error(request, 404, "Not found", "This page does not exist.")

    @app.exception_handler(Exception)
    def _unexpected(request: Request, exc: Exception) -> HTMLResponse:
        """Nobody expected this one: the trace goes to the technical journal, the person gets its reference."""
        mark = logs.failed(LOG, "%s %s" % (request.method, request.url.path), exc)
        return deps.render_error(
            request, 500, "Unexpected error", "The error is written in the technical journal under the reference %s." % mark
        )


GC_THRESHOLD = (50_000, 20, 100)  # Python 3.13 collects every 700 objects made; a page makes tens of thousands
_gc_tuned: list[bool] = [False]


def tune_gc() -> None:
    """The collector of Python, set once for the process (lot 86). A page built without the page cache makes tens of
    thousands of objects (19 144 lines of SQLAlchemy on Dashboard at the volume of the bank): with the default threshold
    the collector went through everything in memory dozens of times, the slots kept between pages too. What is loaded
    at start (modules, templates) is frozen, never scanned again. Measured on the 25 pages of the query guard, cache
    off: 8.6 s then 7.0 s. GC_TUNE=0 in the environment leaves the defaults of Python."""
    if _gc_tuned[0] or (os.environ.get("GC_TUNE") or "1").strip().lower() in ("0", "false", "no", "off"):
        return
    _gc_tuned[0] = True
    gc.freeze()
    gc.set_threshold(*GC_THRESHOLD)


def create_app(settings: Optional[Settings] = None, ctx: Optional[ServiceContext] = None) -> FastAPI:
    settings = settings or load_settings()
    logs.setup(settings)
    LOG.info("Application started: environment %s, sign-in %s, journal %s", settings.env, settings.auth_mode, logs.file_of(settings))

    @asynccontextmanager
    async def _lifespan(started: FastAPI) -> AsyncIterator[None]:
        retire_tech_admin_lines(started)
        set_counters_right(started)
        copying = asyncio.create_task(_every_hour(settings, started.state.ctx))
        yield
        copying.cancel()
        if owned:  # the connections of the database, at shutdown; a database given by the caller (a test) is its own to close
            database_of(started.state.ctx).close()

    app = FastAPI(title="ITO Production Service Management", docs_url=None, redoc_url=None, openapi_url=None, lifespan=_lifespan)
    app.add_middleware(GZipMiddleware, minimum_size=1024)  # a screen of many lines weighs megabytes (15/10/2026)
    app.state.settings = settings
    app.state.ctx = ctx or build_context(settings)
    owned = app.state.ctx.database is None
    database_of(app.state.ctx)  # the database of the application (PostgreSQL), its pool opened once; a test gives its own
    app.mount(bnp_ui.MOUNT, StaticFiles(directory=bnp_ui.static_dir()), name="ui")
    app.mount("/static", StaticFiles(directory=str(HERE / "static")), name="static")
    for module in (auth, budget_views, business, catalogue, documents, entries, fields, files, admin):
        app.include_router(module.router)
    app.add_api_route(settings.callback_path, auth.sso_callback, methods=["GET"], include_in_schema=False)

    _middlewares(app, settings)
    _routes(app)
    _error_handlers(app, settings)
    tune_gc()
    return app
