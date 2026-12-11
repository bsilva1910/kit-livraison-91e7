"""Guards written after the code review of GovCo (15/10/2026, the application being in production), kept for ITO
Production Service Management: the table of the routes as it is served, every address answering without an unexpected
error for every role, every form refused without its token, the hourly round, the accessibility of the tables.

The list of ROUTES is the contract of the application: a route that disappears, changes its method, its path or its
parameters fails the test; a new route is added here on purpose."""

from __future__ import annotations

import asyncio
import re
import threading
import time
from pathlib import Path
from typing import Iterator, List, Tuple

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from bnp_shared import postgres
from ito_production_service_management.models import SETTINGS
from ito_production_service_management.services import admin, backup, journal
from ito_production_service_management.services.access import SERVICE_OWNER
from ito_production_service_management.ui_web import app as web_app
from ito_production_service_management.ui_web import deps
from tests.conftest import BPE_LOGIN, OWNER, TECH, csrf_of, sign_in
from tests.web.screens import settled

TEMPLATES = Path(web_app.__file__).resolve().parent / "templates"

# Read by a tool with the monitoring token, never by a form of a browser: no CSRF token to check (EX-044)
# The survey and /hub answer a script of the kit: their own header protects them, refused without it (X-Requested-With: bnp-ui)
# The rights of IA Project Hub (droits partagés, 10/12/2026): reads at the monitoring token, writes signed (bnp_shared.droits)
TOOL_POSTS = {"/health/acces", "/survey", "/hub"} | {
    "/health/droits/" + n for n in ("catalogue", "valeurs", "personnes", "personne", "attribuer", "retirer")
}

ROUTES = [
    "GET /",
    "GET /admin/audit ?action,actor,automatic,entity,entity_id,q,topic",
    "GET /admin/embedded ?changed",
    "GET /admin/fields ?edit,on",  # lot 11: the fields added by the BPE
    "GET /admin/files",  # the files of the business (lot 2): tried, loaded, undone
    "GET /admin/loading",
    "GET /admin/loading/copy",
    "GET /admin/loading/copy/export",
    "GET /admin/loading/data-platform",
    "GET /admin/logs ?file,level,lines",
    "GET /admin/logs/download/{name}",
    "GET /admin/people",
    "GET /admin/people/values ?dimension,q",
    "GET /brand/logo",
    "GET /brand/logo-dark",
    "GET /budget/checks ?ex,rule,show",  # the checks, the pivot and the reports (lot 7)
    "GET /budget/costs ?ex",  # the invoice and the costs (lot 6, ui_web/routes/budget_views.py)
    "GET /budget/costs/export ?ex",
    "GET /budget/invoice ?entity,ex",
    "GET /budget/invoice/export ?entity,ex",
    "GET /budget/pivot ?cols,ex,measure,rows",
    "GET /budget/pivot/export ?cols,ex,measure,rows",
    "GET /budget/reports ?ex,report",
    "GET /budget/reports/export ?ex,report",
    "GET /budget ?batch,by,cost,cost_op,edit,ex,prepare,vol,vol_op,vs",  # the grids of lot 3, their windows of lots 4 and 5
    "GET /documents ?contract,kind,new,show",  # lot 8: the documents, links only
    "GET /catalogue ?domain,edit,q,state,status",  # lot 9: the catalogue kept in the tool
    "GET /catalogue/export",
    "GET /catalogue/recertification ?answer,state",  # lot 12
    "GET /contracts ?by,edit,fields,on,region,show,status",
    "GET /health",
    "GET /health/details",
    "GET /health/droits/catalogue",  # the rights for IA Project Hub (droits partagés, 10/12/2026): the monitoring token
    "GET /health/droits/personnes",
    "GET /health/droits/valeurs",
    "GET /health/info",
    "GET /health/logs",
    "GET /hub",
    "GET /sso/callback",
    "GET /sso/login ?then",
    "GET /survey",
    "GET /tasks/export",
    "POST /admin/audit/check :csrf",
    "POST /admin/fields/add",  # lot 11
    "POST /admin/fields/change",
    "POST /admin/fields/retire",
    "POST /admin/loading/copy",
    "POST /admin/loading/copy/confirm :csrf,token",
    "POST /admin/loading/copy/empty :csrf,word",
    "POST /admin/loading/data-platform/withdraw :csrf",
    "POST /admin/people/grant",
    "POST /admin/people/open",
    "POST /admin/people/revoke",
    "POST /catalogue/drop",  # lot 9
    "POST /catalogue/edit",
    "POST /catalogue/keep",
    "POST /catalogue/new",
    "POST /catalogue/recertification/answer",  # lot 12
    "POST /catalogue/recertification/close",
    "POST /catalogue/recertification/open",
    "POST /documents/common",  # lot 8
    "POST /documents/remove",
    "POST /documents/review",
    "POST /health/acces",  # the roles of a person, to the monitoring token only (bnp-shared 0.28.0, EX-044)
    "POST /health/droits/attribuer",  # signed (bnp_shared.droits)
    "POST /health/droits/personne",
    "POST /health/droits/retirer",
    "POST /hub",
    "POST /survey",
    "POST /view-as :login",
    "POST /admin/files/load :csrf,kind,name,suffix,token",
    "POST /admin/files/try",
    "POST /admin/files/undo :csrf,kind",
    "POST /budget/batch",  # the cycle of the budget (lot 5): a formula on a group, the next year, a snapshot
    "POST /budget/pivot/keep",
    "POST /budget/prepare",
    "POST /budget/snapshot",
    "POST /budget/checks/look",  # lot 7: an alert looked at, a pivot kept
    "POST /budget/declare",  # the entries of the BPE (lot 4, ui_web/routes/entries.py): their forms read in the route
    "POST /budget/derogation",
    "POST /budget/line",
    "POST /budget/line/drop",
    "POST /budget/line/keep",
    "POST /budget/fields",  # lot 11: the values of the fields added
    "POST /contracts/fields",
    "POST /contracts/edit",
    "POST /contracts/new",
    "POST /contracts/service",
    "POST /contracts/validate",
]

