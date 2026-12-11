"""What the tests of the screens share: a form sent as a browser sends it (its token, the page it comes from), the
message on top of the page, the start of the application settled."""

from __future__ import annotations

import re

from fastapi.testclient import TestClient

from ito_production_service_management.settings import Settings
from tests.conftest import csrf_of, sign_in


def post(client: TestClient, settings: Settings, who: str, address: str, back: str = "/contracts", **data: object):
    """The form sent by who from the page back (the referer a refusal comes back to), the redirect followed."""
    sign_in(client, settings, who)
    fields = {k: str(v) for k, v in data.items()}
    fields.update(csrf=csrf_of(settings, who), back=back)
    return client.post(address, data=fields, headers={"referer": "http://testserver" + back})


def page(client: TestClient, settings: Settings, login: str, address: str) -> str:
    sign_in(client, settings, login)
    answer = client.get(address)
    assert answer.status_code == 200, answer.text[-2000:]
    return answer.text


def flash_ok(text: str) -> str:
    found = re.search(r'<div class="alert alert-success" role="status">([^<]*)</div>', text)
    return found.group(1) if found else ""


def flash_error(text: str) -> str:
    found = re.search(r'<div class="alert alert-danger" role="alert">([^<]*)</div>', text)
    return found.group(1) if found else ""


def settled(client, settings, seeded, login: str = "BPE-LEAD") -> None:
    """The first page opened, then the check of the journal of the start waited for (it writes, in a thread of its own,
    services/journal.py): from then on, nothing else writes nor reads beside the test."""
    import time

    from ito_production_service_management.models import SETTINGS
    from ito_production_service_management.services import journal

    page(client, settings, login, "/contracts")
    for _ in range(200):
        seeded.commit()
        if SETTINGS.get(seeded, journal.CHECK_KEY) is not None:
            break
        time.sleep(0.05)
    with journal.CHECKING:
        pass
