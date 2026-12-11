"""The Fields screen (lot 11) and the fields filled in the windows of Contracts and Budget, grouped by in their grids."""

from __future__ import annotations

from datetime import datetime
from urllib.parse import quote

import pytest

from ito_production_service_management.services import business
from ito_production_service_management.services import custom_fields as cf
from tests import business_files as make
from tests.conftest import BPE_LOGIN, OWNER, csrf_of, sign_in
from tests.web.screens import flash_error, flash_ok, settled
from tests.web.test_entries_screens import key_on

AT = datetime(2026, 12, 11, 9, 0)
REF = "SC_ITO_90000_90001"  # a contract of the register, its versions together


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


def post(client, settings, address, **fields):
    return client.post(address, data={"csrf": csrf_of(settings, BPE_LOGIN), **fields})


@pytest.mark.exigence("EX-104")
def test_the_fields_kept_by_the_bpe(ready, settings, seeded):
    assert "No field added to the contract yet." in ready.get("/admin/fields").text
    assert 'id="field-window"' in ready.get("/admin/fields?on=budget_line&edit=new").text
    added = post(ready, settings, "/admin/fields/add", on="contract", label="Tier", kind="choice", choices="Gold\nSilver", window="new")
    assert flash_ok(added.text).startswith("Field Tier added") and "Gold, Silver" in added.text
    refused = post(ready, settings, "/admin/fields/add", on="contract", label="tier", kind="text", window="new")
    assert flash_error(refused.text) == "The field tier is already there." and 'id="field-window"' in refused.text
    field = cf.fields(seeded, cf.CONTRACT)[0]
    assert 'value="Gold\nSilver"' not in ready.get("/admin/fields?on=contract&edit=%d" % field.id).text
    assert "Gold\nSilver</textarea>" in ready.get("/admin/fields?on=contract&edit=%d" % field.id).text
    changed = post(ready, settings, "/admin/fields/change", on="contract", field=field.id, label="Service tier", choices="Gold\nSilver")
    assert flash_ok(changed.text) == "Field Service tier changed: its values stay."
    retired = post(ready, settings, "/admin/fields/retire", on="contract", field=field.id)
    assert flash_ok(retired.text).startswith("Field Service tier retired") and "Retired" in retired.text
    assert ready.get("/admin/fields?on=nothing").status_code == 200
    sign_in(ready, settings, OWNER)
    assert ready.get("/admin/fields").status_code == 403


@pytest.mark.exigence("EX-105")
def test_a_contract_and_a_line_filled_and_grouped_by(ready, settings, seeded):
    tier = cf.add(seeded, cf.CONTRACT, "Tier", "choice", "Gold\nSilver", by="BPE-LEAD", at=AT)
    lead = cf.add(seeded, cf.BUDGET_LINE, "Lead", "text", "", by="BPE-LEAD", at=AT)
    seeded.commit()
    grid = ready.get("/contracts").text
    assert 'aria-label="Fields of %s"' % REF in grid and ">Tier<" in grid  # a level to add
    window = ready.get("/contracts?fields=" + REF).text
    assert 'id="fields-window"' in window and 'name="f%d"' % tier.id in window
    assert 'id="fields-window"' not in ready.get("/contracts?fields=unknown").text
    wrong = post(
        ready,
        settings,
        "/contracts/fields",
        contract=REF,
        back="/contracts",
        window_param="fields",
        window=REF,
        **{"f%d" % tier.id: "Bronze"},
    )
    assert flash_error(wrong.text) == "Tier is one of Gold, Silver." and 'id="fields-window"' in wrong.text
    done = post(ready, settings, "/contracts/fields", contract=REF, back="/contracts", **{"f%d" % tier.id: "Gold"})
    assert flash_ok(done.text) == "1 field(s) of %s filled." % REF
    assert "Gold" in ready.get("/contracts?by=f%d" % tier.id).text
    page = ready.get("/budget?ex=2026-Budget&by=service").text
    key = key_on(page, "EMEA-2026-001")
    line = ready.get("/budget?ex=2026-Budget&by=service&edit=" + quote(key)).text
    assert ">Fields</h3>" in line and 'name="f%d"' % lead.id in line
    back = "/budget?ex=2026-Budget&by=service"
    done = post(ready, settings, "/budget/fields", ex="2026-Budget", key=key, back=back, **{"f%d" % lead.id: "Fictive lead"})
    assert flash_ok(done.text) == "1 field(s) of the line filled."
    assert "Fictive lead" in ready.get("/budget?ex=2026-Budget&by=f%d" % lead.id).text
    none = post(ready, settings, "/budget/fields", ex="2026-Budget", key="", back=back, **{"f%d" % lead.id: "x"})
    assert flash_error(none.text) == "This line or this contract is unknown."
