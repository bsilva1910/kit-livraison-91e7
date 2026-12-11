"""The card and the report of bnp-shared (28/10/2026): /health/info open to anyone, /health/details with the monitoring
token of the server or for the technical administrator, never the way to the SSO."""

from __future__ import annotations

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from bnp_shared import logs
from ito_production_service_management.ui_web import deps
from ito_production_service_management.ui_web.app import create_app
from tests.conftest import BPE_LOGIN, TECH, sign_in

TOKEN = "monitoring-token-of-the-server-0123"  # at least 24 characters, as bnp-shared asks


@pytest.mark.exigence("EX-042")
def test_the_card_is_open_to_anyone_and_the_details_need_the_token_even_behind_the_sso(settings, ctx, seeded):
    sso = replace(
        settings,
        auth_mode="sso",
        sso_issuer_url="https://idp.example",
        sso_client_id="ito_production_service_management",
        sso_client_secret="hunter2",
        app_base_url="http://testserver",
        monitoring_token=TOKEN,
    )
    with TestClient(create_app(sso, ctx), follow_redirects=False) as anybody:
        answer = anybody.get("/health/info")  # nobody signed in, and no SSO in the way
        card = answer.json()
        assert answer.status_code == 200 and "location" not in answer.headers
        assert (card["kind"], card["app"], card["status"], card["auth"], card["sso"]) == (
            "info",
            "ito_production_service_management",
            "ok",
            "sso",
            True,
        )
        assert card["version"] == deps.APP_VERSION and card["env"] == "dev"
        assert card["libraries"]["bnp_shared"] == card["shared"] and "fastapi" in card["libraries"]
        assert "checks" not in card and TOKEN not in answer.text and "hunter2" not in answer.text
        refused = anybody.get("/health/details")
        assert refused.status_code == 403 and "location" not in refused.headers and refused.json()["detail"]
        assert anybody.get("/health/details", headers={"X-Monitoring-Token": "x" * len(TOKEN)}).status_code == 403
        found = anybody.get("/health/details", headers={"X-Monitoring-Token": TOKEN})
        details = found.json()
        assert found.status_code == 200 and details["kind"] == "details" and details["version"] == deps.APP_VERSION
        assert {c["name"] for c in details["checks"]} >= {"Environment", "Sign-in", "Database", "People"}
        assert {c["status"] for c in details["checks"]} <= {"ok", "warning", "error"}
        assert details["connectors"] == [] and details["sources"] == [] and TOKEN not in found.text


@pytest.mark.exigence("EX-042")
def test_the_details_open_to_the_technical_administrator_alone_without_a_token(app, settings, seeded):
    def arrivals() -> int:
        return seeded.read("SELECT count(*) AS n FROM audit_events WHERE action = %s", ["session.sign_in"])[0]["n"]

    before = arrivals()
    with TestClient(app) as anybody:  # AUTH_MODE=choose, no token on this server
        card = anybody.get("/health/info").json()
        assert (card["auth"], card["sso"]) == ("choose", False)
        assert anybody.get("/health/details").status_code == 403  # nobody opened as the BPE by default here
        assert settings.session_cookie not in anybody.cookies
        assert arrivals() == before  # a call of a tool is not an arrival in the journal
        sign_in(anybody, settings, BPE_LOGIN)
        assert anybody.get("/health/details").status_code == 403
        sign_in(anybody, settings, TECH)
        details = anybody.get("/health/details").json()
        assert details["kind"] == "details" and details["auth"] == "choose"
        failed = {c["name"]: c["status"] for c in details["checks"]}
        assert "failed" not in failed.values()  # the word of ito-production-service-management check, said error in the report


@pytest.mark.exigence("EX-043")
def test_the_logs_are_given_to_the_monitoring_token_and_refused_without_it(settings, ctx, seeded):
    with TestClient(create_app(replace(settings, monitoring_token=TOKEN), ctx), follow_redirects=False) as tool:
        refused = tool.get("/health/logs")
        assert refused.status_code == 403 and "location" not in refused.headers
        assert tool.get("/health/logs", headers={"X-Monitoring-Token": "x" * 40}).status_code == 403
        found = tool.get("/health/logs", headers={"X-Monitoring-Token": TOKEN}).json()
        assert found["schema"] == 1 and found["running"] is True and isinstance(found["startup"], list)
        assert isinstance(found["journal"], list) and TOKEN not in str(found)


@pytest.mark.exigence("EX-043")
def test_the_image_starts_the_application_through_the_rescue_of_the_shared_layer():
    from pathlib import Path as Folder

    script = (Folder(__file__).resolve().parents[2] / "deploy" / "docker" / "entrypoint.sh").read_text(encoding="utf-8")
    assert 'exec python -m bnp_shared.rescue --port 8000 -- "$0" "$@"' in script


@pytest.mark.exigence("EX-044")
def test_the_portal_asks_the_roles_of_a_person_with_the_token_only(settings, ctx, seeded):
    with TestClient(create_app(replace(settings, monitoring_token=TOKEN), ctx), follow_redirects=False) as client:
        header = {"X-Monitoring-Token": TOKEN}
        found = client.post("/health/acces", json={"uid": TECH, "login": "", "email": ""}, headers=header)
        assert found.status_code == 200 and found.headers["cache-control"] == "no-store"
        assert found.json() == {"schema": 1, "known": True, "roles": ["tech_admin"], "labels": ["Tech Admin"]}
        by_login = client.post("/health/acces", json={"uid": "Z99999", "login": BPE_LOGIN.lower()}, headers=header).json()
        assert by_login["roles"] == ["bpe"] and by_login["labels"] == ["BPE"]  # the login when the UID is unknown
        nobody = client.post("/health/acces", json={"uid": "Z99999", "login": "NOBODY.HERE"}, headers=header).json()
        journal = logs.file_of(settings).read_text(encoding="utf-8")
        assert "Application started" in journal and "not a known active user" not in journal  # nobody declared is no error (03/12/2026)
        assert nobody == {"schema": 1, "known": False, "roles": [], "labels": []}
        assert client.post("/health/acces", json={"uid": TECH}).status_code == 401
        assert client.post("/health/acces", json={"uid": TECH}, headers={"X-Monitoring-Token": "x" * len(TOKEN)}).status_code == 401
        assert client.post("/health/acces", content=b"not json", headers=header).status_code == 400
    with TestClient(create_app(settings, ctx), follow_redirects=False) as closed:  # no token on the server: no route
        assert closed.post("/health/acces", json={"uid": TECH}).status_code == 404
