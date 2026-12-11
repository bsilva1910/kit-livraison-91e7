"""What is entered in the tool (lot 4): budget lines changed on top of every load, derogations and their life, an
exercise declared and corrected in the Estimate, contracts created in draft, validated, with dated services."""

from __future__ import annotations

from datetime import date, datetime

import pytest

from ito_production_service_management.models import BUDGET_CHANGES, CONTRACT_CHANGES, DEROGATIONS
from ito_production_service_management.services import budget_entries, business, contract_entries, grids
from ito_production_service_management.services.budget_entries import EntryError, Why
from tests import business_files as make

AT = datetime(2026, 12, 10, 9, 0)
WHY = Why("A fictive budget owner", "Volume confirmed by the service team", "https://mail.example.invalid/1")


def load(session, settings, kind, path):
    return business.load(session, settings, kind, path, file_name=path.name, by="BPE-LEAD", at=AT)


@pytest.fixture
def loaded(tmp_path, seeded, settings, data_store):
    load(seeded, settings, "services", make.catalogue(tmp_path / "catalogue.xlsx"))
    load(seeded, settings, "budget", make.budget(tmp_path / "budget.xlsx"))
    load(seeded, settings, "contracts", make.register(tmp_path / "register.xlsx"))
    seeded.commit()
    return seeded


def rows(session, key="2026-Budget"):
    found = {e.key: e for e in grids.exercises(session)}
    return {r["line"]: r for r in grids.budget_rows(session, found[key])}


def key(session, line_id, category="Budget", year=2026):
    return rows(session, "%d-%s" % (year, category))[line_id]["key"]


# ---------------------------------------------------------------- budget lines


@pytest.mark.exigence("EX-083", "EX-070")
def test_a_line_changed_stays_over_the_next_loads(loaded, settings, tmp_path):
    k = key(loaded, "EMEA-2026-001")
    budget_entries.change_line(loaded, 2026, "Budget", k, volume=120, unit_cost=10.0, why=WHY, by="BPE-LEAD", at=AT)
    row = rows(loaded)["EMEA-2026-001"]
    assert row["mark"] == "Changed" and row["volume"] == 120 and row["charge"] == 1200
    # the same file loaded again: the change stays, nothing to look at
    load(loaded, settings, "budget", make.budget(tmp_path / "again.xlsx"))
    assert rows(loaded)["EMEA-2026-001"]["mark"] == "Changed"
    # a file that now says another volume: the change is flagged, kept or dropped by the BPE
    lines = [dict(make.LINES[0], volume=105, initial_charge=1050, charge=1050), *make.LINES[1:]]
    load(loaded, settings, "budget", make.budget(tmp_path / "other.xlsx", lines))
    row = rows(loaded)["EMEA-2026-001"]
    assert row["mark"] == "File differs" and row["volume"] == 120 and row["file_volume"] == 105
    budget_entries.keep_change(loaded, 2026, "Budget", k, by="BPE-LEAD", at=AT)
    assert rows(loaded)["EMEA-2026-001"]["mark"] == "Changed"
    budget_entries.drop_changes(loaded, 2026, "Budget", k, by="BPE-LEAD", at=AT)
    row = rows(loaded)["EMEA-2026-001"]
    assert row["mark"] == "" and row["volume"] == 105 and row["charge"] == 1050
    steps = budget_entries.steps_of(budget_entries.overlay(loaded, 2026, "Budget").history[k])
    assert len(steps) == 2 and "dropped on 10/12/2026 by BPE-LEAD" in steps[-1]["what"]
    assert steps[-1]["requested_by"] == "A fictive budget owner" and steps[-1]["mail_link"].startswith("https://")


def test_a_change_says_why_and_changes_something(loaded):
    k = key(loaded, "EMEA-2026-001")
    with pytest.raises(EntryError, match="who asked"):
        budget_entries.change_line(loaded, 2026, "Budget", k, volume=1, unit_cost=1, why=Why("", ""), by="B", at=AT)
    with pytest.raises(EntryError, match="starts with https"):
        budget_entries.change_line(loaded, 2026, "Budget", k, volume=1, unit_cost=1, why=Why("a", "b", "mail"), by="B", at=AT)
    with pytest.raises(EntryError, match="Nothing changes"):
        budget_entries.change_line(loaded, 2026, "Budget", k, volume=100, unit_cost=10.0, why=WHY, by="B", at=AT)
    with pytest.raises(EntryError, match="0 or more"):
        budget_entries.change_line(loaded, 2026, "Budget", k, volume=-1, unit_cost=10.0, why=WHY, by="B", at=AT)
    with pytest.raises(EntryError, match="no longer in"):
        budget_entries.change_line(loaded, 2026, "Budget", "nothing", volume=1, unit_cost=1, why=WHY, by="B", at=AT)
    assert BUDGET_CHANGES.count(loaded) == 0


