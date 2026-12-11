"""The technical administrator (as in GovCo, "un persona à part"): Data loading and Logs are theirs alone, People and
Audit shared with the BPE; nothing of the contracts nor the budget."""

from __future__ import annotations

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from ito_production_service_management.models import PEOPLE, ROLES
from ito_production_service_management.services.access import BPE, SERVICE_OWNER
from ito_production_service_management.ui_web.app import create_app
from tests.conftest import BPE_LOGIN, OWNER, TECH, csrf_of, sign_in


def band(page) -> str:
    return page.text.split('aria-label="Main"')[1].split("</nav>")[0]


@pytest.mark.exigence("EX-009")
def test_the_technical_administrator_lands_on_data_loading(tech_client):
    home = tech_client.get("/", follow_redirects=False)
    assert home.headers["location"].endswith("/admin/files")
    menu = band(tech_client.get("/admin/loading/copy"))
    assert '<summary class="active">Data loading</summary>' in menu and 'class="active">Data copy</a>' in menu
    assert 'class="active">Data Platform</a>' in band(tech_client.get("/admin/loading/data-platform"))
    for address in ("/admin/files", "/admin/loading/data-platform", "/admin/loading/copy", "/admin/audit", "/admin/people", "/admin/logs"):
        assert tech_client.get(address).status_code == 200, address
    assert tech_client.get("/admin/loading", follow_redirects=False).headers["location"] == "/admin/files"


def history(session, login: str) -> list:
    return [(r["action"], r["role"], r["by_uid"], r["by_as"]) for r in session.read(
        "SELECT * FROM psm_role_history WHERE login = %s ORDER BY id", [login])]  # fmt: skip


@pytest.mark.exigence("EX-014", "EX-015")
def test_the_technical_administrator_manages_people(tech_client, settings, session):
    """People is the standard screen of the kit (droits partagés, 10/12/2026): a role given to a new person, written in
    the journal under the name of who did it."""
    page = tech_client.get("/admin/people")
    assert page.status_code == 200 and "Lucie MOREAU" in page.text and "Give a role to a person" in page.text
    assert 'value="tech_admin"' not in page.text
    saved = tech_client.post(
        "/admin/people/grant",
        data={"csrf": csrf_of(settings, TECH), "uid": "NEW.PERSON", "name": "New Person", "email": "", "role": SERVICE_OWNER},
    )
    assert saved.status_code == 200 and "NEW.PERSON: Service Owner saved." in saved.text
    assert PEOPLE.get(session, "NEW.PERSON") is not None
    assert history(session, "NEW.PERSON") == [("grant", SERVICE_OWNER, TECH, "tech_admin")]
    assert "New PERSON" in tech_client.get("/admin/audit").text


@pytest.mark.exigence("EX-015")
def test_the_bpe_gives_a_role_on_people_as_the_bpe(bpe_client, settings, session):
    """The history says as what the change was made: bpe on People (rights.Actor), never a role of another application."""
    saved = bpe_client.post(
        "/admin/people/grant",
        data={"csrf": csrf_of(settings, BPE_LOGIN), "uid": "NEW.READER", "name": "New Reader", "email": "", "role": "beneficiary"},
    )
    assert saved.status_code == 200 and "NEW.READER: Beneficiary saved." in saved.text
    assert history(session, "NEW.READER") == [("grant", "beneficiary", BPE_LOGIN, "bpe")]


@pytest.mark.exigence("EX-015")
def test_a_person_is_opened_by_a_form_and_a_refusal_comes_back_with_its_reason(tech_client, settings):
    """A UID never goes in an address: Open sends it in a form; a refused change shows the person again with the reason."""
    opened = tech_client.post("/admin/people/open", data={"csrf": csrf_of(settings, TECH), "uid": "SO-HOSTING"})
    assert opened.status_code == 200 and "Thomas BERNARD" in opened.text and "Service Owner" in opened.text
    refused = tech_client.post(
        "/admin/people/grant",
        data={"csrf": csrf_of(settings, TECH), "uid": "SO-HOSTING", "role": SERVICE_OWNER, "perimeter:service": ["Hosting"]},
    )
    assert "Hosting is not a value of service." in refused.text and "Thomas BERNARD" in refused.text  # lot 8
    # no role has a perimeter yet: the list of the values is always empty
    assert tech_client.get("/admin/people/values?dimension=team&q=host").json() == {"values": []}
    assert tech_client.get("/admin/people/values?dimension=wizard&q=host").json() == {"values": []}


