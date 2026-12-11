"""The Catalogue screen (lot 9): the services read by everyone, the window of a service for the BPE (add, change, retire,
keep or drop what the file contradicts) and the export for the portal."""

from __future__ import annotations

import io
from datetime import datetime

import pytest
from openpyxl import load_workbook

from ito_production_service_management.services import business, catalogue
from tests import business_files as make
from tests.conftest import BPE_LOGIN, OWNER, sign_in
from tests.web.screens import flash_error, flash_ok, page, post, settled

AT = datetime(2026, 12, 11, 9, 0)
WHY = {"requested_by": "Fictive requester", "action": "Catalogue review"}


@pytest.fixture
def ready(client, settings, seeded, tmp_path, data_store):
    settled(client, settings, seeded)
    business.load(seeded, settings, "services", make.catalogue(tmp_path / "c.xlsx"), file_name="c.xlsx", by="BPE-LEAD", at=AT)
    seeded.commit()
    return client


def fields(code="", **changed):
    said = {
        "name": "Fictive workplace",
        "status": "Active",
        "published": "Yes",
        "domain": "Fictive domain",
        "regions": "EMEA, AMER",
        "owner_name": "Thomas BERNARD",
        "owner_email": "thomas.bernard@example.invalid",
        "criticality": "Critical",
        "personal_data_role": "Processor",
        "allocation_key": "Unit Rate: Amount of users",
        "url": "https://catalogue.example.invalid/sheet/1",
        "description": "Available when the provider is located in the region of: #EMEA\nA fictive service; with a semicolon.",
    }
    return dict(said, code=code, **WHY, **changed)


@pytest.mark.exigence("EX-101")
def test_the_catalogue_read_and_kept_by_the_bpe(ready, settings, seeded):
    text = page(ready, settings, OWNER, "/catalogue")
    assert "SC901 - Fictive workplace" in text and "Add a service" not in text and "Export for the portal" not in text
    assert ready.get("/catalogue?edit=SC901").text.count('id="service-window"') == 0  # a reader opens no window
    assert "SC903" not in page(ready, settings, OWNER, "/catalogue?status=Active")
    assert "SC902-B" in page(ready, settings, OWNER, "/catalogue?q=file") and "SC901 -" not in ready.get("/catalogue?q=file").text
    text = page(ready, settings, BPE_LOGIN, "/catalogue?edit=new")
    assert 'id="service-window"' in text and "New service" in text
    added = post(ready, settings, BPE_LOGIN, "/catalogue/new", back="/catalogue", window="new", **fields("SC904", name="Fictive backup"))
    assert flash_ok(added.text) == "Service SC904 added to the catalogue." and "Added" in added.text
    refused = post(ready, settings, BPE_LOGIN, "/catalogue/new", back="/catalogue", window="new", **fields("SC904", name="Again"))
    assert flash_error(refused.text) == "The service SC904 is already in the catalogue." and 'id="service-window"' in refused.text
    changed = post(ready, settings, BPE_LOGIN, "/catalogue/edit", back="/catalogue", window="SC901", **fields("SC901", domain="Other"))
    assert flash_ok(changed.text) == "1 field(s) of SC901 changed."
    assert "Changed" in page(ready, settings, BPE_LOGIN, "/catalogue?state=changed")
    window = page(ready, settings, BPE_LOGIN, "/catalogue?edit=SC901")
    assert "Domain: Fictive domain → Other" in window and "Retire the service" in window
    retired = post(
        ready,
        settings,
        BPE_LOGIN,
        "/catalogue/edit",
        back="/catalogue",
        window="SC904",
        retire="1",
        **fields("SC904", name="Fictive backup"),
    )
    assert flash_ok(retired.text).startswith("Service SC904 retired")
    assert catalogue.services(seeded)["SC904"].status == "Retired"
    assert page(ready, settings, BPE_LOGIN, "/catalogue?edit=SC999").count('id="service-window"') == 0


@pytest.mark.exigence("EX-101")
def test_what_the_file_contradicts_kept_or_dropped(ready, settings, seeded, tmp_path):
    post(ready, settings, BPE_LOGIN, "/catalogue/edit", back="/catalogue", window="SC901", **fields("SC901", domain="Other"))
    post(ready, settings, BPE_LOGIN, "/catalogue/edit", back="/catalogue", window="SC902-A",
         **fields("SC902-A", name="Fictive storage - Block", domain="Other"))  # fmt: skip
    again = [make.service(s["catalogue_name"].split(" - ")[0], "x", domain="Renamed") for s in make.SERVICES]
    business.load(seeded, settings, "services", make.catalogue(tmp_path / "c2.xlsx", again), file_name="c2.xlsx", by="BPE-LEAD", at=AT)
    seeded.commit()
    assert "File differs" in page(ready, settings, BPE_LOGIN, "/catalogue?state=differs")
    assert "now says something else of Domain" in page(ready, settings, BPE_LOGIN, "/catalogue?edit=SC901")
    kept = post(ready, settings, BPE_LOGIN, "/catalogue/keep", back="/catalogue", window="SC901", code="SC901")
    assert flash_ok(kept.text) == "The changes of SC901 are kept over the file loaded."
    dropped = post(ready, settings, BPE_LOGIN, "/catalogue/drop", back="/catalogue", window="SC902-A", code="SC902-A")
    assert flash_ok(dropped.text).startswith("SC902-A says what the file says again")
    again = post(ready, settings, BPE_LOGIN, "/catalogue/drop", back="/catalogue", window="SC902-A", code="SC902-A")
    assert flash_error(again.text) == "There is no change of SC902-A to drop."


@pytest.mark.exigence("EX-102")
def test_the_export_for_the_portal(ready, settings):
    sign_in(ready, settings, OWNER)
    assert ready.get("/catalogue/export").status_code == 403
    sign_in(ready, settings, BPE_LOGIN)
    sheet = ready.get("/catalogue/export")
    assert sheet.status_code == 200 and 'filename="catalogue-portal.xlsx"' in sheet.headers["content-disposition"]
    rows = list(load_workbook(io.BytesIO(sheet.content)).active.iter_rows(values_only=True))
    assert rows[0] == catalogue.PORTAL_HEADERS and [r[6] for r in rows[1:]] == [
        "SC901 - Fictive workplace",
        "SC902-A - Fictive storage - Block",
        "SC902-B - Fictive storage - File",
    ]


def test_nothing_loaded_yet(client, settings, seeded):
    settled(client, settings, seeded)
    assert "The catalogue is empty" in page(client, settings, BPE_LOGIN, "/catalogue")