@pytest.mark.exigence("EX-084")
def test_a_declared_exercise_is_corrected_in_the_estimate(loaded):
    k = key(loaded, "EMEA-2026-001")
    budget_entries.declare(loaded, 2026, "Budget", on=date(2026, 11, 30), by="BPE-LEAD", at=AT)
    with pytest.raises(EntryError, match="declared on 30/11/2026: it no longer changes. Correct the Estimate 2026"):
        budget_entries.change_line(loaded, 2026, "Budget", k, volume=90, unit_cost=10.0, why=WHY, by="B", at=AT)
    with pytest.raises(EntryError, match="already declared"):
        budget_entries.declare(loaded, 2026, "Budget", on=date(2026, 12, 1), by="B", at=AT)
    with pytest.raises(EntryError, match="Only a Budget or a Forecast"):
        budget_entries.declare(loaded, 2026, "Estimate", on=date(2026, 12, 1), by="B", at=AT)
    with pytest.raises(EntryError, match="not loaded"):
        budget_entries.declare(loaded, 2030, "Budget", on=date(2026, 12, 1), by="B", at=AT)
    budget_entries.correct_in_estimate(loaded, 2026, "Budget", k, volume=90, unit_cost=10.0, why=WHY, by="BPE-LEAD", at=AT)
    estimate = rows(loaded, "2026-Estimate")["EMEA-2026-001"]
    assert estimate["mark"] == "Added" and estimate["charge"] == 900
    assert rows(loaded)["EMEA-2026-001"]["charge"] == 1000  # the Budget declared does not move
    # corrected again: the line of the Estimate changes
    budget_entries.correct_in_estimate(loaded, 2026, "Budget", k, volume=95, unit_cost=10.0, why=WHY, by="BPE-LEAD", at=AT)
    assert rows(loaded, "2026-Estimate")["EMEA-2026-001"]["charge"] == 950
    with pytest.raises(EntryError, match="already in the Estimate"):
        budget_entries.correct_in_estimate(loaded, 2026, "Estimate", k, volume=1, unit_cost=1, why=WHY, by="B", at=AT)


@pytest.mark.exigence("EX-085")
def test_a_derogation_and_its_whole_life(loaded):
    k = key(loaded, "EMEA-2026-002")
    with pytest.raises(EntryError, match="its reason and who validated it"):
        budget_entries.set_derogation(loaded, 2026, "Budget", k, form="unit", value=8.0, reason="", validated_by="", why=WHY, by="B", at=AT)
    budget_entries.set_derogation(
        loaded,
        2026,
        "Budget",
        k,
        form="unit",
        value=8.0,
        reason="Volume commitment",
        validated_by="A fictive head",
        why=WHY,
        by="BPE-LEAD",
        at=AT,
    )
    row = rows(loaded)["EMEA-2026-002"]
    assert row["derogation"] == "Derogation" and row["charge"] == 400 and row["unit_cost"] == 8.0
    budget_entries.propose_return(loaded, 2026, "Budget", k, reason="Commitment over", why=WHY, by="BPE-LEAD", at=AT)
    with pytest.raises(EntryError, match="already waits"):
        budget_entries.propose_return(loaded, 2026, "Budget", k, reason="", why=WHY, by="B", at=AT)
    budget_entries.answer_return(loaded, 2026, "Budget", k, accepted=False, validated_by="A fictive head", reason="Not yet", by="B", at=AT)
    assert rows(loaded)["EMEA-2026-002"]["charge"] == 400  # refused: the derogation stays
    budget_entries.propose_return(loaded, 2026, "Budget", k, reason="Again", why=WHY, by="BPE-LEAD", at=AT)
    budget_entries.answer_return(loaded, 2026, "Budget", k, accepted=True, validated_by="A fictive head", reason="", by="B", at=AT)
    row = rows(loaded)["EMEA-2026-002"]
    assert row["charge"] == 500 and row["derogation"] == "Standard price"
    assert [e.event for e in DEROGATIONS.find(loaded, order="id")] == [
        "set",
        "return_proposed",
        "return_refused",
        "return_proposed",
        "return_accepted",
    ]
    with pytest.raises(EntryError, match="no derogation set"):
        budget_entries.propose_return(loaded, 2026, "Budget", k, reason="", why=WHY, by="B", at=AT)
    with pytest.raises(EntryError, match="No return"):
        budget_entries.answer_return(loaded, 2026, "Budget", k, accepted=True, validated_by="x", reason="", by="B", at=AT)


