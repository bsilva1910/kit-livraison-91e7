"""The views of the budget beside its lines: the invoice of an entity and the report of the costs (lot 6), the checks,
the pivot and the standard reports (lot 7), and their Excel files. Thin routes over services/invoice.py, checks.py and
pivot.py."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from ito_production_service_management.models import PREFS
from ito_production_service_management.services import checks, exports, grids, invoice, pivot, prefs, scope
from ito_production_service_management.services.access import BPE, CTO_OFFICE, User, require
from ito_production_service_management.services.budget_entries import EntryError
from ito_production_service_management.services.context import Work, roll_back
from ito_production_service_management.ui_web import deps
from ito_production_service_management.ui_web.routes.business import budget_tabs

router = APIRouter()
COSTS_ONLY = "Only the BPE and the CTO Office read the costs."


def _exercise(session: Work, ex: str) -> Tuple[List[grids.Exercise], Optional[grids.Exercise]]:
    found = grids.exercises(session)
    return found, ({e.key: e for e in found}.get(ex) or (found[0] if found else None))


def _download(data: bytes, name: str) -> Response:
    return Response(data, media_type=exports.XLSX, headers={"Content-Disposition": 'attachment; filename="%s.xlsx"' % name})


def cost_reader(user: User = Depends(deps.reader_user)) -> User:
    require(user.has(BPE, CTO_OFFICE), COSTS_ONLY)
    return user


@router.get("/budget/invoice", response_class=HTMLResponse, include_in_schema=False)
def invoice_page(
    request: Request, session: Work = deps.SESSION, user: User = Depends(deps.reader_user), ex: str = "", entity: str = ""
) -> HTMLResponse:
    found, exercise = _exercise(session, ex)
    context: dict[str, Any] = {"title": "Invoice", "exercises": found, "first": exercise, "entity": entity, "invoice": None, "entities": []}
    context["perimeter_note"] = scope.NONE_YET if scope.nothing(user) else ""
    if exercise is not None:
        rows = scope.budget(user, grids.budget_rows(session, exercise))  # lot 8: within the perimeter
        context["entities"] = scope.entity_codes(user, invoice.entities(session, exercise, rows))
        codes = [code for code, _ in context["entities"]]
        if entity in codes:
            context["invoice"] = invoice.invoice(session, exercise, entity, rows)
        context["tabs"] = budget_tabs(request, user, exercise.key, "/budget/invoice")
    else:
        context["tabs"] = budget_tabs(request, user, "", "/budget/invoice")
    return deps.render(request, "business/invoice.html", context)


@router.get("/budget/invoice/export", include_in_schema=False)
def invoice_export(
    request: Request, session: Work = deps.SESSION, user: User = Depends(deps.reader_user), ex: str = "", entity: str = ""
) -> Response:
    _, exercise = _exercise(session, ex)
    rows = scope.budget(user, grids.budget_rows(session, exercise)) if exercise is not None else []
    if exercise is None or entity not in {code for code, _ in scope.entity_codes(user, invoice.entities(session, exercise, rows))}:
        return deps.render_error(request, 404, "Invoice", "This invoice is unknown.")
    made = invoice.invoice(session, exercise, entity, rows)
    data = exports.workbook("Invoice %s" % entity, invoice.INVOICE_HEADERS, invoice.invoice_rows(made))
    return _download(data, "invoice-%s-%s" % (entity, exercise.key.replace("@", "-snapshot-")))


@router.get("/budget/costs", response_class=HTMLResponse, include_in_schema=False)
def costs_page(request: Request, session: Work = deps.SESSION, user: User = Depends(cost_reader), ex: str = "") -> HTMLResponse:
    found, exercise = _exercise(session, ex)
    lines, total = invoice.costs(session, exercise) if exercise is not None else ([], None)
    return deps.render(
        request,
        "business/costs.html",
        {
            "title": "Costs",
            "exercises": found,
            "first": exercise,
            "lines": lines,
            "total": total,
            "tabs": budget_tabs(request, user, exercise.key if exercise else "", "/budget/costs"),
        },
    )


@router.get("/budget/costs/export", include_in_schema=False)
def costs_export(request: Request, session: Work = deps.SESSION, user: User = Depends(cost_reader), ex: str = "") -> Response:
    _, exercise = _exercise(session, ex)
    if exercise is None:
        return deps.render_error(request, 404, "Costs", "No exercise is loaded.")
    lines, total = invoice.costs(session, exercise)
    data = exports.workbook("Costs %s" % exercise.label, invoice.COST_HEADERS, invoice.cost_rows(lines, total))
    return _download(data, "costs-%s" % exercise.key.replace("@", "-snapshot-"))


# ---------------------------------------------------------------- the checks (lot 7)


@router.get("/budget/checks", response_class=HTMLResponse, include_in_schema=False)
def checks_page(
    request: Request, session: Work = deps.SESSION, user: User = Depends(cost_reader), ex: str = "", rule: str = "", show: str = ""
) -> HTMLResponse:
    found, exercise = _exercise(session, ex)
    alerts = checks.run(session, exercise) if exercise is not None else []
    counts = {r.code: sum(1 for a in alerts if a.rule == r.code and not a.seen) for r in checks.RULES}
    shown = [a for a in alerts if (not rule or a.rule == rule) and (show == "all" or not a.seen)]
    root = deps.settings_of(request).root_path
    query = [(k, v) for k, v in (("ex", exercise.key if exercise else ""), ("rule", rule), ("show", show)) if v]
    return deps.render(
        request,
        "business/checks.html",
        {
            "title": "Checks",
            "exercises": found,
            "first": exercise,
            "alerts": shown,
            "counts": counts,
            "open": sum(counts.values()),
            "rules": checks.RULES,
            "rule": rule,
            "show": show,
            "LABELS": checks.LABELS,
            "back": root + "/budget/checks" + ("?" + urlencode(query) if query else ""),
            "tabs": budget_tabs(request, user, exercise.key if exercise else "", "/budget/checks"),
        },
    )


@router.post("/budget/checks/look", include_in_schema=False)
def checks_look(request: Request, session: Work = deps.SESSION, user: User = Depends(deps.reader_user)) -> RedirectResponse:
    require(user.has(BPE), "Only the BPE marks an alert looked at.")
    form = deps.form_of(request)
    deps.check_csrf(request, user, str(form.get("csrf", "")))
    settings = deps.settings_of(request)
    back = _own(request, str(form.get("back") or ""), "/budget/checks")
    _, exercise = _exercise(session, str(form.get("ex") or ""))
    try:
        if exercise is None:
            raise EntryError("No exercise is loaded.")
        clock = deps.context_of(request).clock
        checks.look(
            session,
            exercise,
            str(form.get("rule") or ""),
            str(form.get("key") or ""),
            note=str(form.get("note") or ""),
            by=user.login,
            at=clock.now(),
        )
    except EntryError as refused:
        roll_back(session)
        return deps.redirect(back, error=str(refused), settings=settings)
    return deps.redirect(back, message="Alert looked at: it is no longer counted.", settings=settings)


def _own(request: Request, given: str, page: str) -> str:
    """An address of this page only (the form says where it came from)."""
    root = deps.settings_of(request).root_path
    return given if given.split("?", 1)[0] == root + page else root + page


# ---------------------------------------------------------------- the pivot and the reports (lot 7)

PIVOT_PAGE = "pivot:"  # a pivot kept by a person: page "pivot:<name>" of psm_user_prefs (services/prefs.py)
PIVOT_ALLOWED = ("rows", "cols", "measure")


def _measures(user: User) -> Dict[str, str]:
    return {k: v for k, v in pivot.MEASURES.items() if k not in pivot.INTERNAL or user.sees_costs}


def _made(session: Work, exercise: grids.Exercise, user: User, rows: str, cols: str, measure: str) -> Tuple[Optional[pivot.Pivot], str]:
    row_dim, col_dim = pivot.dim_of(rows) or pivot.dim_of("recipient"), pivot.dim_of(cols) if cols else None
    measure = measure if measure in _measures(user) else "charge"
    if row_dim is None:  # recipient is a level of the grid: never
        return None, measure
    if col_dim is not None and col_dim.name == row_dim.name:
        col_dim = None
    return pivot.pivot(scope.budget(user, grids.budget_rows(session, exercise)), row_dim, col_dim, measure), measure


def _kept(session: Work, login: str) -> List[Tuple[str, str]]:
    found = PREFS.find(session, "login = %s AND page LIKE %s", [login, PIVOT_PAGE + "%"], order="page")
    return [(p.page[len(PIVOT_PAGE) :], p.value) for p in found]


@router.get("/budget/pivot", response_class=HTMLResponse, include_in_schema=False)
def pivot_page(
    request: Request,
    session: Work = deps.SESSION,
    user: User = Depends(deps.reader_user),
    ex: str = "",
    rows: str = "recipient",
    cols: str = "",
    measure: str = "charge",
) -> HTMLResponse:
    found, exercise = _exercise(session, ex)
    made, measure = _made(session, exercise, user, rows, cols, measure) if exercise is not None else (None, measure)
    root = deps.settings_of(request).root_path
    query = urlencode([("ex", exercise.key if exercise else ""), ("rows", rows), ("cols", cols), ("measure", measure)])
    return deps.render(
        request,
        "business/pivot.html",
        {
            "title": "Pivot",
            "exercises": found,
            "first": exercise,
            "made": made,
            "dims": grids.BUDGET_DIMS,
            "rows_name": made.row_dim.name if made else rows,
            "cols_name": made.col_dim.name if made and made.col_dim else "",
            "measure": measure,
            "measures": _measures(user),
            "kept": [
                (name, root + "/budget/pivot?" + urlencode([("ex", exercise.key if exercise else "")]) + "&" + value)
                for name, value in _kept(session, user.login)
            ],
            "query": query,
            "back": root + "/budget/pivot?" + query,
            "tabs": budget_tabs(request, user, exercise.key if exercise else "", "/budget/pivot"),
        },
    )


@router.get("/budget/pivot/export", include_in_schema=False)
def pivot_export(
    request: Request,
    session: Work = deps.SESSION,
    user: User = Depends(deps.reader_user),
    ex: str = "",
    rows: str = "recipient",
    cols: str = "",
    measure: str = "charge",
) -> Response:
    _, exercise = _exercise(session, ex)
    if exercise is None:
        return deps.render_error(request, 404, "Pivot", "No exercise is loaded.")
    made, _ = _made(session, exercise, user, rows, cols, measure)
    if made is None:
        return deps.render_error(request, 404, "Pivot", "This pivot is unknown.")
    headers, lines = pivot.table(made)
    return _download(exports.workbook("Pivot %s" % exercise.label, headers, lines), "pivot-%s" % exercise.key.replace("@", "-snapshot-"))


@router.post("/budget/pivot/keep", include_in_schema=False)
def pivot_keep(request: Request, session: Work = deps.SESSION, user: User = Depends(deps.reader_user)) -> RedirectResponse:
    """The pivot shown kept under a name, for this person only; the same name again replaces it, an empty pivot forgets it."""
    form = deps.form_of(request)
    deps.check_csrf(request, user, str(form.get("csrf", "")))
    settings = deps.settings_of(request)
    back = _own(request, str(form.get("back") or ""), "/budget/pivot")
    name = " ".join(str(form.get("name") or "").split())[:60]
    if not name:
        return deps.redirect(back, error="Give the pivot a name to keep it.", settings=settings)
    ctx = deps.context_of(request)
    if form.get("forget"):
        prefs.reset(session, ctx, user.login, PIVOT_PAGE + name)
        return deps.redirect(back, message="Pivot %s forgotten." % name, settings=settings)
    prefs.save(session, ctx, user.login, PIVOT_PAGE + name, str(form.get("query") or ""), PIVOT_ALLOWED)
    return deps.redirect(back, message="Pivot kept as %s." % name, settings=settings)


def _report_rows(
    session: Work, exercise: grids.Exercise, user: User
) -> Tuple[List[Dict[str, Any]], Optional[grids.Exercise], List[Dict[str, Any]]]:
    rows = scope.budget(user, grids.budget_rows(session, exercise))
    before = next(
        (e for e in grids.exercises(session) if (e.year, e.category, e.snapshot) == (exercise.year - 1, exercise.category, 0)), None
    )
    return rows, before, scope.budget(user, grids.budget_rows(session, before)) if before is not None else []


@router.get("/budget/reports", response_class=HTMLResponse, include_in_schema=False)
def reports_page(
    request: Request, session: Work = deps.SESSION, user: User = Depends(deps.reader_user), ex: str = "", report: str = "entity"
) -> HTMLResponse:
    found, exercise = _exercise(session, ex)
    context: Dict[str, Any] = {
        "title": "Reports",
        "exercises": found,
        "first": exercise,
        "report": report,
        "REPORTS": pivot.REPORTS,
        "made": None,
        "label": "",
    }
    if exercise is not None:
        rows, before, old = _report_rows(session, exercise, user)
        if report == "year":
            context["label"] = "Year on year by entity invoiced"
            context["before"] = before
            dim = pivot.dim_of("recipient")
            context["years"] = pivot.year_on_year(rows, old, dim) if dim is not None and before is not None else []
        else:
            made = pivot.report(rows, report) or pivot.report(rows, "entity")
            if made is not None:
                context["label"], context["made"] = made
                context["report"] = report if pivot.report(rows, report) else "entity"
    context["tabs"] = budget_tabs(request, user, exercise.key if exercise else "", "/budget/reports")
    return deps.render(request, "business/reports.html", context)


@router.get("/budget/reports/export", include_in_schema=False)
def reports_export(
    request: Request, session: Work = deps.SESSION, user: User = Depends(deps.reader_user), ex: str = "", report: str = "entity"
) -> Response:
    _, exercise = _exercise(session, ex)
    if exercise is None:
        return deps.render_error(request, 404, "Reports", "No exercise is loaded.")
    rows, before, old = _report_rows(session, exercise, user)
    if report == "year":
        dim = pivot.dim_of("recipient")
        lines = pivot.year_on_year(rows, old, dim) if dim is not None and before is not None else []
        headers = ["Entity invoiced", exercise.label, before.label if before else "Year before", "Difference (EUR)", "Change"]
        data = [[y.name, round(y.now, 2), round(y.before, 2), round(y.difference, 2), y.change] for y in lines]
        return _download(exports.workbook("Year on year", headers, data), "report-year-%s" % exercise.key.replace("@", "-snapshot-"))
    made = pivot.report(rows, report)
    if made is None:
        return deps.render_error(request, 404, "Reports", "This report is unknown.")
    headers, data = pivot.table(made[1])
    return _download(exports.workbook(made[0], headers, data), "report-%s-%s" % (report, exercise.key.replace("@", "-snapshot-")))
