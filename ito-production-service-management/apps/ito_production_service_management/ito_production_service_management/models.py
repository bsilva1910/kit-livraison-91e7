"""Tables of the application (prefix psm_).

Lot 1 (the socle, 10/12/2026) holds who may open the application and what they did: the people, their roles and the
history of their rights, the seals of the audit trail, the settings an administrator changes on a screen, the view a
person keeps of a page, and every file loaded (its rows kept in Data Platform first).

Lot 2 (10/12/2026) holds what the three files of the business bring: the entities (the legend of the Regent codes of the
budget file), the services of the catalogue, the contracts (one version a row of the register, its services, chases and
annual reviews) and the lines of budget. Every row carries the load it came from (load_id): every load is kept, so the
whole history stays, and what the screens read is the last load not undone of its kind (of its year and category for
the budget, services/business.py). What a load said of its rows (refused, to look at) is kept in psm_load_notes.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Dict, Optional, Tuple, cast

from bnp_shared.sql_journal import Event as AuditEvent  # noqa: F401  (the shared table audit_events, read by the journal)
from bnp_shared.sql_store import Table
from ito_production_service_management.domain.names import person_name

PEOPLE_TABLE, ROLES_TABLE, ROLE_HISTORY_TABLE = (
    "psm_people",
    "psm_roles",
    "psm_role_history",
)  # services/access.py: bnp_shared.sql_access.People
SEALS_TABLE = "psm_journal_seals"  # services/journal.py: bnp_shared.sql_journal.AuditLog (and the shared audit_events)
# The id of a row not written yet: the database numbers it at insert (Table.insert sets it back on the row). Typed int,
# as every row read from the base has one
NEW = cast(int, None)


class Named[T](Table[T]):
    """A table whose name column is read as People writes it (domain/names.py) on every screen, whatever the base holds;
    written as given. A query of the column outside the table reads it through person_name too."""

    def _make(self, found: Dict[str, Any]) -> T:
        if found.get("name"):
            found = dict(found, name=person_name(found["name"]))
        return super()._make(found)


@dataclass(kw_only=True, eq=False)
class Person:
    """login (the UID of the bank once the SSO gives it), name, email, active: the columns of bnp-shared."""

    login: str
    name: str = ""
    email: str = ""
    active: bool = True


@dataclass(kw_only=True, eq=False)
class RoleAssignment:
    """A role held by a person (bnp_shared.sql_access.People writes them). A role taken away ends (ended_at): the row
    stays, read by nothing that opens the application."""

    id: int = NEW
    login: str
    role: str
    granted_by: str = ""
    granted_at: Optional[datetime] = None
    ended_at: Optional[datetime] = None


@dataclass(kw_only=True, eq=False)
class RoleHistory:
    """Every grant, change and revoke of a role, with its perimeter in JSON (bnp_shared.sql_access.People.record)."""

    id: int = NEW
    login: str
    role: str
    perimeter: str = "{}"
    action: str
    by_uid: str = ""
    by_as: str = ""
    at: datetime


@dataclass(kw_only=True, eq=False)
class Setting:
    """A value the application keeps between two starts, one line per key (the last check of the journal). A key with
    no line takes the default written in the code."""

    key: str
    value: str = ""
    updated_at: Optional[datetime] = None
    updated_by: str = ""


@dataclass(kw_only=True, eq=False)
class UserPref:
    """What a person keeps of a page: the grouping, the columns and the filters of a grid, as the address of the page says
    them; read when the page opens without any."""

    id: int = NEW
    login: str
    page: str
    value: str
    at: datetime


@dataclass(kw_only=True, eq=False)
class Load:
    """A file loaded (the register of the contracts, the masterfile of the services, the budget file...): its rows are
    kept in Data Platform first (data_source, data_load), then read back and loaded here. What it added carries its id,
    so that the last one can be undone. A withdrawal from Data still due when Data did not answer: data_withdraw_due."""

    id: int = NEW
    kind: str
    file_name: str = ""
    loaded_at: datetime
    loaded_by: str
    rows: int = 0
    journal_id: int = 0  # its line in the journal: a change after it leans on it
    data_source: Optional[str] = None
    data_load: Optional[int] = None
    data_withdraw_due: bool = False
    undone_at: Optional[datetime] = None
    undone_by: Optional[str] = None


@dataclass(kw_only=True, eq=False)
class LoadNote:
    """What a load said of one row of its file: refused (not loaded) or to look at (loaded, flagged), with the reason."""

    id: int = NEW
    load_id: int
    sheet: str = ""
    row_no: int = 0
    level: str  # refused, flagged
    text: str


@dataclass(kw_only=True, eq=False)
class Entity:
    """An entity of the group, known by its Regent code (the legend of the Regent codes of the budget file)."""

    id: int = NEW
    load_id: int
    regent_code: str
    name: str = ""
    details: str = "{}"  # the other columns of the legend, in JSON


@dataclass(kw_only=True, eq=False)
class Service:
    """A service or sub-service of the catalogue, keyed by the code at the head of its Catalogue Name (SC123, SC123-A)."""

    id: int = NEW
    load_id: int
    row_no: int = 0
    code: str
    parent_code: str = ""  # SC123 for SC123-A
    reference: str = ""
    name: str = ""
    status: str = ""  # Active, Retired, or the one kept for the reconciliation of the reports
    published: Optional[bool] = None
    updated_on: Optional[date] = None
    domain: str = ""
    regions: str = ""  # AMER, APAC... comma separated
    regions_note: str = ""
    url: str = ""
    owner_name: str = ""
    owner_email: str = ""
    personal_data_role: str = ""
    allocation_key: str = ""
    unit: str = ""  # the unit of the volume of the budget, read from the allocation key
    description: str = ""
    content: str = ""
    criticality: str = ""
    commitments: str = ""
    support: str = ""
    kpis: str = "[]"  # [[id, name, type]] read from the commitments, in JSON


@dataclass(kw_only=True, eq=False)
class ContractVersion:
    """One row of the register of the contracts: one version of a contract (contract_ref: its SC reference without the
    suffix of version). status is the rule of the register (Active, Sent to Client, To be Sent), or Cancelled and
    Retired written by hand; written_status is what the file said."""

    id: int = NEW
    load_id: int
    row_no: int = 0
    contract_ref: str
    reference: str
    version_no: Optional[int] = None
    version_label: str = ""
    cluster: str = ""
    region: str = ""
    requirement: str = ""
    entity_status: str = ""
    follow_status: str = ""
    next_action: str = ""
    next_action_date: str = ""
    beneficiary_business: str = ""
    beneficiary_country: str = ""
    beneficiary_entity: str = ""
    beneficiary_code: str = ""
    provider_business: str = ""
    provider_country: str = ""
    provider_entity: str = ""
    provider_code: str = ""
    request_date: Optional[date] = None
    request_id: str = ""
    draft_delivered_on: Optional[date] = None
    draft_sent_on: Optional[date] = None
    draft_signed_on: Optional[date] = None
    fully_signed_on: Optional[date] = None
    sprint: str = ""
    tool_b_reference: str = ""
    tool_c_reference: str = ""
    document_link: str = ""
    status: str = ""
    written_status: str = ""
    document_type: str = ""
    sent_on: Optional[date] = None
    final_draft_on: Optional[date] = None
    signed_by_beneficiary_on: Optional[date] = None
    signed_by_provider_on: Optional[date] = None
    last_updated_on: Optional[date] = None
    services_start_on: Optional[date] = None
    schedule_a: Optional[bool] = None
    schedule_b: Optional[bool] = None
    schedule_d: Optional[bool] = None


@dataclass(kw_only=True, eq=False)
class ContractService:
    """A service of a version of a contract (a pair "Service #nn", "Service #nn Criticality" of the register), dated
    from the commencement of the services. service_code is empty for an old name without a code."""

    id: int = NEW
    load_id: int
    version_id: int
    position: int
    service_code: str = ""
    service_text: str
    criticality: str = ""
    valid_from: Optional[date] = None
    valid_to: Optional[date] = None


@dataclass(kw_only=True, eq=False)
class ContractChase:
    """A chase of a contract sent and not signed (the five columns of the register, kept without a limit here)."""

    id: int = NEW
    load_id: int
    version_id: int
    position: int
    chased_on: date


@dataclass(kw_only=True, eq=False)
class ContractReview:
    """An annual review of a contract (the three blocks of nine columns of the register), kept for the history."""

    id: int = NEW
    load_id: int
    version_id: int
    position: int
    done: str = ""
    reviewed_on: Optional[date] = None
    expires_on: Optional[date] = None
    template_up_to_date: str = ""
    information_up_to_date: str = ""
    all_services_included: str = ""
    legal_constraint: str = ""
    conclusion: str = ""
    comment: str = ""


@dataclass(kw_only=True, eq=False)
class BudgetLine:
    """A line of the budget file: a service sold to an entity for a year and a category (Budget, Forecast, Estimate).
    Amounts are read from the file and checked against volume x unit cost x (1 - discount). A line of headcount gives
    the base of the volumes and is never invoiced. A discount, or a unit cost other than the standard one of its
    service, variant and year, is a derogation."""

    id: int = NEW
    load_id: int
    row_no: int = 0
    line_id: str = ""
    year: int
    category: str
    provider_code: str = ""
    recipient_code: str = ""
    beneficiary_code: str = ""
    beneficiary_given: bool = False  # False: the column was empty, the recipient of the invoice is the beneficiary
    recharge_model: str = ""
    provider_cluster: str = ""
    invoice_issuer: str = ""
    invoice_recipient: str = ""
    recipient_cluster: str = ""
    cost_nature: str = ""
    sold_type: str = ""
    recipient_region: str = ""
    beneficiary_cluster: str = ""
    beneficiary: str = ""
    country: str = ""
    domain: str = ""
    service_text: str = ""
    service_code: str = ""  # empty: a line out of the catalogue (hardware recharged, a project)
    variant: str = ""
    project_code: str = ""
    project_name: str = ""
    volume: Optional[float] = None
    unit: str = ""
    unit_cost: Optional[float] = None
    initial_charge: Optional[float] = None
    discount: Optional[float] = None  # 0.26 for 26 %
    charge: Optional[float] = None
    provider_cost_center: str = ""
    recipient_cost_center: str = ""
    comment: str = ""
    source: str = ""
    financial_update: str = ""
    declared_on: Optional[date] = None
    to_declare: Optional[bool] = None
    control_comment: str = ""
    headcount: bool = False
    standard_cost: Optional[float] = None
    derogation: bool = False
    derogation_reason: str = ""


# ---------------------------------------------------------------- lot 4: what is entered in the tool
# Kept apart from the loads, on top of every one of them (decision of the kit owner, 10/12/2026): a change names the
# line or the contract by its business key, and is applied over whichever load is in place. When the file loaded later
# says something else than the file the change was made on, the change is flagged for the BPE to keep or drop.


@dataclass(kw_only=True, eq=False)
class Declaration:
    """A Budget or a Forecast declared to the financial tool of the bank: frozen from then on, its corrections go in
    the Estimate of the year (EX-066)."""

    id: int = NEW
    year: int
    category: str
    declared_on: date
    declared_by: str
    declared_at: datetime


@dataclass(kw_only=True, eq=False)
class BudgetChange:
    """A change of a line of the budget made in the tool (EX-070): the line by its key in its exercise, the volume and
    the unit cost it gives, those of the file it was made on (base_*), and why. kind "add": a line the file does not
    hold (an Estimate corrected from a frozen line), its fields in line (JSON). The last change not dropped of a line
    applies; the others are its history."""

    id: int = NEW
    line_key: str
    year: int
    category: str
    kind: str = "edit"
    volume: Optional[float] = None
    unit_cost: Optional[float] = None
    base_volume: Optional[float] = None
    base_unit_cost: Optional[float] = None
    line: str = "{}"
    requested_by: str = ""
    action: str = ""
    mail_link: str = ""
    changed_by: str
    changed_at: datetime
    dropped_by: Optional[str] = None
    dropped_at: Optional[datetime] = None
    batch_id: Optional[int] = None  # lot 5: the change made with others at once (a formula, a year prepared)


@dataclass(kw_only=True, eq=False)
class DerogationEvent:
    """A step of the life of a derogation of a line (EX-065): set (a fixed price or another unit price, its reason and
    who validated it), return proposed (back to the standard price), return refused, return accepted (the standard
    price again). Every step is kept, to analyse and reduce the derogations."""

    id: int = NEW
    line_key: str
    year: int
    category: str
    event: str  # set, return_proposed, return_refused, return_accepted
    form: str = ""  # fixed, unit
    value: Optional[float] = None
    reason: str = ""
    validated_by: str = ""
    requested_by: str = ""
    action: str = ""
    mail_link: str = ""
    by: str
    at: datetime


@dataclass(kw_only=True, eq=False)
class ToolContract:
    """A contract created in the tool (EX-058, EX-059): a draft until its mandatory fields are filled (the SC
    reference, the request type, the Regent codes of the beneficiary and of the provider), then validated. contract_ref:
    its reference without the suffix of version, the key it shares with the register loaded."""

    id: int = NEW
    contract_ref: str
    reference: str
    request_type: str = ""
    beneficiary_code: str = ""
    beneficiary_entity: str = ""
    provider_code: str = ""
    provider_entity: str = ""
    region: str = ""
    document_type: str = ""
    document_link: str = ""
    comment: str = ""
    state: str = "Draft"  # Draft, Validated
    created_by: str
    created_at: datetime
    validated_by: Optional[str] = None
    validated_at: Optional[datetime] = None


@dataclass(kw_only=True, eq=False)
class ToolContractService:
    """A service of a contract of the tool, dated (EX-060): subscribed from valid_from, until valid_to when it ends."""

    id: int = NEW
    contract_id: int
    service_code: str
    service_text: str = ""
    criticality: str = ""
    valid_from: date
    valid_to: Optional[date] = None
    added_by: str
    added_at: datetime


@dataclass(kw_only=True, eq=False)
class ContractChange:
    """One field of a contract of the tool changed (EX-070): its value before and after, who asked, the action done,
    the link of the mail of the request."""

    id: int = NEW
    contract_id: int
    field: str
    before: str = ""
    after: str = ""
    requested_by: str = ""
    action: str = ""
    mail_link: str = ""
    changed_by: str
    changed_at: datetime


@dataclass(kw_only=True, eq=False)
class BudgetBatch:
    """Lines of the budget changed at once (lot 5, EX-089 and EX-090): a formula applied to the lines of a group of the
    grid, or a year prepared from the Estimate of the year before. rule (JSON) says what was done; each line keeps its
    own change, tagged with the batch."""

    id: int = NEW
    year: int
    category: str
    kind: str = "formula"  # formula | prepare
    scope: str = ""  # the group of the grid, or the Estimate prepared from
    rule: str = "{}"
    lines: int = 0
    before_total: float = 0.0
    after_total: float = 0.0
    requested_by: str = ""
    action: str = ""
    mail_link: str = ""
    by: str
    at: datetime


@dataclass(kw_only=True, eq=False)
class Snapshot:
    """An Estimate as it stood on a day (lot 5, EX-091): its lines with the changes and the derogations of the tool,
    kept for the audit, read only."""

    id: int = NEW
    year: int
    category: str
    name: str = ""
    taken_on: date
    lines: int = 0
    total: float = 0.0
    taken_by: str
    taken_at: datetime


@dataclass(kw_only=True, eq=False)
class SnapshotLine:
    """A line of a snapshot: what the grid showed of it (JSON)."""

    id: int = NEW
    snapshot_id: int
    row_no: int = 0
    row: str = "{}"


@dataclass(kw_only=True, eq=False)
class Recharge:
    """A recharge received from finance (lot 6, EX-113): software or hardware, already priced, added to the invoice of
    its entity as it is, never changed in the tool."""

    id: int = NEW
    load_id: int
    row_no: int = 0
    year: int
    category: str
    recipient_code: str = ""
    recipient: str = ""
    beneficiary_code: str = ""
    country: str = ""
    nature: str = ""
    reference: str = ""
    label: str = ""
    amount: float = 0.0


@dataclass(kw_only=True, eq=False)
class CheckReview:
    """An alert of the checks looked at (lot 7, EX-097): the rule and the line in their exercise, what the BPE noted.
    An alert looked at is no longer counted; it comes back if the line changes so that the rule says something else."""

    id: int = NEW
    year: int
    category: str
    rule: str
    line_key: str
    said: str = ""  # what the rule said when it was looked at
    note: str = ""
    by: str
    at: datetime


@dataclass(kw_only=True, eq=False)
class Perimeter:
    """What a role of a person is limited to (lot 8, 10/12/2026, EX-098): one row a value. A Beneficiary reads the
    entities of its Regent codes, a Service Owner its services; a role without a perimeter reads nothing of the kind."""

    id: int = NEW
    login: str
    role: str
    dimension: str  # entity: a Regent code of the legend; service: a code of the catalogue
    value: str


@dataclass(kw_only=True, eq=False)
class ServiceReview:
    """A service review held with the beneficiary of a contract (lot 8, EX-099): its day, the links to its deck and its
    minutes in the documentary space. Links only: no file is kept here."""

    id: int = NEW
    contract_ref: str
    held_on: date
    title: str = ""
    deck_url: str = ""
    minutes_url: str = ""
    by: str
    at: datetime


@dataclass(kw_only=True, eq=False)
class CommonDocument:
    """A document common to every beneficiary (lot 8, EX-100): a BCP or DR test, a due diligence, a permanent control.
    A link to the documentary space, never the file."""

    id: int = NEW
    kind: str
    title: str
    url: str
    year: Optional[int] = None
    by: str
    at: datetime


@dataclass(kw_only=True, eq=False)
class ServiceChange:
    """One field of a service of the catalogue changed in the tool (lot 9, EX-101): kept on top of the catalogue loaded,
    as the changes of a budget line. base: what the file said when it was changed (empty for a service added in the
    tool, field "code"); when the file loaded later says something else, the change is flagged to keep or drop."""

    id: int = NEW
    code: str
    field: str
    before: str = ""
    after: str = ""
    base: str = ""
    requested_by: str = ""
    action: str = ""
    mail_link: str = ""
    changed_by: str
    changed_at: datetime
    dropped_by: Optional[str] = None
    dropped_at: Optional[datetime] = None


@dataclass(kw_only=True, eq=False)
class CustomField:
    """A field the BPE adds to a contract or to a line of budget without a development (lot 11, EX-104): its label, its
    kind (text, number, date, list of choices). Renamed, it keeps its values; retired, it is no longer shown nor
    filled, its values stay."""

    id: int = NEW
    target: str  # contract, budget_line
    label: str
    kind: str = "text"  # text, number, date, choice
    choices: str = "[]"  # the choices of a list, in JSON
    position: int = 0
    created_by: str
    created_at: datetime
    retired_by: Optional[str] = None
    retired_at: Optional[datetime] = None


@dataclass(kw_only=True, eq=False)
class CustomValue:
    """A value of a field added (lot 11, EX-105), for one contract (its reference) or one line of budget (its exercise
    and its key). Never overwritten: the last one says the value, the others its history."""

    id: int = NEW
    field_id: int
    target_key: str
    value: str = ""
    by: str
    at: datetime


@dataclass(kw_only=True, eq=False)
class Recertification:
    """A campaign of recertification of the catalogue (lot 12, EX-106): opened by the BPE on the active services of the
    day, answered by their Service Owners, closed by the BPE."""

    id: int = NEW
    name: str
    services: str = "[]"  # the codes of the services asked, in JSON, as they were at the opening
    due_on: Optional[date] = None
    opened_by: str
    opened_at: datetime
    closed_by: Optional[str] = None
    closed_at: Optional[datetime] = None


@dataclass(kw_only=True, eq=False)
class RecertAnswer:
    """The answer of a Service Owner for one service of a campaign (lot 12, EX-107): confirmed, or a correction to make
    said in its note. Never overwritten: the last one says it."""

    id: int = NEW
    campaign_id: int
    code: str
    answer: str  # confirmed, corrected
    note: str = ""
    by: str
    at: datetime


# ---------------------------------------------------------------- the tables (bnp_shared.sql_store)
#
# Nothing is written that the code does not ask for: a changed field is written by TABLE.update(work, row, "field").

PEOPLE = Named(PEOPLE_TABLE, Person, key=("login",))


ROLES = Table(ROLES_TABLE, RoleAssignment, key=("id",), serial="id")
ROLE_HISTORY = Table(ROLE_HISTORY_TABLE, RoleHistory, key=("id",), serial="id")
SETTINGS = Table("psm_settings", Setting, key=("key",))
PREFS = Table("psm_user_prefs", UserPref, key=("id",), serial="id")
LOADS = Table("psm_loads", Load, key=("id",), serial="id")
LOAD_NOTES = Table("psm_load_notes", LoadNote, key=("id",), serial="id")
ENTITIES = Table("psm_entities", Entity, key=("id",), serial="id")
SERVICES = Table("psm_services", Service, key=("id",), serial="id")
CONTRACTS = Table("psm_contract_versions", ContractVersion, key=("id",), serial="id")
CONTRACT_SERVICES = Table("psm_contract_services", ContractService, key=("id",), serial="id")
CONTRACT_CHASES = Table("psm_contract_chases", ContractChase, key=("id",), serial="id")
CONTRACT_REVIEWS = Table("psm_contract_reviews", ContractReview, key=("id",), serial="id")
BUDGET = Table("psm_budget_lines", BudgetLine, key=("id",), serial="id")
DECLARATIONS = Table("psm_declarations", Declaration, key=("id",), serial="id")
BUDGET_CHANGES = Table("psm_budget_changes", BudgetChange, key=("id",), serial="id")
DEROGATIONS = Table("psm_derogation_events", DerogationEvent, key=("id",), serial="id")
TOOL_CONTRACTS = Table("psm_tool_contracts", ToolContract, key=("id",), serial="id")
TOOL_CONTRACT_SERVICES = Table("psm_tool_contract_services", ToolContractService, key=("id",), serial="id")
CONTRACT_CHANGES = Table("psm_contract_changes", ContractChange, key=("id",), serial="id")
RECHARGES = Table("psm_recharges", Recharge, key=("id",), serial="id")
BUDGET_BATCHES = Table("psm_budget_batches", BudgetBatch, key=("id",), serial="id")
CHECK_REVIEWS = Table("psm_check_reviews", CheckReview, key=("id",), serial="id")
PERIMETERS = Table("psm_perimeters", Perimeter, key=("id",), serial="id")
SERVICE_REVIEWS = Table("psm_service_reviews", ServiceReview, key=("id",), serial="id")
COMMON_DOCUMENTS = Table("psm_common_documents", CommonDocument, key=("id",), serial="id")
SERVICE_CHANGES = Table("psm_service_changes", ServiceChange, key=("id",), serial="id")
RECERTIFICATIONS = Table("psm_recertifications", Recertification, key=("id",), serial="id")
RECERT_ANSWERS = Table("psm_recert_answers", RecertAnswer, key=("id",), serial="id")
CUSTOM_FIELDS = Table("psm_custom_fields", CustomField, key=("id",), serial="id")
CUSTOM_VALUES = Table("psm_custom_values", CustomValue, key=("id",), serial="id")
SNAPSHOTS = Table("psm_snapshots", Snapshot, key=("id",), serial="id")
SNAPSHOT_LINES = Table("psm_snapshot_lines", SnapshotLine, key=("id",), serial="id")
# What a load of each kind writes, parents first
BUSINESS: Tuple[Table[Any], ...] = (
    LOAD_NOTES,
    ENTITIES,
    SERVICES,
    CONTRACTS,
    CONTRACT_SERVICES,
    CONTRACT_CHASES,
    CONTRACT_REVIEWS,
    BUDGET,
    RECHARGES,
)

# What is entered in the tool (lot 4), parents first
ENTRIES: Tuple[Table[Any], ...] = (
    DECLARATIONS,
    BUDGET_BATCHES,
    BUDGET_CHANGES,
    DEROGATIONS,
    TOOL_CONTRACTS,
    TOOL_CONTRACT_SERVICES,
    CONTRACT_CHANGES,
    SNAPSHOTS,
    SNAPSHOT_LINES,
    CHECK_REVIEWS,
    SERVICE_REVIEWS,
    COMMON_DOCUMENTS,
    SERVICE_CHANGES,
    CUSTOM_FIELDS,
    CUSTOM_VALUES,
    RECERTIFICATIONS,
    RECERT_ANSWERS,
)

# Every table of the application, in an order where a table comes after those it names (the copy of a database,
# data_copy): written in this order, deleted in the other
ORDERED: Tuple[Table[Any], ...] = (
    PEOPLE,
    ROLES,
    ROLE_HISTORY,
    PERIMETERS,
    SETTINGS,
    PREFS,
    LOADS,
    *BUSINESS,
    *ENTRIES,
)
