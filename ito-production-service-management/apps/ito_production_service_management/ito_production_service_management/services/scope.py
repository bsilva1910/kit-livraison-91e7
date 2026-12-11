"""What a person reads of the contracts and the budget (lot 8, 10/12/2026, EX-098): the only place of the perimeter.

- BPE and CTO Office read everything.
- A Beneficiary reads the contracts of its Regent codes and the lines invoiced to them or served to them; a Service
  Owner the contracts and the lines of its services. Somebody with both reads what either lets them read.
- Without a perimeter, a Beneficiary or a Service Owner reads nothing: the BPE gives it on People.
- A Beneficiary alone never reads an initial charge, a discount or a unit cost (User.sees_costs): only what is invoiced.
"""

from __future__ import annotations

from typing import Any, Dict, List, Sequence, Tuple

from ito_production_service_management.services.access import User

Row = Dict[str, Any]
NONE_YET = "No perimeter is given to you yet: the BPE gives the entities or the services you read, on People."


def _code(value: Any) -> str:
    return "" if value is None else str(value).strip()


def budget(user: User, rows: Sequence[Row]) -> List[Row]:
    """The lines of the budget the person reads."""
    if user.sees_all:
        return list(rows)
    entities, services = user.entities, user.services
    return [
        r
        for r in rows
        if _code(r.get("recipient_code")) in entities
        or _code(r.get("beneficiary_code")) in entities
        or _code(r.get("service_code")) in services
    ]


def contracts(user: User, every: Sequence[Row], lines: Sequence[Row]) -> Tuple[List[Row], List[Row]]:
    """The contracts the person reads, and their services: a Service Owner reads only its own services of them."""
    if user.sees_all:
        return list(every), list(lines)
    entities, services = user.entities, user.services
    kept = [s for s in lines if _code(s.get("beneficiary_code")) in entities or _code(s.get("service_code")) in services]
    refs = {s["contract"] for s in kept}
    return [c for c in every if _code(c.get("beneficiary_code")) in entities or c["contract"] in refs], kept


def entity_codes(user: User, codes: Sequence[Tuple[str, str]]) -> List[Tuple[str, str]]:
    """The entities invoiced the person may read the invoice of (lot 6)."""
    return list(codes) if user.sees_all else [(c, n) for c, n in codes if c in user.entities]


def contract_refs(user: User, every: Sequence[Row], lines: Sequence[Row]) -> set[str]:
    return {c["contract"] for c in contracts(user, every, lines)[0]}


def nothing(user: User) -> bool:
    """A reader with no perimeter at all: the screens say so rather than an empty list."""
    return not user.sees_all and not user.entities and not user.services
