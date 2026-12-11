"""The Invoice and Costs tabs of Budget (lot 6): the invoice of an entity and its Excel file, the report of the costs
for the BPE and the CTO Office only."""

from __future__ import annotations

import io
from datetime import datetime

import pytest
from openpyxl import load_workbook

from ito_production_service_management.services import business
from tests import business_files as make
from tests.conftest import BPE_LOGIN, OWNER, sign_in
from tests.web.screens import settled

AT = datetime(2026, 12, 10, 9, 0)


@pytest.fixture
def ready(client, settings, seeded, tmp_path, data_store):
    settled(client, settings, seeded)
    for kind, path in (
        ("services", make.catalogue(tmp_path / "c.xlsx")),
        ("budget", make.budget(tmp_path / "b.xlsx")),
        ("recharges", make.recharges(tmp_path / "r.xlsx")),
    ):
        business.load(seeded, settings, kind, path, file_name=path.name, by="BPE-LEAD", at=AT)
    seeded.commit()
    sign_in(client, settings, BPE_LOGIN)
    return client


@pytest.mark.exigence("EX-093")
def test_the_invoice_of_an_entity(ready):
    lines = ready.get("/budget?ex=2026-Budget")
    assert 'href="/budget/invoice?ex=2026-Budget"' in lines.text and 'href="/budget/costs?ex=2026-Budget"' in lines.text
    page = ready.get("/budget/invoice?ex=2026-Budget")
    assert "Choose the entity invoiced: 2 in Budget 2026." in page.text and "Fictive Entity A (90001)" in page.text
    shown = ready.get("/budget/invoice?ex=2026-Budget&entity=90001")
    assert "Recharge: Fictive office suite" in shown.text and "Recharges received" in shown.text and "Total invoiced" in shown.text
    assert ready.get("/budget/invoice?ex=2026-Budget&entity=99999").text.count("Total invoiced") == 0
    sheet = ready.get("/budget/invoice/export?ex=2026-Budget&entity=90001")
    assert sheet.status_code == 200 and 'filename="invoice-90001-2026-Budget.xlsx"' in sheet.headers["content-disposition"]
    rows = list(load_workbook(io.BytesIO(sheet.content)).active.iter_rows(values_only=True))
    assert rows[0][0] == "Country" and rows[-1][0] == "Total"
    assert ready.get("/budget/invoice/export?ex=2026-Budget&entity=99999").status_code == 404


@pytest.mark.exigence("EX-094")
def test_the_costs_for_the_bpe_and_the_cto_office(ready, settings):
    page = ready.get("/budget/costs?ex=2026-Budget")
    assert "Fictive Entity A" in page.text and "Recharges (EUR)" in page.text and "2,000" in page.text
    sheet = ready.get("/budget/costs/export?ex=2026-Budget")
    assert list(load_workbook(io.BytesIO(sheet.content)).active.iter_rows(values_only=True))[-1][1] == "Total"
    sign_in(ready, settings, OWNER)
    assert 'href="/budget/costs' not in ready.get("/budget/invoice").text
    assert ready.get("/budget/costs").status_code == 403 and ready.get("/budget/costs/export").status_code == 403


def test_nothing_loaded_yet(client, settings, seeded):
    settled(client, settings, seeded)
    sign_in(client, settings, BPE_LOGIN)
    assert "No budget file is loaded yet" in client.get("/budget/invoice").text
    assert "No budget file is loaded yet" in client.get("/budget/costs").text
    assert client.get("/budget/costs/export").status_code == 404
