"""The SSO of the bank (AUTH_MODE=sso, 06/10/2026), against an imitation of sso_cib that behaves as its README says."""

from __future__ import annotations

import base64
import json
import sys
import types
import urllib.parse
from dataclasses import replace
from typing import Any, Dict, Iterator
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from bnp_shared import sso
from bnp_shared.auth import session_value
from ito_production_service_management import diagnostics
from ito_production_service_management.services import audit_view, journal
from ito_production_service_management.ui_web.app import create_app
from tests.conftest import csrf_of


def imitation(username: str, reachable: bool = True, **claims: str) -> Any:
    """claims: what the ID token says of the person (email, given_name, family_name), kept as sso_cib keeps it."""
    lib = types.ModuleType("sso_cib")

    class Params:
        def __init__(self, values: Dict[str, str]) -> None:
            self.values = values

        def to_dict(self) -> Dict[str, str]:
            return dict(self.values)

    class Provider:
        def __init__(self, config: Any, user_store: Any, session_store: Any, token_store: Any, query_params: Any) -> None:
            self.store, self.query = token_store, query_params

        def build_auth_url(self) -> str:
            if not reachable:
                raise ConnectionError("discovery failed")
            self.store.set("pkce_verifier", "v-1")
            return "https://idp.example/authorize?client_id=ito_production_service_management&state=S-1"

        def login(self) -> Any:
            query = self.query.to_dict()
            if query.get("state") != self.store.get("oidc_state") or self.store.get("pkce_verifier") != "v-1":
                raise ValueError("state mismatch")
            if claims:
                payload = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
                self.store.set("oidc_id_token", "e30.%s.sig" % payload)
            return types.SimpleNamespace(username=username, display_name="From the SSO"), {"session_id": "s"}

    lib.OIDCConfig = lambda **values: values
    lib.OidcAuthProvider, lib.StaticQueryParams = Provider, Params
    lib.InMemoryUserStore = lib.InMemorySessionStore = object
    return lib


@pytest.fixture()
def sso_settings(settings):
    return replace(
        settings,
        auth_mode="sso",
        sso_issuer_url="https://idp.example",
        sso_client_id="ito_production_service_management",
        sso_client_secret="hunter2",
        app_base_url="http://testserver",
    )


def browser_for(settings, ctx, username: str, monkeypatch, reachable: bool = True, **claims: str) -> Iterator[TestClient]:
    monkeypatch.setitem(sys.modules, "sso_cib", imitation(username, reachable, **claims))
    with TestClient(create_app(settings, ctx), follow_redirects=False) as browser:
        yield browser


@pytest.fixture()
def browser(sso_settings, ctx, seeded, monkeypatch) -> Iterator[TestClient]:
    yield from browser_for(sso_settings, ctx, "DOMAIN\\so-hosting", monkeypatch)


def round_trip(browser: TestClient, page: str = "/contracts", back: str = "/sso/callback") -> Any:
    """Open a page signed out, follow the way to the SSO, and come back as the SSO says."""
    to_start = browser.get(page)
    assert to_start.status_code == 303 and to_start.headers["location"].startswith("/sso/login?then=")
    to_sso = browser.get(to_start.headers["location"])
    assert to_sso.status_code == 303 and to_sso.headers["location"].startswith("https://idp.example/authorize")
    state = parse_qs(urlparse(to_sso.headers["location"]).query)["state"][0]
    return browser.get(back, params={"code": "c-1", "state": state})


@pytest.mark.exigence("EX-001", "EX-025")
def test_a_person_signs_in_through_the_sso_and_comes_back_to_the_page_asked(browser, session):
    back = round_trip(browser, "/budget?year=2026")
    assert back.status_code == 303 and back.headers["location"] == "/budget?year=2026"
    page = browser.get("/contracts")
    assert page.status_code == 200 and "Thomas BERNARD" in page.text
    signed = [e for e in journal.read(session) if e.action == "session.sign_in"]
    assert signed[0].actor == "SO-HOSTING" and signed[0].details == {"mode": "sso", "received": "DOMAIN\\so-hosting"}


