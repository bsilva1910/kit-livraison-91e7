"""The business screens: Contracts and Budget (lot 3, 10/12/2026). Each reads the files of the business loaded through
Data Platform (services/grids.py) and shows them in cascade, grouped by the levels the reader chooses: a view in one
click, or levels added, removed and put in order (?by=, empty for no level at all). Until its file is loaded a screen
says what it waits for."""

from __future__ import annotations

from datetime import date
from typing import Any, Dict, List, Optional, Sequence, Tuple
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse

from ito_production_service_management.services import (
    budget_cycle,
    budget_entries,
    contract_entries,
    custom_fields,
    data_link,
    grids,
    scope,
)
from ito_production_service_management.services.access import BPE, CTO_OFFICE, User
from ito_production_service_management.services.budget_entries import EntryError
from ito_production_service_management.services.context import Work
from ito_production_service_management.ui_web import deps

router = APIRouter()

# What each screen will show, and the files it waits for (the kinds of settings.KINDS)
SCREENS = {
    "contracts": (
        "Contracts",
        "The register of the contracts and of the services really subscribed, dated line by line, with their history.",
        ("contracts", "services"),
    ),
    "budget": (
        "Budget",
        "The budget of the services (volumes by unit price), the pass-through files and the combined invoicing,"
        " by year and by category (Budget, Forecast, Estimate).",
        ("budget", "services"),
    ),
}
SHOWS = {"contracts": "Contracts", "services": "Services of the contracts"}


BUDGET_TABS = (  # the views of the budget (lots 3, 6 and 7): who sees each
    ("Lines", "/budget", None),
    ("Invoice", "/budget/invoice", None),
    ("Costs", "/budget/costs", (BPE, CTO_OFFICE)),
    ("Checks", "/budget/checks", (BPE, CTO_OFFICE)),
    ("Pivot", "/budget/pivot", None),
    ("Reports", "/budget/reports", None),
)


def budget_tabs(request: Request, user: User, ex: str, here: str) -> List[Tuple[str, str, bool]]:
    """The tabs of the Budget screen, each keeping the exercise shown."""
    root = deps.settings_of(request).root_path
    query = "?" + urlencode({"ex": ex}) if ex else ""
    return [(label, root + path + query, path == here) for label, path, roles in BUDGET_TABS if roles is None or user.has(*roles)]


def _waiting(request: Request, session: Work, name: str, user: Optional[User] = None) -> HTMLResponse:
    title, lead, kinds = SCREENS[name]
    loaded = data_link.loaded_kinds(session)
    return deps.render(
        request,
        "business/waiting.html",
        {
            "title": title,
            "lead": lead,
            "files": [(data_link.KIND_LABELS[k], k in loaded) for k in kinds],
            # lot 4: the first contract may be entered in the tool before any register is loaded
            "new_link": deps.settings_of(request).root_path + "/contracts?edit=new" if name == "contracts" and user and user.is_bpe else "",
        },
    )


class Address:
    """The address of the screen, and the same address with some names changed (None or "" removes one, but by="" is
    kept: no level at all)."""

    def __init__(self, request: Request, page: str, names: Sequence[str]) -> None:
        self.path = deps.settings_of(request).root_path + page
        self.values = {n: request.query_params[n] for n in names if n in request.query_params}

    def __call__(self, **changes: Optional[str]) -> str:
        values = dict(self.values)
        for name, value in changes.items():
            if value is None or (value == "" and name != "by"):
                values.pop(name, None)
            else:
                values[name] = value
        return self.path + ("?" + urlencode(values) if values else "")

    def hidden(self, *left_out: str) -> List[Tuple[str, str]]:
        """The names to carry in a form that changes left_out."""
        return [(n, v) for n, v in self.values.items() if n not in left_out]


def _levels(link: Address, dims: List[grids.Dim], known: Sequence[grids.Dim]) -> Dict[str, Any]:
    """The chips of the levels chosen (each with the address without it) and the levels that can be added."""
    names = [d.name for d in dims]
    chips = [{"dim": d.name, "label": d.label, "remove": link(by=",".join(n for n in names if n != d.name))} for d in dims]
    adds = [(",".join(names + [d.name]), d.label) for d in known if d not in dims]
    return {"chips": chips, "adds": adds, "by": ",".join(names), "carried": link.hidden("by")}


