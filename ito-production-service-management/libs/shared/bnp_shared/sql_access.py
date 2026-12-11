"""People and roles of an application through the contract (interfaces), for an application whose database is
reached by the library of the bank (18/11/2026): the same rules as access.Directory, which stays for the applications on
SQLAlchemy, with the same catalog of roles (access.RoleCatalog) and the same Member.

The application keeps its own two tables, in its own schema, created by one of its migrations (ddl() gives the
statements to copy into it):

    PEOPLE = sql_access.People(CATALOG, people="bd_people", roles="bd_roles")
    with database.transaction() as work:
        PEOPLE.declare(work, "jdupont", "steward", at=clock.now(), name="J. Dupont")
    member = PEOPLE.member(database, "jdupont")        # a read: the database itself, or the work of a transaction

A reader is anything with read() (interfaces.Database, or interfaces.Writes inside a transaction); a writer is the work
of a transaction. Nothing is ever removed: a person is made inactive, a role stays written.

0.39.0, opt-in once the migration of the application has added what ddl_droits() gives: ended=True ends a role instead
of deleting it (revoke) and reopens its row when it is given back; history="<prefix>_role_history" writes every grant,
change and revoke. Without them, the statements are exactly those of before.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, List, Optional, Protocol, Sequence, Tuple

from bnp_shared import interfaces
from bnp_shared.access import HISTORY_ACTIONS, AccessError, Member, RoleCatalog, perimeter_text
from bnp_shared.auth import AuthenticationError, normalise_login
from bnp_shared.postgres import quoted


class Reader(Protocol):
    def read(self, query: str, params: interfaces.Params = None, limit: Optional[int] = None) -> List[Dict[str, Any]]: ...


@dataclass(frozen=True)
class Person:
    login: str
    name: str
    email: str
    active: bool


@dataclass(frozen=True)
class Declared:
    person: Person
    granted: bool  # the role was new (or given back): the application writes it in its journal


class People:
    """People and roles of one application, over its two tables."""

    def __init__(
        self, catalog: RoleCatalog, people: str = "people", roles: str = "roles", *, ended: bool = False, history: str = ""
    ) -> None:
        self.catalog = catalog
        self.people, self.roles = quoted(people), quoted(roles)  # names only: refused otherwise, at start-up
        self._index = quoted(roles.split(".")[-1] + "_login", 1)
        self.ended = ended
        self.history = quoted(history) if history else ""
        self._history_index = quoted(history.split(".")[-1] + "_login", 1) if history else ""
        self._active = " AND r.ended_at IS NULL" if ended else ""

    def ddl_droits(self) -> str:
        """What 0.39.0 adds, for a migration of the application: the end of a role, and the history table when named.
        ended_at and at are naive timestamps (timestamp without time zone), like granted_at."""
        sql = "ALTER TABLE %s ADD COLUMN ended_at timestamp;\n" % self.roles
        if self.history:
            sql += (
                "CREATE TABLE %(h)s (\n    id bigserial PRIMARY KEY,\n    login varchar(40) NOT NULL,\n    role varchar(30) NOT NULL,\n"
                "    perimeter text NOT NULL DEFAULT '{}',\n    action varchar(10) NOT NULL,\n"
                "    by_uid varchar(40) NOT NULL DEFAULT '',\n    by_as varchar(20) NOT NULL DEFAULT '',\n    at timestamp NOT NULL);\n"
                "CREATE INDEX %(i)s ON %(h)s (login);\n" % {"h": self.history, "i": self._history_index}
            )
        return sql

    def record(
        self,
        work: interfaces.Writes,
        login: str,
        role: str,
        action: str,
        *,
        at: datetime,
        by: str,
        by_as: str = "",
        perimeter: Optional[Dict[str, List[str]]] = None,
    ) -> None:
        """One row of the history; a Store with perimeters calls it with the perimeter given or replaced. Never the e-mail."""
        if not self.history:
            raise AccessError("This application keeps no history of the rights")
        if action not in HISTORY_ACTIONS:
            raise AccessError("Unknown action: %s" % action)
        work.execute(
            "INSERT INTO %s (login, role, perimeter, action, by_uid, by_as, at) VALUES (%%s, %%s, %%s, %%s, %%s, %%s, %%s)" % self.history,
            [normalise_login(login), role, perimeter_text(perimeter), action, by, by_as, at],
        )

    def ddl(self) -> str:
        """The statements that create the two tables, for the first migration of the application."""
        return (
            "CREATE TABLE %(p)s (\n    login varchar(40) PRIMARY KEY,\n    name varchar(120) NOT NULL,\n"
            "    email varchar(160) NOT NULL DEFAULT '',\n    active boolean NOT NULL DEFAULT true);\n"
            "CREATE TABLE %(r)s (\n    id bigserial PRIMARY KEY,\n"
            "    login varchar(40) NOT NULL REFERENCES %(p)s (login),\n    role varchar(30) NOT NULL,\n"
            "    granted_by varchar(40) NOT NULL DEFAULT '',\n    granted_at timestamp,\n    UNIQUE (login, role));\n"
            "CREATE INDEX %(i)s ON %(r)s (login);\n" % {"p": self.people, "r": self.roles, "i": self._index}
        )

    def anybody_declared(self, reader: Reader) -> bool:
        return bool(reader.read("SELECT 1 AS one FROM %s LIMIT 1" % self.people))

    def person(self, reader: Reader, login: str) -> Optional[Person]:
        rows = reader.read("SELECT login, name, email, active FROM %s WHERE login = %%s" % self.people, [normalise_login(login)])
        return Person(**rows[0]) if rows else None

    def declare(
        self,
        work: interfaces.Writes,
        login: str,
        role: str,
        *,
        at: datetime,
        name: str = "",
        email: str = "",
        by: str = "installation",
        by_as: str = "",
    ) -> Declared:
        """Add a person, or give an existing one one more role; the person is made active. Nothing is ever removed: with
        ended roles, a role given back is its row reopened (ended_at emptied, granted_by and granted_at rewritten)."""
        key = normalise_login(login)
        if not key:
            raise AccessError("Give the identifier of the person")
        if role not in self.catalog.labels:
            raise AccessError("Unknown role: %s" % role)
        row = work.read(
            "INSERT INTO %s (login, name, email, active) VALUES (%%s, %%s, %%s, true) "
            "ON CONFLICT (login) DO UPDATE SET active = true RETURNING login, name, email, active" % self.people,
            [key, name or key, email],
        )[0]
        if self.ended:
            granted = work.read(
                "INSERT INTO %s AS r (login, role, granted_by, granted_at) VALUES (%%s, %%s, %%s, %%s) "
                "ON CONFLICT (login, role) DO UPDATE SET ended_at = NULL, granted_by = EXCLUDED.granted_by, "
                "granted_at = EXCLUDED.granted_at WHERE r.ended_at IS NOT NULL RETURNING r.id" % self.roles,
                [key, role, by, at],
            )
        else:
            granted = work.read(
                "INSERT INTO %s (login, role, granted_by, granted_at) VALUES (%%s, %%s, %%s, %%s) "
                "ON CONFLICT (login, role) DO NOTHING RETURNING id" % self.roles,
                [key, role, by, at],
            )
        if self.history:
            self.record(work, key, role, "grant" if granted else "change", at=at, by=by, by_as=by_as)
        return Declared(Person(**row), bool(granted))

    def revoke(self, work: interfaces.Writes, login: str, role: str, *, at: datetime, by: str, by_as: str = "") -> bool:
        """End an active role (ended_at, the row kept); False when there is nothing to end. A person left without any
        active role is made inactive. Nothing is deleted."""
        if not self.ended:
            raise AccessError("This application does not keep ended roles")
        key = normalise_login(login)
        ended = work.read(
            "UPDATE %s SET ended_at = %%s WHERE login = %%s AND role = %%s AND ended_at IS NULL RETURNING id" % self.roles, [at, key, role]
        )
        if not ended:
            return False
        if self.history:
            self.record(work, key, role, "revoke", at=at, by=by, by_as=by_as)
        work.execute(
            "UPDATE %s p SET active = false WHERE p.login = %%s "
            "AND NOT EXISTS (SELECT 1 FROM %s r WHERE r.login = p.login AND r.ended_at IS NULL)" % (self.people, self.roles),
            [key],
        )
        return True

    def roles_held(self, reader: Reader, login: Optional[str] = None) -> List[Dict[str, Any]]:
        """Every role of the catalog held, active or ended, with its person (login, name, email, active, role, granted_by,
        granted_at, ended_at), by name: what a Store gives as holdings. One person when login is given."""
        where = "r.role = ANY(%s)"
        params: List[Any] = [list(self.catalog.order)]
        if login is not None:
            where += " AND p.login = %s"
            params.append(normalise_login(login))
        return reader.read(
            "SELECT p.login, p.name, p.email, p.active, r.role, r.granted_by, r.granted_at, %s FROM %s p JOIN %s r ON r.login = p.login "
            "WHERE %s ORDER BY p.name, p.login, r.role"
            % ("r.ended_at" if self.ended else "NULL AS ended_at", self.people, self.roles, where),
            params,
        )

    def ensure_people(self, work: interfaces.Writes, people: Sequence[Tuple[str, str, str]], *, at: datetime) -> List[Declared]:
        """Nobody declared at all: write these people (login, name, role), so that an application started on an empty
        base can be opened at once. A base where somebody is declared is never touched."""
        if self.anybody_declared(work):
            return []
        return [self.declare(work, login, role, at=at, name=name) for login, name, role in people]

    def one_per_role(self) -> List[Tuple[str, str, str]]:
        """One person per role, named after it: the default people of a server started on an empty base."""
        return [(code.upper(), self.catalog.labels[code], code) for code in self.catalog.order]

    def member(self, reader: Reader, login: str) -> Member:
        """The connected person, with the roles known by this application: one query, the person and their roles
        (0.26.0, audit of performance of the shared layer, P6: two, at every request of every application)."""
        rows = reader.read(
            "SELECT p.login, p.name, p.email, p.active, r.role FROM %s p LEFT JOIN %s r ON r.login = p.login%s "
            "WHERE p.login = %%s" % (self.people, self.roles, self._active),
            [normalise_login(login)],
        )
        if not rows or not rows[0]["active"]:
            raise AuthenticationError("%s is not a known active user of the application." % login)
        roles = frozenset(r["role"] for r in rows if r["role"] in self.catalog.labels)
        if not roles:
            raise AuthenticationError("%s has no role in this version of the application." % login)
        first = rows[0]
        return Member(first["login"], first["name"], first["email"], roles)

    def sign_in_choices(self, reader: Reader) -> List[Tuple[str, str]]:
        """(login, label) of the active people who can open the application: the View as list. The label is the role;
        the name is added only when several people hold the same role; somebody holding several roles is announced by
        the first one in the opening order."""
        order = self.catalog.order
        rows = reader.read(
            "SELECT p.login, p.name, r.role FROM %s p JOIN %s r ON r.login = p.login "
            "WHERE p.active AND r.role = ANY(%%s)%s ORDER BY p.name, p.login" % (self.people, self.roles, self._active),
            [list(order)],
        )
        held: Dict[str, Tuple[str, List[str]]] = {}
        for row in rows:
            held.setdefault(row["login"], (row["name"] or row["login"], []))[1].append(row["role"])
        people = sorted(
            ((order.index(next(r for r in order if r in roles)), login, name) for login, (name, roles) in held.items()), key=lambda p: p[0]
        )
        ranks = [rank for rank, _, _ in people]
        return [
            (login, self.catalog.choice(order[rank]) if ranks.count(rank) == 1 else "%s - %s" % (self.catalog.choice(order[rank]), name))
            for rank, login, name in people
        ]

    def default_login(self, reader: Reader) -> Optional[str]:
        """Who View as opens as before anybody has been chosen: the first of the list, None when nobody is declared."""
        choices = self.sign_in_choices(reader)
        return choices[0][0] if choices else None
