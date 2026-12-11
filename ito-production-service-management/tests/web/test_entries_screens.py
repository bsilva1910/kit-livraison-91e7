"""The entries on Contracts and Budget (ui_web/routes/entries.py, lot 4): the windows of the BPE, back to the grid as
it was with what was done, or to the window with why not; nobody else enters anything."""

from __future__ import annotations

from datetime import datetime
from urllib.parse import quote

import pytest

from ito_production_service_management.models import TOOL_CONTRACTS
from ito_production_service_management.services import business
from tests import business_files as make
from tests.conftest import BPE_LOGIN, OWNER, csrf_of, sign_in
from tests.web.screens import settled

AT = datetime(2026, 12, 10, 9, 0)
WHY = {"requested_by": "A fictive budget owner", "action": "Volume confirmed", "mail_link": "https://mail.example.invalid/1"}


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


def key_on(page: str, line_id: str) -> str:
    """The key of a line, from the address of its Edit."""
    import html
    from urllib.parse import parse_qs, urlsplit

    for href in __import__("re").findall(r'href="([^"]*edit=[^"]*)"', page):
        found = parse_qs(urlsplit(html.unescape(href)).query)["edit"][0]
        if found.startswith(line_id + "\t"):
            return found
    raise AssertionError(line_id)


def post(client, settings, address, **fields):
    return client.post(address, data={"csrf": csrf_of(settings, BPE_LOGIN), **fields})


@pytest.mark.exigence("EX-083", "EX-070")
def test_a_line_changed_from_its_window(ready, settings):
    page = ready.get("/budget?ex=2026-Budget&by=service")
    assert page.text.count(">Edit</a>") == 5
    k = key_on(page.text, "EMEA-2026-001")
    window = ready.get("/budget?ex=2026-Budget&by=service&edit=" + quote(k))
    assert 'id="line-window"' in window.text and "data-open-on-load" in window.text and "Change the line" in window.text
    back = "/budget?ex=2026-Budget&by=service"
    refused = post(ready, settings, "/budget/line", ex="2026-Budget", key=k, volume="120", unit_cost="10", back=back, window=k)
    assert refused.status_code == 200 and "Say who asked for this change" in refused.text and 'id="line-window"' in refused.text
    done = post(ready, settings, "/budget/line", ex="2026-Budget", key=k, volume="120", unit_cost="10", back=back, window=k, **WHY)
    assert done.status_code == 200 and "Line changed: it stays so over the next loads" in done.text
    assert str(done.url).endswith(back) and ">Changed</span>" in done.text
    history = ready.get(back + "&edit=" + quote(k))
    assert "Asked by A fictive budget owner" in history.text and "The mail" in history.text


@pytest.mark.exigence("EX-084", "EX-085")
def test_a_declared_budget_and_a_derogation(ready, settings):
    page = ready.get("/budget?ex=2026-Budget")
    assert "Budget 2026 is not declared yet" in page.text and "Declare Budget 2026" in page.text
    k = key_on(ready.get("/budget?ex=2026-Budget&by=line").text, "EMEA-2026-002")
    set_ = post(
        ready, settings, "/budget/derogation", ex="2026-Budget", key=k, step="set", form="unit", value="8,00",
        reason="Volume commitment", validated_by="A fictive head", back="/budget?ex=2026-Budget", **WHY,
    )  # fmt: skip
    assert "Derogation set." in set_.text
    window = ready.get("/budget?ex=2026-Budget&edit=" + quote(k))
    assert "Other unit price 8.00. Reason: Volume commitment" in window.text and "Propose the standard price" in window.text
    declared = post(ready, settings, "/budget/declare", ex="2026-Budget", declared_on="2026-11-30", back="/budget?ex=2026-Budget")
    assert "Budget 2026 declared" in declared.text and "Declared on 30/11/2026" in declared.text
    frozen = ready.get("/budget?ex=2026-Budget&edit=" + quote(k))
    assert "Correct in the Estimate 2026" in frozen.text and 'name="to" value="estimate"' in frozen.text
    corrected = post(
        ready,
        settings,
        "/budget/line",
        ex="2026-Budget",
        key=k,
        to="estimate",
        volume="40",
        unit_cost="10",
        back="/budget?ex=2026-Budget",
        **WHY,
    )
    assert "Line corrected in the Estimate 2026." in corrected.text
    assert "Estimate 2026" in ready.get("/budget").text


