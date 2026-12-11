"""The checks of an exercise, the pivot and the standard reports (lot 7)."""

from __future__ import annotations

from datetime import datetime

import pytest

from ito_production_service_management.models import CHECK_REVIEWS
from ito_production_service_management.services import business, checks, grids, pivot
from ito_production_service_management.services.budget_entries import EntryError
from tests import business_files as make

AT = datetime(2026, 12, 10, 9, 0)
LINES = [
    *make.LINES,
    make.line("EMEA-2025-001", 2025, "Budget", "SC901 - Fictive workplace", 100, 5.0),  # 2026-001 doubles it
    make.line("EMEA-2026-007", 2026, "Budget", "SC901 - Fictive workplace", 0, 10.0, recipient_code=90009),  # no volume, unknown
    make.line("EMEA-2026-008", 2026, "Budget", "SC902-B - Fictive storage - File", 1, 500.0, unit="TB"),
    make.line("EMEA-2026-008", 2026, "Budget", "SC902-B - Fictive storage - File", 1, 500.0, unit="TB"),  # twice
]


@pytest.fixture
def loaded(tmp_path, seeded, settings, data_store):
    for kind, path in (("services", make.catalogue(tmp_path / "c.xlsx")), ("budget", make.budget(tmp_path / "b.xlsx", LINES))):
        business.load(seeded, settings, kind, path, file_name=path.name, by="BPE-LEAD", at=AT)
    seeded.commit()
    return seeded


def exercise(session, key):
    return {e.key: e for e in grids.exercises(session)}[key]


@pytest.mark.exigence("EX-097")
def test_the_checks_of_an_exercise(loaded):
    budget = exercise(loaded, "2026-Budget")
    alerts = checks.run(loaded, budget)
    by = {(a.rule, a.line) for a in alerts}
    jumps = [a for a in alerts if a.rule == "jump"]  # the four workplace lines of the same group, against the one of 2025
    assert [(a.line, a.said) for a in jumps] == [("EMEA-2026-001", "1,740 EUR (with 3 lines alike), +248 % on Budget 2025 (500 EUR).")]
    assert ("no_volume", "EMEA-2026-007") in by
    assert ("off_standard", "EMEA-2026-003") in by and ("off_standard", "EMEA-2026-001") not in by
    said = {a.line: a.said for a in alerts if a.rule == "off_standard"}
    assert said["EMEA-2026-003"] == "Unit cost 12, the standard is 10, and no derogation validated in the tool."
    assert said["EMEA-2026-004"] == "Discount of 26 %, and no derogation validated in the tool."
    assert ("unknown_entity", "EMEA-2026-007") in by
    assert [a.line for a in alerts if a.rule == "duplicate"] == ["EMEA-2026-008", "EMEA-2026-008"]
    assert checks.run(loaded, exercise(loaded, "2025-Budget")) == [] or all(
        a.rule != "jump" for a in checks.run(loaded, exercise(loaded, "2025-Budget"))
    )
    seen = next(a for a in alerts if a.rule == "no_volume")
    with pytest.raises(EntryError, match="Say what"):
        checks.look(loaded, budget, "no_volume", seen.key, note=" ", by="BPE-LEAD", at=AT)
    with pytest.raises(EntryError, match="no longer raised"):
        checks.look(loaded, budget, "no_volume", "nothing", note="x", by="BPE-LEAD", at=AT)
    checks.look(loaded, budget, "no_volume", seen.key, note="Volume to come in January", by="BPE-LEAD", at=AT)
    again = next(a for a in checks.run(loaded, budget) if a.rule == "no_volume")
    assert again.seen and again.review.note == "Volume to come in January" and CHECK_REVIEWS.count(loaded) == 1
    again.review.said = "something else"  # the line changed: the alert counts again
    assert not again.seen


def test_no_check_on_a_snapshot_and_no_legend(loaded, tmp_path, settings):
    snapshot = grids.Exercise(2026, "Budget", 0, snapshot=1, name="x")
    with pytest.raises(EntryError, match="read only"):
        checks.look(loaded, snapshot, "no_volume", "k", note="x", by="BPE-LEAD", at=AT)
    business.load(
        loaded, settings, "budget", make.budget(tmp_path / "n.xlsx", LINES, legend=None), file_name="n.xlsx", by="BPE-LEAD", at=AT
    )
    assert all(a.rule != "unknown_entity" for a in checks.run(loaded, exercise(loaded, "2026-Budget")))


@pytest.mark.exigence("EX-095")
def test_a_pivot_of_the_lines(loaded):
    rows = grids.budget_rows(loaded, exercise(loaded, "2026-Budget"))
    recipient, service = pivot.dim_of("recipient"), pivot.dim_of("service")
    made = pivot.pivot(rows, recipient, service, "charge")
    assert made.total == pytest.approx(sum(r["charge"] for r in rows))
    assert sum(made.row_totals.values()) == pytest.approx(made.total) and sum(made.col_totals.values()) == pytest.approx(made.total)
    headers, lines = pivot.table(made)
    assert headers[0] == "Invoice recipient" and headers[-1] == "Total" and lines[-1][0] == "Total"
    counted = pivot.pivot(rows, service, None, "lines")
    assert sum(counted.row_totals.values()) == len(rows)
    assert pivot.table(counted)[0] == ["Service", "Lines"]
    assert pivot.pivot(rows, service, None, "unknown").measure == "charge"
    assert made.cell("nobody", "nothing") is None


@pytest.mark.exigence("EX-096")
def test_the_standard_reports(loaded):
    rows = grids.budget_rows(loaded, exercise(loaded, "2026-Budget"))
    assert [pivot.report(rows, code)[0] for code, *_ in pivot.REPORTS] == [label for _, label, *_ in pivot.REPORTS]
    assert pivot.report(rows, "nothing") is None
    before = grids.budget_rows(loaded, exercise(loaded, "2025-Budget"))
    years = pivot.year_on_year(rows, before, pivot.dim_of("service"))
    a = next(y for y in years if y.before)
    assert a.difference == pytest.approx(a.now - a.before) and a.change == pytest.approx(a.now / a.before - 1)
    assert next(y for y in years if not y.before).change is None
