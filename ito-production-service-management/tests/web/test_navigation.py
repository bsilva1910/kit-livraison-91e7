"""The menu of each role, the screen each one lands on, and the doors of the screens."""

from __future__ import annotations

import pytest

from ito_production_service_management.services.access import BENEFICIARY, BPE, CTO_OFFICE, SERVICE_OWNER, TECH_ADMIN, User, navigation
from tests.conftest import BPE_LOGIN, OWNER, TECH, sign_in
from tests.web.screens import settled


def band(client, address: str) -> str:
    return client.get(address).text.split('aria-label="Main"')[1].split("</nav>")[0]


def labels(*roles: str) -> list:
    return [entry.label for entry in navigation(User("X", "X", "", frozenset(roles))).menu]


def home(*roles: str) -> str:
    return navigation(User("X", "X", "", frozenset(roles))).home


@pytest.mark.exigence("EX-009")
def test_each_role_has_its_own_menu_and_lands_on_its_first_entry():
    assert labels(BPE) == ["Contracts", "Budget", "Catalogue", "Documents", "Settings"]
    for reader in (SERVICE_OWNER, BENEFICIARY, CTO_OFFICE):
        assert labels(reader) == ["Contracts", "Budget", "Catalogue", "Documents"], reader  # Catalogue: lot 9, Documents: lot 8
        assert home(reader) == "/contracts"
    assert labels(TECH_ADMIN) == ["Data loading", "People", "Audit", "Logs"]
    assert labels(BPE, SERVICE_OWNER) == ["Contracts", "Budget", "Catalogue", "Documents", "Settings"]  # each entry once
    assert labels(TECH_ADMIN, SERVICE_OWNER) == ["Contracts", "Budget", "Catalogue", "Documents", "Data loading", "People", "Audit", "Logs"]
    # never both: BPE wins (BOTH_ADMINS)
    assert labels(BPE, TECH_ADMIN) == ["Contracts", "Budget", "Catalogue", "Documents", "Settings"]
    assert home(BPE) == "/contracts"
    assert home(TECH_ADMIN) == "/admin/files"
    assert home() == "/contracts"


@pytest.mark.exigence("EX-002", "EX-009")
def test_the_workstation_opens_as_the_bpe_on_contracts(client):
    assert client.get("/", follow_redirects=False).headers["location"] == "/contracts"
    menu = band(client, "/admin/people")
    assert menu.index("Contracts") < menu.index("Budget") < menu.index("Settings") < menu.index("People") < menu.index("Audit")
    assert "Logs" not in menu and "Data loading" not in menu
    assert '<summary class="active">Settings</summary>' in menu


@pytest.mark.exigence("EX-009")
def test_a_service_owner_reads_contracts_and_budget_and_nothing_else(owner_client):
    assert owner_client.get("/", follow_redirects=False).headers["location"] == "/contracts"
    menu = band(owner_client, "/contracts")
    assert "Contracts" in menu and "Budget" in menu
    assert "People" not in menu and "Audit" not in menu and "Settings" not in menu and "Logs" not in menu
    for address in ("/admin/people", "/admin/audit", "/admin/logs", "/admin/loading/copy", "/admin/loading/data-platform"):
        assert owner_client.get(address).status_code == 403, address


@pytest.mark.exigence("EX-009")
def test_a_beneficiary_and_the_cto_office_read_contracts_and_budget(client, settings):
    for login in ("BEN-ENTITY", "CTO-OFFICE"):
        sign_in(client, settings, login)
        assert client.get("/", follow_redirects=False).headers["location"] == "/contracts"
        assert client.get("/budget").status_code == 200
        assert client.get("/admin/people").status_code == 403


@pytest.mark.exigence("EX-009")
def test_the_technical_administrator_has_the_installation_and_no_contract(tech_client):
    assert tech_client.get("/", follow_redirects=False).headers["location"] == "/admin/files"
    menu = band(tech_client, "/admin/logs")
    for label in ("Data loading", "Business files", "Data Platform", "Data copy", "People", "Audit", "Logs"):
        assert label in menu
    assert "Contracts" not in menu and "Budget" not in menu
    for address in ("/contracts", "/budget"):
        assert tech_client.get(address).status_code == 403, address


@pytest.mark.exigence("EX-009")
def test_the_bpe_is_refused_the_screens_of_the_technical_administrator(bpe_client):
    for address in ("/admin/logs", "/admin/loading", "/admin/loading/copy", "/admin/loading/data-platform"):
        answer = bpe_client.get(address)
        assert answer.status_code == 403 and "Access denied" in answer.text, address


@pytest.mark.exigence("EX-010")
def test_every_page_has_the_logo_the_date_the_version_and_the_contact(client, settings):
    body = client.get("/admin/people").text
    assert 'src="/brand/logo"' in body and "Data as of 29/09/2026" in body
    assert "bnp-ui " in body and " - version " in body and "Contact the team" in body
    assert "mailto:contact-team@groupe.example" in body
    assert client.get("/brand/logo").status_code == 200 and client.get("/brand/logo-dark").status_code == 200
    assert client.get("/health").json() == {"status": "ok"}


@pytest.mark.exigence("EX-008")
def test_the_fictive_badge_goes_once_a_real_person_is_declared(client, settings, seeded):
    assert "Fictive data" in client.get("/admin/people").text
    settled(client, settings, seeded)  # the round of the start done: the test alone writes
    from ito_production_service_management.models import PEOPLE, ROLES, Person, RoleAssignment

    PEOPLE.insert(seeded, Person(login="REAL1", name="Somebody Real", email="real@bank.example", active=True))
    ROLES.insert(seeded, RoleAssignment(login="REAL1", role=BPE))
    seeded.commit()
    assert "Fictive data" not in client.get("/admin/people").text


def test_a_page_that_does_not_exist_says_so(client):
    answer = client.get("/nowhere")
    assert answer.status_code == 404 and "This page does not exist." in answer.text


def test_a_signed_in_person_keeps_their_menu_from_page_to_page(client, settings):
    sign_in(client, settings, TECH)
    assert "Logs" in band(client, "/admin/people")
    sign_in(client, settings, OWNER)
    assert "Logs" not in band(client, "/contracts")
    sign_in(client, settings, BPE_LOGIN)
    menu = band(client, "/admin/audit")
    assert "Logs" not in menu and "Settings" in menu


@pytest.mark.exigence("EX-011")
def test_every_page_says_it_is_loading(bpe_client):
    page = bpe_client.get("/contracts")
    assert "/static/quiet.js" in page.text.split("</head>")[0]  # in the head: the wheel turns before the page is read
    quiet = bpe_client.get("/static/quiet.js").text
    assert all(word in quiet for word in ("psm-loading", "beforeunload", "pageshow", "xlsx"))
    style = bpe_client.get("/static/app.css").text
    assert "html.psm-loading::before" in style and "html.psm-loading::after" in style and "prefers-reduced-motion" in style
