"""The business screens, Contracts and Budget (ui_web/routes/business.py): open to every person with a role, closed to
the technical administrator alone; until the data screens come, each says what it will show and which of its files are
loaded through Data Platform."""

from __future__ import annotations

import re
from datetime import datetime

import pytest

from ito_production_service_management.models import LOADS, Load
from tests.conftest import BPE_LOGIN, OWNER, TECH, sign_in
from tests.web.screens import settled

READERS = (BPE_LOGIN, OWNER, "BEN-ENTITY", "CTO-OFFICE")


def files(page: str) -> dict:
    """File -> Yes / Not yet, as the table of the screen says it."""
    body = page.split("<tbody>")[1].split("</tbody>")[0]
    return dict(re.findall(r"<tr><td>([^<]+)</td><td>([^<]+)</td></tr>", body))


@pytest.mark.parametrize("login", READERS)
def test_every_person_with_a_role_opens_contracts_and_budget(client, settings, login):
    sign_in(client, settings, login)
    contracts = client.get("/contracts")
    assert contracts.status_code == 200 and '<h1 class="page-title">Contracts</h1>' in contracts.text
    assert "The register of the contracts and of the services really subscribed" in contracts.text
    assert files(contracts.text) == {"Contracts": "Not yet", "Services": "Not yet"}
    budget = client.get("/budget")
    assert budget.status_code == 200 and '<h1 class="page-title">Budget</h1>' in budget.text
    assert "The budget of the services" in budget.text
    assert files(budget.text) == {"Budget": "Not yet", "Services": "Not yet"}


def test_the_lit_tab_is_the_screen_opened(owner_client):
    band = owner_client.get("/budget").text.split('aria-label="Main"')[1].split("</nav>")[0]
    assert 'class="active">Budget</a>' in band and 'class="active">Contracts</a>' not in band


def test_the_technical_administrator_reads_no_contract(tech_client):
    for address in ("/contracts", "/budget"):
        answer = tech_client.get(address)
        assert answer.status_code == 403 and "Access denied" in answer.text, address


def test_a_file_loaded_is_said_loaded_until_it_is_undone(bpe_client, settings, seeded):
    settled(bpe_client, settings, seeded)  # the round of the start done: the test alone writes
    at = datetime(2026, 9, 29, 10, 0)
    LOADS.insert(seeded, Load(kind="services", file_name="services.xlsx", loaded_at=at, loaded_by=TECH, rows=12))
    contracts = LOADS.insert(seeded, Load(kind="contracts", file_name="contracts.xlsx", loaded_at=at, loaded_by=TECH, rows=3))
    seeded.commit()
    assert files(bpe_client.get("/contracts").text) == {"Contracts": "Yes", "Services": "Yes"}
    assert files(bpe_client.get("/budget").text) == {"Budget": "Not yet", "Services": "Yes"}
    contracts.undone_at, contracts.undone_by = at, TECH
    LOADS.update(seeded, contracts, "undone_at", "undone_by")
    seeded.commit()
    assert files(bpe_client.get("/contracts").text) == {"Contracts": "Not yet", "Services": "Yes"}
