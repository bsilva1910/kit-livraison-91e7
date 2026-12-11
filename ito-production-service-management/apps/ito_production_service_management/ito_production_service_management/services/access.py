"""Who may do what. The only place of the rights: the screens ask here.

The roles of the prototype (ito-production-service-management-proto), as the workshop of 10/12/2026 left them:

- BPE (the team of the contracts and the budget): runs the register of the contracts, the budget of the services and
  the invoicing; manages the people of the application. Sees everything.
- Service Owner (the product owner of a service): sees their services on every contract and their prices.
- Beneficiary: a person of an entity of the group served; sees their contracts and what they pay, never the costs.
- CTO Office: steering of the whole, read everywhere.
- Tech Admin: a persona of their own, never BPE (BOTH_ADMINS), who loads the files, reads the audit and the technical
  journal. Given by the setting TECH_ADMINS alone: the UIDs listed there open the application as Tech Admin with nothing
  in the database; People never gives it, and a role left in the base is ignored.

The perimeters (lot 8, 10/12/2026): a Beneficiary reads the contracts and the lines of its Regent codes (the legend of
the budget file), a Service Owner those of its services (the catalogue); without a perimeter, nothing of the kind. BPE
and CTO Office read everything. A Beneficiary never reads an initial charge, a discount or a cost: only what is invoiced.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import FrozenSet, List, NamedTuple, Optional, Sequence, Tuple

from bnp_shared.access import AccessDenied, RoleCatalog, require
from bnp_shared.auth import AuthenticationError, normalise_login
from bnp_shared.droits import Dimension
from bnp_shared.sql_access import People, Reader
from ito_production_service_management.domain.names import person_name
from ito_production_service_management.models import PEOPLE_TABLE, ROLE_HISTORY_TABLE, ROLES_TABLE

BPE = "bpe"
SERVICE_OWNER = "service_owner"
BENEFICIARY = "beneficiary"
CTO_OFFICE = "cto_office"
TECH_ADMIN = "tech_admin"
ROLE_LABELS = {BPE: "BPE", SERVICE_OWNER: "Service Owner", BENEFICIARY: "Beneficiary", CTO_OFFICE: "CTO Office", TECH_ADMIN: "Tech Admin"}
ROLES = tuple(ROLE_LABELS)  # the order of View as: BPE first, the one the application opens on
GIVEN = (BPE, SERVICE_OWNER, BENEFICIARY, CTO_OFFICE)  # what People and the hub give; never Tech Admin (TECH_ADMINS)
# The shared rights contract: BPE manages the people of the application, a PO of IA Project Hub neither gives nor takes it
ENTITY = Dimension("entity", "Entities (Regent codes)", "own", "search", required=False)
SERVICE = Dimension("service", "Services", "own", "search", required=False)
CATALOG = RoleCatalog(
    labels=ROLE_LABELS, opening_order=ROLES, admin_roles=(BPE,), dimensions={BENEFICIARY: (ENTITY,), SERVICE_OWNER: (SERVICE,)}
)
# A role taken away ends (ended_at) and is written in the history, never deleted
PEOPLE = People(CATALOG, people=PEOPLE_TABLE, roles=ROLES_TABLE, ended=True, history=ROLE_HISTORY_TABLE)

# BPE decides, the technical administrator runs the installation: two different people
BOTH_ADMINS = "Somebody is either BPE or the technical administrator, never both: declare the technical administrator as another person."
TECH_ADMIN_BY_SETTINGS = (
    "Tech Admin is given by the setting TECH_ADMINS only (the .env of the server, UIDs separated by commas), "
    "never on People: add the UID there and restart."
)


class MenuEntry(NamedTuple):
    """One entry of the menu band. An entry with children opens a sub-menu and is lit on any of their screens."""

    label: str
    href: str
    prefixes: Tuple[str, ...]
    children: Tuple[MenuEntry, ...] = ()
    left: int = 0  # what is left to do behind the tab, shown on it and gone at zero
    group: str = ""  # the title above it in a sub-menu of more than 6 entries (kit), shown where the group changes


def _entry(label: str, href: str, left: int = 0) -> MenuEntry:
    return MenuEntry(label, href, (href,), (), left)


CONTRACTS = _entry("Contracts", "/contracts")
BUDGET = _entry("Budget", "/budget")
CATALOGUE = _entry("Catalogue", "/catalogue")  # lot 9: the services, the file and the tool together
DOCUMENTS = _entry("Documents", "/documents")  # lot 8: the service reviews and the common documents, links only
PEOPLE_MENU = _entry("People", "/admin/people")
AUDIT = _entry("Audit", "/admin/audit")
LOGS = _entry("Logs", "/admin/logs")  # the technical journal, the technical administrator's alone
DATA_PLATFORM = _entry("Data Platform", "/admin/loading/data-platform")
# The files of the business (the catalogue, the register of the contracts, the budget file): the BPE loads them, the
# technical administrator too
BUSINESS_FILES = _entry("Business files", "/admin/files")
LOADING_FILES = (BUSINESS_FILES, DATA_PLATFORM, _entry("Data copy", "/admin/loading/copy"))
LOADING = MenuEntry("Data loading", LOADING_FILES[0].href, ("/admin/loading", "/admin/files"), LOADING_FILES)
FIELDS = _entry("Fields", "/admin/fields")  # lot 11: the fields the BPE adds to the contracts and the budget lines
SETTINGS = MenuEntry(
    "Settings",
    PEOPLE_MENU.href,
    ("/admin/people", "/admin/audit", "/admin/files", "/admin/fields"),
    (PEOPLE_MENU, AUDIT, BUSINESS_FILES, FIELDS),
)
BPE_MENU = (CONTRACTS, BUDGET, CATALOGUE, DOCUMENTS, SETTINGS)
READER_MENU = (CONTRACTS, BUDGET, CATALOGUE, DOCUMENTS)  # Service Owner, Beneficiary, CTO Office: read, within their perimeter
TECH_MENU = (LOADING, PEOPLE_MENU, AUDIT, LOGS)


@dataclass(frozen=True)
class User:
    login: str
    name: str
    email: str
    roles: FrozenSet[str]
    perimeter: Tuple[Tuple[str, str], ...] = ()  # (dimension, value) of the roles held (lot 8)

    @property
    def sees_all(self) -> bool:
        """BPE and CTO Office read every contract and every line; the others within their perimeter."""
        return self.has(BPE, CTO_OFFICE)

    @property
    def sees_costs(self) -> bool:
        """The initial charge, the discount, the unit cost: never for a Beneficiary alone."""
        return self.has(BPE, CTO_OFFICE, SERVICE_OWNER)

    @property
    def entities(self) -> FrozenSet[str]:
        return frozenset(v for d, v in self.perimeter if d == ENTITY.code)

    @property
    def services(self) -> FrozenSet[str]:
        return frozenset(v for d, v in self.perimeter if d == SERVICE.code)

    def has(self, *roles: str) -> bool:
        return bool(self.roles & set(roles))

    @property
    def is_bpe(self) -> bool:
        return BPE in self.roles

    @property
    def is_tech_admin(self) -> bool:
        return TECH_ADMIN in self.roles and BPE not in self.roles  # BOTH_ADMINS

    @property
    def reads(self) -> bool:
        """Somebody who reads the contracts and the budget: every role but the technical administrator alone."""
        return bool(self.roles & {BPE, SERVICE_OWNER, BENEFICIARY, CTO_OFFICE})

    @property
    def tech_only(self) -> bool:
        """The technical administrator and nothing else: the installation, no figure of a contract."""
        return self.is_tech_admin and not self.reads

    @property
    def role_label(self) -> str:
        return ", ".join(ROLE_LABELS[r] for r in ROLES if r in self.roles)


@dataclass(frozen=True)
class Navigation:
    """The menu of one person, and the screen they land on: the entries of each role they hold, BPE first."""

    user: User

    @property
    def menu(self) -> List[MenuEntry]:
        items: List[MenuEntry] = []
        for wanted, entries in (
            (self.user.is_bpe, BPE_MENU),
            (self.user.reads, READER_MENU),
            (self.user.is_tech_admin, TECH_MENU),
        ):
            if wanted:
                items += [entry for entry in entries if entry.href not in {i.href for i in items}]
        return items

    @property
    def home(self) -> str:
        return self.menu[0].href if self.menu else CONTRACTS.href


def navigation(user: User) -> Navigation:
    return Navigation(user)


def anybody_declared(session: Reader) -> bool:
    """At least one person in the base, active or not: the one case where fictive people must not be written."""
    return PEOPLE.anybody_declared(session)


def default_login(session: Reader, tech_admins: Sequence[str] = ()) -> Optional[str]:
    """Who a workstation opens as before anybody has been chosen with View as: the first active person of the strongest
    role (BPE), otherwise the first UID of TECH_ADMINS, None when there is nobody at all."""
    choices = sign_in_choices(session, tech_admins)
    people = [login for login, _ in choices if login not in tech_admins] or [login for login, _ in choices]
    return people[0] if people else None


def sign_in_choices(session: Reader, tech_admins: Sequence[str] = ()) -> List[Tuple[str, str]]:
    """(login, label) of the people who can open the application: the list of View as (bnp-shared). The technical
    administrators are the UIDs of TECH_ADMINS, first, declared in the base or not, and nobody else."""
    label = CATALOG.choice(TECH_ADMIN)
    fixed = []
    for login in tech_admins:
        person = PEOPLE.person(session, login)
        name = person_name(person.name) if person is not None and person.name else login
        fixed.append((login, label if len(tech_admins) == 1 else "%s - %s" % (label, name)))
    return fixed + [(login, said) for login, said in PEOPLE.sign_in_choices(session) if login not in tech_admins]


def load_user(session: Reader, login: str, *, tech_admins: Sequence[str] = ()) -> User:
    """The connected person, with the roles known by the application (a person without one does not open it).

    Tech Admin comes from the setting TECH_ADMINS alone: a UID of the list opens as Tech Admin whether the base knows them
    or not, and the role read in the base, if a line is left there, is ignored. BPE is never added to it (BOTH_ADMINS:
    the check of the installation says it)."""
    key = normalise_login(login)
    if key and key in tech_admins:
        person = PEOPLE.person(session, key)
        try:
            held = PEOPLE.member(session, key).roles
        except AuthenticationError:
            held = frozenset()
        name = person_name(person.name) if person is not None and person.name else key
        roles = (held - {TECH_ADMIN, BPE}) | {TECH_ADMIN}
        return User(key, name, (person.email or "") if person is not None else "", roles, perimeter_of(session, key, roles))
    member = PEOPLE.member(session, login)
    roles = member.roles - {TECH_ADMIN}
    if not roles:
        raise AuthenticationError("%s has no role in this version of the application." % login)
    return User(
        member.login,
        person_name(member.name) if member.name else member.name,
        member.email,
        roles,
        perimeter_of(session, member.login, roles),
    )


def perimeter_of(session: Reader, login: str, roles: FrozenSet[str]) -> Tuple[Tuple[str, str], ...]:
    """(dimension, value) of the roles held now (lot 8): a role taken away takes its perimeter with it."""
    if not roles & {BENEFICIARY, SERVICE_OWNER}:
        return ()
    rows = session.read("SELECT role, dimension, value FROM psm_perimeters WHERE login = %s ORDER BY dimension, value", [login])
    return tuple((r["dimension"], r["value"]) for r in rows if r["role"] in roles)


__all__ = ["AccessDenied", "require"]
