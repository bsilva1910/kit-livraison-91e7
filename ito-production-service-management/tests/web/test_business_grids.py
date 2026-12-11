"""Contracts and Budget (ui_web/routes/business.py, lot 3): the grids in cascade once the files are loaded, the views,
the levels added and removed, the filters, two exercises compared."""

from __future__ import annotations

from datetime import datetime

import pytest

from ito_production_service_management.services import business
from tests import business_files as make
from tests.conftest import BPE_LOGIN, sign_in
from tests.web.screens import settled

AT = datetime(2026, 12, 10, 9, 0)


@pytest.fixture
def ready(client, settings, seeded, tmp_path, data_store):
    settled(client, settings, seeded)
    for kind, path in (
        ("services", make.catalogue(tmp_path / "catalogue.xlsx")),
        ("budget", make.budget(tmp_path / "budget.xlsx")),
        ("contracts", make.register(tmp_path / "register.xlsx")),
    ):
        business.load(seeded, settings, kind, path, file_name=path.name, by="BPE-LEAD", at=AT)
    seeded.commit()
    sign_in(client, settings, BPE_LOGIN)
    return client


@pytest.mark.exigence("EX-078", "EX-082")
def test_the_contracts_in_cascade(ready):
    page = ready.get("/contracts")
    assert page.status_code == 200
    assert 'id="contract-grid"' in page.text and "data-tree" in page.text
    assert 'aria-current="true">Status › Beneficiary</a>' in page.text
    assert "SC_ITO_90000_90001" in page.text and "2 versions" in page.text
    assert 'data-key="g0" class="tree-group tree-group-0"' in page.text
    assert 'data-parent="g0" data-folded' in page.text
    assert "2 contracts <a" in page.text
    # a level removed, one added: the address says them in their order
    assert '<a class="datagrid-chip-remove" href="/contracts?by=beneficiary"' in page.text
    assert '<option value="status,beneficiary,provider">Provider entity</option>' in page.text
    flat = ready.get("/contracts?by=")
    assert "nothing, one row after the other" in flat.text and "tree-group" not in flat.text


@pytest.mark.exigence("EX-079")
def test_the_services_of_the_contracts_and_the_filters(ready):
    page = ready.get("/contracts?show=services")
    assert page.status_code == 200
    assert 'aria-current="page">Services of the contracts</a>' in page.text
    assert "Service › Beneficiary" in page.text and "SC902-A" in page.text and "No code" in page.text
    sent = ready.get("/contracts?status=Sent+to+Client&by=status")
    assert "Sent to Client" in sent.text and "SC_ITO_90000_90001" not in sent.text
    assert "Clear filters" in sent.text
    none = ready.get("/contracts?region=APAC")
    assert "No contract meets these filters." in none.text


@pytest.mark.exigence("EX-080", "EX-081")
def test_the_budget_by_exercise_and_two_compared(ready):
    page = ready.get("/budget")
    assert page.status_code == 200
    assert 'id="budget-grid"' in page.text and "Budget lines, Budget 2027" in page.text
    assert 'aria-current="true">Communication</a>' in page.text
    year = ready.get("/budget?ex=2026-Budget&by=service")
    assert "SC901 - Fictive workplace" in year.text and "1,740" in year.text and "Several units" in year.text
    both = ready.get("/budget?ex=2026-Budget&vs=2026-Forecast&by=line")
    assert "Budget lines, Budget 2026 against Forecast 2026" in both.text
    assert "Amount (EUR)" in both.text and "+10.0 %" in both.text
    assert '<th scope="colgroup" colspan="2">Forecast 2026</th>' in both.text
    same = ready.get("/budget?ex=2026-Budget&vs=2026-Budget")
    assert "against" not in same.text.split("<table")[1].split(">")[0]
