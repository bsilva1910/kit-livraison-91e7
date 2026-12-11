"""Administration, as in GovCo: People, the audit trail, the technical journal and the copy of the data."""

from __future__ import annotations

import hashlib
import re
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Tuple

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from starlette.background import BackgroundTask
from starlette.datastructures import UploadFile

from bnp_shared import droits, logs
from bnp_shared.access import AccessError
from bnp_shared.auth import normalise_login
from ito_production_service_management.models import LOADS as LOAD_ROWS
from ito_production_service_management.services import admin as admin_service
from ito_production_service_management.services import (
    audit_view,
    backup,
    data_copy,
    data_link,
    data_platform,
    housekeeping,
    journal,
    rights,
    techlog,
)
from ito_production_service_management.services.access import CATALOG, ROLE_LABELS, User
from ito_production_service_management.services.context import Work, database_of, roll_back, transaction
from ito_production_service_management.ui_web import deps

router = APIRouter(prefix="/admin")
LOADS = housekeeping.LOADS  # the file tried waits there (swept after a day), then stays as the record of what was loaded
TOKEN = re.compile(r"^[0-9a-f]{16}$")
COPY = "copy"


@router.post("/audit/check", include_in_schema=False)
def audit_check(
    request: Request, session: Work = deps.SESSION, user: User = Depends(deps.any_admin_user), csrf: str = Form("")
) -> Response:
    """Check now: the chain of the journal verified at once, rather than at the next hour."""
    deps.check_csrf(request, user, csrf)
    ctx = deps.context_of(request)
    # never while the hourly round checks: both write the result of the check, kept (committed) before the lock is let go
    with journal.CHECKING, transaction(database_of(ctx)) as checking:
        found = journal.record_check(checking, ctx, user.login)
    root = deps.settings_of(request).root_path
    if found.intact:
        return deps.redirect(root + "/admin/audit", message="Journal intact: %d line(s) sealed." % found.sealed)
    return deps.redirect(root + "/admin/audit", error="Journal altered: %s." % found.reason)


@router.get("/audit", response_class=HTMLResponse, include_in_schema=False)
def audit(
    request: Request,
    topic: str = "",
    actor: str = "",
    q: str = "",
    automatic: str = "",
    entity: str = "",
    entity_id: str = "",
    action: str = "",
    session: Work = deps.SESSION,
    user: User = Depends(deps.any_admin_user),
) -> HTMLResponse:
    """Everything that was written, and by whom, read as sentences. entity, entity_id and action stay accepted in the
    address, for a link that points at one object."""
    return deps.render(
        request,
        "admin/audit.html",
        {
            "chain": journal.last_check(session),  # the check of the hour, or of Check now: never recomputed here
            "lines": audit_view.read(
                session, topic=topic, actor=actor, search=q or entity_id, automatic=automatic == "1", action=action, entity=entity
            ),
            "topic": topic,
            "actor": actor,
            "q": q or entity_id,
            "automatic": automatic == "1",
            "topics": audit_view.topic_labels(),
            "people": admin_service.people(session, active_only=False),
        },
    )


def _people_page(request: Request, session: Work, uid: str = "", message: str = "", error: str = "") -> HTMLResponse:
    """People on the standard screen of the kit (bnp_ui/droits.html, droits partagés, 10/12/2026): who holds which role,
    one person opened by a form (a UID never goes in an address)."""
    settings = deps.settings_of(request)
    login = normalise_login(uid)
    person = [rights.as_json(h) for h in rights.holdings(session, login)] if login else []
    return deps.render(
        request,
        "admin/people.html",
        {
            "catalogue": droits.catalogue(CATALOG, rights.APP, ()),
            "holders": rights.listed(session),
            "person": person or None,
            "values_url": settings.root_path + "/admin/people/values",
            "fixed": settings.tech_admins,
            "flash": message,
            "flash_error": error,
        },
    )


@router.get("/people", response_class=HTMLResponse, include_in_schema=False)
def people(request: Request, session: Work = deps.SESSION, user: User = Depends(deps.any_admin_user)) -> HTMLResponse:
    """Who may open the application, and with which role: the BPE and the technical administrator."""
    return _people_page(request, session)