def _choices(rows: List[Dict[str, Any]], name: str) -> List[str]:
    return sorted({r[name] for r in rows if r.get(name)}, key=str.lower)


@router.get("/contracts", response_class=HTMLResponse, include_in_schema=False)
def contracts(
    request: Request,
    session: Work = deps.SESSION,
    user: User = Depends(deps.reader_user),
    by: Optional[str] = None,
    show: str = "contracts",
    status: str = "",
    region: str = "",
    edit: str = "",
    on: str = "",
    fields: str = "",
) -> HTMLResponse:
    today = deps.context_of(request).clock.today()
    every, lines = grids.contract_rows(session, today)
    if not every and not (user.is_bpe and edit == "new"):
        return _waiting(request, session, "contracts", user)
    every, lines = scope.contracts(user, every, lines)  # lot 8: within the perimeter
    services = show == "services"
    rows = lines if services else every
    statuses, regions = _choices(rows, "status"), _choices(rows, "region")
    rows = [r for r in rows if (not status or r["status"] == status) and (not region or r["region"] == region)]
    rows = custom_fields.annotate(session, custom_fields.CONTRACT, rows, lambda r: r["contract"])  # lot 11
    added = custom_fields.levels(session, custom_fields.CONTRACT)
    known = grids.CONTRACT_DIMS + (grids.SERVICE_DIMS if services else []) + added
    views = grids.SERVICE_VIEWS if services else grids.CONTRACT_VIEWS
    dims = grids.dims_of(by, known, views[0][0])
    nodes, total = grids.cascade(rows, dims, grids.contract_measure)
    link = Address(request, "/contracts", ("show", "status", "region", "by"))
    return deps.render(
        request,
        "business/contracts.html",
        {
            "title": "Contracts",
            "perimeter_note": scope.NONE_YET if scope.nothing(user) else "",
            "nodes": nodes,
            "total": total,
            "services": services,
            "tabs": [
                (SHOWS[k], link(show=None if k == "contracts" else k, by=None), k == show or (k == "contracts" and not services))
                for k in SHOWS
            ],
            "views": [(label, link(by=value), value == ",".join(d.name for d in dims)) for value, label in views],
            "levels": _levels(link, dims, known),
            "statuses": statuses,
            "regions": regions,
            "status": status,
            "region": region,
            "filtered": bool(status or region),
            "clear": link(status=None, region=None),
            "carried": link.hidden("status", "region"),
            "contracts_count": len(every),
            "remember": "%s:%s" % (show, ",".join(d.name for d in dims)),
            "back": link(),
            "new_link": link(edit="new"),
            "edit_link": lambda contract_id: link(edit=str(contract_id)),
            "window": _contract_window(session, user, edit, on, today) if user.is_bpe and edit else None,
            "has_fields": bool(added) and user.is_bpe,
            "fields_link": lambda ref: link(fields=ref),
            "fields_window": _contract_fields(session, every, fields) if user.is_bpe and fields and added else None,
        },
    )


def _contract_fields(session: Work, every: List[Dict[str, Any]], ref: str) -> Optional[Dict[str, Any]]:
    """The window of the fields added to the contracts (lot 11), for a contract of the register or of the tool."""
    row = next((r for r in every if r["contract"] == ref), None)
    if row is None:
        return None
    custom_fields.annotate(session, custom_fields.CONTRACT, [row], lambda r: r["contract"])
    return {"ref": ref, "row": row, "fields": _fields_of(session, custom_fields.CONTRACT, row)}


