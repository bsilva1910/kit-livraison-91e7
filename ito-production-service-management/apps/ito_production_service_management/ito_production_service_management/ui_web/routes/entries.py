"""What the BPE enters on Contracts and Budget (lot 4, 10/12/2026): thin routes over services/budget_entries.py and
services/contract_entries.py. Each form comes from a window of the grid and goes back to the grid as it was (its
address in "back"); a refusal opens the window again with the reason on top."""

from __future__ import annotations

from datetime import date
from typing import Any, Callable, Optional
from urllib.parse import parse_qsl, urlencode, urlsplit

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse

from ito_production_service_management.services import budget_cycle, budget_entries, contract_entries, custom_fields, grids
from ito_production_service_management.services.access import User, require
from ito_production_service_management.services.budget_entries import EntryError, Why
from ito_production_service_management.services.context import Work, roll_back
from ito_production_service_management.services.files import number
from ito_production_service_management.ui_web import deps

router = APIRouter()
BPE_ONLY = "Only the BPE enters contracts and budget lines."


def bpe_user(user: User = Depends(deps.current_user)) -> User:
    require(user.is_bpe, BPE_ONLY)
    return user


WINDOWS = (
    "edit",
    "batch",
    "prepare",
    "fields",
    "answer",
)  # what opens a window of a grid (lot 4: a line, a contract; lot 5: a group, a year)
PREVIEW = ("vol_op", "vol", "cost_op", "cost")  # the formula a group window previews (lot 5)


def _back(request: Request, form: Any, page: str, window: Optional[str] = None) -> str:
    """The address of the grid the form came from (its own page only), without its window, or with the window named
    when it has to open again (with its preview, for a group)."""
    root = deps.settings_of(request).root_path
    given = str(form.get("back") or "")
    parts = urlsplit(given)
    path = parts.path if parts.path == root + page and not parts.scheme and not parts.netloc else root + page
    param = str(form.get("window_param") or "edit")
    param = param if param in WINDOWS else "edit"
    if window is None:
        query = [(k, v) for k, v in parse_qsl(parts.query) if k not in WINDOWS + PREVIEW]
    else:
        query = [(k, v) for k, v in parse_qsl(parts.query) if k != param] + [(param, window)]
    return path + ("?" + urlencode(query) if query else "")


def _amount(form: Any, name: str) -> Optional[float]:
    value, broken = number(str(form.get(name) or ""))
    if broken:
        raise EntryError("%s is not a number." % name.replace("_", " ").capitalize())
    return value


def _day(form: Any, name: str) -> Optional[date]:
    raw = str(form.get(name) or "").strip()
    if not raw:
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError as exc:
        raise EntryError("Write the day as YYYY-MM-DD.") from exc


def _why(form: Any) -> Why:
    return Why(str(form.get("requested_by") or ""), str(form.get("action") or ""), str(form.get("mail_link") or ""))


def _exercise(form: Any) -> tuple[int, str]:
    raw = str(form.get("ex") or "")
    year, _, category = raw.partition("-")
    if not year.isdigit() or category not in ("Budget", "Forecast", "Estimate"):
        raise EntryError("This exercise is unknown.")
    return int(year), category


def _run(request: Request, session: Work, user: User, page: str, window: str, act: Callable[[Any], str]) -> RedirectResponse:
    """The form read and checked, the entry made; back to the grid with what was done, or to the window with why not."""
    form = deps.form_of(request)
    deps.check_csrf(request, user, str(form.get("csrf", "")))
    settings = deps.settings_of(request)
    try:
        said = act(form)
    except EntryError as exc:
        roll_back(session)
        return deps.redirect(_back(request, form, page, str(form.get("window") or window)), error=str(exc), settings=settings)
    return deps.redirect(_back(request, form, page), message=said, settings=settings)


# ---------------------------------------------------------------- the budget


def _now(request: Request) -> Any:
    return deps.context_of(request).clock.now()


