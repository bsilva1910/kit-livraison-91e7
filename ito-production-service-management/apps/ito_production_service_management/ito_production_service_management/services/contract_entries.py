"""The contracts created in the tool (lot 4, 10/12/2026; EX-058 to EX-060, EX-070).

- A contract starts as a draft with its SC reference alone, is completed, then validated once its mandatory fields are
  filled: the request type (New contract, Repapering / update), the Regent codes of the beneficiary and of the provider.
  The entities are chosen in the legend of the Regent codes of the budget file in place, never typed.
- Its services are dated lines: subscribed from a day, ended on another; the contract reads as it was at any date.
- Every change of a field keeps its value before, who asked, the action done and the link of the mail of the request.
- Kept apart from the register loaded (decision of the kit owner, 10/12/2026): a contract of the register is not
  created again here; one the register brings later is flagged on the screen.

Hypotheses to confirm with the team: the steps between the draft and the validated contract, and the full list of its
fields (both awaited by mail after the workshop); a validated contract still changes, its mandatory fields kept.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Dict, List, Mapping, Optional, Tuple

from ito_production_service_management.models import (
    CONTRACT_CHANGES,
    CONTRACTS,
    TOOL_CONTRACT_SERVICES,
    TOOL_CONTRACTS,
    ContractChange,
    ToolContract,
    ToolContractService,
)
from ito_production_service_management.services import business, journal
from ito_production_service_management.services import entities as known_entities
from ito_production_service_management.services.budget_entries import EntryError, Why
from ito_production_service_management.services.contracts_file import contract_of

REQUEST_TYPES = ("New contract", "Repapering / update")
CRITICALITIES = ("Critical", "Not Critical")
REGIONS = ("AMER", "APAC", "EMEA", "MEA")
DRAFT, VALIDATED = "Draft", "Validated"
# The fields a form changes, and their labels; the mandatory ones to validate
FIELDS = {
    "reference": "SC reference",
    "request_type": "Request type",
    "beneficiary_code": "Beneficiary (Regent code)",
    "provider_code": "Provider (Regent code)",
    "region": "Region",
    "document_type": "Document type",
    "document_link": "Link of the document",
    "comment": "Comment",
}
MANDATORY = ("reference", "request_type", "beneficiary_code", "provider_code")


def entities(session: Any) -> Dict[str, str]:
    """The entities to choose from (lot 10: the entity referential, else the legend of the budget file), code -> name;
    a closed entity is no longer chosen."""
    return known_entities.names(session, closed=False)


def catalogue(session: Any) -> Dict[str, str]:
    """The services of the catalogue that can be chosen (lot 9: the file and the tool, not retired), code -> name."""
    from ito_production_service_management.services import catalogue as services_of  # the catalogue leans on this module

    return services_of.names(session)


def in_register(session: Any, contract_ref: str) -> bool:
    load = business.current(session, business.CONTRACTS)
    return load is not None and CONTRACTS.count(session, "load_id = %s AND contract_ref = %s", [load.id, contract_ref]) > 0


def missing(contract: ToolContract) -> List[str]:
    """The mandatory fields still empty: a draft cannot be validated before they are filled."""
    return [FIELDS[name] for name in MANDATORY if not str(getattr(contract, name) or "").strip()]


def _cleaned(session: Any, given: Mapping[str, str]) -> Dict[str, str]:
    values = {name: str(given.get(name) or "").strip()[:1000] for name in FIELDS}
    if not values["reference"]:
        raise EntryError("A contract starts with its SC reference.")
    if values["request_type"] and values["request_type"] not in REQUEST_TYPES:
        raise EntryError("The request type is New contract or Repapering / update.")
    if values["region"] and values["region"] not in REGIONS:
        raise EntryError("The region is one of %s." % ", ".join(REGIONS))
    if values["document_link"] and not values["document_link"].startswith(("https://", "http://")):
        raise EntryError("The link of the document starts with https://.")
    known = entities(session)
    for side in ("beneficiary_code", "provider_code"):
        if values[side] and values[side] not in known:
            raise EntryError("The %s is chosen among the entities known." % FIELDS[side].split(" (")[0].lower())
    return values


def _named(session: Any, contract: ToolContract) -> None:
    known = entities(session)
    contract.beneficiary_entity = known.get(contract.beneficiary_code, "")
    contract.provider_entity = known.get(contract.provider_code, "")


def _same_ref(session: Any, contract_ref: str, but: Optional[int] = None) -> None:
    for other in TOOL_CONTRACTS.find(session, "contract_ref = %s", [contract_ref]):
        if other.id != but:
            raise EntryError("The contract %s is already in the tool." % contract_ref)
    if in_register(session, contract_ref):
        raise EntryError("The contract %s is in the register loaded: it is not created again here." % contract_ref)


def create(session: Any, given: Mapping[str, str], *, by: str, at: datetime) -> ToolContract:
    """A contract created as a draft: its SC reference at least."""
    values = _cleaned(session, given)
    contract_ref = contract_of(values["reference"])[0]
    _same_ref(session, contract_ref)
    contract = ToolContract(contract_ref=contract_ref, reference=values["reference"], created_by=by, created_at=at)
    for name, value in values.items():
        setattr(contract, name, value)
    _named(session, contract)
    TOOL_CONTRACTS.insert(session, contract)
    journal.record(session, at=at, actor=by, action="contract.create", entity="contract", entity_id=contract_ref, details=values)
    return contract


def get(session: Any, contract_id: int) -> ToolContract:
    found = TOOL_CONTRACTS.get(session, contract_id)
    if found is None:
        raise EntryError("This contract is no longer in the tool.")
    return found


def update(session: Any, contract_id: int, given: Mapping[str, str], *, why: Why, by: str, at: datetime) -> List[ContractChange]:
    """The fields of a contract changed, each with its value before (EX-070); a validated contract keeps its
    mandatory fields."""
    contract = get(session, contract_id)
    values = _cleaned(session, given)
    changed = [name for name in FIELDS if values[name] != getattr(contract, name)]
    if not changed:
        raise EntryError("Nothing changes: the contract already says this.")
    why = why.checked()
    if "reference" in changed:
        contract_ref = contract_of(values["reference"])[0]
        _same_ref(session, contract_ref, but=contract.id)
        contract.contract_ref = contract_ref
    done = []
    for name in changed:
        done.append(
            CONTRACT_CHANGES.insert(
                session,
                ContractChange(
                    contract_id=contract.id,
                    field=name,
                    before=getattr(contract, name),
                    after=values[name],
                    requested_by=why.requested_by,
                    action=why.action,
                    mail_link=why.mail_link,
                    changed_by=by,
                    changed_at=at,
                ),
            )
        )
        setattr(contract, name, values[name])
    if contract.state == VALIDATED and missing(contract):
        raise EntryError("A validated contract keeps its mandatory fields: %s." % ", ".join(missing(contract)))
    _named(session, contract)
    TOOL_CONTRACTS.update(session, contract, "contract_ref", "beneficiary_entity", "provider_entity", *changed)
    journal.record(
        session,
        at=at,
        actor=by,
        action="contract.change",
        entity="contract",
        entity_id=contract.contract_ref,
        details={
            "changed": {c.field: [c.before, c.after] for c in done},
            "requested_by": why.requested_by,
            "action": why.action,
            "mail_link": why.mail_link,
        },
    )
    return done


def validate(session: Any, contract_id: int, *, by: str, at: datetime) -> ToolContract:
    """A draft validated: its mandatory fields filled."""
    contract = get(session, contract_id)
    if contract.state == VALIDATED:
        raise EntryError("This contract is already validated.")
    left = missing(contract)
    if left:
        raise EntryError("Fill %s before validating the contract." % ", ".join(left))
    contract.state, contract.validated_by, contract.validated_at = VALIDATED, by, at
    TOOL_CONTRACTS.update(session, contract, "state", "validated_by", "validated_at")
    journal.record(session, at=at, actor=by, action="contract.validate", entity="contract", entity_id=contract.contract_ref)
    return contract


# ---------------------------------------------------------------- the dated services


def services(session: Any, contract_id: int) -> List[ToolContractService]:
    return TOOL_CONTRACT_SERVICES.find(session, "contract_id = %s", [contract_id], order="valid_from, service_code, id")


def at_date(lines: List[ToolContractService], day: date) -> List[ToolContractService]:
    """The services subscribed on that day: begun, not yet ended (valid_to is the last day)."""
    return [s for s in lines if s.valid_from <= day and (s.valid_to is None or day <= s.valid_to)]


def add_service(
    session: Any, contract_id: int, *, code: str, criticality: str, valid_from: Optional[date], by: str, at: datetime
) -> ToolContractService:
    """A service of the catalogue subscribed from a day; the same service is not subscribed twice at once."""
    contract = get(session, contract_id)
    known = catalogue(session)
    if code not in known:
        raise EntryError("Choose a service of the catalogue.")
    if criticality and criticality not in CRITICALITIES:
        raise EntryError("The criticality is Critical or Not Critical.")
    if valid_from is None:
        raise EntryError("Say the day the service starts.")
    for line in services(session, contract.id):
        if line.service_code == code and (line.valid_to is None or valid_from <= line.valid_to):
            raise EntryError("%s is already subscribed by this contract on that day: end it first." % code)
    line = TOOL_CONTRACT_SERVICES.insert(
        session,
        ToolContractService(
            contract_id=contract.id,
            service_code=code,
            service_text="%s - %s" % (code, known[code]),
            criticality=criticality,
            valid_from=valid_from,
            added_by=by,
            added_at=at,
        ),
    )
    journal.record(
        session,
        at=at,
        actor=by,
        action="contract.service",
        entity="contract",
        entity_id=contract.contract_ref,
        details={"added": code, "from": valid_from.isoformat(), "criticality": criticality},
    )
    return line


def end_service(session: Any, line_id: int, *, valid_to: Optional[date], by: str, at: datetime) -> ToolContractService:
    """A service ended: its last day."""
    line = TOOL_CONTRACT_SERVICES.get(session, line_id)
    if line is None:
        raise EntryError("This service is no longer in the contract.")
    if line.valid_to is not None:
        raise EntryError("This service already ends on %s." % line.valid_to.strftime("%d/%m/%Y"))
    if valid_to is None or valid_to < line.valid_from:
        raise EntryError("The last day of a service comes after its first, %s." % line.valid_from.strftime("%d/%m/%Y"))
    line.valid_to = valid_to
    TOOL_CONTRACT_SERVICES.update(session, line, "valid_to")
    contract = get(session, line.contract_id)
    journal.record(
        session,
        at=at,
        actor=by,
        action="contract.service",
        entity="contract",
        entity_id=contract.contract_ref,
        details={"ended": line.service_code, "to": valid_to.isoformat()},
    )
    return line


@dataclass(frozen=True)
class Step:
    at: datetime
    by: str
    what: str
    requested_by: str = ""
    action: str = ""
    mail_link: str = ""


def history(session: Any, contract: ToolContract) -> List[Step]:
    """What happened to a contract, the latest first: created, each field changed, its services, validated."""
    steps = [Step(contract.created_at, contract.created_by, "Created as a draft")]
    for change in CONTRACT_CHANGES.find(session, "contract_id = %s", [contract.id], order="id"):
        steps.append(
            Step(
                change.changed_at,
                change.changed_by,
                "%s: %s → %s" % (FIELDS.get(change.field, change.field), change.before or "empty", change.after or "empty"),
                change.requested_by,
                change.action,
                change.mail_link,
            )
        )
    for line in services(session, contract.id):
        steps.append(
            Step(line.added_at, line.added_by, "%s subscribed from %s" % (line.service_code, line.valid_from.strftime("%d/%m/%Y")))
        )
    if contract.validated_at is not None:
        steps.append(Step(contract.validated_at, contract.validated_by or "", "Validated"))
    order = sorted(enumerate(steps), key=lambda pair: (pair[1].at, pair[0]), reverse=True)  # the same time: the later step first
    return [step for _, step in order]


def all_contracts(session: Any) -> List[Tuple[ToolContract, List[ToolContractService]]]:
    """Every contract of the tool with its services."""
    lines: Dict[int, List[ToolContractService]] = {}
    for line in TOOL_CONTRACT_SERVICES.find(session, order="valid_from, id"):
        lines.setdefault(line.contract_id, []).append(line)
    return [(c, lines.get(c.id, [])) for c in TOOL_CONTRACTS.find(session, order="contract_ref")]
