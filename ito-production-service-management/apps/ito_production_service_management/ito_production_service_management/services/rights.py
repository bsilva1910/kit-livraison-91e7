"""The rights of the application on the contract shared by every application (droits partagés, bnp-shared 0.39.0,
bnp_shared.droits): IA Project Hub reads and changes them through /health/droits/*, and People shows them on the standard
screen of the kit (bnp_ui/droits.html), over the same Store.

Lot 1 (the socle): four roles. BPE is an admin role, which a PO of the hub neither gives nor takes. Lot 8 (10/12/2026):
the perimeters, the Regent codes a Beneficiary reads (values: the legend of the budget file in place) and the services of a
Service Owner (values: the catalogue in place), kept in psm_perimeters; given again, a role takes the perimeter given. The
tech admin is never given here: TECH_ADMINS alone.

The rules (the reason of a refusal in English, said by the hub as it is):
- a UID of TECH_ADMINS is never BPE (BOTH_ADMINS), and nobody changes their own rights;
- taking a role away ends it (psm_roles.ended_at); the history keeps every grant and revoke (psm_role_history); given
  back, its row is opened again. Nothing is deleted.
Every change is written in the journal (person.create or person.update), with its origin.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from bnp_shared.access import AccessError
from bnp_shared.auth import normalise_login
from bnp_shared.droits import By, Holding
from bnp_shared.sql_access import People
from ito_production_service_management.domain.names import person_name
from ito_production_service_management.models import PEOPLE, PEOPLE_TABLE, PERIMETERS, ROLES_TABLE, Perimeter
from ito_production_service_management.services import catalogue, entities, journal
from ito_production_service_management.services.access import BOTH_ADMINS, BPE, CATALOG, ENTITY, GIVEN, SERVICE
from ito_production_service_management.services.access import PEOPLE as DIRECTORY
from ito_production_service_management.services.context import ServiceContext, Work, database_of, transaction

APP = "ito-production-service-management"
HUB = "IA Project Hub"
LOGIN = re.compile(r"^[A-Z0-9][A-Z0-9._-]{0,39}$")
# The roles without the history (People.declare and revoke would write it without the perimeter): written here instead
ROLES_ONLY = People(CATALOG, people=PEOPLE_TABLE, roles=ROLES_TABLE, ended=True)


@dataclass(frozen=True)
class Actor:
    """Who changes the rights: by.uid, by.name and as what (tech_admin or po from the hub; bpe or tech_admin on People),
    and where (origin, written in the journal)."""

    uid: str
    name: str
    as_: str
    origin: str


def from_hub(by: By) -> Actor:
    return Actor(normalise_login(by.uid)[:40], by.name, by.as_, HUB)


class Rights:
    """The Store of bnp_shared.droits for the application. Each call is one transaction of its own; the screens and the
    tests call the functions below with the transaction they hold."""

    def __init__(self, ctx: ServiceContext, tech_admins: Iterable[str]) -> None:
        self.ctx = ctx
        self.tech_admins = tuple(t for t in tech_admins if t)

    def values(self, dimension: str, q: str) -> List[Tuple[str, str]]:
        with transaction(database_of(self.ctx)) as work:
            return values(work, dimension, q)

    def holders(self) -> List[Holding]:
        with transaction(database_of(self.ctx)) as work:
            return holdings(work)

    def holding(self, uid: str) -> List[Holding]:
        with transaction(database_of(self.ctx)) as work:
            return holdings(work, uid)

    def grant(self, uid: str, name: str, email: str, role: str, perimeter: Dict[str, List[str]], by: By) -> Holding:
        with transaction(database_of(self.ctx)) as work:
            return grant(work, self.ctx, uid, name, email, role, perimeter, from_hub(by), self.tech_admins)

    def revoke(self, uid: str, role: str, by: By) -> None:
        with transaction(database_of(self.ctx)) as work:
            revoke(work, self.ctx, uid, role, from_hub(by))


def known(session: Work, dimension: str) -> List[Tuple[str, str]]:
    """Every value of a dimension: the Regent codes of the legend, the services of the catalogue in place."""
    if dimension == ENTITY.code:
        return [(code, "%s (%s)" % (name, code)) for code, name in entities.names(session).items()]
    if dimension == SERVICE.code:
        return [(code, "%s - %s" % (code, name)) for code, name in catalogue.names(session, retired=True).items()]
    raise AccessError("This application has no values for %s" % dimension)


def values(session: Work, dimension: str, q: str) -> List[Tuple[str, str]]:
    """The values of a dimension that contain what is typed, 50 at most."""
    typed = q.strip().lower()
    return [(c, label) for c, label in known(session, dimension) if typed in label.lower()][:50]


def _perimeters(session: Work, uid: Optional[str]) -> Dict[Tuple[str, str], Dict[str, List[str]]]:
    rows = PERIMETERS.find(session, "login = %s", [uid], order="id") if uid else PERIMETERS.find(session, order="id")
    out: Dict[Tuple[str, str], Dict[str, List[str]]] = {}
    for r in rows:
        out.setdefault((r.login, r.role), {}).setdefault(r.dimension, []).append(r.value)
    return out


def holdings(session: Work, uid: Optional[str] = None) -> List[Holding]:
    """Every role of the catalog held, active or ended. One person when uid is given."""
    out = []
    perimeters = _perimeters(session, normalise_login(uid) if uid else None)
    for r in DIRECTORY.roles_held(session, uid):
        out.append(
            Holding(
                r["login"],
                person_name(r["name"]) if r["name"] else r["login"],
                r["email"] or "",
                bool(r["active"]) and r["ended_at"] is None,
                r["role"],
                perimeters.get((r["login"], r["role"]), {}) if r["ended_at"] is None else {},
                r["granted_by"] or "",
                r["granted_at"],
                r["ended_at"],
            )
        )
    return out


def as_json(h: Holding) -> Dict[str, object]:
    """A holding as the routes of the contract give it, for the screen of the kit (dates in ISO)."""
    return {
        "uid": h.uid,
        "name": h.name,
        "email": h.email,
        "active": h.active,
        "role": h.role,
        "perimeter": {k: list(v) for k, v in h.perimeter.items()},
        "granted_by": h.granted_by,
        "granted_at": h.granted_at.isoformat() if h.granted_at else None,
        "ended_at": h.ended_at.isoformat() if h.ended_at else None,
    }


def listed(session: Work) -> List[Dict[str, object]]:
    """Every holding of People, the active ones first, then those ended (kept, never deleted); never Tech Admin."""
    found = [h for h in holdings(session) if h.role in GIVEN]
    return [as_json(h) for h in found if h.active] + [as_json(h) for h in found if not h.active]


def _checked(uid: str, by: Actor) -> str:
    login = normalise_login(uid)
    if not LOGIN.match(login):
        raise AccessError("%s is not a UID: letters, figures, dots, dashes and underscores, 40 at most" % (login or "This"))
    if login == normalise_login(by.uid):
        raise AccessError("Nobody changes their own rights")
    return login


def _active_roles(session: Work, login: str) -> List[str]:
    rows = session.read("SELECT role FROM psm_roles WHERE login = %s AND ended_at IS NULL ORDER BY role", [login])
    return [r["role"] for r in rows]


def _record(session: Work, ctx: ServiceContext, login: str, before: Sequence[str], after: Sequence[str], by: Actor, created: bool) -> None:
    journal.write(
        session,
        ctx,
        by.uid,
        "person.create" if created else "person.update",
        "person",
        login,
        {"before": ", ".join(before) or "no role", "after": ", ".join(after) or "no role", "origin": by.origin, "as": by.as_},
    )


def grant(
    session: Work,
    ctx: ServiceContext,
    uid: str,
    name: str,
    email: str,
    role: str,
    perimeter: Mapping[str, Sequence[str]],
    by: Actor,
    tech_admins: Sequence[str] = (),
) -> Holding:
    """Give a role (the contract); given again, nothing changes but the history. AccessError to refuse."""
    login = _checked(uid, by)
    if role not in GIVEN:
        raise AccessError("Unknown role: %s" % role)
    if role == BPE and login in tech_admins:
        raise AccessError(BOTH_ADMINS)
    wanted = _wanted(session, role, perimeter)
    person = PEOPLE.get(session, login)
    before = _active_roles(session, login)
    at = ctx.clock.now()
    declared = ROLES_ONLY.declare(
        session, login, role, at=at, name=person_name(name, login) or login, email=email.strip()[:160], by=by.uid, by_as=by.as_
    )
    if person is not None and email.strip() and not person.email:  # the e-mail the hub knows, for somebody who had none
        session.execute("UPDATE psm_people SET email = %s WHERE login = %s", [email.strip()[:160], login])
    session.execute("DELETE FROM psm_perimeters WHERE login = %s AND role = %s", [login, role])
    PERIMETERS.insert_many(session, (Perimeter(login=login, role=role, dimension=d, value=v) for d, vs in wanted.items() for v in vs))
    DIRECTORY.record(session, login, role, "grant" if declared.granted else "change", at=at, by=by.uid, by_as=by.as_, perimeter=wanted)
    _record(session, ctx, login, before, sorted(set(before) | {role}), by, person is None)
    return next(h for h in holdings(session, login) if h.role == role)


def _wanted(session: Work, role: str, perimeter: Mapping[str, Sequence[str]]) -> Dict[str, List[str]]:
    """The perimeter given, checked: dimensions of the role only, values known to the files in place."""
    dims = {d.code for d in CATALOG.dimensions.get(role, ())}
    out: Dict[str, List[str]] = {}
    for dimension, given in perimeter.items():
        chosen = sorted({str(v).strip() for v in given if str(v).strip()})
        if not chosen:
            continue
        if dimension not in dims:
            raise AccessError("This role has no such perimeter")
        unknown = sorted(set(chosen) - {c for c, _ in known(session, dimension)})
        if unknown:
            raise AccessError("%s is not a value of %s" % (unknown[0], dimension))
        out[dimension] = chosen
    return out


def revoke(session: Work, ctx: ServiceContext, uid: str, role: str, by: Actor) -> None:
    """Take a role away: ended; nothing to do when it is not held (a retry of the hub)."""
    login = _checked(uid, by)
    before = _active_roles(session, login)
    if role not in before:
        return
    at = ctx.clock.now()
    ROLES_ONLY.revoke(session, login, role, at=at, by=by.uid, by_as=by.as_)
    session.execute("DELETE FROM psm_perimeters WHERE login = %s AND role = %s", [login, role])
    DIRECTORY.record(session, login, role, "revoke", at=at, by=by.uid, by_as=by.as_, perimeter={})
    _record(session, ctx, login, before, [r for r in before if r != role], by, False)
