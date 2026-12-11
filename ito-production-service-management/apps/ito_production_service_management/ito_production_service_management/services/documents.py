"""The documents of the beneficiaries (lot 8, 10/12/2026, EX-099 and EX-100): links to the documentary space, never a
file kept here. The service reviews of a contract (their day, the deck and the minutes), read by the beneficiary of the
contract; the documents common to every beneficiary (the tests of the continuity plan and of the recovery, the due
diligences, the permanent controls), read by everybody. The BPE adds and takes them away; each step goes to the journal.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Collection, List, Optional

from ito_production_service_management.models import COMMON_DOCUMENTS, SERVICE_REVIEWS, CommonDocument, ServiceReview
from ito_production_service_management.services import journal
from ito_production_service_management.services.budget_entries import EntryError

KINDS = ("BCP / DR test", "Due diligence", "Permanent control")
URL_MAX = 500


def link(value: str, name: str, required: bool = True) -> str:
    """A link to the documentary space: http or https, nothing else (no file path, no script)."""
    given = value.strip()
    if not given:
        if required:
            raise EntryError("Give the link of the %s." % name)
        return ""
    if not given.lower().startswith(("https://", "http://")) or len(given) > URL_MAX or any(c.isspace() for c in given):
        raise EntryError("The link of the %s must be an address starting with https:// (%d characters at most)." % (name, URL_MAX))
    return given


def reviews(session: Any, refs: Optional[Collection[str]] = None, contract: str = "") -> List[ServiceReview]:
    """The service reviews, the last first; refs: the contracts the person reads (None: all)."""
    found = SERVICE_REVIEWS.find(session, order="held_on DESC, id DESC")
    return [r for r in found if (refs is None or r.contract_ref in refs) and (not contract or r.contract_ref == contract)]


def add_review(
    session: Any, contracts: Collection[str], contract: str, held_on: str, title: str, deck: str, minutes: str, *, by: str, at: datetime
) -> ServiceReview:
    if contract not in contracts:
        raise EntryError("Choose the contract of the review.")
    try:
        day = date.fromisoformat(held_on)
    except ValueError:
        raise EntryError("Give the day of the review.") from None
    deck_url, minutes_url = link(deck, "deck", required=False), link(minutes, "minutes", required=False)
    if not deck_url and not minutes_url:
        raise EntryError("Give the link of the deck, of the minutes, or both.")
    review = SERVICE_REVIEWS.insert(
        session,
        ServiceReview(
            contract_ref=contract, held_on=day, title=title.strip()[:200], deck_url=deck_url, minutes_url=minutes_url, by=by, at=at
        ),
    )
    journal.record(
        session, at=at, actor=by, action="review.add", entity="contract", entity_id=contract, details={"held_on": day.isoformat()}
    )
    return review


def documents(session: Any, kind: str = "") -> List[CommonDocument]:
    found = COMMON_DOCUMENTS.find(session, order="kind, year DESC NULLS LAST, title")
    return [d for d in found if not kind or d.kind == kind]


def add_document(session: Any, kind: str, title: str, url: str, year: str, *, by: str, at: datetime) -> CommonDocument:
    if kind not in KINDS:
        raise EntryError("Choose the kind of the document.")
    if not title.strip():
        raise EntryError("Give the title of the document.")
    said = year.strip()
    if said and not (said.isdigit() and 2000 <= int(said) <= 2100):
        raise EntryError("The year is a year, such as 2026.")
    document = COMMON_DOCUMENTS.insert(
        session,
        CommonDocument(kind=kind, title=title.strip()[:200], url=link(url, "document"), year=int(said) if said else None, by=by, at=at),
    )
    journal.record(
        session, at=at, actor=by, action="document.add", entity="document", entity_id=str(document.id), details={"title": document.title}
    )
    return document


def remove(session: Any, what: str, ident: str, *, by: str, at: datetime) -> str:
    """A review or a document taken away (the link only: the document stays in the documentary space)."""
    key = int(ident) if ident.isdigit() else 0
    if what == "review":
        review = SERVICE_REVIEWS.first(session, "id = %s", [key])
        if review is None:
            raise EntryError("This link is already gone.")
        SERVICE_REVIEWS.delete(session, review)
        said, found_id = review.contract_ref, review.id
    else:
        document = COMMON_DOCUMENTS.first(session, "id = %s", [key])
        if document is None:
            raise EntryError("This link is already gone.")
        COMMON_DOCUMENTS.delete(session, document)
        said, found_id = document.title, document.id
    journal.record(session, at=at, actor=by, action=what + ".remove", entity=what, entity_id=str(found_id), details={"of": said})
    return said