@router.get("/people/values", include_in_schema=False)
def people_values(
    request: Request, dimension: str = "", q: str = "", session: Work = deps.SESSION, user: User = Depends(deps.any_admin_user)
) -> Response:
    """The values of a perimeter (lot 8): the Regent codes of the legend, the services of the catalogue in place."""
    try:
        found = rights.values(session, dimension, q)
    except AccessError:
        found = []
    return JSONResponse({"values": [{"code": c, "label": label} for c, label in found]}, headers={"Cache-Control": "no-store"})


@router.post("/people/open", response_class=HTMLResponse, include_in_schema=False)
def people_open(request: Request, session: Work = deps.SESSION, user: User = Depends(deps.any_admin_user)) -> HTMLResponse:
    form = deps.form_of(request)
    deps.check_csrf(request, user, str(form.get("csrf", "")))
    return _people_page(request, session, str(form.get("uid", "")))


def _actor(user: User) -> rights.Actor:
    return rights.Actor(user.login, user.name, "tech_admin" if user.is_tech_admin else "bpe", "People")


@router.post("/people/grant", response_class=HTMLResponse, include_in_schema=False)
def people_grant(request: Request, session: Work = deps.SESSION, user: User = Depends(deps.any_admin_user)) -> HTMLResponse:
    """Give a role: the same rules as from IA Project Hub (services/rights.py)."""
    form = deps.form_of(request)
    deps.check_csrf(request, user, str(form.get("csrf", "")))
    uid, role = str(form.get("uid", "")), str(form.get("role", ""))
    perimeter = {
        key[len("perimeter:") :]: [str(v) for v in form.getlist(key) if str(v).strip()] for key in form if key.startswith("perimeter:")
    }
    try:
        held = rights.grant(
            session,
            deps.context_of(request),
            uid,
            str(form.get("name", "")),
            str(form.get("email", "")),
            role,
            perimeter,
            _actor(user),
            deps.settings_of(request).tech_admins,
        )
    except AccessError as exc:
        roll_back(session)
        return _people_page(request, session, uid if normalise_login(uid) else "", error=str(exc) + ".")
    return _people_page(request, session, held.uid, message="%s: %s saved." % (held.uid, ROLE_LABELS.get(role, role)))


@router.post("/people/revoke", response_class=HTMLResponse, include_in_schema=False)
def people_revoke(request: Request, session: Work = deps.SESSION, user: User = Depends(deps.any_admin_user)) -> HTMLResponse:
    form = deps.form_of(request)
    deps.check_csrf(request, user, str(form.get("csrf", "")))
    uid, role = str(form.get("uid", "")), str(form.get("role", ""))
    try:
        rights.revoke(session, deps.context_of(request), uid, role, _actor(user))
    except AccessError as exc:
        roll_back(session)
        return _people_page(request, session, uid, error=str(exc) + ".")
    return _people_page(
        request, session, uid, message="%s no longer holds the role %s." % (normalise_login(uid), ROLE_LABELS.get(role, role))
    )


@router.get("/embedded", response_class=HTMLResponse, include_in_schema=False)
def embedded(request: Request, changed: str = "", user: User = Depends(deps.any_admin_user)) -> HTMLResponse:
    """A window opened in a frame is done: the page tells the screen around it that a line was saved (the list reads
    itself again, with the message, kept for it), or that the window was closed."""
    return deps.render(request, "admin/embedded.html", {"changed": changed == "1", "embed": True, "keep_flash": True})


@router.get("/logs", response_class=HTMLResponse, include_in_schema=False)
def logs_screen(request: Request, file: str = "", lines: str = "", level: str = "", user: User = Depends(deps.tech_user)) -> HTMLResponse:
    """The technical journal, for the technical administrator alone: one file of the rotation, its last lines newest
    first, the feature that wrote each one; the grid sorts and filters. Reading is not a write: nothing goes to the audit
    journal, as for the Audit screen."""
    settings = deps.settings_of(request)
    try:
        chosen = techlog.file_named(settings, file) if techlog.files(settings) else None
    except techlog.TechLogError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    count = techlog.count_of(lines)
    entries = techlog.read(settings, chosen.name, count) if chosen else []
    level = level if level in logs.VIEWS else ""
    return deps.render(
        request,
        "admin/logs.html",
        {
            "entries": [x for x in entries if not level or x.view == level],
            "level": level,
            "level_counts": {"": len(entries), **{v: sum(1 for x in entries if x.view == v) for v in logs.VIEWS}},
            "files": techlog.files(settings),
            "chosen": chosen,
            "described": techlog.describe(chosen),
            "count": count,
            "counts": techlog.COUNTS,
        },
    )