def started(session) -> None:
    """The check of the journal of the start waited for (services/journal.py, in a thread of its own): from then on, the
    test alone writes in the base (as screens.settled, which opens a page the SSO would not let through)."""
    import time

    from ito_production_service_management.models import SETTINGS

    for _ in range(200):
        session.commit()
        if SETTINGS.get(session, journal.CHECK_KEY) is not None:
            break
        time.sleep(0.05)
    with journal.CHECKING:
        pass


def sso_section(page: str) -> str:
    return page.split('<span class="user-menu-label">SSO</span>')[1].split("</div>")[0]


@pytest.mark.exigence("EX-007")
def test_the_badge_shows_what_the_sso_gave(sso_settings, ctx, seeded, monkeypatch):
    for browser in browser_for(
        sso_settings, ctx, "SO-HOSTING", monkeypatch, email="thomas.bernard@example.invalid", given_name="Thomas", family_name="BERNARD"
    ):
        round_trip(browser)
        section = sso_section(browser.get("/contracts").text)
        for shown in ("SO-HOSTING", "Thomas BERNARD", "thomas.bernard@example.invalid"):
            assert '<span class="user-menu-sso">%s</span>' % shown in section
        assert "Back to my SSO identity" not in section


@pytest.mark.exigence("EX-007")
def test_the_badge_shows_the_uid_of_the_bank_when_the_sso_gives_one(sso_settings, ctx, seeded, monkeypatch):
    """A UID of six characters, a letter or a digit then five digits (bnp-shared 0.10.0)."""
    for browser in browser_for(sso_settings, ctx, "SO-HOSTING", monkeypatch, uid="a12345"):
        round_trip(browser)
        assert '<span class="user-menu-sso">UID A12345</span>' in sso_section(browser.get("/contracts").text)
    for browser in browser_for(sso_settings, ctx, "BEN-ENTITY", monkeypatch, uid="not-one"):
        round_trip(browser)
        assert "UID " not in sso_section(browser.get("/contracts").text)
    for browser in browser_for(sso_settings, ctx, "PAUL.NOBODY", monkeypatch, uid="b54321"):
        refused = round_trip(browser)
        assert "<dt>UID</dt><dd>B54321</dd>" in refused.text


@pytest.mark.exigence("EX-004")
def test_somebody_ito_production_service_management_does_not_know_reads_no_access_and_whom_to_ask(
    sso_settings, ctx, seeded, monkeypatch, session
):
    """In every environment: nobody is let in as somebody else outside production."""
    for env in ("dev", "prod"):
        for browser in browser_for(replace(sso_settings, env=env), ctx, "PAUL.NOBODY", monkeypatch, email="paul.nobody@example.invalid"):
            back = round_trip(browser)
            assert back.status_code == 403 and "No access to ITO Production Service Management" in back.text
            assert (
                "You don't have enough rights to access the ITO Production Service Management application. Please raise a request."
                in back.text
            )
            assert "<dt>Email</dt><dd>paul.nobody@example.invalid</dd>" in back.text
            mail = back.text.split('href="mailto:')[1].split('"')[0]
            assert mail.startswith(sso_settings.contact_mail + "?subject=ITO Production Service Management%20access&amp;body=")
            assert ">Contact the team</a>" in back.text
            body = urllib.parse.unquote(mail.split("body=")[1])  # what the SSO gave, ready for the team
            assert "SSO user name: PAUL.NOBODY" in body and "Email: paul.nobody@example.invalid" in body
            assert browser.get("/contracts").status_code == 303  # still nobody signed in: back to the SSO
    refused = [e for e in journal.read(session) if e.action == "session.refused"]
    assert len(refused) == 2 and refused[0].details == {"received": "PAUL.NOBODY", "email": "paul.nobody@example.invalid", "login": ""}
    assert not [e for e in journal.read(session) if e.action == "session.sign_in"]