def _contract_window(session: Work, user: User, edit: str, on: str, today: date) -> Optional[Dict[str, Any]]:
    """The window of a contract of the tool: new, or one with its dated services (as on a day) and its history."""
    window: Dict[str, Any] = {
        "edit": edit,
        "entities": contract_entries.entities(session),
        "catalogue": contract_entries.catalogue(session),
        "REQUEST_TYPES": contract_entries.REQUEST_TYPES,
        "REGIONS": contract_entries.REGIONS,
        "CRITICALITIES": contract_entries.CRITICALITIES,
        "FIELDS": contract_entries.FIELDS,
        "contract": None,
    }
    if edit == "new":
        return window
    if not edit.isdigit():
        return None
    try:
        contract = contract_entries.get(session, int(edit))
    except EntryError:
        return None
    try:
        day = date.fromisoformat(on) if on else today
    except ValueError:
        day = today
    lines = contract_entries.services(session, contract.id)
    window.update(
        contract=contract,
        missing=contract_entries.missing(contract),
        lines=lines,
        day=day,
        at_day={s.id for s in contract_entries.at_date(lines, day)},
        history=contract_entries.history(session, contract),
        in_register=contract_entries.in_register(session, contract.contract_ref),
    )
    return window


@router.get("/budget", response_class=HTMLResponse, include_in_schema=False)
def budget(
    request: Request,
    session: Work = deps.SESSION,
    user: User = Depends(deps.reader_user),
    by: Optional[str] = None,
    ex: str = "",
    vs: str = "",
    edit: str = "",
    batch: str = "",
    vol_op: str = "keep",
    vol: str = "",
    cost_op: str = "keep",
    cost: str = "",
    prepare: str = "",
) -> HTMLResponse:
    found = grids.exercises(session)
    if not found:
        return _waiting(request, session, "budget")
    by_key = {e.key: e for e in found}
    first = by_key.get(ex) or found[0]
    second = by_key.get(vs) if vs != first.key else None
    rows = scope.budget(user, grids.budget_rows(session, first))  # lot 8: within the perimeter
    rows = custom_fields.annotate(  # lot 11: the fields added by the BPE
        session, custom_fields.BUDGET_LINE, rows, lambda r: custom_fields.budget_key(first.year, first.category, r["key"])
    )
    added = custom_fields.levels(session, custom_fields.BUDGET_LINE)
    measure = grids.budget_measure
    if second is not None:
        rows = grids.compared(rows, scope.budget(user, grids.budget_rows(session, second)))
        measure = grids.compare_measure
    dims = grids.dims_of(by, grids.BUDGET_DIMS + added, grids.BUDGET_VIEWS[0][0])
    if second is None:
        nodes, total = grids.cascade(rows, dims, measure)
    else:  # each line beside its counterpart, under the levels chosen
        nodes, total = grids.cascade(rows, [*dims, grids.PAIR], measure, leaves=False)
    link = Address(request, "/budget", ("ex", "vs", "by"))
    return deps.render(
        request,
        "business/budget.html",
        {
            "title": "Budget",
            "perimeter_note": scope.NONE_YET if scope.nothing(user) else "",
            "tabs": budget_tabs(request, user, first.key, "/budget"),
            "nodes": nodes,
            "total": total,
            "first": first,
            "second": second,
            "exercises": found,
            "views": [(label, link(by=value), value == ",".join(d.name for d in dims)) for value, label in grids.BUDGET_VIEWS],
            "levels": _levels(link, dims, grids.BUDGET_DIMS + added),
            "carried": link.hidden("ex", "vs"),
            "remember": "%s:%s:%s" % (first.key, second.key if second else "", ",".join(d.name for d in dims)),
            "back": link(),
            "edit_link": lambda key: link(edit=key),
            "declaration": None if first.snapshot else budget_entries.declared(session, first.year, first.category),
            "can_declare": user.is_bpe and first.category in budget_entries.FROZEN and not first.snapshot,
            "editable": user.is_bpe and second is None and not first.snapshot,
            "by_value": ",".join(d.name for d in dims),
            "batch_link": lambda node_key: link(batch=node_key),
            "snapshot": _snapshot_of(session, first),
            "cycle": _cycle(session, user, first, found),
            "window": _line_window(session, rows, first, edit, added)
            if user.is_bpe and edit and second is None and not first.snapshot
            else None,
            "batch_window": _batch_window(session, nodes, first, batch, (vol_op, vol, cost_op, cost))
            if user.is_bpe and batch and second is None and not first.snapshot
            else None,
            "prepare_window": _prepare_window(rows, first)
            if user.is_bpe and prepare and _cycle(session, user, first, found).get("can_prepare")
            else None,
        },
    )


