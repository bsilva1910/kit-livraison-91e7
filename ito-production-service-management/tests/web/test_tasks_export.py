"""What each person has to do, for the Manager Portal (bnp-shared 0.19.0): /tasks/export, with the monitoring token.
Nothing to do yet: the tasks of the contracts and the budget come with their screens."""

from __future__ import annotations

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from bnp_shared import tasks
from ito_production_service_management.ui_web.app import create_app
from tests.conftest import BPE_LOGIN, TECH, TODAY, sign_in

TOKEN = "monitoring-token-of-the-server-0123"
HEADER = {"X-Monitoring-Token": TOKEN}


@pytest.mark.exigence("EX-046")
def test_the_tasks_are_given_to_the_monitoring_token_and_to_nobody_else(settings, ctx, seeded):
    with TestClient(create_app(replace(settings, monitoring_token=TOKEN), ctx), follow_redirects=False) as anybody:
        for login in ("", BPE_LOGIN, TECH):
            if login:
                sign_in(anybody, settings, login)
            refused = anybody.get(tasks.EXPORT_PATH)
            assert refused.status_code == 403 and "location" not in refused.headers
        assert anybody.get(tasks.EXPORT_PATH, headers={"X-Monitoring-Token": "x" * len(TOKEN)}).status_code == 403
        answer = anybody.get(tasks.EXPORT_PATH, headers=HEADER)
        read = tasks.read(answer.json())  # the reader of the portal takes it as it is
        assert answer.status_code == 200 and read.at.date() == TODAY and TOKEN not in answer.text
        assert read.app == "ito_production_service_management"
        assert not read.tasks  # nothing asked of anybody until the screens of the business come


@pytest.mark.exigence("EX-046")
def test_without_a_token_on_the_server_nobody_reads_the_tasks(client):
    assert client.get(tasks.EXPORT_PATH, headers=HEADER).status_code == 403
