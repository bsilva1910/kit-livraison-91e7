"""The rights of ITO Production Service Management on the contract shared by every application (droits partagés,
10/12/2026, bnp-shared 0.39.0): IA Project Hub reads them at the monitoring token and changes them by signed writes under
/health/droits; no role has a perimeter yet (the entities and the services come with their tables)."""

from __future__ import annotations

import json
import secrets
import time
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from bnp_shared import droits
from bnp_shared.access import AccessError
from ito_production_service_management.models import PEOPLE, ROLES
from ito_production_service_management.services import rights
from ito_production_service_management.services.access import BENEFICIARY, BPE, CTO_OFFICE, SERVICE_OWNER
from ito_production_service_management.ui_web.app import create_app

TOKEN = "monitoring-token-of-the-server-0123"
READ = {"X-Monitoring-Token": TOKEN}
HUB_ADMIN = {"uid": "TECHADMIN", "name": "Morgan PETIT", "as": "tech_admin"}
PO = {"uid": "PO1", "name": "Pat OWNER", "as": "po"}


@pytest.fixture
def hub(settings, ctx, seeded):
    with TestClient(create_app(replace(settings, monitoring_token=TOKEN), ctx)) as client:
        yield client


def write(client: TestClient, route: str, payload: dict, by: dict = HUB_ADMIN, env: str = "dev", token: str = TOKEN):
    body = json.dumps(dict(payload, by=by)).encode()
    path = droits.PATHS[route]
    headers = droits.sign(token, "POST", path, env, body, time.time(), secrets.token_hex(16))
    return client.post(path, content=body, headers=dict(headers, **{"Content-Type": "application/json"}))


def history(session, login: str) -> list:
    return [
        (r["action"], r["role"], json.loads(r["perimeter"]), r["by_uid"], r["by_as"])
        for r in session.read("SELECT * FROM psm_role_history WHERE login = %s ORDER BY id", [login])
    ]


@pytest.mark.exigence("EX-018")
def test_the_hub_reads_the_catalogue_and_the_people_at_the_monitoring_token(hub):
    assert hub.get("/health/droits/catalogue").status_code == 401
    catalogue = hub.get("/health/droits/catalogue", headers=READ).json()
    assert catalogue["app"] == "ito-production-service-management"
    assert [r["code"] for r in catalogue["roles"]] == [BPE, SERVICE_OWNER, BENEFICIARY, CTO_OFFICE]  # never Tech Admin
    assert [(r["admin"], [d["code"] for d in r["dimensions"]]) for r in catalogue["roles"]] == [  # the perimeters: lot 8
        (True, []),
        (False, ["service"]),
        (False, ["entity"]),
        (False, []),
    ]
    held = hub.get("/health/droits/personnes", headers=READ).json()["holdings"]
    owner = next(h for h in held if h["uid"] == "SO-HOSTING")
    assert (owner["role"], owner["perimeter"], owner["active"]) == (
        SERVICE_OWNER,
        {"service": ["SC901", "SC902-B"]},
        True,
    )  # the fictive perimeter (lot 8)
    assert {h["uid"]: h["role"] for h in held} == {
        "BPE-LEAD": BPE,
        "SO-HOSTING": SERVICE_OWNER,
        "BEN-ENTITY": BENEFICIARY,
        "CTO-OFFICE": CTO_OFFICE,
    }
    one = hub.post("/health/droits/personne", json={"uid": "BEN-ENTITY"}, headers=READ).json()["holdings"]
    assert [(h["role"], h["perimeter"]) for h in one] == [(BENEFICIARY, {"entity": ["90001"]})]


@pytest.mark.exigence("EX-018")
def test_the_values_of_a_perimeter(hub, seeded):
    """The contract refuses a dimension no role declares; the values of the others come from the files in place (lot 8:
    none loaded here)."""
    asked = hub.get("/health/droits/valeurs", params={"dimension": "team", "q": "netw"}, headers=READ)
    assert asked.status_code == 400 and asked.json() == {"detail": "unknown dimension"}
    with pytest.raises(AccessError, match="no values for team"):
        rights.values(seeded, "team", "net")
    assert hub.get("/health/droits/valeurs", params={"dimension": "service", "q": "host"}, headers=READ).status_code == 200
    assert rights.values(seeded, "entity", "") == [] and rights.values(seeded, "service", "") == []


def test_no_route_answers_without_a_token_set_on_the_server(app):
    with TestClient(app) as client:
        assert client.get("/health/droits/catalogue", headers=READ).status_code == 404