@router.post("/budget/declare", include_in_schema=False)
def budget_declare(request: Request, session: Work = deps.SESSION, user: User = Depends(bpe_user)) -> RedirectResponse:
    def act(form: Any) -> str:
        year, category = _exercise(form)
        on = _day(form, "declared_on") or deps.context_of(request).clock.today()
        budget_entries.declare(session, year, category, on=on, by=user.login, at=_now(request))
        return "%s declared: it no longer changes, its corrections go in the Estimate %d." % (budget_entries.label_of(year, category), year)

    return _run(request, session, user, "/budget", "", act)


@router.post("/budget/line", include_in_schema=False)
def budget_line(request: Request, session: Work = deps.SESSION, user: User = Depends(bpe_user)) -> RedirectResponse:
    def act(form: Any) -> str:
        year, category = _exercise(form)
        key = str(form.get("key") or "")
        values = {"volume": _amount(form, "volume"), "unit_cost": _amount(form, "unit_cost")}
        if form.get("to") == "estimate":
            budget_entries.correct_in_estimate(
                session,
                year,
                category,
                key,
                volume=values["volume"],
                unit_cost=values["unit_cost"],
                why=_why(form),
                by=user.login,
                at=_now(request),
            )
            return "Line corrected in the Estimate %d." % year
        budget_entries.change_line(
            session,
            year,
            category,
            key,
            volume=values["volume"],
            unit_cost=values["unit_cost"],
            why=_why(form),
            by=user.login,
            at=_now(request),
        )
        return "Line changed: it stays so over the next loads of the file."

    return _run(request, session, user, "/budget", "", act)


@router.post("/budget/line/keep", include_in_schema=False)
def budget_keep(request: Request, session: Work = deps.SESSION, user: User = Depends(bpe_user)) -> RedirectResponse:
    def act(form: Any) -> str:
        year, category = _exercise(form)
        budget_entries.keep_change(session, year, category, str(form.get("key") or ""), by=user.login, at=_now(request))
        return "The change is kept over the file loaded."

    return _run(request, session, user, "/budget", "", act)


@router.post("/budget/line/drop", include_in_schema=False)
def budget_drop(request: Request, session: Work = deps.SESSION, user: User = Depends(bpe_user)) -> RedirectResponse:
    def act(form: Any) -> str:
        year, category = _exercise(form)
        budget_entries.drop_changes(session, year, category, str(form.get("key") or ""), by=user.login, at=_now(request))
        return "The line says what the file says again; its changes stay in its history."

    return _run(request, session, user, "/budget", "", act)


@router.post("/budget/derogation", include_in_schema=False)
def budget_derogation(request: Request, session: Work = deps.SESSION, user: User = Depends(bpe_user)) -> RedirectResponse:
    def act(form: Any) -> str:
        year, category = _exercise(form)
        key, step = str(form.get("key") or ""), str(form.get("step") or "set")
        common = {"by": user.login, "at": _now(request)}
        if step == "propose":
            budget_entries.propose_return(session, year, category, key, reason=str(form.get("reason") or ""), why=_why(form), **common)
            return "Return to the standard price proposed: the derogation stays until the answer."
        if step in ("accept", "refuse"):
            budget_entries.answer_return(
                session, year, category, key, accepted=step == "accept", validated_by=str(form.get("validated_by") or ""),
                reason=str(form.get("reason") or ""), **common,
            )  # fmt: skip
            return "Back to the standard price." if step == "accept" else "Return refused: the derogation stays."
        budget_entries.set_derogation(
            session, year, category, key, form=str(form.get("form") or ""), value=_amount(form, "value"),
            reason=str(form.get("reason") or ""), validated_by=str(form.get("validated_by") or ""), why=_why(form), **common,
        )  # fmt: skip
        return "Derogation set."

    return _run(request, session, user, "/budget", "", act)


# ---------------------------------------------------------------- the cycle of the budget (lot 5)


