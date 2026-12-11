"""Contracts and Budget in cascade (services/grids.py, lot 3): the rows read from the loads in place, grouped by the
levels chosen, the sums of each group, the exercises of the budget and their comparison."""

from __future__ import annotations

from datetime import datetime

import pytest

from ito_production_service_management.domain import money
from ito_production_service_management.services import business, grids
from tests import business_files as make

AT = datetime(2026, 12, 10, 9, 0)


def load(session, settings, kind, path):
    return business.load(session, settings, kind, path, file_name=path.name, by="BPE-LEAD", at=AT)


@pytest.fixture
def loaded(tmp_path, seeded, settings, data_store):
    load(seeded, settings, "services", make.catalogue(tmp_path / "catalogue.xlsx"))
    load(seeded, settings, "budget", make.budget(tmp_path / "budget.xlsx"))
    load(seeded, settings, "contracts", make.register(tmp_path / "register.xlsx"))
    seeded.commit()
    return seeded


@pytest.mark.exigence("EX-078")
def test_a_contract_is_its_last_version_with_its_services(loaded):
    contracts, lines = grids.contract_rows(loaded)
    assert [c["contract"] for c in contracts] == ["SC_ITO_90000_90001", "SC_ITO_90000_90002"]
    first = contracts[0]
    assert first["versions"] == 2 and first["version"] == "V02" and first["status"] == "Active"
    assert first["services"] == 2 and first["critical"] == 1
    assert first["link"].startswith("https://")
    assert [(r["contract"], r["service_code"], r["in_catalogue"]) for r in lines] == [
        ("SC_ITO_90000_90001", "SC901", True),
        ("SC_ITO_90000_90001", "SC902-A", True),
        ("SC_ITO_90000_90002", "", False),
    ]


@pytest.mark.exigence("EX-078", "EX-082")
def test_the_contracts_grouped_in_cascade(loaded):
    contracts, _ = grids.contract_rows(loaded)
    dims = grids.dims_of("status,beneficiary", grids.CONTRACT_DIMS, "")
    nodes, total = grids.cascade(contracts, dims, grids.contract_measure)
    groups = [(n.depth, n.label, n.count, n.values["services"]) for n in nodes if not n.leaf]
    assert groups == [
        (0, "Active", 1, 2),
        (1, "Fictive Entity A (90001)", 1, 2),
        (0, "Sent to Client", 1, 1),
        (1, "Fictive Entity A (90002)", 1, 1),
    ]
    leaves = [n for n in nodes if n.leaf]
    assert [n.parent for n in leaves] == ["g0/0", "g1/0"] and leaves[0].key == "g0/0/r0"
    assert total == {"contracts": 2, "services": 3, "critical": 2}


def test_the_levels_named_by_the_address():
    known = grids.CONTRACT_DIMS
    assert [d.name for d in grids.dims_of(None, known, "region,status")] == ["region", "status"]
    assert grids.dims_of("", known, "region") == []  # no level at all: one row after the other
    assert [d.name for d in grids.dims_of("type, region,unknown,type", known, "")] == ["type", "region"]


def test_no_register_no_contract(seeded):
    assert grids.contract_rows(seeded) == ([], [])
    assert grids.exercises(seeded) == []


@pytest.mark.exigence("EX-080")
def test_the_exercises_and_their_lines_to_invoice(loaded):
    found = grids.exercises(loaded)
    assert [e.label for e in found] == ["Budget 2027", "Budget 2026", "Forecast 2026"]
    budget = next(e for e in found if e.key == "2026-Budget")
    rows = grids.budget_rows(loaded, budget)
    assert len(rows) == 5  # the line of headcount is never invoiced
    assert {r["catalogue"] for r in rows} == {"In the catalogue", "Out of the catalogue"}
    nodes, total = grids.cascade(rows, grids.dims_of("service", grids.BUDGET_DIMS, ""), grids.budget_measure)
    workplace = next(n for n in nodes if n.label == "SC901 - Fictive workplace")
    assert workplace.values["volume"] == 170 and workplace.values["unit"] == "users"
    assert workplace.values["charge"] == pytest.approx(1000 + 500 + 240)
    assert total["volume"] is None  # users, TB and a line without a unit: no sum that means anything
    assert total["discount"] == pytest.approx(2000 * 0.26)
    assert total["charge"] == pytest.approx(1740 + 1480 + 3000)


@pytest.mark.exigence("EX-081")
def test_two_exercises_side_by_side(loaded):
    found = {e.key: e for e in grids.exercises(loaded)}
    rows = grids.compared(grids.budget_rows(loaded, found["2026-Budget"]), grids.budget_rows(loaded, found["2026-Forecast"]))
    nodes, total = grids.cascade(rows, grids.dims_of("line", grids.BUDGET_DIMS, ""), grids.compare_measure, leaves=False)
    first = next(n for n in nodes if n.label == "EMEA-2026-001")
    assert first.values["charge_a"] == 1000 and first.values["charge_b"] == 1100
    assert first.values["difference"] == 100 and first.values["change"] == pytest.approx(0.1)
    gone = next(n for n in nodes if n.label == "EMEA-2026-002")
    assert gone.values["charge_b"] == 0 and gone.values["volume_b"] is None
    assert total["difference"] == pytest.approx(1100 - 6220)


def test_a_newer_budget_file_replaces_only_its_exercises(loaded, settings, tmp_path):
    later = [make.line("EMEA-2026-001", 2026, "Forecast", "SC901 - Fictive workplace", 130, 10.0)]
    load(loaded, settings, "budget", make.budget(tmp_path / "forecast.xlsx", later))
    loaded.commit()
    found = {e.key: e for e in grids.exercises(loaded)}
    assert found["2026-Forecast"].load_id > found["2026-Budget"].load_id
    assert [r["volume"] for r in grids.budget_rows(loaded, found["2026-Forecast"])] == [130]
    assert len(grids.budget_rows(loaded, found["2026-Budget"])) == 5


def test_the_figures_of_the_screens():
    assert money.amount(1234567.4) == "1,234,567" and money.amount(-250) == "−250" and money.amount(None) == "–"
    assert money.gap(1200) == "+1,200" and money.gap(-300) == "−300" and money.gap(0.2) == "0" and money.gap(None) == "–"
    assert money.volume(12.0) == "12" and money.volume(2.25) == "2.25" and money.volume(-0.5) == "−0.5"
    assert money.volume(1500.5) == "1,500.5" and money.volume(None) == "–"
    assert money.change(0.042) == "+4.2 %" and money.change(-0.1) == "−10.0 %" and money.change(0.0) == "0.0 %"
    assert money.change(None) == "–"


@pytest.mark.exigence("EX-081")
def test_a_line_beside_its_counterpart_of_the_next_year(loaded):
    found = {e.key: e for e in grids.exercises(loaded)}
    rows = grids.compared(grids.budget_rows(loaded, found["2026-Budget"]), grids.budget_rows(loaded, found["2027-Budget"]))
    nodes, _ = grids.cascade(rows, [grids.PAIR], grids.compare_measure, leaves=False)
    assert all(n.leaf and n.row is not None for n in nodes)
    paired = [n for n in nodes if n.values["charge_a"] and n.values["charge_b"]]
    assert len(paired) == 1  # EMEA-2026-001 and EMEA-2027-001: other IDs, the same service, recipient and beneficiary
    assert paired[0].values["charge_a"] == 1000 + 500 + 240 and paired[0].values["charge_b"] == 1320
