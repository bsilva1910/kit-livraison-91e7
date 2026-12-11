"""Catalogue (lot 9, 11/12/2026): the services of the catalogue, the file and the tool together, the window of a service
for the BPE (add, change, retire, keep or drop what the file contradicts) and the export for the portal of the
catalogue. Thin routes over services/catalogue.py; the forms go back to the grid as entries.py does."""

from __future__ import annotations

from typing import Any, Dict, List, Optional
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from ito_production_service_management.services import catalogue, exports, recertification
from ito_production_service_management.services.access import User, require
from ito_production_service_management.services.budget_entries import EntryError
from ito_production_service_management.services.context import Work
from ito_production_service_management.ui_web import deps
from ito_production_service_management.ui_web.routes.entries import _day, _now, _run, _why, bpe_user

router = APIRouter()
STATES = (("changed", "Changed in the tool"), ("differs", "File differs"), ("added", "Added in the tool"))


def tabs(root: str, on: str) -> List[Any]:
    """The views of the catalogue: its services, their recertification (lot 12)."""
    return [
        ("Services", root + "/catalogue", on == "services"),
        ("Recertification", root + "/catalogue/recertification", on == "recertification"),
    ]


def _shown(found: List[catalogue.Entry], status: str, domain: str, state: str, q: str) -> List[catalogue.Entry]:
    typed = q.strip().lower()
    out = []
    for e in found:
        s = e.service
        if status and s.status != status or domain and s.domain != domain:
            continue
        if state == "changed" and not e.changed or state == "differs" and not e.differs or state == "added" and not e.added:
            continue
        if typed and typed not in " ".join((s.code, s.name, s.owner_name, s.domain)).lower():
            continue
        out.append(e)
    return out


@router.get("/catalogue", response_class=HTMLResponse, include_in_schema=False)
def catalogue_page(
    request: Request,
    session: Work = deps.SESSION,
    user: User = Depends(deps.reader_user),
    status: str = "",
    domain: str = "",
    state: str = "",
    q: str = "",
    edit: str = "",
) -> HTMLResponse:
    found = catalogue.entries(session)
    root = deps.settings_of(request).root_path
    filters = [(k, v) for k, v in (("status", status), ("domain", domain), ("state", state), ("q", q)) if v]
    back = root + "/catalogue" + ("?" + urlencode(filters) if filters else "")

    def link(**extra: str) -> str:
        return root + "/catalogue?" + urlencode(filters + list(extra.items()))

    return deps.render(
        request,
        "business/catalogue.html",
        {
            "title": "Catalogue",
            "tabs": tabs(root, "services"),
            "entries": _shown(found, status, domain, state, q),
            "count": len(found),
            "statuses": sorted({e.service.status for e in found if e.service.status}),
            "domains": sorted({e.service.domain for e in found if e.service.domain}),
            "STATES": STATES,
            "status": status,
            "domain": domain,
            "state": state,
            "q": q,
            "filtered": bool(filters),
            "clear": root + "/catalogue",
            "back": back,
            "edit_link": lambda code: link(edit=code),
            "new_link": link(edit="new"),
            "export_link": root + "/catalogue/export",
            "window": _window(session, edit) if user.is_bpe and edit else None,
        },
    )


def _window(session: Work, edit: str) -> Optional[Dict[str, Any]]:
    window: Dict[str, Any] = {
        "edit": edit,
        "FIELDS": catalogue.FIELDS,
        "STATUSES": catalogue.STATUSES,
        "CRITICALITIES": catalogue.CRITICALITIES,
        "DATA_ROLES": catalogue.DATA_ROLES,
        "entry": None,
    }
    if edit == "new":
        return window
    try:
        found = catalogue.entry(session, edit)
    except EntryError:
        return None
    window.update(entry=found, history=catalogue.history(session, edit), differs=[catalogue.FIELDS[f] for f in found.differs])
    return window


@router.get("/catalogue/export", include_in_schema=False)
def catalogue_export(session: Work = deps.SESSION, user: User = Depends(deps.reader_user)) -> Response:
    """The services active and published, in the columns of the file of the services: what the portal imports."""
    require(user.is_bpe, "Only the BPE exports the catalogue for the portal.")
    data = exports.workbook("Catalogue", catalogue.PORTAL_HEADERS, catalogue.portal_rows(catalogue.entries(session)))
    return Response(data, media_type=exports.XLSX, headers={"Content-Disposition": 'attachment; filename="catalogue-portal.xlsx"'})


def _values(form: Any) -> Dict[str, str]:
    return {name: str(form.get(name) or "") for name in catalogue.FIELDS}


def _code(form: Any) -> str:
    return str(form.get("code") or "").strip().upper()


