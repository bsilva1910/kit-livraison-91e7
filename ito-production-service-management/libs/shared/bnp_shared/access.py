"""The mechanism of the rights: people, their roles, the View as list, the first people of a server.

The roles themselves belong to each application (their codes, labels, menus and home pages). The application declares
its two tables with the mixins below, keeping its own table names (tp_people, gc_roles...):

    class Person(PersonMixin, Base):
        __tablename__ = "tp_people"

    class RoleAssignment(RoleMixin, Base):
        __tablename__ = "tp_roles"
        __people_table__ = "tp_people"

then describes its roles once:

    ROLES = RoleCatalog(labels={"technical_admin": "Technical administrator", "goc": "GOC"},
                        choice_labels={"technical_admin": "Tech Admin", "goc": "GOC"},
                        opening_order=("goc", "technical_admin"))
    people = Directory(Person, RoleAssignment, ROLES)

An application on the contract alone (PostgreSQL) uses sql_access.People with the same RoleCatalog instead.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Dict, FrozenSet, Mapping, Optional, Sequence, Tuple


class AccessDenied(Exception):
    refusal = True  # an answer of the application, never a failure of a connector (calls.watch, 0.33.0)


class AccessError(Exception):
    """A declaration refused: no identifier, or a role the application does not know."""


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AccessDenied(message)


@dataclass(frozen=True)
class RoleCatalog:
    """The roles of one application: code -> label, the short name shown in View as, and the order of the View as list
    (the first role is the one the application opens on)."""

    labels: Mapping[str, str]
    choice_labels: Mapping[str, str] = field(default_factory=dict)
    opening_order: Sequence[str] = ()
    # What each role is limited to (droits.Dimension) and the roles that manage the rights of the others; both optional.
    dimensions: Mapping[str, Tuple[Dimension, ...]] = field(default_factory=dict)
    admin_roles: Tuple[str, ...] = ()

    def __post_init__(self) -> None:
        from bnp_shared import droits  # here and not above: droits imports this module

        for role in tuple(self.dimensions) + tuple(self.admin_roles):
            if role not in self.labels:
                raise ValueError("role %r is not in the labels of the catalog" % role)
        seen: Dict[str, Dimension] = {}
        for dimensions in self.dimensions.values():
            for dim in dimensions:
                if dim.kind == "common" and dim.code not in droits.COMMON:
                    raise ValueError("common dimension %r is not in the common referential" % dim.code)
                if seen.setdefault(dim.code, dim) != dim:
                    raise ValueError("dimension %r is defined twice in different ways" % dim.code)

    @property
    def codes(self) -> Tuple[str, ...]:
        return tuple(self.labels)

    @property
    def order(self) -> Tuple[str, ...]:
        """Every role once: the opening order first, then the others as declared."""
        return tuple(self.opening_order) + tuple(c for c in self.labels if c not in self.opening_order)

    def choice(self, role: str) -> str:
        return self.choice_labels.get(role, self.labels[role])


@dataclass(frozen=True)
class Member:
    """The connected person with the roles this application knows (other roles open nothing)."""

    login: str
    name: str
    email: str
    roles: FrozenSet[str]

    def has(self, *roles: str) -> bool:
        return bool(self.roles & set(roles))


@dataclass(frozen=True)
class Declared:
    person: Any
    granted: bool  # the role was new (or given back): the application writes it in its journal


# The actions written in the history of the rights (<prefix>_role_history, 0.39.0).
HISTORY_ACTIONS = ("grant", "change", "revoke")


def perimeter_text(perimeter: Optional[Mapping[str, Sequence[str]]]) -> str:
    """The perimeter of a history row: JSON with sorted keys, "{}" for a role without perimeter."""
    return json.dumps({k: list(v) for k, v in sorted((perimeter or {}).items())})


# END


# 0.20.0: the parts on SQLAlchemy live in access_orm.py and are loaded only when an application asks for them, so
# that an application on the contract alone (sql_access) runs without SQLAlchemy. Every import of before still works.
_ORM = (
    "PersonMixin",
    "RoleMixin",
    "EndedRoleMixin",
    "HistoryMixin",
    "Directory",
)

if TYPE_CHECKING:
    from bnp_shared.access_orm import Directory, EndedRoleMixin, HistoryMixin, PersonMixin, RoleMixin  # noqa: F401
    from bnp_shared.droits import Dimension


def __getattr__(name: str) -> Any:
    """The parts on SQLAlchemy, imported the first time an application asks for one of them (bnp_shared.access_orm)."""
    if name in _ORM:
        from bnp_shared import access_orm

        return getattr(access_orm, name)
    raise AttributeError("module %r has no attribute %r" % (__name__, name))