@pytest.mark.exigence("EX-019")
def test_giving_a_role_declares_the_person_and_writes_the_history(hub, seeded):
    given = write(hub, "attribuer", {"uid": "b12345", "name": "Jane NEW", "email": "jane@example.invalid", "role": SERVICE_OWNER,
                                     "perimeter": {}})  # fmt: skip
    assert given.status_code == 200 and given.json()["holding"]["perimeter"] == {}
    assert PEOPLE.get(seeded, "B12345").name == "Jane NEW"
    again = write(hub, "attribuer", {"uid": "B12345", "role": SERVICE_OWNER})
    assert again.status_code == 200 and again.json()["holding"]["active"] is True
    assert history(seeded, "B12345") == [
        ("grant", SERVICE_OWNER, {}, "TECHADMIN", "tech_admin"),
        ("change", SERVICE_OWNER, {}, "TECHADMIN", "tech_admin"),
    ]
    journal = seeded.read("SELECT action FROM audit_events WHERE entity_id = 'B12345' ORDER BY id")
    assert [j["action"] for j in journal] == ["person.create", "person.update"]


@pytest.mark.exigence("EX-019")
def test_a_perimeter_or_ones_own_rights_are_refused_with_the_reason(hub, seeded, ctx):
    refused = write(hub, "attribuer", {"uid": "B12345", "role": SERVICE_OWNER, "perimeter": {"service": ["Hosting"]}})
    assert refused.status_code == 409 and refused.json()["reason"] == "Hosting is not a value of service"  # no catalogue loaded
    with pytest.raises(AccessError, match="This role has no such perimeter"):  # the Store refuses another dimension
        rights.grant(
            seeded, ctx, "B12345", "", "", SERVICE_OWNER, {"entity": ["90001"]}, rights.Actor("TECHADMIN", "", "tech_admin", "test")
        )
    assert PEOPLE.get(seeded, "B12345") is None  # nothing written
    itself = write(hub, "attribuer", {"uid": "TECHADMIN", "role": SERVICE_OWNER})
    assert itself.status_code == 409 and itself.json()["reason"] == "Nobody changes their own rights"


@pytest.mark.exigence("EX-020")
def test_taking_a_role_away_ends_it_and_keeps_the_history(hub, seeded):
    first = ROLES.first(seeded, "login = %s AND role = %s", ["BEN-ENTITY", BENEFICIARY])
    taken = write(hub, "retirer", {"uid": "BEN-ENTITY", "role": BENEFICIARY})
    assert taken.status_code == 200 and taken.json() == {"ok": True}
    assert PEOPLE.get(seeded, "BEN-ENTITY").active is False
    ended = ROLES.first(seeded, "login = %s AND role = %s", ["BEN-ENTITY", BENEFICIARY])
    assert ended.id == first.id and ended.ended_at is not None  # the row kept, never deleted
    held = hub.post("/health/droits/personne", json={"uid": "BEN-ENTITY"}, headers=READ).json()["holdings"]
    assert [(h["active"], h["perimeter"]) for h in held] == [(False, {})]
    assert write(hub, "retirer", {"uid": "BEN-ENTITY", "role": BENEFICIARY}).status_code == 200  # a retry: nothing to do
    again = write(hub, "attribuer", {"uid": "BEN-ENTITY", "role": BENEFICIARY})
    assert again.status_code == 200 and again.json()["holding"]["active"] is True
    reopened = ROLES.first(seeded, "login = %s AND role = %s", ["BEN-ENTITY", BENEFICIARY])
    assert reopened.id == first.id and reopened.ended_at is None and PEOPLE.get(seeded, "BEN-ENTITY").active
    assert [a for a, *_ in history(seeded, "BEN-ENTITY")] == ["revoke", "grant"]


@pytest.mark.exigence("EX-018")
def test_a_write_is_refused_unsigned_for_another_environment_or_by_whom_it_may_not_be(hub, seeded):
    path = droits.PATHS["attribuer"]
    assert hub.post(path, json={"uid": "B12345", "role": SERVICE_OWNER, "by": HUB_ADMIN}).status_code == 401
    assert write(hub, "attribuer", {"uid": "B12345", "role": SERVICE_OWNER}, token="x" * len(TOKEN)).status_code == 401
    assert write(hub, "attribuer", {"uid": "B12345", "role": SERVICE_OWNER}, env="prod").status_code == 403
    stranger = write(hub, "attribuer", {"uid": "B12345", "role": SERVICE_OWNER}, by={"uid": "Z9", "name": "", "as": "tech_admin"})
    assert stranger.status_code == 403
    assert write(hub, "attribuer", {"uid": "B12345", "role": BPE}, by=PO).status_code == 403  # an admin role
    assert write(hub, "attribuer", {"uid": "B12345", "role": "tech_admin"}).status_code == 409
    assert PEOPLE.get(seeded, "B12345") is None
    given = write(hub, "attribuer", {"uid": "B12345", "role": CTO_OFFICE}, by=PO)  # a PO gives the roles that are not admin
    assert given.status_code == 200 and given.json()["holding"]["perimeter"] == {}