@pytest.mark.exigence("EX-005")
def test_a_person_declared_before_is_found_by_email_or_name_and_takes_the_login_of_the_sso(sso_settings, ctx, seeded, monkeypatch, session):
    from ito_production_service_management.models import PEOPLE, ROLES

    held = {r.role for r in ROLES.find(session, "login = %s", ["SO-HOSTING"])}
    for browser in browser_for(sso_settings, ctx, "thomas-b", monkeypatch, email="SO-HOSTING@example.invalid"):
        assert round_trip(browser).status_code == 303  # by the email, whatever its case
        assert "Thomas BERNARD" in browser.get("/contracts").text
    assert PEOPLE.get(session, "SO-HOSTING") is None and PEOPLE.get(session, "THOMAS-B").name == "Thomas BERNARD"
    assert {r.role for r in ROLES.find(session, "login = %s", ["THOMAS-B"])} == held
    moved = [e for e in journal.read(session) if e.action == "person.login"]
    assert moved[0].details == {"before": "SO-HOSTING", "after": "THOMAS-B", "origin": "sso"}
    for browser in browser_for(sso_settings, ctx, "ELENA.ROSSI", monkeypatch):  # by the words of the name
        assert round_trip(browser).status_code == 303
    assert PEOPLE.get(session, "ELENA.ROSSI").email == "ben-entity@example.invalid"  # the one it had is kept
    assert "found by the SSO" in str(audit_view.read(session, topic="people"))


@pytest.mark.exigence("EX-005")
def test_the_uid_of_the_sso_finds_the_person_whose_uid_is_declared_on_people(sso_settings, ctx, seeded, monkeypatch, session):
    """The UID of the SSO matched with the UID of People, whatever the login and the email say."""
    from ito_production_service_management.models import PEOPLE
    from ito_production_service_management.services import admin

    admin.rename(session, ctx, "BPE-LEAD", "BEN-ENTITY", "B12345")
    session.commit()
    for browser in browser_for(sso_settings, ctx, "SOMEBODY.ELSE", monkeypatch, uid="b12345", email="nobody@example.invalid"):
        assert round_trip(browser).status_code == 303
        assert "UID B12345" in browser.get("/contracts").text
    assert PEOPLE.get(session, "B12345") is not None and PEOPLE.get(session, "SOMEBODY.ELSE") is None
    assert not [e for e in journal.read(session) if e.action == "person.login" and e.details.get("origin") == "sso"]


@pytest.mark.exigence("EX-005")
def test_a_person_found_by_the_login_of_the_sso_takes_its_uid(sso_settings, ctx, seeded, monkeypatch, session):
    from ito_production_service_management.models import PEOPLE

    for browser in browser_for(sso_settings, ctx, "SO-HOSTING", monkeypatch, uid="c54321"):
        assert round_trip(browser).status_code == 303
    assert PEOPLE.get(session, "SO-HOSTING") is None and PEOPLE.get(session, "C54321").name
    moved = [e for e in journal.read(session) if e.action == "person.login"]
    assert moved[-1].details == {"before": "SO-HOSTING", "after": "C54321", "origin": "sso"}
    for browser in browser_for(sso_settings, ctx, "SO-HOSTING", monkeypatch, uid="c54321"):  # the next time, by the UID
        assert round_trip(browser).status_code == 303


@pytest.mark.exigence("EX-005")
def test_the_email_of_the_sso_is_written_once_and_two_candidates_find_nobody(sso_settings, ctx, seeded, monkeypatch, session):
    from ito_production_service_management.models import PEOPLE, Person

    owner = PEOPLE.get(session, "SO-HOSTING")
    owner.email = ""
    PEOPLE.update(session, owner, "email")
    PEOPLE.insert(session, Person(login="THOMAS.BERNARD.2", name="Bernard Thomas", email="", active=True))
    session.commit()
    for browser in browser_for(sso_settings, ctx, "THOMAS.BERNARD", monkeypatch):
        assert round_trip(browser).status_code == 403  # two people answer to these words: nobody is chosen
    for browser in browser_for(sso_settings, ctx, "SO-HOSTING", monkeypatch, email="thomas.bernard@example.invalid"):
        assert round_trip(browser).status_code == 303
    assert PEOPLE.get(session, "SO-HOSTING").email == "thomas.bernard@example.invalid"
    written = [e for e in journal.read(session) if e.action == "person.email"]
    assert len(written) == 1 and written[0].details == {"after": "thomas.bernard@example.invalid", "origin": "sso"}


@pytest.mark.exigence("EX-003")
def test_view_as_does_not_exist_with_the_sso_whatever_the_environment(browser, sso_settings):
    round_trip(browser)
    assert "View as" not in browser.get("/contracts").text
    csrf = csrf_of(sso_settings, "SO-HOSTING", browser)
    assert browser.post("/view-as", data={"login": "BEN-ENTITY", "csrf": csrf}).status_code == 404


