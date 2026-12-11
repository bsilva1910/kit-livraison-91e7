"""Declaring people and giving them a role. The first administrator is declared from the command line, because
there is nobody yet to do it from a screen."""

from __future__ import annotations

import logging
import re
from typing import List, Optional, Sequence

from bnp_shared.auth import normalise_login
from bnp_shared.postgres import quoted
from bnp_shared.sso import Identity
from ito_production_service_management.domain.names import person_name, plain
from ito_production_service_management.models import LOADS, PEOPLE, PREFS, ROLE_HISTORY, ROLES, SETTINGS, Person
from ito_production_service_management.services import journal
from ito_production_service_management.services.access import PEOPLE as PEOPLE_ROLES
from ito_production_service_management.services.access import ROLE_LABELS, TECH_ADMIN, TECH_ADMIN_BY_SETTINGS
from ito_production_service_management.services.context import ServiceContext, Work

LOG = logging.getLogger("ito_production_service_management.people")
LOGIN = re.compile(r"^[A-Z0-9][A-Z0-9._-]*$")


class AdminError(Exception):
    pass


def people(session: Work, active_only: bool = True, role: str = "", also: Sequence[str] = ()) -> List[Person]:
    """The declared people. With a role, only the ones who hold it, and the logins of also (who holds the item
    already, so that saving a window does not drop them)."""
    where: List[str] = []
    params: List[object] = []
    if active_only:
        where.append("active")
    if role:
        holding = "login IN (SELECT login FROM psm_roles WHERE role = %s AND ended_at IS NULL)"
        params.append(role)
        if also:
            holding = "(%s OR login = ANY(%%s))" % holding
            params.append(list(also))
        where.append(holding)
    return PEOPLE.find(session, " AND ".join(where), params, order='name COLLATE "C"')  # the order of SQLite: byte by byte


def declare(session: Work, ctx: ServiceContext, login: str, name: str = "", email: str = "", roles: Sequence[str] = ()) -> Person:
    """Add a person, or give an existing one more roles. Nothing is ever removed here."""
    key = normalise_login(login)
    if not key:
        raise AdminError("A person needs a login.")
    for role in roles:
        if role not in ROLE_LABELS:
            raise AdminError("Unknown role %r." % role)
        if role == TECH_ADMIN:  # the setting alone gives it (01/12/2026)
            raise AdminError(TECH_ADMIN_BY_SETTINGS)
    person = PEOPLE.get(session, key)
    if person is None:
        person = PEOPLE.insert(session, Person(login=key, name=person_name(name, key) or key, email=email.strip(), active=True))
    else:
        person.name = person_name(name, key) or person.name
        person.email = email.strip() or person.email
        person.active = True
        PEOPLE.update(session, person, "name", "email", "active")
    held = {r.role for r in ROLES.find(session, "login = %s AND ended_at IS NULL", [key])}
    for role in roles:
        if role not in held:  # a role ended before is opened again (droits partagés, 10/12/2026)
            PEOPLE_ROLES.declare(session, key, role, at=ctx.clock.now(), by="cli", by_as="cli")
    journal.record(
        session,
        at=ctx.clock.now(),
        actor="cli",
        action="person.declare",
        entity="person",
        entity_id=key,
        details={"roles": ", ".join(sorted(held | set(roles)))},
    )
    return person


