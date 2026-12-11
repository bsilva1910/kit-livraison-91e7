"""A person declared before the SSO is known comes with a login made from their name (as in GovCo): it is replaced by
the UID on People, everything they hold following. And the technical administrators named in the settings."""

from __future__ import annotations

from dataclasses import replace

import pytest

from bnp_shared.access import AccessError
from ito_production_service_management import demo_data, diagnostics
from ito_production_service_management.models import PEOPLE, ROLES, SETTINGS, RoleAssignment, Setting
from ito_production_service_management.services import access, admin, audit_view, journal, rights
from ito_production_service_management.services.access import BENEFICIARY, BOTH_ADMINS, BPE, CTO_OFFICE, SERVICE_OWNER, TECH_ADMIN
from ito_production_service_management.services.admin import AdminError
from ito_production_service_management.settings import load_settings, logins


def holdings(session, login):
    return {
        "roles": {r.role for r in ROLES.find(session, "login = %s AND ended_at IS NULL", [login])},
        "granted": ROLES.count(session, "granted_by = %s", [login]),
        "settings": SETTINGS.count(session, "updated_by = %s", [login]),
    }


@pytest.mark.exigence("EX-017")
def test_a_change_of_login_carries_over_everything_the_person_holds(seeded, ctx):
    admin.save(seeded, ctx, "SO-HOSTING", "BEN-ENTITY", "Elena ROSSI", "", [BENEFICIARY, CTO_OFFICE])
    SETTINGS.insert(seeded, Setting(key="some.key", value="1", updated_by="SO-HOSTING"))
    seeded.commit()
    before = holdings(seeded, "SO-HOSTING")
    assert before["roles"] and before["granted"] and before["settings"]
    moved = admin.rename(seeded, ctx, "BPE-LEAD", "so-hosting", "domain\\tbernard")
    seeded.commit()
    assert moved.login == "TBERNARD" and moved.name == "Thomas BERNARD" and PEOPLE.get(seeded, "SO-HOSTING") is None
    assert holdings(seeded, "TBERNARD") == before and holdings(seeded, "SO-HOSTING")["roles"] == set()
    line = journal.read(seeded, action="person.login", limit=5)[0]
    assert (line.actor, line.entity_id, line.details) == ("BPE-LEAD", "TBERNARD", {"before": "SO-HOSTING", "after": "TBERNARD"})
    assert journal.verify(seeded).intact


@pytest.mark.exigence("EX-017")
def test_the_audit_names_the_person_under_the_logins_they_had(seeded, ctx):
    journal.record(
        seeded,
        at=ctx.clock.now(),
        actor="SO-HOSTING",
        action="person.update",
        entity="person",
        entity_id="BEN-ENTITY",
        details={"before": "a", "after": "b"},
    )
    admin.rename(seeded, ctx, "BPE-LEAD", "SO-HOSTING", "TB1")
    admin.rename(seeded, ctx, "BPE-LEAD", "TB1", "TBERNARD")
    seeded.commit()
    lines = [line for line in audit_view.read(seeded, actor="TBERNARD") if line.action == "person.update"]
    assert [line.who for line in lines] == ["Thomas BERNARD"]
    moved = audit_view.read(seeded, topic="people", search="Thomas")
    assert [line.verb for line in moved][:2] == ["changed the login of", "changed the login of"]


@pytest.mark.exigence("EX-017")
def test_a_change_of_login_is_refused_when_it_cannot_hold(seeded, ctx):
    for old, new, said in (
        ("NOBODY", "X", "NOBODY is not a declared person."),
        ("SO-HOSTING", " ", "A person needs a login."),
        ("SO-HOSTING", "BEN-ENTITY", "BEN-ENTITY is already the login of somebody else."),
        ("SO-HOSTING", "A B", "A login is made of letters"),
        ("TECHADMIN", "T2", "TECHADMIN is named in TECH_ADMINS"),
    ):
        with pytest.raises(AdminError, match=said):
            admin.rename(seeded, ctx, "BPE-LEAD", old, new, fixed=("TECHADMIN",))
    assert admin.rename(seeded, ctx, "BPE-LEAD", "SO-HOSTING", "so-hosting").login == "SO-HOSTING"  # the same login


@pytest.mark.exigence("EX-026", "EX-027")
def test_the_technical_administrators_of_the_settings_need_nothing_in_the_base(seeded, ctx):
    """Since 01/12/2026 the setting alone gives Tech Admin: nothing declared, a line of before taken away."""
    ROLES.insert(seeded, RoleAssignment(login="BEN-ENTITY", role=TECH_ADMIN))
    assert admin.retire_tech_admin_lines(seeded, ctx) == ["BEN-ENTITY"]
    assert holdings(seeded, "BEN-ENTITY")["roles"] == {BENEFICIARY}
    assert {e.details.get("origin") for e in journal.read(seeded, entity_id="BEN-ENTITY", actor="cli", limit=10)} == {"TECH_ADMINS"}
    assert access.load_user(seeded, "TADMIN", tech_admins=("TADMIN",)).is_tech_admin
    assert PEOPLE.get(seeded, "TADMIN") is None


