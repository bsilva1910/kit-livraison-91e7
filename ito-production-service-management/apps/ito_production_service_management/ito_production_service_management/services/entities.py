"""The entities the tool knows (lot 10, 11/12/2026, EX-103): the one place every screen and every check reads them.

The entity referential loaded (services/entities_file.py) is the source: its Regent codes and the names of the legal
entities, written as in the official referential of the bank. Until it is loaded, the legend of the Regent codes of the
budget file in place stands in for it, as in lots 2 to 8. An entity is chosen from this list, never typed.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Dict, List

from ito_production_service_management.models import ENTITIES
from ito_production_service_management.services import business

REFERENTIAL, LEGEND = "referential", "legend"
WHERE = {REFERENTIAL: "the entity referential", LEGEND: "the legend of the budget file"}


@dataclass(frozen=True)
class Known:
    code: str
    name: str
    country: str = ""
    business_line: str = ""
    closed: bool = False


def source(session: Any) -> str:
    """Where the entities come from: the referential, the legend of the budget file, or nowhere yet ("")."""
    if business.current(session, business.ENTITIES_KIND) is not None:
        return REFERENTIAL
    return LEGEND if business.current(session, business.BUDGET_KIND) is not None else ""


def known(session: Any) -> List[Known]:
    """Every entity known, by name."""
    referential = business.current(session, business.ENTITIES_KIND)
    load = referential or business.current(session, business.BUDGET_KIND)
    if load is None:
        return []
    out = []
    for e in ENTITIES.find(session, "load_id = %s", [load.id], order="name, regent_code"):
        more = json.loads(e.details or "{}") if referential is not None else {}
        more = more if isinstance(more, dict) else {}
        out.append(Known(e.regent_code, e.name, more.get("country", ""), more.get("business_line", ""), more.get("status") == "Closed"))
    return out


def names(session: Any, *, closed: bool = True) -> Dict[str, str]:
    """code -> name; closed=False: only those that can still be chosen."""
    return {e.code: e.name for e in known(session) if closed or not e.closed}


def referential(session: Any) -> Dict[str, str]:
    """code -> name of the referential alone (empty until it is loaded): the names every grid shows."""
    return names(session) if source(session) == REFERENTIAL else {}