def save(
    session: Work,
    ctx: ServiceContext,
    actor: str,
    login: str,
    name: str,
    email: str,
    roles: Sequence[str],
    active: bool = True,
    origin: str = "",
) -> Person:
    """Declare somebody, or change what they may do. Roles taken away are taken away here, unlike declare()."""
    key = normalise_login(login)
    if not key:
        raise AdminError("A person needs a login.")
    wanted = sorted({role for role in roles if role})
    for role in wanted:
        if role not in ROLE_LABELS:
            raise AdminError("Unknown role %r." % role)
    held = {r.role: r for r in ROLES.find(session, "login = %s AND ended_at IS NULL", [key], order="id")}
    if TECH_ADMIN in wanted:  # never written (consigne du 01/12/2026); a line left from before goes with this save
        if TECH_ADMIN not in held:
            raise AdminError(TECH_ADMIN_BY_SETTINGS)
        wanted.remove(TECH_ADMIN)
    person = PEOPLE.get(session, key)
    creating = person is None
    if person is None:
        person = PEOPLE.insert(session, Person(login=key, name=person_name(name, key) or key, email=email.strip(), active=active))
    else:
        person.name = person_name(name, key) or person.name
        person.email = email.strip()
        person.active = active
        PEOPLE.update(session, person, "name", "email", "active")
    # a role taken away ends, its row and its history kept; given back, it is opened again (droits partagés, 10/12/2026)
    for role in held:
        if role not in wanted:
            PEOPLE_ROLES.revoke(session, key, role, at=ctx.clock.now(), by=actor[:40], by_as=origin)
    for role in wanted:
        if role not in held:
            PEOPLE_ROLES.declare(session, key, role, at=ctx.clock.now(), by=actor[:40], by_as=origin)
    PEOPLE.update(session, person, "active")  # revoke makes a person without a role inactive: as the caller says
    journal.record(
        session,
        at=ctx.clock.now(),
        actor=actor,
        action="person.create" if creating else "person.update",
        entity="person",
        entity_id=key,
        details=dict(
            {"before": ", ".join(sorted(held)) or "no role", "after": ", ".join(wanted) or "no role", "active": active},
            **({"origin": origin} if origin else {}),
        ),
    )
    return person


def retire_tech_admin_lines(session: Work, ctx: ServiceContext) -> List[str]:
    """The lines Tech Admin written in the base before 01/12/2026 (consigne du 01/12/2026: Tech Admin comes from the
    setting TECH_ADMINS alone, "rien besoin en base pour ça"), taken away: the person stays, with their other roles.
    Called after the migrations, at each start and by the fictive data; nothing to do the second time. Each one
    journalled (person.update, origin TECH_ADMINS). Returns the logins changed."""
    done = []
    for row in ROLES.find(session, "role = %s", [TECH_ADMIN], order="login"):
        held = sorted(r.role for r in ROLES.find(session, "login = %s AND ended_at IS NULL", [row.login], order="id"))
        ROLES.delete(session, row)
        after = [r for r in held if r != TECH_ADMIN]
        journal.record(
            session,
            at=ctx.clock.now(),
            actor="cli",
            action="person.update",
            entity="person",
            entity_id=row.login,
            details={"before": ", ".join(held), "after": ", ".join(after) or "no role", "origin": "TECH_ADMINS"},
        )
        done.append(row.login)
    return done


# Every column that holds the login of a person (07/10/2026): what a change of login carries over. The journal is
# not among them: it is sealed, and the audit finds the name back through the line person.login.
LOGIN_COLUMNS = (
    (ROLES, "login"),
    (ROLES, "granted_by"),
    (ROLE_HISTORY, "login"),
    (ROLE_HISTORY, "by_uid"),
    (SETTINGS, "updated_by"),
    (PREFS, "login"),
    (LOADS, "loaded_by"),
    (LOADS, "undone_by"),
)


def rename(session: Work, ctx: ServiceContext, actor: str, old: str, new: str, fixed: Sequence[str] = (), origin: str = "") -> Person:
    """Change the login of a person (as in GovCo): somebody declared before the SSO is known comes with a login made
    from their name, to be replaced by the UID of the bank. Everything they hold follows (LOGIN_COLUMNS). fixed: the
    logins of TECH_ADMINS, which the settings would declare again at the next start."""
    before, after = normalise_login(old), normalise_login(new)
    person = PEOPLE.get(session, before)
    if person is None:
        raise AdminError("%s is not a declared person." % (before or "This login"))
    if not after:
        raise AdminError("A person needs a login.")
    if after == before:
        return person
    if len(after) > 40 or not LOGIN.match(after):
        raise AdminError("A login is made of letters, figures, dots, dashes and underscores, 40 at most: %r is not." % new.strip())
    if PEOPLE.get(session, after) is not None:
        raise AdminError("%s is already the login of somebody else." % after)
    if before in fixed:
        raise AdminError("%s is named in TECH_ADMINS: change it in the settings (.env), the next start declares the new one." % before)
    PEOPLE.insert(session, Person(login=after, name=person.name, email=person.email, active=person.active))
    for table, column in LOGIN_COLUMNS:
        # the names of the tables and columns of ITO Production Service Management (models), never typed by anybody
        session.execute(
            "UPDATE %s SET %s = %%s WHERE %s = %%s" % (quoted(table.name), quoted(column, 1), quoted(column, 1)),  # noqa: S608
            [after, before],
        )
    PEOPLE.delete_where(session, "login = %s", [before])
    journal.record(
        session,
        at=ctx.clock.now(),
        actor=actor,
        action="person.login",
        entity="person",
        entity_id=after,
        details=dict({"before": before, "after": after}, **({"origin": origin} if origin else {})),
    )
    found = PEOPLE.get(session, after)
    assert found is not None  # noqa: S101  written a moment ago
    return found