@pytest.mark.exigence("EX-040", "EX-003")
def test_in_production_the_sso_is_the_only_way_in(sso_settings, ctx, seeded, monkeypatch):
    production = replace(sso_settings, env="prod")
    for browser in browser_for(production, ctx, "DOMAIN\\so-hosting", monkeypatch):
        round_trip(browser)
        assert "View as" not in browser.get("/contracts").text
        csrf = csrf_of(production, "SO-HOSTING", browser)
        assert browser.post("/view-as", data={"login": "BPE-LEAD", "csrf": csrf}).status_code == 404
        assert browser.get("/login").status_code == 404


@pytest.mark.exigence("EX-003", "EX-025")
def test_the_tech_admin_keeps_view_as_with_the_sso_and_comes_back_to_themself(sso_settings, ctx, seeded, session, monkeypatch):
    production = replace(sso_settings, env="prod")
    for browser in browser_for(production, ctx, "DOMAIN\\techadmin", monkeypatch):
        round_trip(browser, "/admin/logs")
        assert "View as" in browser.get("/admin/logs").text
        to_owner = browser.post("/view-as", data={"login": "SO-HOSTING", "csrf": csrf_of(production, "TECHADMIN", browser)})
        assert to_owner.status_code == 303
        page = browser.get("/contracts")  # the screens of the service owner, as them
        assert page.status_code == 200 and "View as" in page.text  # still the tech admin behind: they can come back
        back = browser.post("/view-as", data={"login": "TECHADMIN", "csrf": csrf_of(production, "SO-HOSTING", browser)})
        assert back.status_code == 303 and browser.get("/contracts").status_code == 403
    handed = [e for e in journal.read(session) if e.action == "session.view_as"]
    assert sorted((e.actor, e.details["from"], e.details["signed_in"]) for e in handed) == [
        ("SO-HOSTING", "TECHADMIN", "TECHADMIN"),
        ("TECHADMIN", "SO-HOSTING", "TECHADMIN"),
    ]
    lines = audit_view.read(session, automatic=True, action="session.view_as")
    assert any(line.note.startswith("signed in through the SSO as ") for line in lines)


@pytest.mark.exigence("EX-006")
def test_a_broken_way_back_starts_the_sign_in_again_once_then_says_why(browser):
    """A person sent back "denied" by the SSO, most likely an expiry: the application starts again by itself, once; a
    second failure in a row says why."""
    refused = browser.get("/sso/callback", params={"error": "access_denied", "state": "S-1"})
    assert refused.status_code == 303 and refused.headers["location"] == "/sso/login"
    assert browser.cookies.get("ito_production_service_management_sso_retry") == "1"
    again = browser.get("/sso/callback", params={"error": "access_denied", "state": "S-1"})
    assert again.status_code == 401 and "refused the sign-in (access_denied)" in again.text and "/sso/login" in again.text
    assert not browser.cookies.get("ito_production_service_management_sso_retry")
    no_flow = browser.get("/sso/callback", params={"code": "c", "state": "S-1"})  # expired: started again too
    assert no_flow.status_code == 303 and no_flow.headers["location"] == "/sso/login"
    no_flow = browser.get("/sso/callback", params={"code": "c", "state": "S-1"})
    assert no_flow.status_code == 401 and "sign in again" in no_flow.text


@pytest.mark.exigence("EX-006")
def test_the_sign_in_started_again_succeeds_and_forgets_the_retry(browser):
    assert browser.get("/sso/callback", params={"code": "c", "state": "S-1"}).status_code == 303
    assert browser.cookies.get("ito_production_service_management_sso_retry") == "1"
    back = round_trip(browser)
    assert back.status_code == 303 and back.headers["location"] == "/contracts"
    assert not browser.cookies.get("ito_production_service_management_sso_retry")
    # a later failure starts again by itself, as the first one did
    assert browser.get("/sso/callback", params={"code": "c", "state": "S-1"}).headers["location"] == "/sso/login"


def test_an_unreachable_sso_is_said_plainly(sso_settings, ctx, seeded, monkeypatch):
    for browser in browser_for(sso_settings, ctx, "x", monkeypatch, reachable=False):
        answer = browser.get("/sso/login")
        assert answer.status_code == 503 and "cannot be reached (ConnectionError)" in answer.text