def _group_keys(session: Work, form: Any, year: int, category: str) -> tuple[list[str], str]:
    """The lines of the group of the grid the formula applies to, read again as the grid shows them now."""
    exercise = next((e for e in grids.exercises(session) if e.key == "%d-%s" % (year, category)), None)
    if exercise is None:
        raise EntryError("This exercise is unknown.")
    dims = grids.dims_of(str(form.get("by") or "") or None, grids.BUDGET_DIMS, grids.BUDGET_VIEWS[0][0])
    nodes, _ = grids.cascade(grids.budget_rows(session, exercise), dims, grids.budget_measure)
    node = next((n for n in nodes if n.key == str(form.get("group") or "") and not n.leaf), None)
    if node is None:
        raise EntryError("This group is no longer in the grid: look at it again.")
    return [r["key"] for r in node.members], "%s: %s" % (node.dim, node.label)


@router.post("/budget/batch", include_in_schema=False)
def budget_batch(request: Request, session: Work = deps.SESSION, user: User = Depends(bpe_user)) -> RedirectResponse:
    def act(form: Any) -> str:
        year, category = _exercise(form)
        keys, scope = _group_keys(session, form, year, category)
        formula = budget_cycle.Formula(
            str(form.get("vol_op") or "keep"), _amount(form, "vol"), str(form.get("cost_op") or "keep"), _amount(form, "cost")
        )
        expected = int(str(form.get("expected") or "0")) if str(form.get("expected") or "0").isdigit() else 0
        done = budget_cycle.apply_formula(
            session, year, category, keys, formula, scope=scope, expected=expected, why=_why(form), by=user.login, at=_now(request)
        )
        where = "" if (done.year, done.category) == (year, category) else " in the %s" % budget_entries.label_of(done.year, done.category)
        return "%d line(s) changed%s: %s." % (done.lines, where, formula.said())

    return _run(request, session, user, "/budget", "", act)


@router.post("/budget/prepare", include_in_schema=False)
def budget_prepare(request: Request, session: Work = deps.SESSION, user: User = Depends(bpe_user)) -> RedirectResponse:
    def act(form: Any) -> str:
        year, category = _exercise(form)
        if category != budget_entries.ESTIMATE:
            raise EntryError("The next year is prepared from an Estimate.")
        exercise = next((e for e in grids.exercises(session) if e.key == "%d-%s" % (year, category)), None)
        rows = grids.budget_rows(session, exercise) if exercise is not None else []
        growth = {}
        for n, domain in enumerate(str(form.get("domains") or "").split("\t")):
            value = _amount(form, "growth_%d" % n)
            if domain and value:
                growth[domain] = value
        done = budget_cycle.prepare_year(
            session,
            year,
            inflation=_amount(form, "inflation") or 0.0,
            growth=growth,
            domains={r["key"]: r["domain"] for r in rows},
            why=_why(form),
            by=user.login,
            at=_now(request),
        )
        return "%s prepared from %s: %d line(s), to confirm line by line." % (
            budget_entries.label_of(done.year, done.category),
            done.scope,
            done.lines,
        )

    return _run(request, session, user, "/budget", "", act)


@router.post("/budget/snapshot", include_in_schema=False)
def budget_snapshot(request: Request, session: Work = deps.SESSION, user: User = Depends(bpe_user)) -> RedirectResponse:
    def act(form: Any) -> str:
        year, category = _exercise(form)
        exercise = next((e for e in grids.exercises(session) if e.key == "%d-%s" % (year, category)), None)
        rows = grids.budget_rows(session, exercise) if exercise is not None else []
        clock = deps.context_of(request).clock
        done = budget_cycle.take_snapshot(
            session, year, category, rows, name=str(form.get("name") or ""), on=clock.today(), by=user.login, at=clock.now()
        )
        return "Snapshot of %s taken: %d line(s), to read in the list of the exercises." % (
            budget_entries.label_of(year, category),
            done.lines,
        )

    return _run(request, session, user, "/budget", "", act)


# ---------------------------------------------------------------- the contracts


