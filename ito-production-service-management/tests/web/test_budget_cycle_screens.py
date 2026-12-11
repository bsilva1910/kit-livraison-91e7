"""The cycle of the budget on the Budget screen (lot 5): a group changed by a formula previewed first, the next year
prepared from an Estimate, an Estimate kept as it stood and read only."""

from __future__ import annotations

import html
import re
from datetime import datetime

import pytest

from ito_production_service_management.services import business
from tests import business_files as make
from tests.conftest import BPE_LOGIN, OWNER, csrf_of, sign_in
from tests.web.screens import settled

AT = datetime(2026, 12, 10, 9, 0)
WHY = {"requested_by": "A fictive budget owner", "action": "Volumes confirmed"}
ESTIMATE = [
    make.line("EMEA-2026-001", 2026, "Estimate", "SC901 - Fictive workplace", 100, 10.0),
    make.line("EMEA-2026-004", 2026, "Estimate", "SC902-B - Fictive storage - File", 4, 500.0, unit="TB", domain="Storage"),
]


@pytest.fixture
def ready(client, settings, seeded, tmp_path, data_store):
    settled(client, settings, seeded)
    lines = [line for line in make.LINES if line["year"] == 2026] + ESTIMATE
    business.load(seeded, settings, "services", make.catalogue(tmp_path / "c.xlsx"), file_name="c.xlsx", by="BPE-LEAD", at=AT)
    business.load(seeded, settings, "budget", make.budget(tmp_path / "b.xlsx", lines), file_name="b.xlsx", by="BPE-LEAD", at=AT)
    seeded.commit()
    sign_in(client, settings, BPE_LOGIN)
    return client


def post(client, settings, address, **fields):
    return client.post(address, data={"csrf": csrf_of(settings, BPE_LOGIN), **fields})


def group_link(page: str, label: str) -> str:
    found = re.search(r'href="([^"]*batch=[^"]*)" aria-label="Change the \d+ lines of %s"' % re.escape(label), page)
    assert found, label
    return html.unescape(found.group(1))


@pytest.mark.exigence("EX-089")
def test_a_group_changed_by_a_formula(ready, settings):
    page = ready.get("/budget?ex=2026-Budget&by=service")
    address = group_link(page.text, "SC901 - Fictive workplace")
    window = ready.get(address)
    assert 'id="batch-window"' in window.text and "Change 3 lines" in window.text and "Preview</button>" in window.text
    seen = ready.get(address + "&vol_op=multiply&vol=1.1&cost_op=keep&cost=")
    assert "3 lines change" in seen.text and "Charge of the group: 1,740 EUR, then 1,914 EUR." in seen.text
    assert "Apply to 3 lines" in seen.text and 'data-confirm="3 line(s) will change: volume x 1.1."' in seen.text
    wrong = ready.get(address + "&vol_op=multiply&vol=&cost_op=keep&cost=")
    assert "The value of the formula is a number, 0 or more." in wrong.text
    group = re.search(r"batch=([^&\"]+)", address).group(1)
    fields = {"ex": "2026-Budget", "by": "service", "group": group, "vol_op": "multiply", "vol": "1.1", "cost_op": "keep", "cost": ""}
    refused = post(
        ready,
        settings,
        "/budget/batch",
        **fields,
        expected="3",
        window_param="batch",
        window=group,
        back="/budget?ex=2026-Budget&by=service",
    )
    assert "Say who asked" in refused.text and 'id="batch-window"' in refused.text
    done = post(ready, settings, "/budget/batch", **fields, expected="3", back="/budget?ex=2026-Budget&by=service", **WHY)
    assert "3 line(s) changed: volume x 1.1." in done.text and str(done.url).endswith("/budget?ex=2026-Budget&by=service")
    assert done.text.count(">Changed</span>") == 3
    gone = post(ready, settings, "/budget/batch", **dict(fields, group="g99"), expected="3", back="/budget", **WHY)
    assert "This group is no longer in the grid" in gone.text


@pytest.mark.exigence("EX-090")
def test_the_next_year_prepared_from_the_estimate(ready, settings):
    page = ready.get("/budget?ex=2026-Estimate")
    assert "Prepare Budget 2027" in page.text and "Take a snapshot" in page.text
    assert "Prepare Budget" not in ready.get("/budget?ex=2026-Budget").text
    window = ready.get("/budget?ex=2026-Estimate&prepare=1")
    assert 'id="prepare-window"' in window.text and "Growth of the volumes, Storage (%)" in window.text
    domains = html.unescape(re.search(r'name="domains" value="([^"]*)"', window.text).group(1))
    growth = {"growth_%d" % n: "50" for n, d in enumerate(domains.split("\t")) if d == "Storage"}
    done = post(
        ready,
        settings,
        "/budget/prepare",
        ex="2026-Estimate",
        inflation="2",
        domains=domains,
        back="/budget?ex=2026-Estimate",
        **growth,
        **WHY,
    )
    assert "Budget 2027 prepared from Estimate 2026: 2 line(s)" in done.text
    budget = ready.get("/budget?ex=2027-Budget&by=line")
    assert budget.text.count(">Added</span>") == 2 and "3,060" in budget.text  # 6 TB at 510
    assert "Prepare Budget 2027" not in ready.get("/budget?ex=2026-Estimate").text
    again = post(ready, settings, "/budget/prepare", ex="2026-Estimate", back="/budget?ex=2026-Estimate", **WHY)
    assert "already exists" in again.text
    wrong = post(ready, settings, "/budget/prepare", ex="2026-Budget", back="/budget", **WHY)
    assert "prepared from an Estimate" in wrong.text


@pytest.mark.exigence("EX-091")
def test_an_estimate_kept_as_it_stood(ready, settings):
    done = post(ready, settings, "/budget/snapshot", ex="2026-Estimate", name="Before the committee", back="/budget?ex=2026-Estimate")
    assert "Snapshot of Estimate 2026 taken: 2 line(s)" in done.text
    assert "Estimate 2026 at 29/09/2026 (Before the committee)" in done.text
    kept = ready.get("/budget?ex=2026-Estimate@1&by=line")
    assert "It no longer changes." in kept.text and ">Edit</a>" not in kept.text and "Change 1 lines" not in kept.text
    assert "Take a snapshot" not in kept.text and 'id="line-window"' not in ready.get("/budget?ex=2026-Estimate@1&edit=x").text
    compared = ready.get("/budget?ex=2026-Estimate&vs=2026-Estimate@1")
    assert "Estimate 2026 at 29/09/2026 (Before the committee)</th>" in compared.text
    refused = post(ready, settings, "/budget/snapshot", ex="2026-Budget", back="/budget")
    assert "taken of an Estimate" in refused.text


def test_nobody_else_changes_the_cycle(ready, settings):
    sign_in(ready, settings, OWNER)
    page = ready.get("/budget?ex=2026-Estimate")
    assert "Prepare Budget" not in page.text and "Take a snapshot" not in page.text and "batch=" not in page.text
    assert 'id="batch-window"' not in ready.get("/budget?ex=2026-Estimate&batch=g0").text
    for address in ("/budget/batch", "/budget/prepare", "/budget/snapshot"):
        assert ready.post(address, data={"csrf": csrf_of(settings, OWNER)}).status_code == 403, address
