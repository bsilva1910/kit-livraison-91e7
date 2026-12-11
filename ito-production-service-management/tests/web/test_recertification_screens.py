"""The Recertification tab of Catalogue (lot 12): the BPE opens, follows and closes; a Service Owner answers."""

from __future__ import annotations

from datetime import datetime

import pytest

from ito_production_service_management.services import business
from tests import business_files as make
from tests.conftest import BPE_LOGIN, OWNER, csrf_of, sign_in
from tests.web.screens import flash_error, flash_ok, settled

AT = datetime(2026, 12, 11, 9, 0)
PAGE = "/catalogue/recertification"


@pytest.fixture
def ready(client, settings, seeded, tmp_path, data_store):
    settled(client, settings, seeded)
    business.load(seeded, settings, "services", make.catalogue(tmp_path / "c.xlsx"), file_name="c.xlsx", by="BPE-LEAD", at=AT)
    seeded.commit()
    return client


def post(client, settings, who, address, **fields):
    sign_in(client, settings, who)
    return client.post(address, data={"csrf": csrf_of(settings, who), "back": PAGE, **fields})


@pytest.mark.exigence("EX-106", "EX-107")
def test_a_recertification_from_the_screen(ready, settings):
    sign_in(ready, settings, OWNER)
    text = ready.get(PAGE).text
    assert "No recertification open" in text and "Open the recertification" not in text and 'aria-current="page">Recertification' in text
    sign_in(ready, settings, BPE_LOGIN)
    assert "Open the recertification" in ready.get(PAGE).text
    refused = post(ready, settings, BPE_LOGIN, PAGE + "/open", name="R", due_on="31/01/2027")
    assert flash_error(refused.text) == "Write the day as YYYY-MM-DD."
    opened = post(ready, settings, BPE_LOGIN, PAGE + "/open", name="Recertification 2027", due_on="2027-01-31")
    assert flash_ok(opened.text).startswith("Recertification Recertification 2027 opened on 3 services")
    assert "No Service Owner on People" in opened.text and ">Answer</a>" not in opened.text  # the BPE follows, never answers
    sign_in(ready, settings, OWNER)
    mine = ready.get(PAGE).text
    assert "SC901 -" in mine and "SC902-A -" not in mine and "Close the recertification" not in mine
    window = ready.get(PAGE + "?answer=SC902-B").text
    assert 'id="answer-window"' in window and "Confirm the service" in window
    assert 'id="answer-window"' not in ready.get(PAGE + "?answer=SC902-A").text
    wrong = post(
        ready, settings, OWNER, PAGE + "/answer", campaign="1", code="SC902-B", answer="corrected", window_param="answer", window="SC902-B"
    )
    assert flash_error(wrong.text) == "Say what is to be corrected." and 'id="answer-window"' in wrong.text
    done = post(ready, settings, OWNER, PAGE + "/answer", campaign="1", code="SC902-B", answer="corrected", note="Its domain changed.")
    assert flash_ok(done.text) == "SC902-B sent back with its correction." and "Its domain changed." in done.text
    done = post(ready, settings, OWNER, PAGE + "/answer", campaign="1", code="SC901", answer="confirmed")
    assert flash_ok(done.text) == "SC901 confirmed."
    assert "SC901 -" not in ready.get(PAGE + "?state=corrected").text
    assert ready.post(PAGE + "/close", data={"csrf": csrf_of(settings, OWNER), "campaign": "1"}).status_code == 403
    sign_in(ready, settings, BPE_LOGIN)
    assert "Correction asked (1)" in ready.get(PAGE).text
    closed = post(ready, settings, BPE_LOGIN, PAGE + "/close", campaign="1")
    assert flash_ok(closed.text) == "Recertification Recertification 2027 closed: its answers stay."
    assert "No recertification open" in closed.text and "Recertifications closed" in closed.text
    assert 'aria-current="page">Services' in ready.get("/catalogue").text