def test_a_form_sent_after_the_sign_in_expired_is_not_replayed(browser):
    assert browser.post("/admin/people/grant", data={}).status_code == 401
    assert browser.get("/contracts", headers={"HX-Request": "true"}).status_code == 401


@pytest.mark.exigence("EX-004", "EX-016")
def test_somebody_removed_since_is_refused_with_a_valid_cookie(browser, sso_settings, session):
    from ito_production_service_management.models import PEOPLE

    started(session)
    gone = PEOPLE.get(session, "BEN-ENTITY")
    gone.active = False
    PEOPLE.update(session, gone, "active")
    session.commit()
    browser.cookies.set(sso_settings.session_cookie, session_value(sso_settings, "BEN-ENTITY"))
    browser.cookies.set(sso.identity_cookie(sso_settings), sso.identity_value(sso_settings, sso.Identity("ben-entity", "BEN-ENTITY")))
    refused = browser.get("/contracts")
    assert refused.status_code == 403 and "No access to ITO Production Service Management" in refused.text
    assert browser.get("/contracts", headers={"HX-Request": "true"}).status_code == 401


@pytest.mark.exigence("EX-001")
def test_the_way_back_is_served_where_the_sso_was_told_to_come_back(sso_settings, ctx, seeded, monkeypatch):
    registered = replace(sso_settings, sso_redirect_uri="http://testserver/callback")
    for browser in browser_for(registered, ctx, "DOMAIN\\so-hosting", monkeypatch):
        back = round_trip(browser, back="/callback")
        assert back.status_code == 303 and back.headers["location"] == "/contracts"
        assert browser.get("/sso/callback").status_code == 404


def test_without_the_sso_its_addresses_do_not_exist(client):
    assert client.get("/sso/login").status_code == 404
    assert client.get("/sso/callback").status_code == 404


@pytest.mark.exigence("EX-033")
def test_the_check_says_whether_the_sso_answers_and_the_address_to_register(sso_settings, settings, monkeypatch):
    monkeypatch.setitem(sys.modules, "sso_cib", imitation("x"))
    check = diagnostics.sign_in(sso_settings)
    assert check.state == diagnostics.OK and "http://testserver/sso/callback" in check.detail
    assert "View as" not in check.detail and "hunter2" not in check.detail
    assert diagnostics.discovery(replace(sso_settings, sso_issuer_url="https://idp.example/realms/psm"), check) == [
        diagnostics.Check("SSO discovery", diagnostics.OK, "sso_cib reads https://idp.example/realms/psm/.well-known/openid-configuration")
    ]
    assert diagnostics.discovery(settings, check) == []  # choose: no SSO
    monkeypatch.setitem(sys.modules, "sso_cib", imitation("x", reachable=False))
    assert diagnostics.sign_in(replace(sso_settings, env="prod")).state == diagnostics.FAIL
    monkeypatch.setitem(sys.modules, "sso_cib", types.SimpleNamespace(STANDIN=True))
    assert diagnostics.sign_in(sso_settings).state == diagnostics.WARN
    assert diagnostics.sign_in(settings).state == diagnostics.WARN  # choose


@pytest.mark.exigence("EX-004")
def test_a_session_the_sso_did_not_give_goes_back_to_the_sso(browser, sso_settings, session):
    """A session kept by the browser from the days of View as, for a person gone since the real data came in."""
    from ito_production_service_management.models import PEOPLE

    started(session)
    lead = PEOPLE.get(session, "BPE-LEAD")
    lead.active = False
    PEOPLE.update(session, lead, "active")
    session.commit()
    browser.cookies.set(sso_settings.session_cookie, session_value(sso_settings, "BPE-LEAD"))
    gone = browser.get("/contracts")
    assert gone.status_code == 303 and gone.headers["location"].startswith("/sso/login?then=")
    browser.cookies.set(sso.identity_cookie(sso_settings), sso.identity_value(sso_settings, sso.Identity("h1", "H1")))
    assert browser.get("/contracts").status_code == 303  # the SSO said somebody else: it is asked again
    assert round_trip(browser).status_code == 303 and "Thomas BERNARD" in browser.get("/contracts").text
