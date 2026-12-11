"""The catalogue kept in the tool (lot 9): a service added, changed and retired on top of the file loaded, what a file
loaded later contradicts kept or dropped, every screen reading the same catalogue, the export for the portal."""

from __future__ import annotations

from datetime import datetime

import pytest

from ito_production_service_management.services import business, catalogue, contract_entries, grids, rights
from ito_production_service_management.services.budget_entries import EntryError, Why
from tests import business_files as make

AT = datetime(2026, 12, 11, 9, 0)
WHY = Why("Fictive requester", "Catalogue review")


@pytest.fixture
def loaded(tmp_path, seeded, settings, data_store):
    business.load(seeded, settings, "services", make.catalogue(tmp_path / "c.xlsx"), file_name="c.xlsx", by="BPE-LEAD", at=AT)
    seeded.commit()
    return seeded


def values(session, code, **changed):
    found = catalogue.entry(session, code).service
    said = {name: catalogue._said(found, name) for name in catalogue.FIELDS}
    return dict(said, **changed)


@pytest.mark.exigence("EX-101")
def test_a_service_added_changed_and_retired_in_the_tool(loaded):
    added = catalogue.add(
        loaded,
        "sc904",
        {"name": "Fictive backup", "regions": "#emea, AMER", "allocation_key": "Unit Rate: Amount of servers", "published": "Yes"},
        why=WHY,
        by="BPE-LEAD",
        at=AT,
    )
    assert (added.code, added.status, added.regions, added.unit, added.published) == ("SC904", "Active", "EMEA, AMER", "servers", True)
    assert "SC904" in contract_entries.catalogue(loaded) and "SC904" in business.known(loaded).services
    assert ("SC904", "SC904 - Fictive backup") in rights.known(loaded, "service")
    done = catalogue.update(loaded, "SC901", values(loaded, "SC901", name="Fictive workplace plus"), why=WHY, by="BPE-LEAD", at=AT)
    assert [(c.field, c.before, c.after, c.base) for c in done] == [
        ("name", "Fictive workplace", "Fictive workplace plus", "Fictive workplace")
    ]
    assert grids._catalogue(loaded)["SC901"].name == "Fictive workplace plus"  # the grids read it too
    catalogue.retire(loaded, "SC904", why=WHY, by="BPE-LEAD", at=AT)
    assert "SC904" not in contract_entries.catalogue(loaded) and catalogue.services(loaded)["SC904"].status == "Retired"
    found = {e.code: e for e in catalogue.entries(loaded)}
    assert found["SC904"].added and found["SC901"].changed == ("name",) and not found["SC902-A"].changed
    steps = [s.what for s in catalogue.history(loaded, "SC904")]
    assert steps[0] == "Status: Active → Retired" and steps[-1] == "Added in the tool"


@pytest.mark.parametrize(
    "code, given, said",
    [
        ("SC9", {"name": "x"}, "SC and three digits"),
        ("SC901", {"name": "x"}, "already in the catalogue"),
        ("SC905", {"name": ""}, "has a name"),
        ("SC905", {"name": "x", "regions": "MARS"}, "MARS is not"),
        ("SC905", {"name": "x", "criticality": "High"}, "Critical or Not Critical"),
        ("SC905", {"name": "x", "personal_data_role": "Owner"}, "Controller or Processor"),
        ("SC905", {"name": "x", "owner_email": "nobody"}, "is an address"),
        ("SC905", {"name": "x", "url": "ftp://x"}, "https://"),
        ("SC905", {"name": "x", "allocation_key": "per user"}, "Unit Rate"),
        ("SC905", {"name": "x", "published": "Maybe"}, "Yes or No"),
        ("SC905", {"name": "x", "status": "Gone"}, "Active or Retired"),
    ],
)
def test_a_service_refused_with_the_reason(loaded, code, given, said):
    with pytest.raises(EntryError, match=said):
        catalogue.add(loaded, code, given, why=WHY, by="BPE-LEAD", at=AT)