def _words(text: str) -> tuple:
    """Jean-Pierre DUPONT, JEAN.PIERRE.DUPONT and DUPONT Jean Pierre read the same: their words, without accents."""
    return tuple(sorted(w for w in re.split(r"[^A-Z0-9]+", plain(text).upper()) if w))


def sso_login_of(session: Work, identity: Identity, tech_admins: Sequence[str] = ()) -> str:
    """The login ITO Production Service Management knows the person of the SSO by, without writing anything: a UID (or login) of
    TECH_ADMINS as it is, declared or not (01/12/2026), the UID of the bank when a person holds it (People shows the
    login as UID), otherwise the login of the SSO (PRENOM.NOM)."""
    for given in (identity.uid, identity.login):
        if given and given in tech_admins:
            return given
    if identity.uid and PEOPLE.get(session, identity.uid) is not None:
        return identity.uid
    return identity.login


def sso_person(session: Work, ctx: ServiceContext, identity: Identity, fixed: Sequence[str] = ()) -> Optional[str]:
    """The login under which the application knows the person the SSO vouches for (the kit owner, 14/10/2026), None
    when nobody matches.

    The UID of the bank first (the kit owner, 14/10/2026: "matcher l'uid du sso avec l'uid de people"), then the login of the
    SSO (PRENOM.NOM), whatever the state of the person: somebody removed stays refused. Otherwise one active person
    only, found by the email the SSO gives, then by the words of the login against the login or the name of the people
    declared (a load writes JEAN.PIERRE.DUPONT where the SSO says JEAN-PIERRE.DUPONT). An active person found other than
    by the UID takes it as login when the SSO gives one, otherwise the login of the SSO (person.login, origin sso),
    once. Two candidates: nobody, the administrator settles it on People. The email of the SSO is written on the person
    who has none (person.email).
    """
    login, uid = identity.login, identity.uid
    for given in (uid, login):  # a technical administrator of the settings: nothing in the base needed (01/12/2026)
        if given and given in fixed:
            return given
    wanted = uid or login  # the login the person keeps: the UID of the bank, once the SSO gives it
    person = PEOPLE.get(session, uid) if uid else None
    if person is None and login:
        person = PEOPLE.get(session, login)
    if person is None and login:
        active = PEOPLE.find(session, "active", order="login")
        email = identity.email.strip().lower()
        found = [p for p in active if email and (p.email or "").strip().lower() == email]
        if not found:
            words = _words(login)
            found = [p for p in active if words and words in (_words(p.login), _words(p.name or ""))]
        if len(found) != 1:
            return None
        person = found[0]
    if person is None:
        return None
    if person.login != wanted and person.active:
        try:
            person = rename(session, ctx, wanted, person.login, wanted, fixed, origin="sso")
        except AdminError as exc:  # a login the people screen would refuse, or one held by TECH_ADMINS: kept as it is
            LOG.warning("SSO login %s kept as %s: %s", wanted, person.login, exc)
    if identity.email and not person.email:
        person.email = identity.email.strip()[:160]
        PEOPLE.update(session, person, "email")
        journal.record(
            session,
            at=ctx.clock.now(),
            actor=person.login,
            action="person.email",
            entity="person",
            entity_id=person.login,
            details={"after": person.email, "origin": "sso"},
        )
    return person.login
