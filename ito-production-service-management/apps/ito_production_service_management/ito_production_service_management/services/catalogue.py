"""The catalogue of the services as the tool reads it (lot 9, 11/12/2026; EX-101 and EX-102).

- The catalogue is loaded in bulk from the file of the services (Business files, lot 2), then kept in the tool: a
  service is added, changed or retired here, as easily as a line of the file (workshop of 10/12/2026).
- What is entered is kept apart from the load, on top of it, as the changes of the budget lines: one row per field
  changed, with its value before, what the file said then (base), who asked, the action done and the link of the mail.
  A file loaded later that says something else of a field changed here is flagged: the BPE keeps the change or drops it.
- A service is never deleted: it is retired (the contracts and the budget lines still name it).
- Every screen that reads the catalogue reads it from here (services()): the grids, the contracts, the perimeters.
- The export for the portal of the catalogue gives the columns of the file, in the same order, for the services active
  and published (hypothesis of 10/12/2026: the portal takes the format of the file, docs/format-catalogue-services.md).

Hypotheses to confirm with the team: the long texts (content, commitments, support) stay those of the file; the third
status of the file (kept for the reconciliation of the reports) is kept, never chosen here.
"""

from __future__ import annotations

import dataclasses
import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple

from ito_production_service_management.models import NEW, SERVICE_CHANGES, SERVICES, Service, ServiceChange
from ito_production_service_management.services import business, journal
from ito_production_service_management.services.budget_entries import EntryError, Why
from ito_production_service_management.services.catalogue_file import REGIONS, UNIT

ACTIVE, RETIRED = "Active", "Retired"
STATUSES = (ACTIVE, RETIRED)
CRITICALITIES = ("Critical", "Not Critical")
DATA_ROLES = ("Controller", "Processor")
YES, NO = "Yes", "No"
ADDED = "code"  # the field of the row that adds a service in the tool
CODE = re.compile(r"^SC\d{3}(-[A-Z0-9]{1,3})?$")
# The fields the tool changes, and their labels; the long texts stay those of the file
FIELDS = {
    "name": "Name",
    "status": "Status",
    "published": "Published on the portal",
    "domain": "Domain",
    "regions": "Availability",
    "owner_name": "Service Owner",
    "owner_email": "Email of the Service Owner",
    "criticality": "Criticality",
    "personal_data_role": "Personal data: role of the supplier",
    "allocation_key": "Allocation key",
    "url": "Page on the portal",
    "description": "Description",
}
# The columns of the file of the services (A to Q), as the portal of the catalogue takes them
PORTAL_HEADERS = (
    "Status",
    "Published on the catalogue portal",
    "Last time update",
    "Domain",
    "Availability",
    "Reference",
    "Catalogue Name",
    "Services URLs",
    "Service Owner : Name",
    "Service Owner : Email",
    "Personal Data - Role of Supplier",
    "Allocation key",
    "Service Description",
    "Service Content",
    "Service Criticality",
    "Service Commitments",
    "Support",
)


def _said(service: Optional[Service], name: str) -> str:
    """A field of a service as text (published: Yes, No or empty)."""
    if service is None:
        return ""
    value = getattr(service, name)
    if name == "published":
        return "" if value is None else (YES if value else NO)
    return str(value or "")


def _set(service: Service, name: str, value: str) -> None:
    if name == "published":
        service.published = None if not value else value == YES
    else:
        setattr(service, name, value)
    if name == "allocation_key":
        unit = UNIT.match(value)
        service.unit = unit.group(1) if unit else ""


@dataclass
class Entry:
    """A service as the tool reads it: the file with the changes of the tool on top."""

    service: Service
    in_file: bool
    added: bool  # added in the tool
    changed: Tuple[str, ...]  # the fields changed in the tool
    differs: Tuple[str, ...]  # the fields the file now says otherwise than when they were changed
    changed_at: Optional[datetime]

    @property
    def code(self) -> str:
        return self.service.code


def _file(session: Any) -> Dict[str, Service]:
    load = business.current(session, business.CATALOGUE)
    return {s.code: s for s in SERVICES.find(session, "load_id = %s", [load.id], order="code")} if load else {}


def _active(session: Any, code: Optional[str] = None) -> List[ServiceChange]:
    where, params = ("dropped_at IS NULL AND code = %s", [code]) if code else ("dropped_at IS NULL", [])
    return SERVICE_CHANGES.find(session, where, params, order="id")


