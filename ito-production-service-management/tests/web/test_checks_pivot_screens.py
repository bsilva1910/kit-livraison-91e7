"""The Checks, Pivot and Reports tabs of Budget (lot 7)."""

from __future__ import annotations

import io
from datetime import datetime

import pytest
from openpyxl import load_workbook

from ito_production_service_management.models import PREFS
from ito_production_service_management.services import business, checks, grids
from tests import business_files as make
from tests.conftest import BPE_LOGIN, OWNER, csrf_of, sign_in
from tests.services.test_checks_pivot import LINES
from tests.web.screens import settled

AT = datetime(2026, 12, 10, 9, 0)


@pytest.fixture
def ready(client, settings, seeded, tmp_path, data_store):
    settled(client, settings, seeded)
    for kind, path in (("services", make.catalogue(tmp_path / "c.xlsx")), ("budget", make.budget(tmp_path / "b.xlsx", LINES))):
        business.load(seeded, settings, kind, path, file_name=path.name, by="BPE-LEAD", at=AT)
    seeded.commit()
    sign_in(client, settings, BPE_LOGIN)
    return client


def rows_of(response):
    return list(load_workbook(io.BytesIO(response.content)).active.iter_rows(values_only=True))


@pytest.mark.exigence("EX-097")
def test_the_checks_marked_looked_at(ready, seeded, settings):
    page = ready.get("/budget/checks?ex=2026-Budget")
    assert "Line without volume (1)" in page.text and "alerts to look at" in page.text
    only = ready.get("/budget/checks?ex=2026-Budget&rule=no_volume")
    assert "EMEA-2026-007" in only.text and "EMEA-2026-003" not in only.text
    key = next(a.key for a in checks.run(seeded, {e.key: e for e in grids.exercises(seeded)}["2026-Budget"]) if a.rule == "no_volume")
    back = "/budget/checks?ex=2026-Budget&rule=no_volume"
    form = {"csrf": csrf_of(settings, BPE_LOGIN), "back": back, "ex": "2026-Budget", "rule": "no_volume", "key": key}
    refused = ready.post("/budget/checks/look", data={**form, "note": " "}, follow_redirects=True)
    assert "Say what was looked at." in refused.text
    done = ready.post("/budget/checks/look", data={**form, "note": "Volume in January"}, follow_redirects=True)
    assert "Alert looked at" in done.text and "No alert to look at" in done.text
    assert "Volume in January" in ready.get(back + "&show=all").text
    assert ready.post("/budget/checks/look", data={**form, "ex": "nothing", "note": "x"}, follow_redirects=True).status_code == 200


def test_the_checks_are_for_the_bpe(ready, settings):
    sign_in(ready, settings, OWNER)
    assert ready.get("/budget/checks").status_code == 403
    assert 'href="/budget/checks' not in ready.get("/budget/pivot").text


@pytest.mark.exigence("EX-095")
def test_a_pivot_kept_by_its_person(ready, seeded, settings):
    page = ready.get("/budget/pivot?ex=2026-Budget&rows=service&cols=country&measure=charge")
    assert "Rows: Service" in page.text and "Keep this pivot" in page.text and ">Total<" in page.text
    sheet = ready.get("/budget/pivot/export?ex=2026-Budget&rows=service&cols=country&measure=volume")
    assert rows_of(sheet)[0][0] == "Service" and rows_of(sheet)[-1][0] == "Total"
    form = {
        "csrf": csrf_of(settings, BPE_LOGIN),
        "back": "/budget/pivot?ex=2026-Budget",
        "query": "rows=service&cols=country&measure=charge",
    }
    assert "Give the pivot a name" in ready.post("/budget/pivot/keep", data={**form, "name": " "}, follow_redirects=True).text
    kept = ready.post("/budget/pivot/keep", data={**form, "name": "By service"}, follow_redirects=True)
    assert "Pivot kept as By service." in kept.text and ">By service</a>" in kept.text
    assert [p.value for p in PREFS.find(seeded, "page = %s", ["pivot:By service"])] == ["rows=service&cols=country&measure=charge"]
    gone = ready.post("/budget/pivot/keep", data={**form, "name": "By service", "forget": "1"}, follow_redirects=True)
    assert "Pivot By service forgotten." in gone.text and PREFS.count(seeded, "page LIKE %s", ["pivot:%"]) == 0
    same = ready.get("/budget/pivot?ex=2026-Budget&rows=service&cols=service&measure=initial")
    assert "No columns" in same.text


def test_a_beneficiary_has_no_initial_charge_in_the_pivot(ready, settings):
    sign_in(ready, settings, OWNER)  # a service owner reads the prices of its services (lot 8)
    assert "Initial charge (EUR)</option>" in ready.get("/budget/pivot?ex=2026-Budget&measure=initial").text
    sign_in(ready, settings, "BEN-ENTITY")
    page = ready.get("/budget/pivot?ex=2026-Budget&measure=initial")
    assert "Initial charge (EUR)" not in page.text and "Charge (EUR)" in page.text


@pytest.mark.exigence("EX-096")
def test_the_standard_reports(ready):
    for code in ("entity", "service", "domain", "volumes"):
        page = ready.get("/budget/reports?ex=2026-Budget&report=" + code)
        assert page.status_code == 200 and "Budget 2026" in page.text
        assert rows_of(ready.get("/budget/reports/export?ex=2026-Budget&report=" + code))[-1][0] == "Total"
    year = ready.get("/budget/reports?ex=2026-Budget&report=year")
    assert "Year on year by entity invoiced" in year.text and "Budget 2025" in year.text
    assert rows_of(ready.get("/budget/reports/export?ex=2026-Budget&report=year"))[0][1] == "Budget 2026"
    assert "is not loaded: nothing to compare with" in ready.get("/budget/reports?ex=2025-Budget&report=year").text
    assert ready.get("/budget/reports?ex=2026-Budget&report=nothing").status_code == 200
    assert ready.get("/budget/reports/export?ex=2026-Budget&report=nothing").status_code == 404


def test_nothing_loaded_yet(client, settings, seeded):
    settled(client, settings, seeded)
    sign_in(client, settings, BPE_LOGIN)
    for page in ("checks", "pivot", "reports"):
        assert "No budget file is loaded yet" in client.get("/budget/" + page).text
    assert client.get("/budget/pivot/export").status_code == 404 and client.get("/budget/reports/export").status_code == 404
