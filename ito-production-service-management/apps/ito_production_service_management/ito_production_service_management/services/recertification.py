"""The recertification of the catalogue by the Service Owners (lot 12, 11/12/2026; EX-106 and EX-107).

The workshop of 10/12/2026 asked that each Service Owner confirm its services in the tool rather than by mail. The BPE
opens a campaign on the active services of the day, with a day to answer by; each Service Owner answers for the
services of its perimeter (People): confirmed, or a correction to make, said in a note. The BPE follows who has
answered, makes the corrections in the window of the service (services/catalogue.py) and closes the campaign. One
campaign is open at a time; a closed one keeps its answers.

Hypothesis to confirm with the team: the frequency of the campaigns (once a year assumed, before the budget).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Dict, List, Optional

from ito_production_service_management.models import RECERT_ANSWERS, RECERTIFICATIONS, RecertAnswer, Recertification
from ito_production_service_management.services import catalogue, journal
from ito_production_service_management.services.access import SERVICE_OWNER, User
from ito_production_service_management.services.budget_entries import EntryError

CONFIRMED, CORRECTED, WAITING = "confirmed", "corrected", "waiting"
ANSWERS = {CONFIRMED: "Confirmed", CORRECTED: "Correction asked", WAITING: "Waiting"}
NOTE_MAX = 2000


@dataclass
class Row:
    """A service of a campaign: its owners, its last answer."""

    code: str
    name: str
    owners: List[str]
    state: str
    note: str = ""
    by: str = ""
    at: Optional[datetime] = None

    @property
    def label(self) -> str:
        return ANSWERS[self.state]


def campaigns(session: Any) -> List[Recertification]:
    return RECERTIFICATIONS.find(session, "TRUE", [], order="id DESC")


def current(session: Any) -> Optional[Recertification]:
    return next((c for c in campaigns(session) if c.closed_at is None), None)


def codes(campaign: Recertification) -> List[str]:
    return [str(c) for c in json.loads(campaign.services or "[]")]


def get(session: Any, campaign_id: Any) -> Recertification:
    found = RECERTIFICATIONS.get(session, int(campaign_id)) if str(campaign_id).isdigit() else None
    if found is None:
        raise EntryError("This recertification is no longer in the tool.")
    return found


def open_campaign(session: Any, name: str, due_on: Optional[date], *, by: str, at: datetime) -> Recertification:
    """A campaign on the active services of the day; one at a time."""
    if current(session) is not None:
        raise EntryError("A recertification is already open: close it first.")
    said = " ".join(name.split())[:200]
    if not said:
        raise EntryError("A recertification has a name.")
    if due_on is not None and due_on < at.date():
        raise EntryError("The day to answer by is not in the past.")
    asked = sorted(code for code, s in catalogue.services(session).items() if s.status == catalogue.ACTIVE)
    if not asked:
        raise EntryError("No active service in the catalogue to recertify.")
    made = RECERTIFICATIONS.insert(
        session, Recertification(name=said, services=json.dumps(asked), due_on=due_on, opened_by=by, opened_at=at)
    )
    journal.record(
        session, at=at, actor=by, action="recertification.open", entity="recertification", entity_id=str(made.id),
        details={"name": said, "services": len(asked), "due_on": due_on.isoformat() if due_on else None},
    )  # fmt: skip
    return made


def close(session: Any, campaign_id: Any, *, by: str, at: datetime) -> Recertification:
    campaign = get(session, campaign_id)
    if campaign.closed_at is not None:
        raise EntryError("The recertification %s is already closed." % campaign.name)
    campaign.closed_by, campaign.closed_at = by, at
    RECERTIFICATIONS.update(session, campaign, "closed_by", "closed_at")
    waiting = sum(1 for r in rows(session, campaign) if r.state == WAITING)
    journal.record(
        session, at=at, actor=by, action="recertification.close", entity="recertification", entity_id=str(campaign.id),
        details={"name": campaign.name, "waiting": waiting},
    )  # fmt: skip
    return campaign


def owners(session: Any) -> Dict[str, List[str]]:
    """code -> the names of its Service Owners (their perimeter on People)."""
    found = session.read(
        "SELECT p.value AS code, COALESCE(NULLIF(x.name, ''), p.login) AS name FROM psm_perimeters p"
        " LEFT JOIN psm_people x ON x.login = p.login WHERE p.role = %s AND p.dimension = 'service' ORDER BY 2",
        [SERVICE_OWNER],
    )
    out: Dict[str, List[str]] = {}
    for row in found:
        out.setdefault(str(row["code"]), []).append(str(row["name"]))
    return out


def rows(session: Any, campaign: Recertification) -> List[Row]:
    """The services of the campaign, each with its owners and its last answer."""
    names = catalogue.names(session, retired=True)
    held = owners(session)
    last: Dict[str, RecertAnswer] = {a.code: a for a in RECERT_ANSWERS.find(session, "campaign_id = %s", [campaign.id], order="id")}
    out = []
    for code in codes(campaign):
        a = last.get(code)
        out.append(
            Row(
                code,
                names.get(code, ""),
                held.get(code, []),
                a.answer if a else WAITING,
                a.note if a else "",
                a.by if a else "",
                a.at if a else None,
            )
        )
    return out


def mine(session: Any, user: User, campaign: Recertification) -> List[Row]:
    """The services of the campaign the person answers for: those of its perimeter as Service Owner."""
    if not user.has(SERVICE_OWNER):
        return []
    return [r for r in rows(session, campaign) if r.code in user.services]


def answer(session: Any, user: User, campaign_id: Any, code: str, said: str, note: str, *, at: datetime) -> RecertAnswer:
    campaign = get(session, campaign_id)
    if campaign.closed_at is not None:
        raise EntryError("The recertification %s is closed." % campaign.name)
    if code not in codes(campaign):
        raise EntryError("The service %s is not in this recertification." % code)
    if not user.has(SERVICE_OWNER) or code not in user.services:
        raise EntryError("Only a Service Owner of %s answers for it." % code)
    if said not in (CONFIRMED, CORRECTED):
        raise EntryError("A service is confirmed, or a correction is asked.")
    written = note.strip()[:NOTE_MAX]
    if said == CORRECTED and not written:
        raise EntryError("Say what is to be corrected.")
    made = RECERT_ANSWERS.insert(session, RecertAnswer(campaign_id=campaign.id, code=code, answer=said, note=written, by=user.login, at=at))
    journal.record(
        session, at=at, actor=user.login, action="recertification.answer", entity="service", entity_id=code,
        details={"campaign": campaign.id, "answer": said, "note": written},
    )  # fmt: skip
    return made


def counts(found: List[Row]) -> Dict[str, int]:
    return {state: sum(1 for r in found if r.state == state) for state in ANSWERS}
