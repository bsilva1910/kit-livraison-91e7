"""Tech Admin given by the setting TECH_ADMINS alone (consigne du 01/12/2026, as GovCo on 30/11/2026, for every
application: "rien besoin en base pour ça"): a UID of the list opens the application with nothing in the base, People
never gives the role, a role left in the base is ignored then taken away."""

from __future__ import annotations

from dataclasses import replace

import pytest

from bnp_shared.access import AccessError
from ito_production_service_management import diagnostics
from ito_production_service_management.models import PEOPLE, ROLES, RoleAssignment
from ito_production_service_management.services import access, admin, journal, rights
from ito_production_service_management.services.access import BPE, SERVICE_OWNER, TECH_ADMIN
from ito_production_service_management.services.admin import AdminError
from tests.conftest import TECH, csrf_of
from tests.web.test_sso import browser_for, round_trip, sso_settings  # noqa: F401  (the fixture)


@pytest.mark.exigence("EX-027")
def test_a_uid_of_tech_admins_signs_in_through_the_sso_with_nothing_in_the_base(
    sso_settings,  # noqa: F811
    ctx,
    seeded,
    monkeypatch,
    session,
):
    settings = replace(sso_settings, env="prod", tech_admins=("A12345",))
    assert PEOPLE.get(session, "A12345") is None
    for browser in browser_for(settings, ctx, "JEAN.NOUVEAU", monkeypatch, uid="a12345"):
        back = round_trip(browser, "/admin/logs")
        assert back.status_code == 303, back.text
        assert browser.get("/admin/loading/data-platform").status_code == 200
        assert "View as" in browser.get("/admin/logs").text
    assert PEOPLE.get(session, "A12345") is None  # still nothing written in the base
    assert not ROLES.find(session, "login = %s", ["A12345"])
    signed = [e for e in journal.read(session) if e.action == "session.sign_in"]
    assert [e.actor for e in signed] == ["A12345"]


@pytest.mark.exigence("EX-027")
def test_the_role_comes_from_the_setting_and_never_from_the_base(seeded, ctx, session):
    """Named in the list: Tech Admin, even removed or without a line; not named: a line left in the base gives nothing."""
    user = access.load_user(session, "TECHADMIN", tech_admins=("TECHADMIN",))
    assert user.is_tech_admin and user.name == "Morgan PETIT"
    unknown = access.load_user(session, "Z99999", tech_admins=("Z99999",))
    assert unknown.roles == frozenset({TECH_ADMIN}) and unknown.name == "Z99999"
    with pytest.raises(Exception, match="no role|not a known"):
        access.load_user(session, "TECHADMIN", tech_admins=())
    ROLES.insert(session, RoleAssignment(login="SO-HOSTING", role=TECH_ADMIN))
    assert access.load_user(session, "SO-HOSTING", tech_admins=()).roles == frozenset({SERVICE_OWNER})
    bpe = access.load_user(session, "BPE-LEAD", tech_admins=("BPE-LEAD",))  # never both (BOTH_ADMINS)
    assert bpe.roles == frozenset({TECH_ADMIN}) and bpe.is_tech_admin and not bpe.is_bpe
    assert admin.retire_tech_admin_lines(session, ctx) == ["SO-HOSTING"]
    assert admin.retire_tech_admin_lines(session, ctx) == []  # nothing the second time
    assert {r.role for r in ROLES.find(session, "login = %s", ["SO-HOSTING"])} == {SERVICE_OWNER}
    said = [e for e in journal.read(session) if e.action == "person.update" and e.entity_id == "SO-HOSTING"]
    assert said[-1].details == {"before": "service_owner, tech_admin", "after": "service_owner", "origin": "TECH_ADMINS"}


@pytest.mark.exigence("EX-027")
def test_view_as_lists_the_uids_of_tech_admins_first(seeded, session):
    choices = access.sign_in_choices(session, ("TECHADMIN", "Z99999"))
    assert choices[:2] == [("TECHADMIN", "Tech Admin - Morgan PETIT"), ("Z99999", "Tech Admin - Z99999")]
    assert [login for login, _ in choices].count("TECHADMIN") == 1
    assert access.default_login(session, ("TECHADMIN",)) == "BPE-LEAD"  # the demonstration still opens on the BPE


@pytest.mark.exigence("EX-027")
def test_people_never_gives_tech_admin(tech_client, settings, session, ctx):
    page = tech_client.get("/admin/people").text
    assert 'value="tech_admin"' not in page
    assert "Given by the setting TECH_ADMINS" in page and '<span class="code">TECHADMIN</span>' in page
    refused = tech_client.post(
        "/admin/people/grant", data={"csrf": csrf_of(settings, TECH), "uid": "NEW.PERSON", "name": "New Person", "role": TECH_ADMIN}
    )
    assert "Unknown role" in refused.text
    assert PEOPLE.get(session, "NEW.PERSON") is None
    with pytest.raises(AdminError, match="TECH_ADMINS"):
        admin.declare(session, ctx, "NEW.PERSON", roles=(TECH_ADMIN,))
    with pytest.raises(AccessError, match="never both"):
        rights.grant(session, ctx, "TECHADMIN", "Morgan PETIT", "", BPE, {}, rights.Actor("BPE-LEAD", "", "po", "test"), ("TECHADMIN",))


@pytest.mark.exigence("EX-027")
def test_the_check_names_the_setting_and_fails_empty_in_production(settings):
    assert diagnostics.tech_admins(settings) == diagnostics.Check("TECH_ADMINS", diagnostics.OK, "TECHADMIN")
    assert diagnostics.tech_admins(replace(settings, tech_admins=())).state == diagnostics.WARN
    assert diagnostics.tech_admins(replace(settings, tech_admins=(), env="prod")).state == diagnostics.FAIL