def entries(session: Any) -> List[Entry]:
    """Every service, the file and the tool together, by code."""
    loaded = _file(session)
    changes: Dict[str, List[ServiceChange]] = {}
    for change in _active(session):
        changes.setdefault(change.code, []).append(change)
    out = []
    for code in sorted(set(loaded) | set(changes)):
        own = changes.get(code, [])
        base = loaded.get(code)
        added = any(c.field == ADDED for c in own)
        if base is None and not added:
            continue  # changes of a service the catalogue in place no longer holds: nothing to show them on
        service = dataclasses.replace(base) if base is not None else Service(id=NEW, load_id=0, code=code)
        if base is None:
            service.parent_code = code.split("-")[0] if "-" in code else ""
            service.reference = service.parent_code or code
        last: Dict[str, ServiceChange] = {}
        for change in own:
            if change.field in FIELDS:
                last[change.field] = change
        for name, change in last.items():
            _set(service, name, change.after)
        differs = tuple(n for n, c in last.items() if base is not None and _said(base, n) != c.base)
        out.append(Entry(service, base is not None, added, tuple(last), differs, max((c.changed_at for c in own), default=None)))
    return out


def services(session: Any) -> Dict[str, Service]:
    """The catalogue as every screen reads it: code -> service."""
    return {e.code: e.service for e in entries(session)}


def names(session: Any, *, retired: bool = False) -> Dict[str, str]:
    """code -> name, to choose a service (a retired one is not chosen any more)."""
    return {code: s.name for code, s in services(session).items() if retired or s.status != RETIRED}


def entry(session: Any, code: str) -> Entry:
    found = next((e for e in entries(session) if e.code == code), None)
    if found is None:
        raise EntryError("The service %s is not in the catalogue." % code)
    return found


def _cleaned(given: Mapping[str, str], now: Optional[Service]) -> Dict[str, str]:
    values = {name: " ".join(str(given.get(name) or "").split())[:1000] for name in FIELDS}
    values["description"] = str(given.get("description") or "").strip()[:4000]
    if not values["name"]:
        raise EntryError("A service has a name.")
    if values["status"] not in STATUSES and not (now is not None and values["status"] == now.status):
        raise EntryError("The status is Active or Retired.")
    if values["published"] not in ("", YES, NO):
        raise EntryError("Published on the portal is Yes or No.")
    regions = [r.strip().lstrip("#").upper() for r in values["regions"].split(",") if r.strip()]
    unknown = [r for r in regions if r not in REGIONS]
    if unknown:
        raise EntryError("The availability is among %s: %s is not." % (", ".join(REGIONS), ", ".join(unknown)))
    values["regions"] = ", ".join(dict.fromkeys(regions))
    if values["criticality"] and values["criticality"] not in CRITICALITIES:
        raise EntryError("The criticality is Critical or Not Critical.")
    if values["personal_data_role"] and values["personal_data_role"] not in DATA_ROLES:
        raise EntryError("The role on personal data is Controller or Processor.")
    if values["owner_email"] and ("@" not in values["owner_email"] or " " in values["owner_email"]):
        raise EntryError("The email of the Service Owner is an address.")
    if values["url"] and not values["url"].startswith(("https://", "http://")):
        raise EntryError("The page on the portal starts with https://.")
    if values["allocation_key"] and not UNIT.match(values["allocation_key"]):
        raise EntryError("The allocation key reads « Unit Rate: Amount of » and the unit of the volume.")
    return values


def _write(
    session: Any, code: str, values: Mapping[str, str], now: Optional[Service], base: Optional[Service], why: Why, by: str, at: datetime
) -> List[ServiceChange]:
    done = []
    for name, value in values.items():
        if value == _said(now, name) and now is not None:
            continue
        done.append(
            SERVICE_CHANGES.insert(
                session,
                ServiceChange(
                    code=code,
                    field=name,
                    before=_said(now, name),
                    after=value,
                    base=_said(base, name),
                    requested_by=why.requested_by,
                    action=why.action,
                    mail_link=why.mail_link,
                    changed_by=by,
                    changed_at=at,
                ),
            )
        )
    return done


def add(session: Any, code: str, given: Mapping[str, str], *, why: Why, by: str, at: datetime) -> Service:
    """A service added in the tool: its code SCnnn (or SCnnn-X for a sub-service), not yet in the catalogue."""
    code = code.strip().upper()
    if not CODE.match(code):
        raise EntryError("The code of a service is SC and three digits, SC123, or SC123-A for a sub-service.")
    if code in services(session):
        raise EntryError("The service %s is already in the catalogue." % code)
    values = _cleaned(dict(given, status=given.get("status") or ACTIVE), None)
    why = why.checked()
    SERVICE_CHANGES.insert(
        session,
        ServiceChange(
            code=code,
            field=ADDED,
            after=code,
            requested_by=why.requested_by,
            action=why.action,
            mail_link=why.mail_link,
            changed_by=by,
            changed_at=at,
        ),
    )
    _write(session, code, {k: v for k, v in values.items() if v}, None, None, why, by, at)
    journal.record(session, at=at, actor=by, action="service.add", entity="service", entity_id=code, details={"name": values["name"]})
    return services(session)[code]