@pytest.mark.exigence("EX-086", "EX-087", "EX-088")
def test_a_contract_created_completed_and_its_services(ready, settings):
    page = ready.get("/contracts")
    assert 'href="/contracts?edit=new">New contract</a>' in page.text
    new = ready.get("/contracts?edit=new")
    assert 'id="contract-window"' in new.text and "Create the draft" in new.text and "Fictive Entity B (90002)" in new.text
    made = post(ready, settings, "/contracts/new", reference="SC_ITO_90000_90002_NEW_V01", back="/contracts")
    assert "Contract SC_ITO_90000_90002_NEW created as a draft." in made.text and "Entered in the tool" in made.text
    contract = TOOL_CONTRACTS.find(ready.app.state.ctx.database)[0]
    window = ready.get("/contracts?edit=%d" % contract.id)
    assert "To validate it, fill Request type" in window.text and "Validate the contract" in window.text
    refused = post(ready, settings, "/contracts/validate", contract=str(contract.id), back="/contracts", window=str(contract.id))
    assert "Fill Request type" in refused.text and 'id="contract-window"' in refused.text
    fields = {"reference": contract.reference, "request_type": "New contract", "beneficiary_code": "90002", "provider_code": "90000"}
    changed = post(ready, settings, "/contracts/edit", contract=str(contract.id), back="/contracts", **fields, **WHY)
    assert "3 field(s) changed." in changed.text
    validated = post(ready, settings, "/contracts/validate", contract=str(contract.id), back="/contracts")
    assert "Contract SC_ITO_90000_90002_NEW validated." in validated.text
    added = post(
        ready,
        settings,
        "/contracts/service",
        contract=str(contract.id),
        service_code="SC901",
        criticality="Critical",
        valid_from="2026-01-01",
        back="/contracts",
    )
    assert "SC901 subscribed from 01/01/2026." in added.text
    on = ready.get("/contracts?edit=%d&on=2025-06-01" % contract.id)
    assert "On 01/06/2025" in on.text and ">Subscribed<" not in on.text
    assert ">Subscribed<" in ready.get("/contracts?edit=%d" % contract.id).text


def test_the_first_contract_before_any_register(client, settings, seeded):
    settled(client, settings, seeded)
    sign_in(client, settings, BPE_LOGIN)
    assert 'href="/contracts?edit=new">New contract</a>' in client.get("/contracts").text
    assert 'id="contract-window"' in client.get("/contracts?edit=new").text


def test_a_form_goes_back_to_its_own_grid_only(ready, settings):
    done = post(ready, settings, "/budget/declare", ex="2026-Budget", back="https://elsewhere.example.invalid/budget")
    assert done.status_code == 200 and str(done.url).endswith("/budget")
    unknown = post(ready, settings, "/budget/declare", ex="2026-Nothing", back="/budget")
    assert "This exercise is unknown." in unknown.text


def test_nobody_but_the_bpe_enters_anything(ready, settings):
    sign_in(ready, settings, OWNER)
    page = ready.get("/budget?ex=2026-Budget")
    assert ">Edit</a>" not in page.text and "Declare" not in page.text and "line-window" not in ready.get("/budget?edit=x").text
    assert "New contract" not in ready.get("/contracts").text
    for address in ("/budget/line", "/budget/declare", "/budget/derogation", "/contracts/new", "/contracts/service"):
        answer = ready.post(address, data={"csrf": csrf_of(settings, OWNER)})
        assert answer.status_code == 403, address
