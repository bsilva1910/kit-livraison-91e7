"""The recertification of the catalogue (lot 12): a campaign opened by the BPE on the active services, answered by
each Service Owner for its own services, followed and closed by the BPE."""

from __future__ import annotations

from datetime import date, datetime

import pytest

from ito_production_service_management.services import business
from ito_production_service_management.services import recertification as rc
from ito_production_service_management.services.access import BENEFICIARY, SERVICE_OWNER, User
from ito_production_service_management.services.budget_entries import EntryError
from tests import business_files as make

AT = datetime(2026, 12, 11, 9, 0)
OWNER = User("SO-HOSTING", "Thomas BERNARD", "", frozenset({SERVICE_OWNER}), (("service", "SC901"), ("service", "SC902-B")))


@pytest.fixture
def loaded(seeded, settings, tmp_path, data_store):
    business.load(seeded, settings, "services", make.catalogue(tmp_path / "c.xlsx"), file_name="c.xlsx", by="BPE-LEAD", at=AT)
    seeded.commit()
    return seeded


@pytest.mark.exigence("EX-106")
def test_a_campaign_opened_followed_and_closed(loaded):
    made = rc.open_campaign(loaded, " Recertification  2027 ", date(2027, 1, 31), by="BPE-LEAD", at=AT)
    assert made.name == "Recertification 2027" and rc.codes(made) == ["SC901", "SC902-A", "SC902-B"]  # SC903 is retired
    assert rc.current(loaded) is made or rc.current(loaded).id == made.id
    with pytest.raises(EntryError, match="already open"):
        rc.open_campaign(loaded, "Again", None, by="BPE-LEAD", at=AT)
    rows = {r.code: r for r in rc.rows(loaded, made)}
    assert rows["SC901"].owners == ["Thomas BERNARD"] and rows["SC902-A"].owners == [] and rows["SC901"].label == "Waiting"
    rc.answer(loaded, OWNER, made.id, "SC901", rc.CONFIRMED, "", at=AT)
    assert rc.counts(rc.rows(loaded, made)) == {"confirmed": 1, "corrected": 0, "waiting": 2}
    rc.close(loaded, made.id, by="BPE-LEAD", at=AT)
    assert rc.current(loaded) is None and rc.campaigns(loaded)[0].closed_by == "BPE-LEAD"
    with pytest.raises(EntryError, match="already closed"):
        rc.close(loaded, made.id, by="BPE-LEAD", at=AT)
    with pytest.raises(EntryError, match="is closed"):
        rc.answer(loaded, OWNER, made.id, "SC901", rc.CONFIRMED, "", at=AT)
    with pytest.raises(EntryError, match="no longer in the tool"):
        rc.close(loaded, "x", by="BPE-LEAD", at=AT)


def test_a_campaign_refused(seeded, loaded):
    with pytest.raises(EntryError, match="has a name"):
        rc.open_campaign(loaded, " ", None, by="BPE-LEAD", at=AT)
    with pytest.raises(EntryError, match="not in the past"):
        rc.open_campaign(loaded, "Late", date(2026, 1, 1), by="BPE-LEAD", at=AT)


def test_no_campaign_without_an_active_service(seeded):
    with pytest.raises(EntryError, match="No active service"):
        rc.open_campaign(seeded, "Empty", None, by="BPE-LEAD", at=AT)


@pytest.mark.exigence("EX-107")
def test_a_service_owner_answers_for_its_own(loaded):
    made = rc.open_campaign(loaded, "Recertification 2027", None, by="BPE-LEAD", at=AT)
    assert [r.code for r in rc.mine(loaded, OWNER, made)] == ["SC901", "SC902-B"]
    other = User("BEN-ENTITY", "Elena ROSSI", "", frozenset({BENEFICIARY}), (("entity", "90001"),))
    assert rc.mine(loaded, other, made) == []
    with pytest.raises(EntryError, match="Say what is to be corrected"):
        rc.answer(loaded, OWNER, made.id, "SC902-B", rc.CORRECTED, " ", at=AT)
    rc.answer(loaded, OWNER, made.id, "SC902-B", rc.CORRECTED, "The domain changed.", at=AT)
    rc.answer(loaded, OWNER, made.id, "SC902-B", rc.CONFIRMED, "", at=AT)  # changed: the last answer says it
    assert {r.code: r.state for r in rc.rows(loaded, made)}["SC902-B"] == rc.CONFIRMED
    for who, code, said, refused in (
        (OWNER, "SC902-A", rc.CONFIRMED, "Only a Service Owner of SC902-A"),
        (other, "SC901", rc.CONFIRMED, "Only a Service Owner of SC901"),
        (OWNER, "SC903", rc.CONFIRMED, "not in this recertification"),
        (OWNER, "SC901", "maybe", "confirmed, or a correction"),
    ):
        with pytest.raises(EntryError, match=refused):
            rc.answer(loaded, who, made.id, code, said, "", at=AT)