def _number(text: str) -> Optional[float]:
    try:
        return float(text.replace(" ", "").replace(",", ".")) if text.strip() else None
    except ValueError:
        return None


def _snapshot_of(session: Work, exercise: grids.Exercise) -> Any:
    if not exercise.snapshot:
        return None
    return next((s for s in budget_cycle.snapshots(session, exercise.year, exercise.category) if s.id == exercise.snapshot), None)


def _cycle(session: Work, user: User, exercise: grids.Exercise, found: Sequence[grids.Exercise]) -> Dict[str, Any]:
    """Lot 5 on an Estimate: the Budget of the next year to prepare from it, a snapshot to take of it."""
    if not user.is_bpe or exercise.snapshot or exercise.category != budget_entries.ESTIMATE:
        return {}
    next_year = "%d-%s" % (exercise.year + 1, budget_cycle.PREPARED)
    return {
        "can_prepare": all(e.key != next_year for e in found),
        "next_label": budget_entries.label_of(exercise.year + 1, budget_cycle.PREPARED),
        "can_snapshot": True,
    }


def _batch_window(
    session: Work, nodes: Sequence[grids.Node], exercise: grids.Exercise, key: str, given: Tuple[str, str, str, str]
) -> Optional[Dict[str, Any]]:
    """The window of a group of the grid (lot 5): a formula for all its lines, previewed before it is applied."""
    node = next((n for n in nodes if n.key == key and not n.leaf), None)
    if node is None:
        return None
    vol_op, vol, cost_op, cost = given
    formula = budget_cycle.Formula(vol_op, _number(vol), cost_op, _number(cost))
    window: Dict[str, Any] = {
        "node": node,
        "line_keys": [r["key"] for r in node.members],
        "formula": formula,
        "given": {"vol_op": vol_op, "vol": vol, "cost_op": cost_op, "cost": cost},
        "VOLUME_OPS": budget_cycle.VOLUME_OPS,
        "COST_OPS": budget_cycle.COST_OPS,
        "preview": None,
        "error": "",
    }
    if vol_op != "keep" or cost_op != "keep":
        try:
            window["preview"] = budget_cycle.preview(session, exercise.year, exercise.category, window["line_keys"], formula)
        except EntryError as refused:
            window["error"] = str(refused)
    return window


def _prepare_window(rows: Sequence[Dict[str, Any]], exercise: grids.Exercise) -> Dict[str, Any]:
    """The window that prepares the Budget of the next year from this Estimate (lot 5): its rule by domain."""
    domains = sorted({r["domain"] for r in rows if r["domain"]})
    return {"domains": domains, "lines": len(rows), "total": sum(r["charge"] for r in rows), "next_year": exercise.year + 1}


def _line_window(
    session: Work, rows: List[Dict[str, Any]], exercise: grids.Exercise, key: str, added: Sequence[grids.Dim] = ()
) -> Optional[Dict[str, Any]]:
    """The window of a line of the budget: its figures, its change and its derogation, its history; a declared
    exercise corrects it in the Estimate."""
    row = next((r for r in rows if r["key"] == key), None)
    if row is None:
        return None
    over = budget_entries.overlay(session, exercise.year, exercise.category)
    return {
        "row": row,
        "key": key,
        "frozen": budget_entries.declared(session, exercise.year, exercise.category),
        "derogation": over.derogations.get(key),
        "history": budget_entries.steps_of(over.history.get(key, [])),
        "FORMS": budget_entries.FORMS,
        "fields": _fields_of(session, custom_fields.BUDGET_LINE, row) if added else [],
    }


def _fields_of(session: Work, target: str, row: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The fields added by the BPE (lot 11), each with its value for the row, to fill in a window."""
    return [
        {"name": custom_fields.PREFIX + str(f.id), "label": f.label, "kind": f.kind, "choices": custom_fields.choices(f),
         "value": row.get(custom_fields.PREFIX + str(f.id), "")}
        for f in custom_fields.fields(session, target)
    ]  # fmt: skip