def test_what_is_refused_on_a_change(loaded):
    with pytest.raises(EntryError, match="Nothing changes"):
        catalogue.update(loaded, "SC901", values(loaded, "SC901"), why=WHY, by="BPE-LEAD", at=AT)
    with pytest.raises(EntryError, match="who asked"):
        catalogue.update(loaded, "SC901", values(loaded, "SC901", name="Other"), why=Why("", ""), by="BPE-LEAD", at=AT)
    with pytest.raises(EntryError, match="not in the catalogue"):
        catalogue.update(loaded, "SC999", {}, why=WHY, by="BPE-LEAD", at=AT)
    with pytest.raises(EntryError, match="already retired"):
        catalogue.retire(loaded, "SC903", why=WHY, by="BPE-LEAD", at=AT)
    with pytest.raises(EntryError, match="nothing to keep"):
        catalogue.keep(loaded, "SC901", by="BPE-LEAD", at=AT)
    with pytest.raises(EntryError, match="no change of SC901 to drop"):
        catalogue.drop(loaded, "SC901", by="BPE-LEAD", at=AT)
    catalogue.add(loaded, "SC905", {"name": "Fictive tool"}, why=WHY, by="BPE-LEAD", at=AT)
    with pytest.raises(EntryError, match="retire it instead"):
        catalogue.drop(loaded, "SC905", by="BPE-LEAD", at=AT)
    # the third status of the file is kept when the service is changed
    assert catalogue.update(loaded, "SC903", values(loaded, "SC903", domain="Other"), why=WHY, by="BPE-LEAD", at=AT)


@pytest.mark.exigence("EX-101")
def test_a_file_loaded_later_that_says_something_else(loaded, settings, tmp_path):
    catalogue.update(loaded, "SC901", values(loaded, "SC901", domain="Fictive workplace domain"), why=WHY, by="BPE-LEAD", at=AT)
    catalogue.update(loaded, "SC902-A", values(loaded, "SC902-A", criticality="Not Critical"), why=WHY, by="BPE-LEAD", at=AT)
    again = [make.service("SC901", "Fictive workplace", domain="Renamed domain"), *make.SERVICES[1:]]
    business.load(loaded, settings, "services", make.catalogue(tmp_path / "c2.xlsx", again), file_name="c2.xlsx", by="BPE-LEAD", at=AT)
    found = {e.code: e for e in catalogue.entries(loaded)}
    assert found["SC901"].differs == ("domain",) and found["SC901"].service.domain == "Fictive workplace domain"
    assert found["SC902-A"].differs == ()  # the file says what it said
    assert catalogue.keep(loaded, "SC901", by="BPE-LEAD", at=AT) == 1
    assert catalogue.entry(loaded, "SC901").differs == ()
    assert catalogue.drop(loaded, "SC902-A", by="BPE-LEAD", at=AT) == 1
    assert catalogue.entry(loaded, "SC902-A").service.criticality == "Critical"
    assert "(dropped" in catalogue.history(loaded, "SC902-A")[0].what


@pytest.mark.exigence("EX-102")
def test_the_export_for_the_portal(loaded):
    catalogue.update(loaded, "SC902-A", values(loaded, "SC902-A", published="No"), why=WHY, by="BPE-LEAD", at=AT)
    catalogue.update(loaded, "SC901", values(loaded, "SC901", name="Fictive workplace plus"), why=WHY, by="BPE-LEAD", at=AT)
    rows = catalogue.portal_rows(catalogue.entries(loaded))
    assert [r[6] for r in rows] == ["SC901 - Fictive workplace plus", "SC902-B - Fictive storage - File"]  # active, published
    first = rows[0]
    assert len(first) == len(catalogue.PORTAL_HEADERS) == 17
    assert first[:6] == ["Active", "Yes", "11/12/2026", "Fictive domain", "#EMEA #AMER (fictive country only)", "SC901"]
    assert rows[1][2] == "01/03/2026"  # unchanged: the day of the file
