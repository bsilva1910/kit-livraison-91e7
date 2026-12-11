"""Fields (lot 11, 11/12/2026, EX-104): the fields the BPE adds to the contracts and to the lines of budget, renames and
retires, without a development. Thin routes over services/custom_fields.py; the values are filled in the windows of
Contracts and Budget (routes/entries.py)."""

from __future__ import annotations

from typing import Any, Dict, Optional
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from ito_production_service_management.services import custom_fields
from ito_production_service_management.services.access import User
from ito_production_service_management.services.budget_entries import EntryError
from ito_production_service_management.services.context import Work, roll_back
from ito_production_service_management.ui_web import deps
from ito_production_service_management.ui_web.routes.entries import _now, bpe_user

router = APIRouter()
PAGE = "/admin/fields"


@router.get(PAGE, response_class=HTMLResponse, include_in_schema=False)
def fields_page(
    request: Request, session: Work = deps.SESSION, user: User = Depends(bpe_user), on: str = custom_fields.CONTRACT, edit: str = ""
) -> HTMLResponse:
    on = on if on in custom_fields.TARGETS else custom_fields.CONTRACT
    root = deps.settings_of(request).root_path
    found = custom_fields.fields(session, on, retired=True)
    back = root + PAGE + "?" + urlencode({"on": on})
    window: Optional[Dict[str, Any]] = None
    if edit == "new":
        window = {"field": None}
    elif edit.isdigit():
        field = next((f for f in found if f.id == int(edit) and f.retired_at is None), None)
        window = {"field": field, "choices": "\n".join(custom_fields.choices(field))} if field else None
    return deps.render(
        request,
        "admin/fields.html",
        {
            "title": "Fields",
            "on": on,
            "fields": found,
            "choices_of": custom_fields.choices,
            "TARGETS": custom_fields.TARGETS,
            "KINDS": custom_fields.KINDS,
            "tabs": [(label, root + PAGE + "?" + urlencode({"on": code}), code == on) for code, label in custom_fields.TARGETS.items()],
            "back": back,
            "edit_link": lambda ident: back + "&" + urlencode({"edit": ident}),
            "window": window,
        },
    )


def _act(request: Request, session: Work, user: User, act: Any) -> RedirectResponse:
    form = deps.form_of(request)
    deps.check_csrf(request, user, str(form.get("csrf", "")))
    settings = deps.settings_of(request)
    on = str(form.get("on") or "")
    back = (
        deps.settings_of(request).root_path + PAGE + "?" + urlencode({"on": on if on in custom_fields.TARGETS else custom_fields.CONTRACT})
    )
    try:
        said = act(form)
    except EntryError as refused:
        roll_back(session)
        window = str(form.get("window") or "")
        return deps.redirect(back + ("&" + urlencode({"edit": window}) if window else ""), error=str(refused), settings=settings)
    return deps.redirect(back, message=said, settings=settings)


@router.post(PAGE + "/add", include_in_schema=False)
def field_add(request: Request, session: Work = deps.SESSION, user: User = Depends(bpe_user)) -> RedirectResponse:
    def act(form: Any) -> str:
        made = custom_fields.add(
            session, str(form.get("on") or ""), str(form.get("label") or ""), str(form.get("kind") or ""), str(form.get("choices") or ""),
            by=user.login, at=_now(request),
        )  # fmt: skip
        return "Field %s added: it is filled in the windows and grouped by in the grid." % made.label

    return _act(request, session, user, act)


@router.post(PAGE + "/change", include_in_schema=False)
def field_change(request: Request, session: Work = deps.SESSION, user: User = Depends(bpe_user)) -> RedirectResponse:
    def act(form: Any) -> str:
        done = custom_fields.change(
            session, form.get("field"), str(form.get("label") or ""), str(form.get("choices") or ""), by=user.login, at=_now(request)
        )
        return "Field %s changed: its values stay." % done.label

    return _act(request, session, user, act)


@router.post(PAGE + "/retire", include_in_schema=False)
def field_retire(request: Request, session: Work = deps.SESSION, user: User = Depends(bpe_user)) -> RedirectResponse:
    def act(form: Any) -> str:
        done = custom_fields.retire(session, form.get("field"), by=user.login, at=_now(request))
        return "Field %s retired: no longer shown nor filled, its values stay." % done.label

    return _act(request, session, user, act)