def _fields(form: Any) -> dict[str, str]:
    return {name: str(form.get(name) or "") for name in contract_entries.FIELDS}


def _contract_id(form: Any) -> int:
    raw = str(form.get("contract") or "")
    if not raw.isdigit():
        raise EntryError("This contract is no longer in the tool.")
    return int(raw)


@router.post("/contracts/new", include_in_schema=False)
def contract_new(request: Request, session: Work = deps.SESSION, user: User = Depends(bpe_user)) -> RedirectResponse:
    def act(form: Any) -> str:
        made = contract_entries.create(session, _fields(form), by=user.login, at=_now(request))
        return "Contract %s created as a draft." % made.contract_ref

    return _run(request, session, user, "/contracts", "new", act)


@router.post("/contracts/edit", include_in_schema=False)
def contract_edit(request: Request, session: Work = deps.SESSION, user: User = Depends(bpe_user)) -> RedirectResponse:
    def act(form: Any) -> str:
        done = contract_entries.update(session, _contract_id(form), _fields(form), why=_why(form), by=user.login, at=_now(request))
        return "%d field(s) changed." % len(done)

    return _run(request, session, user, "/contracts", "", act)


@router.post("/contracts/validate", include_in_schema=False)
def contract_validate(request: Request, session: Work = deps.SESSION, user: User = Depends(bpe_user)) -> RedirectResponse:
    def act(form: Any) -> str:
        done = contract_entries.validate(session, _contract_id(form), by=user.login, at=_now(request))
        return "Contract %s validated." % done.contract_ref

    return _run(request, session, user, "/contracts", "", act)


@router.post("/contracts/service", include_in_schema=False)
def contract_service(request: Request, session: Work = deps.SESSION, user: User = Depends(bpe_user)) -> RedirectResponse:
    def act(form: Any) -> str:
        if form.get("line"):
            raw = str(form.get("line"))
            if not raw.isdigit():
                raise EntryError("This service is no longer in the contract.")
            ended = contract_entries.end_service(session, int(raw), valid_to=_day(form, "valid_to"), by=user.login, at=_now(request))
            return "%s ends on %s." % (ended.service_code, ended.valid_to.strftime("%d/%m/%Y") if ended.valid_to else "")
        added = contract_entries.add_service(
            session, _contract_id(form), code=str(form.get("service_code") or ""), criticality=str(form.get("criticality") or ""),
            valid_from=_day(form, "valid_from"), by=user.login, at=_now(request),
        )  # fmt: skip
        return "%s subscribed from %s." % (added.service_code, added.valid_from.strftime("%d/%m/%Y"))

    return _run(request, session, user, "/contracts", "", act)


# ---------------------------------------------------------------- the fields added by the BPE (lot 11)


def _given(form: Any) -> dict[str, str]:
    return {str(k): str(v) for k, v in form.items() if str(k).startswith(custom_fields.PREFIX) and str(k)[1:].isdigit()}


@router.post("/contracts/fields", include_in_schema=False)
def contract_fields(request: Request, session: Work = deps.SESSION, user: User = Depends(bpe_user)) -> RedirectResponse:
    def act(form: Any) -> str:
        ref = str(form.get("contract") or "")
        done = custom_fields.fill(session, custom_fields.CONTRACT, ref, _given(form), by=user.login, at=_now(request))
        return "%d field(s) of %s filled." % (done, ref)

    return _run(request, session, user, "/contracts", "", act)


@router.post("/budget/fields", include_in_schema=False)
def budget_fields(request: Request, session: Work = deps.SESSION, user: User = Depends(bpe_user)) -> RedirectResponse:
    def act(form: Any) -> str:
        year, category = _exercise(form)
        key = custom_fields.budget_key(year, category, str(form.get("key") or "")) if form.get("key") else ""
        done = custom_fields.fill(session, custom_fields.BUDGET_LINE, key, _given(form), by=user.login, at=_now(request))
        return "%d field(s) of the line filled." % done

    return _run(request, session, user, "/budget", "", act)
