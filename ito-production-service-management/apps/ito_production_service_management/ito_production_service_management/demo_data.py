"""Fictive people, so that the screens can be opened and judged on a workstation without a single real person.

Nothing here comes from the bank: the people are invented, one per role, as the View as of the prototype. The data of the
business (contracts, services, budget) is never invented here: it comes from the files of the business, loaded through
Data Platform.
"""

from __future__ import annotations

from typing import Sequence, Tuple

from ito_production_service_management.models import (
    BUSINESS,
    ENTRIES,
    LOADS,
    PERIMETERS,
    PREFS,
    ROLE_HISTORY,
    ROLES,
    SEALS_TABLE,
    SETTINGS,
    Perimeter,
    Person,
    RoleAssignment,
)
from ito_production_service_management.models import PEOPLE as PEOPLE_ROWS
from ito_production_service_management.services.access import BENEFICIARY, BPE, CTO_OFFICE, SERVICE_OWNER
from ito_production_service_management.services.context import APP_NAME, Work

# (login, name, roles). Invented people: any resemblance to a colleague would be a coincidence. BPE first: the workstation
# opens as that person.
PEOPLE: Sequence[Tuple[str, str, Tuple[str, ...]]] = (
    ("BPE-LEAD", "Lucie MOREAU", (BPE,)),
    ("SO-HOSTING", "Thomas BERNARD", (SERVICE_OWNER,)),
    ("BEN-ENTITY", "Elena ROSSI", (BENEFICIARY,)),
    ("CTO-OFFICE", "Marc LEFEBVRE", (CTO_OFFICE,)),
    # Declared without any role: Tech Admin comes from the setting TECH_ADMINS alone; the .env of a workstation names
    # TECHADMIN there, and so do the tests
    ("TECHADMIN", "Morgan PETIT", ()),
)

# Lot 8: what the fictive beneficiary and service owner read (the codes of the fictive files of the tests and the preview)
FICTIVE_PERIMETERS = (
    ("BEN-ENTITY", BENEFICIARY, "entity", "90001"),
    ("SO-HOSTING", SERVICE_OWNER, "service", "SC901"),
    ("SO-HOSTING", SERVICE_OWNER, "service", "SC902-B"),
)

FICTIVE_MAIL = "@example.invalid"
# The tables emptied with the fictive people, in the order they are emptied (a table before the ones it points to)
TABLES = (PREFS, *reversed(ENTRIES), *reversed(BUSINESS), LOADS)  # the entries (lot 4), then the rows of a load before the load


def only_fictive(session: Work, keep: Sequence[str] = ()) -> bool:
    """True when every person declared is one of the fictive people (their mail ends in example.invalid, which no real
    address can): putting the fictive people back then loses nothing real. keep: the technical administrators of the
    settings (TECH_ADMINS)."""
    from ito_production_service_management.services.page import once

    def read() -> bool:
        rows = session.read("SELECT login, email FROM psm_people")
        return all((r["email"] or "").lower().endswith(FICTIVE_MAIL) for r in rows if r["login"] not in keep)

    return once(session, ("fictive", tuple(keep)), read)


def drop(session: Work) -> None:
    """Everything the fictive people write, gone: before they are written again. The seals of the journal go with the
    events they seal, so that the journal that follows starts an intact chain."""
    session.execute("DELETE FROM %s" % SEALS_TABLE)  # noqa: S608  (the names of models)
    for table in TABLES + (SETTINGS, PERIMETERS, ROLE_HISTORY, ROLES, PEOPLE_ROWS):
        session.execute("DELETE FROM %s" % table.name)  # noqa: S608
    session.execute("DELETE FROM audit_events WHERE app_name = %s", [APP_NAME])


# The base with no fictive people: the technical administrator alone, who loads the files and declares the others in
# People. A mail in example.invalid, as the fictive people: an empty base may be emptied again
ADMIN = ("TECHADMIN", "Tech ADMIN")


def seed_admin(session: Work) -> None:
    """Empty the database, and declare the technical administrator alone."""
    drop(session)
    login, name = ADMIN
    PEOPLE_ROWS.insert(session, Person(login=login, name=name, email=login.lower() + FICTIVE_MAIL, active=True))


def seed(session: Work) -> None:
    """Fill an empty database with the fictive people, one per role. Everything already there is dropped."""
    drop(session)
    PEOPLE_ROWS.insert_many(
        session, (Person(login=login, name=name, email=login.lower() + FICTIVE_MAIL, active=True) for login, name, _ in PEOPLE)
    )
    ROLES.insert_many(session, (RoleAssignment(login=login, role=role) for login, _name, roles in PEOPLE for role in roles))
    PERIMETERS.insert_many(
        session, (Perimeter(login=login, role=role, dimension=dim, value=value) for login, role, dim, value in FICTIVE_PERIMETERS)
    )
