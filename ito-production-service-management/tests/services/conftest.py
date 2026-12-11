"""Fixtures shared by the tests of the services."""

from __future__ import annotations

import pytest

from ito_production_service_management import demo_data
from ito_production_service_management.services import admin
from ito_production_service_management.services.access import BPE, SERVICE_OWNER

# Real people declared by hand, under the logins of the SSO
DECLARED = (
    ("IDUVAL", "Ines Duval", (BPE,)),
    ("HLAMBERT", "Hugo Lambert", (SERVICE_OWNER,)),
    ("LFONTAINE", "Léa Fontaine", (SERVICE_OWNER,)),
)


@pytest.fixture()
def declared(seeded, ctx):
    """The fictive data gone, three real people declared: what a database holds once the real data is in."""
    demo_data.drop(seeded)
    for login, name, roles in DECLARED:
        admin.save(seeded, ctx, "cli", login, name, "", roles)
    seeded.commit()
    return seeded
