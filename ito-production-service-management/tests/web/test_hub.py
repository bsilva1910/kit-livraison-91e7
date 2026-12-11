"""What IA Project Hub brings to every screen, through /hub (bnp-shared 0.37.0 and kit 0.23.0, 03/12/2026): the hub is asked
from server to server, the person is the one the server knows, nothing shows without the hub or the monitoring token."""

from __future__ import annotations

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from bnp_shared import hub, usage
from bnp_shared.auth import session_value
from ito_production_service_management.ui_web import deps
from ito_production_service_management.ui_web.app import create_app
from tests.conftest import BPE_LOGIN

TOKEN = "m" * 32
OFFERED = {"help": {"kinds": ["problem"]}}
META = '<meta name="bnp-ui-hub" content="%s/hub">'
HEADER = {"X-Requested-With": "bnp-ui"}


def browser(settings, ctx) -> TestClient:
    client = TestClient(create_app(settings, ctx))
    client.cookies.set(settings.session_cookie, session_value(settings, BPE_LOGIN))
    return client


@pytest.mark.exigence("EX-013")
def test_the_page_asks_the_hub_for_the_person_signed_in_and_passes_on_what_they_do(settings, ctx, seeded, monkeypatch):
    asked = []

    def answer(settings, url, question):
        asked.append((url, question))
        return 200, OFFERED if question["action"] == "open" else {"ok": True}

    monkeypatch.setattr(hub, "call", answer)
    with_hub = replace(settings, hub_url="https://hub.example", monitoring_token=TOKEN)
    client = browser(with_hub, ctx)
    assert META % settings.root_path in client.get("/").text
    found = client.get("/hub")
    assert found.json() == OFFERED and found.headers["cache-control"] == "no-store"
    body = {"action": "help", "kind": "problem", "word": "It is slow", "screen": "Home", "path": "/", "login": "SOMEBODY"}
    assert client.post("/hub", json=body).status_code == 403  # not from a page of the application
    assert client.post("/hub", json=body, headers=HEADER).json() == {"ok": True}
    assert [q["action"] for _, q in asked] == ["open", "help"] and {u for u, _ in asked} == {"https://hub.example"}
    assert {q["login"] for _, q in asked} == {BPE_LOGIN.upper()} and asked[1][1]["word"] == "It is slow"
    assert {q["version"] for _, q in asked} == {deps.APP_VERSION}
    client.cookies.clear()
    assert client.get("/hub").json() == {}
    assert client.post("/hub", json=body, headers=HEADER).status_code == 403


@pytest.mark.exigence("EX-013")
def test_without_the_hub_or_the_token_nothing_shows_and_the_person_is_counted(settings, ctx, seeded):
    for missing in (replace(settings, hub_url=""), replace(settings, hub_url="https://hub.example", monitoring_token="")):
        assert browser(missing, ctx).get("/hub").json() == {}
    assert usage.report(settings)["users"] == 1