@pytest.mark.exigence("EX-016")
def test_a_person_whose_last_role_is_taken_away_can_no_longer_come_in(bpe_client, settings, client, session):
    taken = bpe_client.post("/admin/people/revoke", data={"csrf": csrf_of(settings, BPE_LOGIN), "uid": OWNER, "role": SERVICE_OWNER})
    assert "SO-HOSTING no longer holds the role Service Owner." in taken.text
    page = bpe_client.get("/admin/people").text
    assert ">Ended</span>" in page and "SO-HOSTING" not in page.split('id="view-as-select"')[1].split("</select>")[0]
    assert PEOPLE.get(session, OWNER).active is False
    assert [r.ended_at is not None for r in ROLES.find(session, "login = %s", [OWNER])] == [True]  # ended, never deleted
    sign_in(client, settings, OWNER)  # the workstation no longer opens as them: as the first BPE (AUTH_MODE=choose)
    answer = client.get("/contracts")
    assert "Settings" in band(answer) and "Lucie MOREAU" in answer.text


@pytest.mark.exigence("EX-017", "EX-026", "EX-027")
def test_the_technical_administrators_of_the_settings_need_no_line_in_the_base(settings, ctx, seeded):
    """Nothing declared at start (01/12/2026); given another role on People, the screen says Tech Admin comes from the
    setting and never offers it."""
    named = replace(settings, tech_admins=("TADMIN", "TECHADMIN"))
    with TestClient(create_app(named, ctx)) as client:
        assert PEOPLE.get(seeded, "TADMIN") is None
        sign_in(client, named, "TADMIN")
        assert client.get("/admin/loading/data-platform").status_code == 200  # in, with nothing in the base
        sign_in(client, named, BPE_LOGIN)
        client.post(
            "/admin/people/grant", data={"csrf": csrf_of(named, BPE_LOGIN), "uid": "TADMIN", "name": "Tess Admin", "role": SERVICE_OWNER}
        )
        page = client.get("/admin/people")
        assert page.status_code == 200 and '<span class="code">TADMIN</span>' in page.text and 'value="tech_admin"' not in page.text
        refused = client.post("/admin/people/grant", data={"csrf": csrf_of(named, BPE_LOGIN), "uid": "TADMIN", "role": BPE})
        assert "either BPE or the technical administrator" in refused.text
    assert PEOPLE.get(seeded, "TADMIN").name == "Tess ADMIN"
    assert {r.role for r in ROLES.find(seeded, "login = %s", ["TADMIN"])} == {SERVICE_OWNER}  # Tech Admin never written


@pytest.mark.exigence("EX-030")
def test_the_technical_administrator_exports_the_data_and_loads_a_copy_in_place_of_it(tech_client, settings):
    page = tech_client.get("/admin/loading/copy").text
    assert ">Data copy</a>" in page and "Export the data" in page and "Try a copy" in page
    exported = tech_client.get("/admin/loading/copy/export")
    assert exported.status_code == 200 and exported.headers["content-type"] == "application/gzip"
    assert 'filename="ito-production-service-management-data-DEV-' in exported.headers["content-disposition"]
    empty = tech_client.post("/admin/loading/copy", data={"csrf": csrf_of(settings, TECH)})
    assert empty.status_code == 409 and "Choose the copy to try." in empty.text
    tried = tech_client.post(
        "/admin/loading/copy",
        data={"csrf": csrf_of(settings, TECH)},
        files={"file": ("copy.json.gz", exported.content, "application/gzip")},
    )
    assert tried.status_code == 200 and "Tried, nothing written" in tried.text and "Replace all the data" in tried.text
    token = tried.text.split('name="token" value="')[1].split('"')[0]
    done = tech_client.post("/admin/loading/copy/confirm", data={"csrf": csrf_of(settings, TECH), "token": token})
    assert done.status_code == 200 and ">Loaded</span>" in done.text and "before-copy" in done.text
    again = tech_client.post("/admin/loading/copy/confirm", data={"csrf": csrf_of(settings, TECH), "token": token})
    assert again.status_code == 409 and "no longer waiting" in again.text
    bad = tech_client.post("/admin/loading/copy/confirm", data={"csrf": csrf_of(settings, TECH), "token": "nope"})
    assert bad.status_code == 409 and "no longer waiting" in bad.text
    wrong = tech_client.post(
        "/admin/loading/copy", data={"csrf": csrf_of(settings, TECH)}, files={"file": ("people.csv", b"UID;name", "text/csv")}
    )
    assert wrong.status_code == 409 and "not a copy of the data of ITO Production Service Management" in wrong.text