def update(session: Any, code: str, given: Mapping[str, str], *, why: Why, by: str, at: datetime) -> List[ServiceChange]:
    """The fields of a service changed, each with its value before and what the file said."""
    found = entry(session, code)
    values = _cleaned(given, found.service)
    if all(values[name] == _said(found.service, name) for name in FIELDS):
        raise EntryError("Nothing changes: the service already says this.")
    why = why.checked()
    done = _write(session, code, values, found.service, _file(session).get(code), why, by, at)
    journal.record(
        session,
        at=at,
        actor=by,
        action="service.change",
        entity="service",
        entity_id=code,
        details={"changed": {c.field: [c.before, c.after] for c in done}, "requested_by": why.requested_by, "action": why.action},
    )
    return done


def retire(session: Any, code: str, *, why: Why, by: str, at: datetime) -> ServiceChange:
    """A service retired: never deleted, the contracts and the budget lines still name it."""
    found = entry(session, code)
    if found.service.status == RETIRED:
        raise EntryError("The service %s is already retired." % code)
    values = {name: _said(found.service, name) for name in FIELDS}
    done = update(session, code, dict(values, status=RETIRED), why=why, by=by, at=at)
    return done[0]


def keep(session: Any, code: str, *, by: str, at: datetime) -> int:
    """The changes the file now contradicts, kept: made again over the file in place."""
    found = entry(session, code)
    if not found.differs:
        raise EntryError("The file says nothing else of %s: there is nothing to keep." % code)
    loaded = _file(session)[code]
    kept = 0
    for change in _active(session, code):
        if change.field in found.differs:
            change.base = _said(loaded, change.field)
            SERVICE_CHANGES.update(session, change, "base")
            kept += 1
    details = {"fields": list(found.differs)}
    journal.record(session, at=at, actor=by, action="service.keep", entity="service", entity_id=code, details=details)
    return kept


def drop(session: Any, code: str, *, by: str, at: datetime) -> int:
    """The changes of a service of the file dropped: it says what the file says again. They stay in its history."""
    found = entry(session, code)
    if not found.in_file:
        raise EntryError("The service %s was added in the tool: retire it instead." % code)
    active = [c for c in _active(session, code) if c.field != ADDED]
    if not active:
        raise EntryError("There is no change of %s to drop." % code)
    for change in active:
        change.dropped_by, change.dropped_at = by, at
        SERVICE_CHANGES.update(session, change, "dropped_by", "dropped_at")
    journal.record(session, at=at, actor=by, action="service.drop", entity="service", entity_id=code, details={"changes": len(active)})
    return len(active)


@dataclass(frozen=True)
class Step:
    at: datetime
    by: str
    what: str
    requested_by: str = ""
    action: str = ""
    mail_link: str = ""


def history(session: Any, code: str) -> List[Step]:
    """What happened to a service in the tool, the latest first (a change dropped says so)."""
    steps = []
    for c in SERVICE_CHANGES.find(session, "code = %s", [code], order="id"):
        if c.field == ADDED:
            what = "Added in the tool"
        else:
            what = "%s: %s → %s" % (FIELDS.get(c.field, c.field), c.before or "empty", c.after or "empty")
        if c.dropped_at is not None:
            what += " (dropped %s)" % c.dropped_at.strftime("%d/%m/%Y")
        steps.append(Step(c.changed_at, c.changed_by, what, c.requested_by, c.action, c.mail_link))
    order = sorted(enumerate(steps), key=lambda pair: (pair[1].at, pair[0]), reverse=True)
    return [step for _, step in order]


# ---------------------------------------------------------------- the export for the portal


def _availability(service: Service) -> str:
    tags = " ".join("#" + r.strip() for r in service.regions.split(",") if r.strip())
    return "%s (%s)" % (tags, service.regions_note) if service.regions_note and tags else tags


def portal_rows(found: Iterable[Entry]) -> List[List[object]]:
    """The services active and published, as the lines of the file of the services."""
    rows: List[List[object]] = []
    for e in found:
        s = e.service
        if s.status != ACTIVE or not s.published:
            continue
        updated: Optional[date] = s.updated_on
        if e.changed_at is not None and (updated is None or e.changed_at.date() > updated):
            updated = e.changed_at.date()
        rows.append(
            [
                s.status,
                YES,
                updated.strftime("%d/%m/%Y") if updated else "",
                s.domain,
                _availability(s),
                s.reference,
                "%s - %s" % (s.code, s.name),
                s.url,
                s.owner_name,
                s.owner_email,
                s.personal_data_role,
                s.allocation_key,
                s.description,
                s.content,
                s.criticality,
                s.commitments,
                s.support,
            ]
        )
    return rows
