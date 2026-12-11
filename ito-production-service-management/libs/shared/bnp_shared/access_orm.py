"""The rights over SQLAlchemy (bnp_shared.access explains them): the mixins of the two tables of an application and
Directory over a Session. Imported only through access (access.PersonMixin, access.Directory...): an application on
the contract alone never loads it."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional, Sequence, Tuple

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, and_, select, update
from sqlalchemy.orm import Mapped, Session, declared_attr, mapped_column

from bnp_shared.access import HISTORY_ACTIONS, AccessError, Declared, Member, RoleCatalog, perimeter_text
from bnp_shared.auth import AuthenticationError, normalise_login


class PersonMixin:
    """A person who may open the application. The table name is the application's (__tablename__)."""

    login: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(160), default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class RoleMixin:
    """One role held by one person; __people_table__ names the table of the people of the application."""

    __people_table__: str = ""

    @declared_attr.directive
    def __table_args__(cls) -> Tuple[Any, ...]:  # noqa: N805
        return (UniqueConstraint("login", "role"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    @declared_attr
    def login(cls) -> Mapped[str]:  # noqa: N805
        return mapped_column(ForeignKey("%s.login" % cls.__people_table__), index=True)

    role: Mapped[str] = mapped_column(String(30))
    granted_by: Mapped[str] = mapped_column(String(40), default="")
    granted_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class EndedRoleMixin(RoleMixin):
    """A role that is ended instead of deleted (0.39.0): ended_at set, the row kept, reopened when the role is given back.
    Opt-in: an application keeps RoleMixin until its migration adds the column (ALTER TABLE ... ADD COLUMN ended_at)."""

    ended_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class HistoryMixin:
    """The history of the rights of an application (<prefix>_role_history, 0.39.0): one row per grant, change or revoke,
    with the perimeter in JSON, who did it and as what. Never the e-mail. The table name is the application's. at is a
    naive datetime (DateTime without time zone), like granted_at and ended_at."""

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    login: Mapped[str] = mapped_column(String(40), index=True)
    role: Mapped[str] = mapped_column(String(30))
    perimeter: Mapped[str] = mapped_column(Text, default="{}")
    action: Mapped[str] = mapped_column(String(10))
    by_uid: Mapped[str] = mapped_column(String(40), default="")
    by_as: Mapped[str] = mapped_column(String(20), default="")
    at: Mapped[datetime] = mapped_column(DateTime)


class Directory:
    """People and roles of one application, over its two tables; with a role model on EndedRoleMixin, roles are ended
    and given back (revoke), and with history= (a model on HistoryMixin) every change is written in it."""

    def __init__(self, person_model: Any, role_model: Any, catalog: RoleCatalog, history: Any = None) -> None:
        self.person = person_model
        self.role = role_model
        self.catalog = catalog
        self.history = history
        self.ends = hasattr(role_model, "ended_at")

    def _active(self) -> Any:
        """The condition of an active role: every role without ended support."""
        return self.role.ended_at.is_(None) if self.ends else True

    def record(
        self,
        session: Session,
        login: str,
        role: str,
        action: str,
        *,
        at: datetime,
        by: str,
        by_as: str = "",
        perimeter: Optional[Dict[str, List[str]]] = None,
    ) -> None:
        """One row of the history; a Store with perimeters calls it with the perimeter given or replaced."""
        if self.history is None:
            raise AccessError("This application keeps no history of the rights")
        if action not in HISTORY_ACTIONS:
            raise AccessError("Unknown action: %s" % action)
        session.add(
            self.history(
                login=normalise_login(login), role=role, perimeter=perimeter_text(perimeter), action=action, by_uid=by, by_as=by_as, at=at
            )
        )
        session.flush()

    def anybody_declared(self, session: Session) -> bool:
        return session.scalars(select(self.person.login).limit(1)).first() is not None

    def declare(
        self,
        session: Session,
        login: str,
        role: str,
        *,
        at: datetime,
        name: str = "",
        email: str = "",
        by: str = "installation",
        by_as: str = "",
    ) -> Declared:
        """Add a person, or give an existing one one more role; the person is made active. Nothing is ever removed: an
        ended role given back is its row reopened (ended_at emptied, granted_by and granted_at rewritten)."""
        key = normalise_login(login)
        if not key:
            raise AccessError("Give the identifier of the person")
        if role not in self.catalog.labels:
            raise AccessError("Unknown role: %s" % role)
        person = session.get(self.person, key) or self.person(login=key, name=name or key, email=email, active=True)
        person.active = True
        session.add(person)
        session.flush()
        held = session.scalars(select(self.role).where(self.role.login == key, self.role.role == role)).first()
        granted = held is None
        if held is None:
            session.add(self.role(login=key, role=role, granted_by=by, granted_at=at))
            session.flush()
        elif self.ends and held.ended_at is not None:
            held.ended_at, held.granted_by, held.granted_at, granted = None, by, at, True
            session.flush()
        if self.history is not None:
            self.record(session, key, role, "grant" if granted else "change", at=at, by=by, by_as=by_as)
        return Declared(person, granted)

    def revoke(self, session: Session, login: str, role: str, *, at: datetime, by: str, by_as: str = "") -> bool:
        """End an active role (ended_at, the row kept); False when there is nothing to end. A person left without any
        active role is made inactive. Nothing is deleted."""
        if not self.ends:
            raise AccessError("This application does not keep ended roles")
        key = normalise_login(login)
        held = session.scalars(
            select(self.role).where(self.role.login == key, self.role.role == role, self.role.ended_at.is_(None))
        ).first()
        if held is None:
            return False
        held.ended_at = at
        session.flush()
        if self.history is not None:
            self.record(session, key, role, "revoke", at=at, by=by, by_as=by_as)
        left = session.scalars(select(self.role.id).where(self.role.login == key, self.role.ended_at.is_(None)).limit(1)).first()
        if left is None:
            session.execute(update(self.person).where(self.person.login == key).values(active=False))
            session.flush()
        return True

    def roles_held(self, session: Session, login: Optional[str] = None) -> List[Dict[str, Any]]:
        """Every role of the catalog held, active or ended, with its person (login, name, email, active, role, granted_by,
        granted_at, ended_at), by name: what a Store gives as holdings. One person when login is given."""
        ended = self.role.ended_at if self.ends else None
        columns = [self.person.login, self.person.name, self.person.email, self.person.active, self.role.role]
        columns += [self.role.granted_by, self.role.granted_at]
        query = select(*columns, *([ended] if ended is not None else [])).join(self.role, self.role.login == self.person.login)
        query = query.where(self.role.role.in_(self.catalog.order))
        if login is not None:
            query = query.where(self.person.login == normalise_login(login))
        found = []
        for row in session.execute(query.order_by(self.person.name, self.person.login, self.role.role)):
            item = dict(zip(("login", "name", "email", "active", "role", "granted_by", "granted_at"), row[:7], strict=True))
            item["ended_at"] = row[7] if ended is not None else None
            found.append(item)
        return found

    def ensure_people(self, session: Session, people: Sequence[Tuple[str, str, str]], *, at: datetime) -> List[Declared]:
        """Nobody declared at all: write these people (login, name, role), usually one per role, so that an application
        started on an empty base (the development server of the bank, 28/09/2026) can be opened at once. A base where
        somebody is declared is never touched."""
        if self.anybody_declared(session):
            return []
        return [self.declare(session, login, role, at=at, name=name) for login, name, role in people]

    def one_per_role(self) -> List[Tuple[str, str, str]]:
        """One person per role, named after it: the default people of a server started on an empty base."""
        return [(code.upper(), self.catalog.labels[code], code) for code in self.catalog.order]

    def member(self, session: Session, login: str) -> Member:
        """The connected person, with the roles known by this application: one query, the person and their roles
        (0.26.0, audit of performance of the shared layer, P6: two, at every request of every application)."""
        rows = session.execute(
            select(self.person.login, self.person.name, self.person.email, self.person.active, self.role.role)
            .outerjoin(self.role, and_(self.role.login == self.person.login, self._active()))
            .where(self.person.login == normalise_login(login))
        ).all()
        if not rows or not rows[0].active:
            raise AuthenticationError("%s is not a known active user of the application." % login)
        roles = frozenset(row.role for row in rows if row.role in self.catalog.labels)
        if not roles:
            raise AuthenticationError("%s has no role in this version of the application." % login)
        first = rows[0]
        return Member(first.login, first.name, first.email, roles)

    def sign_in_choices(self, session: Session) -> List[Tuple[str, str]]:
        """(login, label) of the active people who can open the application: the View as list, which stands in for the
        SSO. The label is the role; the name is added only when several people hold the same role. Somebody holding
        several roles is announced by the first one in the opening order."""
        order = self.catalog.order
        rows = session.execute(
            select(self.person.login, self.person.name, self.role.role)
            .join(self.role, self.role.login == self.person.login)
            .where(self.person.active.is_(True), self.role.role.in_(order), self._active())
            .order_by(self.person.name, self.person.login)
        )
        held: Dict[str, Tuple[str, List[str]]] = {}
        for login, name, role in rows:
            held.setdefault(login, (name or login, []))[1].append(role)
        people = sorted(
            ((order.index(next(r for r in order if r in roles)), login, name) for login, (name, roles) in held.items()), key=lambda p: p[0]
        )
        ranks = [rank for rank, _, _ in people]
        return [
            (login, self.catalog.choice(order[rank]) if ranks.count(rank) == 1 else "%s - %s" % (self.catalog.choice(order[rank]), name))
            for rank, login, name in people
        ]

    def default_login(self, session: Session) -> Optional[str]:
        """Who View as opens as before anybody has been chosen: the first of the list, None when nobody is declared."""
        choices = self.sign_in_choices(session)
        return choices[0][0] if choices else None
