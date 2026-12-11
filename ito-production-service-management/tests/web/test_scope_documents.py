"""The perimeter of a role and the documents (lot 8): a Beneficiary reads its entities and never a cost, a Service Owner
its services, both nothing without a perimeter; the service reviews and the common documents, links only."""

from __future__ import annotations

from datetime import datetime

import pytest

from ito_production_service_management.models import COMMON_DOCUMENTS, PERIMETERS, SERVICE_REVIEWS
from ito_production_service_management.services import business, documents, rights, scope
from ito_production_service_management.services.access import BENEFICIARY, SERVICE_OWNER, User, load_user
from ito_production_service_management.services.budget_entries import EntryError
from tests import business_files as make
from tests.conftest import BPE_LOGIN, OWNER, csrf_of, sign_in
from tests.web.screens import settled

AT = datetime(2026, 12, 10, 9, 0)
BEN = "BEN-ENTITY"


@pytest.fixture
def ready(client, settings, seeded, tmp_path, data_store):
    settled(client, settings, seeded)
    for kind, path in (
        ("services", make.catalogue(tmp_path / "c.xlsx")),
        ("contracts", make.register(tmp_path / "k.xlsx")),
        ("budget", make.budget(tmp_path / "b.xlsx")),
        ("recharges", make.recharges(tmp_path / "r.xlsx")),
    ):
        business.load(seeded, settings, kind, path, file_name=path.name, by="BPE-LEAD", at=AT)
    seeded.commit()
    return client


def user(roles, *perimeter):
    return User("X", "X", "", frozenset(roles), tuple(perimeter))


@pytest.mark.exigence("EX-098")
def test_the_perimeter_rule():
    rows = [
        {"recipient_code": "90001", "beneficiary_code": "90001", "service_code": "SC901"},
        {"recipient_code": "90002", "beneficiary_code": "90001", "service_code": "SC902-B"},
        {"recipient_code": "90002", "beneficiary_code": "90002", "service_code": "SC903"},
    ]
    assert len(scope.budget(user({"bpe"}), rows)) == 3
    assert len(scope.budget(user({BENEFICIARY}, ("entity", "90001")), rows)) == 2
    assert len(scope.budget(user({SERVICE_OWNER}, ("service", "SC903")), rows)) == 1
    assert scope.budget(user({BENEFICIARY}), rows) == [] and scope.nothing(user({BENEFICIARY}))
    assert not user({BENEFICIARY}).sees_costs and user({SERVICE_OWNER}).sees_costs
    every = [{"contract": "C1", "beneficiary_code": "90001"}, {"contract": "C2", "beneficiary_code": "90002"}]
    lines = [
        {"contract": "C2", "beneficiary_code": "90002", "service_code": "SC903"},
        {"contract": "C1", "beneficiary_code": "90001", "service_code": "SC901"},
    ]
    kept, own = scope.contracts(user({SERVICE_OWNER}, ("service", "SC903")), every, lines)
    assert [c["contract"] for c in kept] == ["C2"] and len(own) == 1
    assert scope.entity_codes(user({BENEFICIARY}, ("entity", "90001")), [("90001", "A"), ("90002", "B")]) == [("90001", "A")]


@pytest.mark.exigence("EX-098")
def test_people_gives_a_perimeter(ready, seeded, settings, ctx):
    assert [c for c, _ in rights.values(seeded, "entity", "")] == ["90001", "90002", "90000"]  # by name
    assert [c for c, _ in rights.values(seeded, "service", "storage")] == ["SC902-A", "SC902-B"]
    sign_in(ready, settings, BPE_LOGIN)
    found = ready.get("/admin/people/values?dimension=entity&q=Entity B").json()
    assert found == {"values": [{"code": "90002", "label": "Fictive Entity B (90002)"}]}
    assert ready.get("/admin/people/values?dimension=other").json() == {"values": []}
    actor = rights.Actor(BPE_LOGIN, "BPE", "bpe", "People")
    held = rights.grant(seeded, ctx, "NEW-BEN", "New BEN", "", BENEFICIARY, {"entity": ["90002"]}, actor)
    assert held.perimeter == {"entity": ["90002"]}
    assert load_user(seeded, "NEW-BEN").entities == {"90002"}
    with pytest.raises(rights.AccessError, match="99999 is not a value"):
        rights.grant(seeded, ctx, "NEW-BEN", "", "", BENEFICIARY, {"entity": ["99999"]}, actor)
    with pytest.raises(rights.AccessError, match="no such perimeter"):
        rights.grant(seeded, ctx, "NEW-BEN", "", "", "cto_office", {"entity": ["90002"]}, actor)
    rights.revoke(seeded, ctx, "NEW-BEN", BENEFICIARY, actor)
    assert PERIMETERS.count(seeded, "login = %s", ["NEW-BEN"]) == 0


@pytest.mark.exigence("EX-098")
def test_a_beneficiary_reads_its_entities_and_no_cost(ready, settings):
    sign_in(ready, settings, BEN)
    budget = ready.get("/budget?ex=2026-Budget")
    assert "Initial charge (EUR)" not in budget.text and "Discount (EUR)" not in budget.text
    assert "EMEA-2026-001" in budget.text and "EMEA-2026-003" not in budget.text  # 003: invoiced to and served to 90002
    invoice = ready.get("/budget/invoice?ex=2026-Budget")
    assert "Fictive Entity A (90001)" in invoice.text and "Fictive Entity B (90002)" not in invoice.text
    assert ready.get("/budget/invoice/export?ex=2026-Budget&entity=90002").status_code == 404
    assert "Initial charge (EUR)" not in ready.get("/budget/pivot?ex=2026-Budget&measure=initial").text
    assert ready.get("/budget/costs").status_code == 403