@router.get("/logs/download/{name}", include_in_schema=False)
def logs_download(request: Request, name: str, session: Work = deps.SESSION, user: User = Depends(deps.tech_user)) -> Response:
    """One file of the journal as it is; the download is in the audit journal (logs.download)."""
    try:
        data, held = techlog.download(session, deps.context_of(request), user.login, deps.settings_of(request), name)
    except techlog.TechLogError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return Response(
        data,
        media_type=techlog.CONTENT_TYPE,
        headers={"Content-Disposition": 'attachment; filename="ito-production-service-management-%s"' % held.name},
    )


def _loads(request: Request) -> Path:
    return Path(deps.settings_of(request).data_dir) / LOADS


def _copy_page(
    request: Request,
    *,
    copy: Optional[data_copy.Copy] = None,
    name: str = "",
    token: str = "",
    error: str = "",
    written: Optional[int] = None,
    before: str = "",
    lines: Optional[List[Tuple[str, int, int]]] = None,
    status_code: int = 200,
    session: Optional[Work] = None,
    held: Optional[List[Tuple[str, int]]] = None,
    emptied: Optional[int] = None,
) -> HTMLResponse:
    return deps.render(
        request,
        "admin/data_copy.html",
        {
            "copy": copy,
            "name": name,
            "token": token,
            "error": error,
            "written": written,
            "before": before,
            "lines": lines if lines is not None else (data_copy.counts_said(copy.counts) if copy else []),
            "production": deps.settings_of(request).is_production,
            "held": held if held is not None else data_copy.held(session) if session is not None else [],
            "EMPTY_WORD": data_copy.EMPTY_WORD,
            "emptied": emptied,
        },
        status_code=status_code,
    )


def _copy_waiting(request: Request, token: str) -> Path:
    if not TOKEN.match(token or ""):
        raise data_copy.CopyError("This copy is no longer waiting: try it again.")
    return _loads(request) / ("pending-%s-%s" % (COPY, token))


@router.get("/loading", include_in_schema=False)
def loading_screen(request: Request, user: User = Depends(deps.tech_user)) -> Response:
    """Data loading: the files of the business first, the link with Data Platform and the copy of the data beside them."""
    return deps.redirect(deps.settings_of(request).root_path + "/admin/files")


@router.get("/loading/data-platform", response_class=HTMLResponse, include_in_schema=False)
def data_platform_screen(request: Request, session: Work = deps.SESSION, user: User = Depends(deps.tech_user)) -> HTMLResponse:
    """The link with Data Platform: Data answers, knows the sources, their objects hold their rows, each file loaded
    here is held there. Data is asked now, at each opening of the page only."""
    return _data_platform_page(request, session)


@router.post("/loading/data-platform/withdraw", response_class=HTMLResponse, include_in_schema=False)
def data_platform_withdraw(
    request: Request, session: Work = deps.SESSION, user: User = Depends(deps.tech_user), csrf: str = Form("")
) -> HTMLResponse:
    """Retry now the withdrawals Data could not take when their file was undone (as each round of housekeeping)."""
    deps.check_csrf(request, user, csrf)
    settings = deps.settings_of(request)
    before = len(LOAD_ROWS.find(session, "data_withdraw_due"))
    left = data_platform.withdraw_due(session, settings)
    journal.write(
        session, deps.context_of(request), user.login, "data.withdraw", "database", "", {"withdrawn": before - left, "left": left}
    )
    said = "%d load(s) withdrawn from Data, %d still due." % (before - left, left)
    return _data_platform_page(request, session, said=said, failed=left > 0)


def _data_platform_page(request: Request, session: Work, said: str = "", failed: bool = False) -> HTMLResponse:
    found = data_link.link(session, deps.settings_of(request))
    return deps.render(request, "admin/data_platform.html", {"v": found, "said": said, "failed": failed})


@router.get("/loading/copy", response_class=HTMLResponse, include_in_schema=False)
def copy_screen(request: Request, session: Work = deps.SESSION, user: User = Depends(deps.tech_user)) -> HTMLResponse:
    return _copy_page(request, session=session)