# What a path parameter is replaced by when every address is called: a thing of the fictive data, or a word a route
# refuses cleanly (404, 409), never one it chokes on.
SAMPLES = {
    "{name}": "app.log",
}
ROLES = (BPE_LOGIN, OWNER, TECH)


def _served(app) -> List[Tuple[str, str, List[str], List[str]]]:
    """(method, path, query parameters, body parameters) of every route, in the order the application tries them."""
    found: List[Tuple[str, str, List[str], List[str]]] = []

    def walk(routes: list, prefix: str = "") -> None:
        for route in routes:
            if isinstance(route, APIRoute):
                for method in sorted(route.methods):
                    found.append(
                        (
                            method,
                            prefix + route.path,
                            sorted(p.name for p in route.dependant.query_params),
                            sorted(p.name for p in route.dependant.body_params),
                        )
                    )
            elif hasattr(route, "original_router"):  # a router included by FastAPI, with its prefix
                walk(route.original_router.routes, prefix + (getattr(route.include_context, "prefix", "") or ""))
            elif hasattr(route, "routes"):
                walk(route.routes, prefix)

    walk(app.router.routes)
    return found


def _line(method: str, path: str, query: List[str], body: List[str]) -> str:
    return "%s %s%s%s" % (method, path, " ?" + ",".join(query) if query else "", " :" + ",".join(body) if body else "")


def _address(path: str) -> str:
    for pattern, sample in SAMPLES.items():
        if pattern.startswith("/") and path.startswith(pattern):
            path = path.replace(pattern, pattern.rsplit("{", 1)[0] + sample, 1)
    return re.sub(r"\{(\w+)\}", lambda m: SAMPLES.get("{%s}" % m.group(1), "zz"), path)


def test_the_table_of_the_routes_is_the_one_of_production(app):
    """The contract: every address of the delivery, with its method and its parameters, and nothing else."""
    assert sorted(_line(*row) for row in _served(app)) == sorted(ROUTES)


def test_no_route_is_caught_by_an_earlier_pattern(app):
    """A route declared after a pattern that matches its address is never served: the order of the routes holds."""
    rows = _served(app)
    caught = []
    for index, (method, path, _, _) in enumerate(rows):
        pattern = re.compile("^" + re.sub(r"\{[^}]+\}", "[^/]+", path) + "$")
        for later_method, later_path, _, _ in rows[index + 1 :]:
            if later_method == method and later_path != path and pattern.match(re.sub(r"\{[^}]+\}", "zz", later_path)):
                caught.append((path, later_path))
    assert caught == []