@router.post("/catalogue/new", include_in_schema=False)
def service_new(request: Request, session: Work = deps.SESSION, user: User = Depends(bpe_user)) -> RedirectResponse:
    def act(form: Any) -> str:
        made = catalogue.add(session, _code(form), _values(form), why=_why(form), by=user.login, at=_now(request))
        return "Service %s added to the catalogue." % made.code

    return _run(request, session, user, "/catalogue", "new", act)


@router.post("/catalogue/edit", include_in_schema=False)
def service_edit(request: Request, session: Work = deps.SESSION, user: User = Depends(bpe_user)) -> RedirectResponse:
    def act(form: Any) -> str:
        code = _code(form)
        if form.get("retire"):
            catalogue.retire(session, code, why=_why(form), by=user.login, at=_now(request))
            return "Service %s retired: the contracts and the budget lines still name it." % code
        done = catalogue.update(session, code, _values(form), why=_why(form), by=user.login, at=_now(request))
        return "%d field(s) of %s changed." % (len(done), code)

    return _run(request, session, user, "/catalogue", "", act)


@router.post("/catalogue/keep", include_in_schema=False)
def service_keep(request: Request, session: Work = deps.SESSION, user: User = Depends(bpe_user)) -> RedirectResponse:
    def act(form: Any) -> str:
        catalogue.keep(session, _code(form), by=user.login, at=_now(request))
        return "The changes of %s are kept over the file loaded." % _code(form)

    return _run(request, session, user, "/catalogue", "", act)


@router.post("/catalogue/drop", include_in_schema=False)
def service_drop(request: Request, session: Work = deps.SESSION, user: User = Depends(bpe_user)) -> RedirectResponse:
    def act(form: Any) -> str:
        catalogue.drop(session, _code(form), by=user.login, at=_now(request))
        return "%s says what the file says again: its changes stay in its history." % _code(form)

    return _run(request, session, user, "/catalogue", "", act)


# ---------------------------------------------------------------- the recertification (lot 12)

RECERT = "/catalogue/recertification"


@router.get(RECERT, response_class=HTMLResponse, include_in_schema=False)
def recertification_page(
    request: Request, session: Work = deps.SESSION, user: User = Depends(deps.reader_user), answer: str = "", state: str = ""
) -> HTMLResponse:
    root = deps.settings_of(request).root_path
    campaign = recertification.current(session)
    every = recertification.rows(session, campaign) if campaign else []
    mine = recertification.mine(session, user, campaign) if campaign else []
    shown = every if user.is_bpe else mine
    shown = [r for r in shown if not state or r.state == state]
    back = root + RECERT + ("?" + urlencode({"state": state}) if state else "")
    asked = next((r for r in mine if r.code == answer), None)
    return deps.render(
        request,
        "business/recertification.html",
        {
            "title": "Catalogue",
            "tabs": tabs(root, "recertification"),
            "campaign": campaign,
            "rows": shown,
            "counts": recertification.counts(every if user.is_bpe else mine),
            "ANSWERS": recertification.ANSWERS,
            "state": state,
            "clear": root + RECERT,
            "back": back,
            "answer_link": lambda code: back + ("&" if "?" in back else "?") + urlencode({"answer": code}),
            "mine": {r.code for r in mine},
            "past": [c for c in recertification.campaigns(session) if c.closed_at is not None][:5],
            "window": asked if campaign and asked else None,
            "today": deps.context_of(request).clock.today(),
        },
    )


@router.post(RECERT + "/open", include_in_schema=False)
def recertification_open(request: Request, session: Work = deps.SESSION, user: User = Depends(bpe_user)) -> RedirectResponse:
    def act(form: Any) -> str:
        made = recertification.open_campaign(session, str(form.get("name") or ""), _day(form, "due_on"), by=user.login, at=_now(request))
        return "Recertification %s opened on %d services: each Service Owner answers for its own." % (
            made.name,
            len(recertification.codes(made)),
        )

    return _run(request, session, user, RECERT, "", act)


@router.post(RECERT + "/close", include_in_schema=False)
def recertification_close(request: Request, session: Work = deps.SESSION, user: User = Depends(bpe_user)) -> RedirectResponse:
    def act(form: Any) -> str:
        done = recertification.close(session, form.get("campaign"), by=user.login, at=_now(request))
        return "Recertification %s closed: its answers stay." % done.name

    return _run(request, session, user, RECERT, "", act)


@router.post(RECERT + "/answer", include_in_schema=False)
def recertification_answer(request: Request, session: Work = deps.SESSION, user: User = Depends(deps.reader_user)) -> RedirectResponse:
    def act(form: Any) -> str:
        code = str(form.get("code") or "")
        said = str(form.get("answer") or "")
        recertification.answer(session, user, form.get("campaign"), code, said, str(form.get("note") or ""), at=_now(request))
        return "%s %s." % (code, "confirmed" if said == recertification.CONFIRMED else "sent back with its correction")

    return _run(request, session, user, RECERT, "", act)
