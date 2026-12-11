"""The recharges received and the invoice of an entity (lot 6): loaded as they are, the invoice of an entity bringing
together the budget of its services and its recharges, the report of the costs."""

from __future__ import annotations

from datetime import datetime

import pytest

from ito_production_service_management.models import RECHARGES
from ito_production_service_management.services import business, grids, invoice
from ito_production_service_management.services.business import LoadError
from ito_production_service_management.services.files import FileError
from tests import business_files as make

AT = datetime(2026, 12, 10, 9, 0)


def load(session, settings, kind, path):
    return business.load(session, settings, kind, path, file_name=path.name, by="BPE-LEAD", at=AT)


@pytest.fixture
def loaded(tmp_path, seeded, settings, data_store):
    load(seeded, settings, "services", make.catalogue(tmp_path / "c.xlsx"))
    load(seeded, settings, "budget", make.budget(tmp_path / "b.xlsx"))
    load(seeded, settings, "recharges", make.recharges(tmp_path / "r.xlsx"))
    seeded.commit()
    return seeded


def exercise(session, key):
    return {e.key: e for e in grids.exercises(session)}[key]


@pytest.mark.exigence("EX-092")
def test_the_recharges_are_loaded_as_they_are(loaded, settings, tmp_path):
    assert RECHARGES.count(loaded) == 4
    assert [r.amount for r in invoice.recharges(loaded, 2026, "Budget")] == [1200.0, 800.0, 500.0]
    tried = business.tried(loaded, settings, "recharges", make.recharges(tmp_path / "t.xlsx"), "t.xlsx")
    assert tried.loadable and tried.parsed.counts["Amount (EUR)"] == 3800.0
    wrong = [
        [2026, "Budget", 90001, "", "", "", "Software", "", "", "a lot"],
        [2026, "Other", 90001, "", "", "", "", "", "", 1],
        [None, "Budget", 1, "", "", "", "", "", "", 1],
    ]
    refused = business.tried(loaded, settings, "recharges", make.recharges(tmp_path / "w.xlsx", wrong), "w.xlsx")
    assert [n.text.split(" (")[0] for n in refused.parsed.refused] == ["Amount", "Category", "Year"]
    with pytest.raises(LoadError, match="3 row\\(s\\) refused"):
        load(loaded, settings, "recharges", make.recharges(tmp_path / "w2.xlsx", wrong))
    unknown = business.tried(
        loaded, settings, "recharges", make.recharges(tmp_path / "u.xlsx", [[2026, "Budget", 12345, "", None, "", "", "", "", 1]]), "u.xlsx"
    )
    assert unknown.loadable and "12345" in unknown.parsed.flagged[0].text
    no_code = business.tried(
        loaded, settings, "recharges", make.recharges(tmp_path / "n.xlsx", [[2026, "Budget", None, "", None, "", "", "", "", 1]]), "n.xlsx"
    )
    assert "No Recipient Regent code" in no_code.parsed.refused[0].text
    with pytest.raises(FileError, match="not a file of recharges"):
        business.tried(loaded, settings, "recharges", make.budget(tmp_path / "b2.xlsx"), "b2.xlsx")


@pytest.mark.exigence("EX-093")
def test_the_invoice_of_an_entity(loaded):
    budget = exercise(loaded, "2026-Budget")
    assert invoice.entities(loaded, budget) == [("90001", "Fictive Entity A"), ("90002", "Fictive Entity B")]
    made = invoice.invoice(loaded, budget, "90001")
    assert made.name == "Fictive Entity A" and not made.centralised
    assert made.services_total == pytest.approx(1000 + 2000 * 0.74 + 3000)
    assert made.recharges_total == 2000.0 and made.total == pytest.approx(made.services_total + 2000)
    rows = invoice.invoice_rows(made)
    assert rows[-1] == ["Total", "", "", "", None, "", round(made.total, 2)] and rows[-2][1] == "Recharge: Fictive laptops"
    b = invoice.invoice(loaded, budget, "90002")
    assert b.services_total == pytest.approx(500 + 240) and b.recharges_total == 500.0
    assert invoice.invoice(loaded, exercise(loaded, "2026-Forecast"), "90001").recharges_total == 1300.0


def test_a_centralised_invoice_is_said_by_country(loaded, settings, tmp_path):
    lines = [*make.LINES, make.line("EMEA-2026-009", 2026, "Budget", "SC901 - Fictive workplace", 10, 10.0, country="Otherland")]
    load(loaded, settings, "budget", make.budget(tmp_path / "b3.xlsx", lines))
    made = invoice.invoice(loaded, exercise(loaded, "2026-Budget"), "90001")
    assert made.centralised and [c.name for c in made.countries] == ["Fictiveland", "Otherland"]
    assert made.countries[1].total == 100


@pytest.mark.exigence("EX-094")
def test_the_report_of_the_costs(loaded):
    lines, total = invoice.costs(loaded, exercise(loaded, "2026-Budget"))
    assert [(c.code, c.lines) for c in lines] == [("90001", 3), ("90002", 2)]
    a = lines[0]
    assert a.initial == pytest.approx(1000 + 2000 + 3000) and a.discount == pytest.approx(520) and a.recharges == 2000
    assert total.total == pytest.approx(sum(c.total for c in lines))
    assert invoice.cost_rows(lines, total)[-1][1] == "Total"
