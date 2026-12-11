"""The survey of the month of IA Project Hub, offered here (bnp-shared 0.36.0 and kit 0.22.0, 03/12/2026): the hub is asked
from server to server, the person is the one the server knows, nothing shows without the hub or the monitoring token."""

from __future__ import annotations

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from bnp_shared import survey
from bnp_shared.auth import session_value
from ito_production_service_management.ui_web.app import create_app
from tests.conftest import BPE_LOGIN

TOKEN = "m" * 32
OPEN = {"open": True, "questions": [{"key": "overall", "label": "Happy?"}], "stars": 5, "word_max": 500}
META = '<meta name="bnp-ui-survey" content="%s/survey">'
HEADER = {"X-Requested-With": "bnp-ui"}


def browser(settings, ctx) -> TestClient:
    client = TestClient(create_app(settings, ctx))
    client.cookies.set(settings.session_cookie, session_value(settings, BPE_LOGIN))
    return client


@pytest.mark.exigence("EX-045")
def test_the_page_names_the_survey_and_passes_it_on_for_the_person_signed_in(settings, ctx, seeded, monkeypatch):
    asked = []

    def hub(settings, url, question):
        asked.append((url, question))
        return 200, OPEN if question["action"] == "status" else {"ok": True}

    monkeypatch.setattr(survey, "_call", hub)
    with_hub = replace(settings, hub_url="https://hub.example", monitoring_token=TOKEN)
    client = browser(with_hub, ctx)
    assert META % settings.root_path in client.get("/").text
    found = client.get("/survey")
    assert found.json() == OPEN and found.headers["cache-control"] == "no-store"
    body = {"stars": {"overall": "4"}, "word": "Fine"}
    assert client.post("/survey", json=body).status_code == 403  # not from a page of the application
    assert client.post("/survey", json=body, headers=HEADER).json() == {"ok": True}
    assert [q["action"] for _, q in asked] == ["status", "answer"] and {u for u, _ in asked} == {"https://hub.example"}
    assert {q["login"] for _, q in asked} == {BPE_LOGIN.upper()} and asked[1][1]["word"] == "Fine"
    client.cookies.clear()
    assert client.post("/survey", json=body, headers=HEADER).status_code == 403


@pytest.mark.exigence("EX-045")
def test_nothing_shows_without_the_hub_or_the_token(settings, ctx, seeded):
    for missing in (replace(settings, monitoring_token=TOKEN), replace(settings, hub_url="https://hub.example")):
        client = browser(missing, ctx)
        assert "bnp-ui-survey" not in client.get("/").text
        assert client.get("/survey").json() == {"open": False}