@pytest.mark.exigence("EX-021", "EX-027")
def test_nobody_is_both_bpe_and_technical_administrator(seeded, ctx):
    with pytest.raises(AdminError, match="TECH_ADMINS"):
        admin.save(seeded, ctx, "TECHADMIN", "BPE-LEAD", "Lucie MOREAU", "", [BPE, TECH_ADMIN])
    with pytest.raises(AccessError, match="never both"):
        rights.grant(seeded, ctx, "TECHADMIN", "Morgan PETIT", "", BPE, {}, rights.Actor("BPE-LEAD", "", "po", "test"), ("TECHADMIN",))
    assert BOTH_ADMINS.startswith("Somebody is either BPE")
    with pytest.raises(AdminError, match="Unknown role"):
        admin.save(seeded, ctx, "TECHADMIN", "BPE-LEAD", "Lucie MOREAU", "", ["committee_reader"])


def test_tech_admins_are_read_from_the_settings_as_the_sso_gives_them(tmp_path):
    assert logins(" domain\\tadmin, bob@REALM ;bob  carl ") == ("TADMIN", "BOB", "CARL")
    assert load_settings({"TECH_ADMINS": "a,b"}, env_file=tmp_path / "none").tech_admins == ("A", "B")
    assert load_settings({}, env_file=tmp_path / "none").tech_admins == ()


def test_the_fictive_data_may_come_back_over_the_technical_administrators_alone(seeded, ctx):
    admin.declare(seeded, ctx, "TADMIN", "Tess Admin")
    assert not demo_data.only_fictive(seeded) and demo_data.only_fictive(seeded, ("TADMIN",))


@pytest.mark.exigence("EX-026", "EX-032")
def test_check_says_who_the_technical_administrators_are(settings):
    assert diagnostics.tech_admins(replace(settings, tech_admins=("TADMIN",))) == diagnostics.Check("TECH_ADMINS", diagnostics.OK, "TADMIN")
    empty = diagnostics.tech_admins(replace(settings, tech_admins=()))
    assert empty.state == diagnostics.WARN and empty.detail == "none"


@pytest.mark.exigence("EX-022")
def test_a_name_is_written_first_name_then_last_name_in_capitals_however_typed(seeded, ctx):
    """The first word is the first name, first letter in capitals, the rest the last name in capitals (as in GovCo)."""
    assert admin.person_name("jean-pierre de la fontaine") == "Jean-Pierre DE LA FONTAINE"
    assert admin.person_name("  ÉLOÏSE   d'angelo ") == "Éloïse D'ANGELO"
    assert admin.person_name("HUGO.LAMBERT", "hugo.lambert") == "HUGO.LAMBERT"  # the login standing for a name
    assert admin.save(seeded, ctx, "BPE-LEAD", "NEW1", "hUGO lambert", "", [SERVICE_OWNER]).name == "Hugo LAMBERT"
    assert admin.declare(seeded, ctx, "NEW3", "paul durand").name == "Paul DURAND"


@pytest.mark.exigence("EX-037")
def test_declare_adds_roles_and_never_takes_one_away(seeded, ctx):
    admin.declare(seeded, ctx, "SO-HOSTING", roles=(CTO_OFFICE,))
    assert holdings(seeded, "SO-HOSTING")["roles"] == {SERVICE_OWNER, CTO_OFFICE}
    with pytest.raises(AdminError, match="needs a login"):
        admin.declare(seeded, ctx, " ")
    with pytest.raises(AdminError, match="Unknown role"):
        admin.declare(seeded, ctx, "X", roles=("reader",))
    admin.declare(seeded, ctx, "SO-NETWORK", "Ana COSTA", roles=(SERVICE_OWNER,))
    assert [p.login for p in admin.people(seeded, role=SERVICE_OWNER)] == ["SO-NETWORK", "SO-HOSTING"]  # by name
    assert [p.login for p in admin.people(seeded, role=CTO_OFFICE, also=("TECHADMIN",))] == ["CTO-OFFICE", "TECHADMIN", "SO-HOSTING"]
    with pytest.raises(AdminError, match="TECH_ADMINS"):  # the setting alone gives it (01/12/2026)
        admin.declare(seeded, ctx, "X", roles=(TECH_ADMIN,))
