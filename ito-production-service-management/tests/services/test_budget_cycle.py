"""The cycle of the budget (lot 5): a formula on the lines of a group, the next year prepared from the Estimate and met
by its file later, an Estimate kept as it stood on a day."""

from __future__ import annotations

from datetime import date, datetime

import pytest

from ito_production_service_management.models import BUDGET_BATCHES, BUDGET_CHANGES
from ito_production_service_management.services import budget_cycle, budget_entries, business, grids
from ito_production_service_management.services.budget_cycle import Formula
from ito_production_service_management.services.budget_entries import EntryError, Why
from tests import business_files as make

AT = datetime(2026, 12, 10, 9, 0)
WHY = Why("A fictive budget owner", "Volumes confirmed by the service team")
ESTIMATE = [
    make.line("EMEA-2026-001", 2026, "Estimate", "SC901 - Fictive workplace", 100, 10.0),
    make.line("EMEA-2026-002", 2026, "Estimate", "SC901 - Fictive workplace", 50, 10.0, recipient_code=90002, beneficiary_code=90001),
    make.line("EMEA-2026-004", 2026, "Estimate", "SC902-B - Fictive storage - File", 4, 500.0, discount=0.25, unit="TB", domain="Storage"),
]
BUDGET = [line for line in make.LINES if line["year"] == 2026]


def load(session, settings, path, lines):
    return business.load(session, settings, "budget", make.budget(path, lines), file_name=path.name, by="BPE-LEAD", at=AT)


@pytest.fixture
def loaded(tmp_path, seeded, settings, data_store):
    business.load(seeded, settings, "services", make.catalogue(tmp_path / "c.xlsx"), file_name="c.xlsx", by="BPE-LEAD", at=AT)
    load(seeded, settings, tmp_path / "budget.xlsx", [*BUDGET, *ESTIMATE])
    seeded.commit()
    return seeded


def exercise(session, key):
    return {e.key: e for e in grids.exercises(session)}[key]


def rows(session, key):
    return {r["line"]: r for r in grids.budget_rows(session, exercise(session, key))}


def keys(session, key, *line_ids):
    found = rows(session, key)
    return [found[i]["key"] for i in line_ids]


@pytest.mark.exigence("EX-089")
def test_a_formula_on_the_lines_of_a_group(loaded):
    chosen = keys(loaded, "2026-Budget", "EMEA-2026-001", "EMEA-2026-002", "EMEA-2026-003")
    formula = Formula(volume_op="multiply", volume_value=1.1, cost_op="discount", cost_value=10)
    seen = budget_cycle.preview(loaded, 2026, "Budget", chosen, formula)
    assert seen.target == (2026, "Budget") and len(seen.lines) == 3
    assert seen.before == pytest.approx(1000 + 500 + 240) and seen.after == pytest.approx(110 * 9 + 55 * 9 + 22 * 10.8)
    with pytest.raises(EntryError, match="changed since the preview"):
        budget_cycle.apply_formula(loaded, 2026, "Budget", chosen, formula, scope="SC901", expected=2, why=WHY, by="B", at=AT)
    batch = budget_cycle.apply_formula(
        loaded, 2026, "Budget", chosen, formula, scope="Service SC901", expected=3, why=WHY, by="BPE-LEAD", at=AT
    )
    assert batch.lines == 3 and batch.after_total == pytest.approx(seen.after)
    now = rows(loaded, "2026-Budget")
    assert now["EMEA-2026-001"]["mark"] == "Changed" and now["EMEA-2026-001"]["volume"] == pytest.approx(110)
    assert now["EMEA-2026-001"]["unit_cost"] == pytest.approx(9.0)
    assert {c.batch_id for c in BUDGET_CHANGES.find(loaded)} == {batch.id}
    # the same formula again moves the lines again; a formula that changes nothing is refused
    with pytest.raises(EntryError, match="Nothing changes"):
        budget_cycle.apply_formula(
            loaded, 2026, "Budget", chosen[:1], Formula(volume_op="set", volume_value=110), scope="x", expected=1, why=WHY, by="B", at=AT
        )
    assert budget_cycle.batches(loaded, 2026, "Budget")[0].id == batch.id


def test_a_formula_says_what_it_does(loaded):
    chosen = keys(loaded, "2026-Budget", "EMEA-2026-001")
    for wrong, message in (
        (Formula(), "changes nothing"),
        (Formula(volume_op="other"), "Choose what"),
        (Formula(volume_op="multiply"), "0 or more"),
        (Formula(cost_op="discount", cost_value=120), "between 0 and 100"),
    ):
        with pytest.raises(EntryError, match=message):
            budget_cycle.preview(loaded, 2026, "Budget", chosen, wrong)
    with pytest.raises(EntryError, match="who asked"):
        budget_cycle.apply_formula(
            loaded, 2026, "Budget", chosen, Formula(volume_op="set", volume_value=1), scope="", expected=1, why=Why("", ""), by="B", at=AT
        )
    assert Formula(volume_op="set", volume_value=5, cost_op="multiply", cost_value=1.02).said() == "volume = 5, unit cost x 1.02"