def test_a_fixed_price_derogation(loaded):
    k = key(loaded, "EMEA-2026-004")
    budget_entries.set_derogation(
        loaded, 2026, "Budget", k, form="fixed", value=1000.0, reason="Flat fee", validated_by="H", why=WHY, by="B", at=AT
    )
    row = rows(loaded)["EMEA-2026-004"]
    assert row["charge"] == 1000 and row["initial"] == 2000
    with pytest.raises(EntryError, match="fixed price or another"):
        budget_entries.set_derogation(
            loaded, 2026, "Budget", k, form="other", value=1.0, reason="r", validated_by="v", why=WHY, by="B", at=AT
        )


# ---------------------------------------------------------------- contracts


@pytest.mark.exigence("EX-086", "EX-087")
def test_a_contract_from_draft_to_validated(loaded):
    with pytest.raises(EntryError, match="SC reference"):
        contract_entries.create(loaded, {}, by="BPE-LEAD", at=AT)
    with pytest.raises(EntryError, match="in the register loaded"):
        contract_entries.create(loaded, {"reference": "SC_ITO_90000_90001_V03"}, by="BPE-LEAD", at=AT)
    draft = contract_entries.create(loaded, {"reference": "SC_ITO_90000_90002_NEW_V01"}, by="BPE-LEAD", at=AT)
    assert draft.state == "Draft" and draft.contract_ref == "SC_ITO_90000_90002_NEW"
    with pytest.raises(EntryError, match="already in the tool"):
        contract_entries.create(loaded, {"reference": "SC_ITO_90000_90002_NEW_V02"}, by="BPE-LEAD", at=AT)
    with pytest.raises(EntryError, match="Fill Request type, Beneficiary"):
        contract_entries.validate(loaded, draft.id, by="BPE-LEAD", at=AT)
    with pytest.raises(EntryError, match="chosen among the entities"):
        contract_entries.update(loaded, draft.id, {"reference": draft.reference, "beneficiary_code": "12345"}, why=WHY, by="B", at=AT)
    filled = {"reference": draft.reference, "request_type": "New contract", "beneficiary_code": "90002", "provider_code": "90000"}
    done = contract_entries.update(loaded, draft.id, filled, why=WHY, by="BPE-LEAD", at=AT)
    assert {c.field for c in done} == {"request_type", "beneficiary_code", "provider_code"}
    assert contract_entries.get(loaded, draft.id).beneficiary_entity == "Fictive Entity B"
    contract_entries.validate(loaded, draft.id, by="BPE-LEAD", at=AT)
    with pytest.raises(EntryError, match="keeps its mandatory fields"):
        contract_entries.update(loaded, draft.id, dict(filled, request_type=""), why=WHY, by="B", at=AT)
    loaded.rollback()


@pytest.mark.exigence("EX-088")
def test_the_services_of_a_contract_are_dated(loaded):
    c = contract_entries.create(loaded, {"reference": "SC_NEW_1"}, by="B", at=AT)
    contract_entries.add_service(loaded, c.id, code="SC901", criticality="Critical", valid_from=date(2026, 1, 1), by="B", at=AT)
    with pytest.raises(EntryError, match="already subscribed"):
        contract_entries.add_service(loaded, c.id, code="SC901", criticality="", valid_from=date(2026, 6, 1), by="B", at=AT)
    with pytest.raises(EntryError, match="catalogue"):
        contract_entries.add_service(loaded, c.id, code="SC999", criticality="", valid_from=date(2026, 6, 1), by="B", at=AT)
    line = contract_entries.services(loaded, c.id)[0]
    with pytest.raises(EntryError, match="comes after its first"):
        contract_entries.end_service(loaded, line.id, valid_to=date(2025, 1, 1), by="B", at=AT)
    contract_entries.end_service(loaded, line.id, valid_to=date(2026, 6, 30), by="B", at=AT)
    with pytest.raises(EntryError, match="already ends"):
        contract_entries.end_service(loaded, line.id, valid_to=date(2026, 7, 30), by="B", at=AT)
    contract_entries.add_service(loaded, c.id, code="SC902-A", criticality="Not Critical", valid_from=date(2026, 7, 1), by="B", at=AT)
    lines = contract_entries.services(loaded, c.id)
    assert [s.service_code for s in contract_entries.at_date(lines, date(2026, 3, 1))] == ["SC901"]
    assert [s.service_code for s in contract_entries.at_date(lines, date(2026, 9, 1))] == ["SC902-A"]
    contracts, services = grids.contract_rows(loaded, date(2026, 9, 1))
    mine = next(r for r in contracts if r["tool_id"] == c.id)
    assert mine["status"] == "Draft" and mine["services"] == 1 and not mine["in_register"]
    assert [s["service_code"] for s in services if s["tool_id"] == c.id] == ["SC902-A"]
    assert [s.what for s in contract_entries.history(loaded, contract_entries.get(loaded, c.id))][-1] == "Created as a draft"
    assert CONTRACT_CHANGES.count(loaded) == 0