@pytest.mark.exigence("EX-030")
def test_a_copy_is_never_loaded_on_the_screen_in_production(settings, ctx, seeded):
    production = replace(settings, env="prod", auth_mode="choose")  # choose only to sign in the test browser
    with TestClient(create_app(production, ctx)) as client:
        sign_in(client, production, TECH)
        page = client.get("/admin/loading/copy").text
        assert "A copy is never loaded in production" in page and "Try a copy" not in page
        tried = client.post(
            "/admin/loading/copy", data={"csrf": csrf_of(production, TECH)}, files={"file": ("copy.json.gz", b"x", "application/gzip")}
        )
        assert tried.status_code == 409 and "never loaded in production" in tried.text
        confirmed = client.post("/admin/loading/copy/confirm", data={"csrf": csrf_of(production, TECH), "token": "0" * 16})
        assert confirmed.status_code == 409 and "never loaded in production" in confirmed.text


@pytest.mark.exigence("EX-030")
def test_the_bpe_does_not_copy_the_data(bpe_client):
    assert bpe_client.get("/admin/loading/copy").status_code == 403
    assert bpe_client.get("/admin/loading/copy/export").status_code == 403


@pytest.mark.exigence("EX-049")
def test_the_technical_administrator_empties_the_database_and_stays_alone(tech_client, settings, session):
    """On the bank's server, 29/10/2026: no launcher empties the base. A strong warning, what goes, a word to type."""
    page = tech_client.get("/admin/loading/copy").text
    assert "Warning: this deletes ALL the people and ALL the data of ITO Production Service Management." in page
    assert 'action="/admin/loading/copy/empty"' in page and "<td>People</td>" in page
    wrong = tech_client.post("/admin/loading/copy/empty", data={"csrf": csrf_of(settings, TECH), "word": "empty"})
    assert wrong.status_code == 409 and "Type EMPTY to empty the database: nothing is deleted." in wrong.text
    assert PEOPLE.get(session, BPE_LOGIN) is not None
    done = tech_client.post("/admin/loading/copy/empty", data={"csrf": csrf_of(settings, TECH), "word": "EMPTY"})
    assert done.status_code == 200 and "The database is emptied:" in done.text and "before-empty" in done.text
    assert [p.login for p in PEOPLE.find(session)] == [TECH]
    assert not ROLES.find(session)  # Tech Admin comes from TECH_ADMINS alone (01/12/2026)
    assert tech_client.get("/admin/audit").status_code == 200  # still signed in, and the journal says it
    assert "emptied the database" in tech_client.get("/admin/audit").text


@pytest.mark.exigence("EX-049")
def test_the_database_is_emptied_in_production_too_but_never_by_the_bpe(settings, ctx, seeded, bpe_client):
    """In production for the first delivery only (29/10/2026), to take away once production is set up."""
    assert bpe_client.post("/admin/loading/copy/empty", data={"csrf": csrf_of(settings, BPE_LOGIN), "word": "EMPTY"}).status_code == 403
    production = replace(settings, env="prod", auth_mode="choose")  # choose only to sign in the test browser
    with TestClient(create_app(production, ctx)) as client:
        sign_in(client, production, TECH)
        page = client.get("/admin/loading/copy").text
        assert "Empty the database" in page and "This is PRODUCTION." in page
        done = client.post("/admin/loading/copy/empty", data={"csrf": csrf_of(production, TECH), "word": "EMPTY"})
        assert done.status_code == 200 and "The database is emptied:" in done.text
    assert [p.login for p in PEOPLE.find(seeded)] == [TECH]