def test_without_a_perimeter_nothing_is_read(ready, settings, seeded):
    PERIMETERS.find(seeded)  # the fictive perimeters, then none for the owner
    seeded.execute("DELETE FROM psm_perimeters WHERE login = %s", [OWNER])
    seeded.commit()
    sign_in(ready, settings, OWNER)
    assert scope.NONE_YET in ready.get("/budget?ex=2026-Budget").text
    assert scope.NONE_YET in ready.get("/contracts").text and scope.NONE_YET in ready.get("/budget/invoice?ex=2026-Budget").text


@pytest.mark.exigence("EX-099")
def test_the_service_reviews_of_a_contract(ready, settings, seeded):
    sign_in(ready, settings, BPE_LOGIN)
    page = ready.get("/documents?new=review")
    assert "New service review" in page.text and "Add a review" in page.text
    ref = page.text.split('name="contract" required><option value="">Choose</option>')[1].split('value="')[1].split('"')[0]
    form = {
        "csrf": csrf_of(settings, BPE_LOGIN),
        "back": "/documents?show=reviews",
        "contract": ref,
        "held_on": "2026-11-20",
        "title": "Q4 review",
    }
    refused = ready.post("/documents/review", data={**form, "deck": "file://x"}, follow_redirects=True)
    assert "must be an address starting with https://" in refused.text and "New service review" in refused.text
    assert "Give the link of the deck, of the minutes, or both." in ready.post("/documents/review", data=form, follow_redirects=True).text
    assert (
        "Give the day"
        in ready.post("/documents/review", data={**form, "held_on": "", "deck": "https://docs.example/d"}, follow_redirects=True).text
    )
    assert (
        "Choose the contract"
        in ready.post("/documents/review", data={**form, "contract": "nope", "deck": "https://docs.example/d"}, follow_redirects=True).text
    )
    done = ready.post(
        "/documents/review",
        data={**form, "deck": "https://docs.example/deck", "minutes": "https://docs.example/minutes"},
        follow_redirects=True,
    )
    assert "Service review of %s added." % ref in done.text and 'href="https://docs.example/deck"' in done.text
    (review,) = SERVICE_REVIEWS.find(seeded)
    sign_in(ready, settings, OWNER)
    shown = ready.get("/documents").text
    assert "Add a review" not in shown and "Take away" not in shown
    assert ready.post("/documents/review", data={**form, "csrf": csrf_of(settings, OWNER)}).status_code == 403
    sign_in(ready, settings, BPE_LOGIN)
    gone = ready.post(
        "/documents/remove",
        data={"csrf": csrf_of(settings, BPE_LOGIN), "back": "/documents", "what": "review", "id": str(review.id)},
        follow_redirects=True,
    )
    assert "taken away" in gone.text and SERVICE_REVIEWS.count(seeded) == 0
    again = ready.post(
        "/documents/remove",
        data={"csrf": csrf_of(settings, BPE_LOGIN), "back": "/documents", "what": "review", "id": str(review.id)},
        follow_redirects=True,
    )
    assert "already gone" in again.text


@pytest.mark.exigence("EX-100")
def test_the_common_documents(ready, settings, seeded):
    sign_in(ready, settings, BPE_LOGIN)
    form = {
        "csrf": csrf_of(settings, BPE_LOGIN),
        "back": "/documents?show=common",
        "kind": "Due diligence",
        "title": "Due diligence 2026",
        "url": "https://docs.example/dd",
        "year": "2026",
    }
    assert "Choose the kind" in ready.post("/documents/common", data={**form, "kind": "x"}, follow_redirects=True).text
    assert "Give the title" in ready.post("/documents/common", data={**form, "title": " "}, follow_redirects=True).text
    assert "The year is a year" in ready.post("/documents/common", data={**form, "year": "26"}, follow_redirects=True).text
    assert "Give the link of the document" in ready.post("/documents/common", data={**form, "url": ""}, follow_redirects=True).text
    done = ready.post("/documents/common", data=form, follow_redirects=True)
    assert "Due diligence 2026 added." in done.text
    (made,) = COMMON_DOCUMENTS.find(seeded)
    sign_in(ready, settings, BEN)
    shown = ready.get("/documents?show=common&kind=Due diligence").text
    assert 'href="https://docs.example/dd"' in shown and "Add a document" not in shown
    assert "No common document yet." in ready.get("/documents?show=common&kind=Permanent control").text
    sign_in(ready, settings, BPE_LOGIN)
    ready.post(
        "/documents/remove",
        data={"csrf": csrf_of(settings, BPE_LOGIN), "back": "/documents?show=common", "what": "document", "id": str(made.id)},
    )
    assert COMMON_DOCUMENTS.count(seeded) == 0
    with pytest.raises(EntryError, match="already gone"):
        documents.remove(seeded, "document", "x", by=BPE_LOGIN, at=AT)
