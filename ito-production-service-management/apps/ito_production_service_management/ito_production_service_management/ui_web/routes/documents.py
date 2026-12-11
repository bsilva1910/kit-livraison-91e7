"""Documents (lot 8, 10/12/2026): the service reviews of the contracts and the common documents, links only. Thin routes
over services/documents.py; the contracts read come from services/scope.py."""

from __future__ import annotations

from typing import Any, Dict, List, Tuple
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from ito_production_service_management.services import documents, grids, scope
from ito_production_service_management.services.access import BPE, User, require
from ito_production_service_management.services.budget_entries import EntryError
from ito_production_service_management.services.context import Work, roll_back
from ito_production_service_management.ui_web import deps

router = APIRouter()
VIEWS = (("reviews", "Service reviews"), ("common", "Common documents"))


def _contracts(request: Request, session: Work, user: User) -> List[Tuple[str, str]]:
    """(reference, label) of the contracts the person reads."""
    every, lines = grids.contract_rows(session, deps.context_of(request).clock.today())
    kept, _ = scope.contracts(user, every, lines)
    return [(c["contract"], "%s - %s" % (c["contract"], c["beneficiary"] or "no beneficiary")) for c in kept]


@router.get("/documents", response_class=HTMLResponse, include_in_schema=False)
def documents_page(
    request: Request,
    session: Work = deps.SESSION,
    user: User = Depends(deps.reader_user),
    show: str = "reviews",
    contract: str = "",
    kind: str = "",
    new: str = "",
) -> HTMLResponse:
    show = show if show in dict(VIEWS) else "reviews"
    root = deps.settings_of(request).root_path
    contracts = _contracts(request, session, user)
    refs = {ref for ref, _ in contracts}
    context: Dict[str, Any] = {
        "title": "Documents",
        "show": show,
        "contract": contract,
        "kind": kind,
        "contracts": contracts,
        "KINDS": documents.KINDS,
        "perimeter_note": scope.NONE_YET if scope.nothing(user) else "",
        "tabs": [(label, root + "/documents?" + urlencode({"show": code}), code == show) for code, label in VIEWS],
        "back": root + "/documents?" + urlencode([(k, v) for k, v in (("show", show), ("contract", contract), ("kind", kind)) if v]),
        "new": new if user.is_bpe and new in ("review", "document") else "",
    }
    if show == "reviews":
        context["reviews"] = documents.reviews(session, None if user.sees_all else refs, contract)
        context["names"] = dict(contracts)
    else:
        context["documents"] = documents.documents(session, kind)
    return deps.render(request, "business/documents.html", context)


def _form(request: Request, user: User) -> Tuple[Dict[str, str], str]:
    require(user.has(BPE), "Only the BPE adds and takes away the links of the documents.")
    form = deps.form_of(request)
    deps.check_csrf(request, user, str(form.get("csrf", "")))
    root = deps.settings_of(request).root_path
    back = str(form.get("back") or "")
    return {k: str(v) for k, v in form.items()}, back if back.split("?", 1)[0] == root + "/documents" else root + "/documents"


@router.post("/documents/review", include_in_schema=False)
def review_add(request: Request, session: Work = deps.SESSION, user: User = Depends(deps.reader_user)) -> RedirectResponse:
    form, back = _form(request, user)
    settings = deps.settings_of(request)
    try:
        refs = [ref for ref, _ in _contracts(request, session, user)]
        documents.add_review(
            session,
            refs,
            form.get("contract", ""),
            form.get("held_on", ""),
            form.get("title", ""),
            form.get("deck", ""),
            form.get("minutes", ""),
            by=user.login,
            at=deps.context_of(request).clock.now(),
        )
    except EntryError as refused:
        roll_back(session)
        return deps.redirect(back + ("&" if "?" in back else "?") + "new=review", error=str(refused), settings=settings, shown_on="")
    return deps.redirect(back, message="Service review of %s added." % form.get("contract", ""), settings=settings)


@router.post("/documents/common", include_in_schema=False)
def document_add(request: Request, session: Work = deps.SESSION, user: User = Depends(deps.reader_user)) -> RedirectResponse:
    form, back = _form(request, user)
    settings = deps.settings_of(request)
    try:
        made = documents.add_document(
            session,
            form.get("kind", ""),
            form.get("title", ""),
            form.get("url", ""),
            form.get("year", ""),
            by=user.login,
            at=deps.context_of(request).clock.now(),
        )
    except EntryError as refused:
        roll_back(session)
        return deps.redirect(back + ("&" if "?" in back else "?") + "new=document", error=str(refused), settings=settings, shown_on="")
    return deps.redirect(back, message="%s added." % made.title, settings=settings)


@router.post("/documents/remove", include_in_schema=False)
def remove(request: Request, session: Work = deps.SESSION, user: User = Depends(deps.reader_user)) -> RedirectResponse:
    form, back = _form(request, user)
    settings = deps.settings_of(request)
    try:
        said = documents.remove(session, form.get("what", ""), form.get("id", ""), by=user.login, at=deps.context_of(request).clock.now())
    except EntryError as refused:
        roll_back(session)
        return deps.redirect(back, error=str(refused), settings=settings)
    return deps.redirect(back, message="Link of %s taken away: the document stays in the documentary space." % said, settings=settings)