def test_a_formula_on_a_declared_budget_goes_in_the_estimate(loaded):
    budget_entries.declare(loaded, 2026, "Budget", on=date(2026, 11, 30), by="BPE-LEAD", at=AT)
    chosen = keys(loaded, "2026-Budget", "EMEA-2026-001", "EMEA-2026-003")
    formula = Formula(volume_op="multiply", volume_value=2)
    seen = budget_cycle.preview(loaded, 2026, "Budget", chosen, formula)
    assert seen.target == (2026, "Estimate")
    budget_cycle.apply_formula(loaded, 2026, "Budget", chosen, formula, scope="All", expected=2, why=WHY, by="BPE-LEAD", at=AT)
    estimate = rows(loaded, "2026-Estimate")
    assert estimate["EMEA-2026-001"]["volume"] == 200 and estimate["EMEA-2026-001"]["mark"] == "Changed"
    assert estimate["EMEA-2026-003"]["volume"] == 40 and estimate["EMEA-2026-003"]["mark"] == "Added"
    assert rows(loaded, "2026-Budget")["EMEA-2026-001"]["volume"] == 100


@pytest.mark.exigence("EX-090")
def test_the_next_year_prepared_then_met_by_its_file(loaded, settings, tmp_path):
    k = keys(loaded, "2026-Estimate", "EMEA-2026-002")[0]
    budget_entries.set_derogation(
        loaded, 2026, "Estimate", k, form="unit", value=8.0, reason="Commitment", validated_by="H", why=WHY, by="B", at=AT
    )
    batch = budget_cycle.prepare_year(loaded, 2026, inflation=2.0, growth={"Storage": 50.0}, why=WHY, by="BPE-LEAD", at=AT)
    assert batch.lines == 3 and batch.kind == "prepare" and batch.scope == "Estimate 2026"
    prepared = rows(loaded, "2027-Budget")
    assert {r["mark"] for r in prepared.values()} == {"Added"}
    assert prepared["EMEA-2026-001"]["volume"] == 100 and prepared["EMEA-2026-001"]["unit_cost"] == pytest.approx(10.2)
    assert prepared["EMEA-2026-004"]["volume"] == 6 and prepared["EMEA-2026-004"]["charge"] == pytest.approx(6 * 510 * 0.75)
    assert prepared["EMEA-2026-002"]["unit_cost"] == 8.0 and prepared["EMEA-2026-002"]["derogation"] == "Derogation"
    assert batch.after_total == pytest.approx(sum(r["charge"] for r in prepared.values()))
    with pytest.raises(EntryError, match="already exists"):
        budget_cycle.prepare_year(loaded, 2026, why=WHY, by="B", at=AT)
    with pytest.raises(EntryError, match="holds no line"):
        budget_cycle.prepare_year(loaded, 2030, why=WHY, by="B", at=AT)
    with pytest.raises(EntryError, match="-100 % or more"):
        budget_cycle.prepare_year(loaded, 2026, inflation=-200, why=WHY, by="B", at=AT)
    # the file of the Budget 2027 comes: it says the same for one line, something else for another
    agrees = make.line("EMEA-2026-001", 2027, "Budget", "SC901 - Fictive workplace", 100, 10.2)
    other = make.line(
        "EMEA-2026-004", 2027, "Budget", "SC902-B - Fictive storage - File", 5, 510.0, discount=0.25, unit="TB", domain="Storage"
    )
    load(loaded, settings, tmp_path / "budget-2027.xlsx", [*BUDGET, *ESTIMATE, agrees, other])
    met = rows(loaded, "2027-Budget")
    assert met["EMEA-2026-001"]["mark"] == "" and met["EMEA-2026-004"]["mark"] == "File differs"
    assert met["EMEA-2026-004"]["volume"] == 6 and met["EMEA-2026-002"]["mark"] == "Added"
    budget_entries.keep_change(loaded, 2027, "Budget", met["EMEA-2026-004"]["key"], by="BPE-LEAD", at=AT)
    assert rows(loaded, "2027-Budget")["EMEA-2026-004"]["mark"] == "Changed"
    assert BUDGET_BATCHES.count(loaded) == 1


@pytest.mark.exigence("EX-091")
def test_an_estimate_kept_as_it_stood(loaded):
    estimate = exercise(loaded, "2026-Estimate")
    with pytest.raises(EntryError, match="taken of an Estimate"):
        budget_cycle.take_snapshot(loaded, 2026, "Budget", [], name="", on=date(2026, 12, 10), by="B", at=AT)
    k = keys(loaded, "2026-Estimate", "EMEA-2026-001")[0]
    budget_entries.change_line(loaded, 2026, "Estimate", k, volume=90, unit_cost=10.0, why=WHY, by="B", at=AT)
    shot = budget_cycle.take_snapshot(
        loaded,
        2026,
        "Estimate",
        grids.budget_rows(loaded, estimate),
        name="Before the committee",
        on=date(2026, 12, 10),
        by="BPE-LEAD",
        at=AT,
    )
    assert shot.lines == 3 and shot.total == pytest.approx(900 + 500 + 1500)
    budget_entries.change_line(loaded, 2026, "Estimate", k, volume=80, unit_cost=10.0, why=WHY, by="B", at=AT)
    kept = exercise(loaded, "2026-Estimate@%d" % shot.id)
    assert kept.label == "Estimate 2026 at 10/12/2026 (Before the committee)"
    old = {r["line"]: r for r in grids.budget_rows(loaded, kept)}
    assert old["EMEA-2026-001"]["charge"] == 900 and old["EMEA-2026-001"]["mark"] == ""
    assert rows(loaded, "2026-Estimate")["EMEA-2026-001"]["charge"] == 800
    compared = grids.compared(grids.budget_rows(loaded, estimate), grids.budget_rows(loaded, kept))
    assert len(compared) == 6  # both sides, paired by the grid
    assert [e.key for e in grids.exercises(loaded)][:3] == ["2026-Budget", "2026-Forecast", "2026-Estimate"]
    assert budget_cycle.snapshots(loaded, 2026, "Estimate")[0].id == shot.id