def _get_routes(app) -> Iterator[str]:
    for method, path, _, _ in _served(app):
        if method == "GET" and not path.startswith("/sso/"):
            yield _address(path)


def test_every_address_answers_every_role_without_an_unexpected_error(app, settings):
    """Every GET of the table, as each of the three roles: a screen, a refusal, a redirect, never a 500."""
    failed = []
    for login in ROLES:
        with TestClient(app) as browser:
            sign_in(browser, settings, login)
            for address in _get_routes(app):
                answer = browser.get(address, follow_redirects=False)
                if answer.status_code >= 500:
                    failed.append((login, address, answer.status_code))
    assert failed == []


def test_every_form_is_refused_without_its_token(app, settings):
    """Every POST of the table, as each role, with its fields but no token: refused (403) before anything is read or
    written, by the role when the screen is not theirs, by the token otherwise; and every form has at least one role
    for whom the token is what refuses it (no POST goes without a token check)."""
    accepted, expired = [], set()
    for login in ROLES:
        with TestClient(app) as browser:
            sign_in(browser, settings, login)
            for method, path, _, _ in _served(app):
                if method != "POST" or path in TOOL_POSTS:
                    continue
                answer = browser.post(
                    _address(path),
                    data={"login": OWNER, "name": "x", "roles": SERVICE_OWNER},
                    files={"file": ("f.bin", b"x", "application/octet-stream")},  # the uploads
                    follow_redirects=False,
                )
                if answer.status_code != 403:
                    accepted.append((login, path, answer.status_code))
                elif "The form has expired" in answer.text:
                    expired.add(path)
    assert accepted == []
    without_check = sorted({path for method, path, _, _ in _served(app) if method == "POST"} - expired - TOOL_POSTS)
    assert without_check == []


def test_the_token_of_a_page_is_the_one_its_forms_need(bpe_client, settings):
    """The token written in a page (bound to the cookie of the session) is accepted by the POST of that page."""
    page = bpe_client.get("/admin/audit").text
    token = re.search(r'name="csrf" value="([0-9a-f]+)"', page).group(1)
    assert token == csrf_of(settings, BPE_LOGIN, bpe_client)
    answer = bpe_client.post("/admin/audit/check", data={"csrf": token}, follow_redirects=False)
    assert answer.status_code == 303


def test_a_workstation_without_a_cookie_gets_a_token_that_works_at_once(client, settings):
    """AUTH_MODE=choose, no cookie yet: the page renders the token of the cookie it sets on the same answer."""
    page = client.get("/admin/people")
    assert settings.session_cookie in page.headers.get("set-cookie", "")
    token = re.search(r'name="csrf" value="([0-9a-f]+)"', page.text).group(1)
    answer = client.post("/admin/audit/check", data={"csrf": token}, follow_redirects=False)
    assert answer.status_code == 303


def test_check_now_waits_for_the_check_of_the_round_of_the_start(app, monkeypatch):
    """The round of the start checks the journal in its own thread; « Check now » clicked meanwhile, on a database
    that holds no result yet, used to insert the same line and answer an unexpected error (seen under load, 20/11/2026)."""
    real, entered = journal.check, threading.Event()

    def slow(session, *args, **kwargs):
        found = real(session, *args, **kwargs)
        entered.set()
        time.sleep(0.5)  # its result is written, not yet committed
        return found

    monkeypatch.setattr(journal, "check", slow)
    with TestClient(app) as client:
        page = client.get("/admin/people")
        token = re.search(r'name="csrf" value="([0-9a-f]+)"', page.text).group(1)
        assert entered.wait(10)  # the round of the start is in its check
        answer = client.post("/admin/audit/check", data={"csrf": token}, follow_redirects=False)
        assert answer.status_code == 303


def test_the_hourly_round_goes_on_when_a_step_fails(seeded, settings, ctx, monkeypatch, caplog):
    """The copy of the day fails (a full disk): the files are still swept and the journal still checked, the failure
    is in the technical journal; the application keeps serving."""

    def broken(_settings):
        raise OSError("disk full")

    monkeypatch.setattr(backup, "daily", broken)

    async def stop(_seconds):
        raise asyncio.CancelledError

    monkeypatch.setattr(web_app.asyncio, "sleep", stop)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(web_app._every_hour(settings, ctx))
    assert "The copy of the day of the database failed" in caplog.text
    checked = journal.last_check(seeded)  # committed by the round, in its own transaction
    assert checked is not None and checked.intact and checked.by == journal.BY_APPLICATION


