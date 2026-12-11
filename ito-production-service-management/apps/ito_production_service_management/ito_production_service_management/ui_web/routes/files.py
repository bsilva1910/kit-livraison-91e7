"""Business files (lot 2, 10/12/2026): the catalogue of the services, the register of the contracts and the budget file,
loaded by the BPE or the technical administrator. A file is tried first (read and checked, nothing written), waits under
pending-<kind>-<token> in the data folder, then is loaded for good after a copy of the database: through Data Platform,
all its rows or none (services/business.py). The last load of a kind can be undone."""

from __future__ import annotations

import hashlib
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse
from starlette.background import BackgroundTask
from starlette.datastructures import UploadFile

from ito_production_service_management.services import backup, business, data_platform, housekeeping
from ito_production_service_management.services.access import User
from ito_production_service_management.services.context import Work, roll_back
from ito_production_service_management.services.files import FileError
from ito_production_service_management.ui_web import deps

router = APIRouter(prefix="/admin/files")

MAX_BYTES = 60 * 1024 * 1024  # the register and the budget file weigh a few megabytes; far above, a wrong file
SUFFIXES = (".xlsx", ".xlsm", ".csv")
TOKEN = re.compile(r"^[0-9a-f]{16}$")
REFUSALS = (FileError, business.LoadError, data_platform.DataError, backup.BackupError)
SHOWN = 50  # the reasons said on the page, each with up to this many rows


def _folder(request: Request) -> Path:
    return Path(deps.settings_of(request).data_dir) / housekeeping.LOADS


def _waiting(request: Request, kind: str, token: str, suffix: str) -> Path:
    if not TOKEN.match(token or "") or suffix not in SUFFIXES:
        raise FileError("This file is no longer waiting: try it again.")
    return _folder(request) / ("%s%s-%s%s" % (housekeeping.PENDING, business.kind_of(kind), token, suffix))


def grouped(notes: Sequence[Any]) -> List[Tuple[str, str, List[int]]]:
    """The notes of a file (files.Note, or models.LoadNote kept for a load) by reason, the same text together, refused
    first: (level, text, rows), the rows in their order."""
    out: Dict[Tuple[str, str], List[int]] = {}
    for note in sorted(notes, key=lambda n: (n.level != "refused", n.row_no)):
        out.setdefault((note.level, note.text), []).append(note.row_no)
    return [(level, text, rows) for (level, text), rows in out.items()]


def _page(request: Request, session: Work, *, status_code: int = 200, **shown: Any) -> HTMLResponse:
    standing = business.standing(session)
    values: Dict[str, Any] = {
        "standing": standing,
        "groups": {s.kind: grouped(s.notes) for s in standing},  # a LoadNote kept reads as a Note
        "labels": business.LABELS,
        "tried": None,
        "notes": [],
        "error": "",
        "said": "",
        "token": "",
        "suffix": "",
        "SHOWN": SHOWN,
    }
    values.update(shown)
    return deps.render(request, "admin/files.html", values, status_code=status_code)


@router.get("", response_class=HTMLResponse, include_in_schema=False)
def files_screen(request: Request, session: Work = deps.SESSION, user: User = Depends(deps.any_admin_user)) -> HTMLResponse:
    """Each kind of file: the load in place, what it held and said, the loads before it; a file to try."""
    return _page(request, session)


@router.post("/try", response_class=HTMLResponse, include_in_schema=False)
def files_try(request: Request, session: Work = deps.SESSION, user: User = Depends(deps.any_admin_user)) -> HTMLResponse:
    """A file tried: read and checked as it would be loaded, nothing written; a file without a row refused waits."""
    form = deps.form_of(request)
    deps.check_csrf(request, user, str(form.get("csrf", "")))
    upload = form.get("file")
    kind = str(form.get("kind", ""))
    data = deps.read_upload(upload, MAX_BYTES + 1) if isinstance(upload, UploadFile) else b""
    name = Path(getattr(upload, "filename", "") or "").name
    suffix = Path(name).suffix.lower()
    try:
        business.kind_of(kind)
        if not data:
            raise FileError("Choose the file to try.")
        if len(data) > MAX_BYTES:
            raise FileError("This file weighs more than %d MB: it is not one of the files of the business." % (MAX_BYTES // 2**20))
        if suffix not in SUFFIXES:
            raise FileError("A file .xlsx or .csv is expected, not %s." % (suffix or "a file without extension"))
        token = hashlib.sha256(kind.encode() + b"\0" + data).hexdigest()[:16]
        folder = _folder(request)
        folder.mkdir(parents=True, exist_ok=True)
        for old in folder.glob("%s%s-*" % (housekeeping.PENDING, kind)):
            old.unlink()
        path = _waiting(request, kind, token, suffix)
        path.write_bytes(data)
        tried = business.tried(session, deps.settings_of(request), kind, path, name)
    except REFUSALS as exc:
        return _page(request, session, error=str(exc), status_code=409)
    if not tried.loadable:
        path.unlink(missing_ok=True)
        token = ""
    return _page(request, session, tried=tried, notes=grouped(tried.parsed.notes), token=token, suffix=suffix)


@router.post("/load", response_class=HTMLResponse, include_in_schema=False)
def files_load(
    request: Request,
    session: Work = deps.SESSION,
    user: User = Depends(deps.any_admin_user),
    csrf: str = Form(""),
    kind: str = Form(""),
    token: str = Form(""),
    suffix: str = Form(""),
    name: str = Form(""),
) -> HTMLResponse:
    """The file tried, loaded for good after a copy of the database: through Data Platform, all its rows or none."""
    deps.check_csrf(request, user, csrf)
    settings = deps.settings_of(request)
    try:
        path = _waiting(request, kind, token, suffix)
        if not path.is_file():
            raise FileError("This file is no longer waiting: try it again.")
        kept = backup.take(settings, backup.BEFORE_LOAD)
        done = business.load(
            session, settings, kind, path, file_name=Path(name).name or path.name, by=user.login, at=deps.context_of(request).clock.now()
        )
    except REFUSALS as exc:
        roll_back(session)
        return _page(request, session, error=str(exc), status_code=409)
    said = "%s loaded: %d row(s), kept in Data Platform%s." % (
        business.LABELS[kind],
        done.rows,
        "; copy of the database before: %s" % kept.name if kept else "",
    )
    page = _page(request, session, said=said)
    # the file waiting becomes the record of what was loaded once the transaction of the request is kept
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    page.background = BackgroundTask(path.replace, path.with_name("%s-load-%d-%s%s" % (stamp, done.id, kind, suffix)))
    return page


@router.post("/undo", response_class=HTMLResponse, include_in_schema=False)
def files_undo(
    request: Request,
    session: Work = deps.SESSION,
    user: User = Depends(deps.any_admin_user),
    csrf: str = Form(""),
    kind: str = Form(""),
) -> HTMLResponse:
    """The last load of a kind undone after a copy of the database: the screens read the one before it again."""
    deps.check_csrf(request, user, csrf)
    settings = deps.settings_of(request)
    try:
        kept: Optional[backup.Copy] = backup.take(settings, backup.BEFORE_UNDO)
        undone = business.undo(session, kind, by=user.login, at=deps.context_of(request).clock.now())
    except REFUSALS as exc:
        roll_back(session)
        return _page(request, session, error=str(exc), status_code=409)
    said = "The load of %s (%s) is undone: the load before it is read again." % (undone.file_name, business.LABELS[kind].lower())
    return _page(request, session, said=said + (" Copy of the database before: %s." % kept.name if kept else ""))
