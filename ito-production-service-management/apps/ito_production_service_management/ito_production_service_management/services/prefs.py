"""The view a person keeps of a page (lot 74, consigne du 19/11/2026): Variations opens on the budgets they compare, in
their order, and on their levels, until they go back to the default.

- What is kept is the address of the page, only the names it allows (the page says which), never a figure.
- Each person keeps their own; saving again replaces it. Each save and each reset goes to the journal.
"""

from __future__ import annotations

from typing import Collection, Optional
from urllib.parse import parse_qsl, urlencode

from ito_production_service_management.models import PREFS, UserPref
from ito_production_service_management.services import journal
from ito_production_service_management.services.context import ServiceContext, Work

VALUE_MAX = 4000  # an address of the page, never more


def clean(query: str, allowed: Collection[str]) -> str:
    """The address kept: the names the page allows, each value as sent, nothing else."""
    kept = [(k, v[:100]) for k, v in parse_qsl(query or "") if k in allowed and v]
    while kept and len(urlencode(kept)) > VALUE_MAX:
        kept.pop()  # a value whole, or not at all
    return urlencode(kept)


def of(session: Work, login: str, page: str) -> Optional[str]:
    """What this person keeps of the page, None when nothing."""
    found = PREFS.first(session, "login = %s AND page = %s", [login, page])
    return found.value if found else None


def save(session: Work, ctx: ServiceContext, login: str, page: str, query: str, allowed: Collection[str]) -> str:
    """Keeps the view of the page (an empty one: back to the default)."""
    value = clean(query, allowed)
    if not value:
        reset(session, ctx, login, page)
        return value
    found = PREFS.first(session, "login = %s AND page = %s", [login, page])
    if found is None:
        PREFS.insert(session, UserPref(login=login, page=page, value=value, at=ctx.clock.now()))
    else:
        found.value, found.at = value, ctx.clock.now()
        PREFS.update(session, found, "value", "at")
    journal.write(session, ctx, login, "view.save", "page", page, {"view": value})
    return value


def reset(session: Work, ctx: ServiceContext, login: str, page: str) -> bool:
    """Back to the default view of the page; False when nothing was kept."""
    found = PREFS.first(session, "login = %s AND page = %s", [login, page])
    if found is None:
        return False
    PREFS.delete(session, found)
    journal.write(session, ctx, login, "view.reset", "page", page, {"view": found.value})
    return True