@router.post("/loading/copy/empty", response_class=HTMLResponse, include_in_schema=False)
def copy_empty(
    request: Request,
    session: Work = deps.SESSION,
    user: User = Depends(deps.tech_user),
    csrf: str = Form(""),
    word: str = Form(""),
) -> HTMLResponse:
    """Empty the database, people and data, after a copy of it: the technical administrator who empties it stays
    (consigne du 29/10/2026: on the bank's server there is no launcher to empty it). In production too, for the first
    delivery only: to take away once production is set up. A server database is not copied: export the data first."""
    deps.check_csrf(request, user, csrf)
    settings = deps.settings_of(request)
    try:
        if word.strip() != data_copy.EMPTY_WORD:
            raise data_copy.CopyError("Type %s to empty the database: nothing is deleted." % data_copy.EMPTY_WORD)
        kept = backup.take(settings, backup.BEFORE_EMPTY)
        deleted = data_copy.empty(session, deps.context_of(request), user.login, user.name, user.email, word, kept.name if kept else "")
    except (data_copy.CopyError, backup.BackupError) as exc:
        roll_back(session)
        return _copy_page(request, error=str(exc), status_code=409, session=session)
    return _copy_page(request, before=kept.name if kept else "", session=session, emptied=deleted)


@router.get("/loading/copy/export", include_in_schema=False)
def copy_export(request: Request, session: Work = deps.SESSION, user: User = Depends(deps.tech_user)) -> Response:
    """Every table of this installation, as a file to load on another; the export is in the journal."""
    made = data_copy.export(session, deps.context_of(request), user.login)
    return Response(made.data, media_type=data_copy.CONTENT_TYPE, headers={"Content-Disposition": 'attachment; filename="%s"' % made.name})


@router.post("/loading/copy", response_class=HTMLResponse, include_in_schema=False)
def copy_try(request: Request, session: Work = deps.SESSION, user: User = Depends(deps.tech_user)) -> HTMLResponse:
    """Try a copy: read and checked, nothing written; a good one waits for its load."""
    form = deps.form_of(request)
    deps.check_csrf(request, user, str(form.get("csrf", "")))
    upload = form.get("file")
    data = deps.read_upload(upload, data_copy.MAX_BYTES + 1) if isinstance(upload, UploadFile) else b""
    name = (getattr(upload, "filename", "") or "copy") if data else ""
    try:
        if deps.settings_of(request).is_production:
            raise data_copy.CopyError("A copy is never loaded in production: it is where copies are taken.")
        if not data:
            raise data_copy.CopyError("Choose the copy to try.")
        copy = data_copy.read(session, data)
    except data_copy.CopyError as exc:
        return _copy_page(request, error=str(exc), status_code=409, session=session)
    token = hashlib.sha256(b"copy\0" + data).hexdigest()[:16]
    folder = _loads(request)
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("pending-%s-*" % COPY):
        old.unlink()
    _copy_waiting(request, token).write_bytes(data)
    return _copy_page(request, copy=copy, name=name, token=token)


@router.post("/loading/copy/confirm", response_class=HTMLResponse, include_in_schema=False)
def copy_confirm(
    request: Request,
    session: Work = deps.SESSION,
    user: User = Depends(deps.tech_user),
    csrf: str = Form(""),
    token: str = Form(""),
) -> HTMLResponse:
    """Load for good the copy tried, in place of every table, after a copy of the database."""
    deps.check_csrf(request, user, csrf)
    settings = deps.settings_of(request)
    try:
        if settings.is_production:
            raise data_copy.CopyError("A copy is never loaded in production: it is where copies are taken.")
        path = _copy_waiting(request, token)
        if not path.is_file():
            raise data_copy.CopyError("This copy is no longer waiting: try it again.")
        copy = data_copy.read(session, path.read_bytes())
        lines = data_copy.counts_said(copy.counts)
        kept = backup.take(settings, backup.BEFORE_COPY)
        written, _again = data_copy.replace(session, deps.context_of(request), user.login, copy, kept.name if kept else "")
    except data_copy.CopyError as exc:
        roll_back(session)
        return _copy_page(request, error=str(exc), status_code=409, session=session)
    page = _copy_page(request, copy=copy, name="Copy loaded", written=written, before=kept.name if kept else "", lines=lines)
    # the copy waiting becomes the record of what was loaded only once the transaction of the request is kept (after its
    # commit, lot 80): a commit that fails leaves it waiting
    page.background = BackgroundTask(
        path.replace, path.with_name("%s-%s-%s.json.gz" % (datetime.now().strftime("%Y%m%d-%H%M%S"), COPY, token[:8]))
    )
    return page