def test_the_journal_check_is_never_recomputed_by_a_screen(seeded, bpe_client, monkeypatch):
    """The Audit screen reads the last check (psm_settings) and never verifies the chain itself."""

    def never(_session):
        raise AssertionError("the screen verified the chain")

    monkeypatch.setattr(journal, "verify", never)
    assert bpe_client.get("/admin/audit").status_code == 200
    assert SETTINGS.get(seeded, journal.CHECK_KEY) is None  # no check ran through the screen


def test_every_table_of_the_screens_is_named_and_its_headings_declared():
    """As in GovCo: every table has an aria-label, every heading cell of a thead says scope=col (or colgroup), every button says its
    type. A template added later follows."""
    unnamed, unscoped, untyped = [], [], []
    for template in sorted(TEMPLATES.rglob("*.html")):
        text = template.read_text()
        for tag in re.findall(r"<table\b[^>]*>", text):
            if "aria-label=" not in tag and "aria-labelledby=" not in tag:
                unnamed.append((template.name, tag))
        for head in re.findall(r"<thead\b.*?</thead>", text, flags=re.S):
            for th in re.findall(r"<th\b[^>]*>", head):
                if 'scope="col"' not in th and 'scope="colgroup"' not in th:  # colgroup: a title over several columns
                    unscoped.append((template.name, th))
        for button in re.findall(r'<button\b[^>]*class="[^"]*\bbtn\b[^"]*"[^>]*>', text):
            if "type=" not in button:
                untyped.append((template.name, button))
    assert unnamed == [] and unscoped == [] and untyped == []


def test_the_static_files_carry_the_stamp_and_the_stamp_follows_the_files(bpe_client):
    """Every script and style sheet of a page is asked for with ?v=<stamp>: the browser keeps it for a year, and the
    next delivery changes the stamp. A reference without the stamp would be kept stale."""
    page = bpe_client.get("/admin/people").text
    for address in re.findall(r'(?:src|href)="(/static/[^"]+)"', page):
        assert "?v=" + deps.STAMP in address, address
    assert bpe_client.get("/static/app.css?v=" + deps.STAMP).headers["cache-control"] == web_app.STATIC_CACHE


def test_the_health_check_needs_nothing(app):
    with TestClient(app) as anybody:
        assert anybody.get("/health").json() == {"status": "ok"}
        assert anybody.get("/health").headers["x-content-type-options"] == "nosniff"


def test_the_sql_of_a_screen_does_not_grow_with_the_lines(seeded, bpe_client, settings, ctx, monkeypatch):
    """People and Audit read with grouped queries: the count of statements of a screen stays the same when the base
    holds more people (no query per line). Every statement of the contract goes through postgres._Links.run."""
    settled(bpe_client, settings, seeded)  # the round of the start done: the test alone writes
    counted: List[int] = []
    run = postgres._Links.run

    def count(links, *args, **kwargs):
        counted.append(1)
        return run(links, *args, **kwargs)

    monkeypatch.setattr(postgres._Links, "run", count)
    from ito_production_service_management.services import page

    for address in ("/admin/people", "/admin/audit"):
        page.forget()  # lot 83: both counts read the base, none the slots kept by the page before
        counted.clear()
        bpe_client.get(address)
        first = len(counted)
        assert first > 0, address  # the statements of the screen are counted
        for number in range(12):
            admin.save(seeded, ctx, BPE_LOGIN, "P%02d-%s" % (number, address[-5:]), "Person %d" % number, "", [SERVICE_OWNER])
        seeded.commit()
        page.forget()
        counted.clear()
        bpe_client.get(address)
        assert len(counted) <= first + 2, address  # a dozen people more cost no query per person


def test_a_refusal_is_no_failure_of_the_database(bpe_client, seeded, caplog):
    """Lot 80: a refused page answers with its page, and the transaction of the request ends cleanly before the refusal
    goes on, so that the database layer never logs it as a failure of PostgreSQL with a reference and a trace (the
    technical journal and the monitoring would read every refusal as a broken database)."""
    with caplog.at_level("ERROR"):
        answer = bpe_client.get("/admin/logs")  # the technical journal is the technical administrator's alone
    assert answer.status_code == 403 and "Access denied" in answer.text
    assert not [r for r in caplog.records if r.levelname == "ERROR"], [r.getMessage() for r in caplog.records]
