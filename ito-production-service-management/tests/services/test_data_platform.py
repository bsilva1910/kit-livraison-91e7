"""Every file of the business kept in Data Platform first (as HC Monitoring does, its lot 92): its rows are sent to Data,
given back, and loaded here from what Data gave back; nothing is kept anywhere when one of them fails; an undo withdraws
it from Data. The store of the tests (data_platform.MemoryStore, put in place for every test by tests/conftest.py)
stands for Data. No loader of the business exists yet: the load here is a function of the test that records the rows."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Dict, List, Tuple

import pytest

from ito_production_service_management.models import LOADS, Load
from ito_production_service_management.services import data_platform
from ito_production_service_management.services.data_platform import DataError, MemoryStore
from ito_production_service_management.settings import KINDS
from tests.conftest import make_settings

AT = datetime(2026, 9, 29, 9, 0)
BY = "TECHADMIN"
SOURCE = "psm_contracts"


def rows() -> List[Tuple[int, Dict[str, Any]]]:
    """Rows of a file as the reading of a file gives them: their number in the file, their cells (a date, a float, an
    empty cell)."""
    return [
        (2, {"contract": "C-001", "entity": "Entity A", "start": date(2026, 1, 1), "amount": 1200.0, "note": None}),
        (3, {"contract": "C-002", "entity": "Entity B", "start": date(2026, 4, 1), "amount": 85.5, "note": "renewed"}),
        (5, {"contract": "C-003", "entity": "Entity A", "start": date(2026, 7, 1), "amount": 0.0, "note": ""}),
    ]


def in_place(store: MemoryStore, source: str) -> List[int]:
    """The loads Data holds for a source."""
    return sorted(store.held.get(source, {}))


class Recorder:
    """The load here of the test: it records each load and the rows Data gave back; broken, it refuses the file."""

    def __init__(self, broken: bool = False) -> None:
        self.calls: List[Tuple[Load, List[Tuple[int, Dict[str, Any]]]]] = []
        self.broken = broken

    def __call__(self, load: Load, given: List[Tuple[int, Dict[str, Any]]]) -> int:
        if self.broken:
            raise ValueError("The base refused the file.")
        self.calls.append((load, given))
        return len(given)


def load_contracts(work, settings, recorder=None, name="contracts.xlsx"):
    return data_platform.loaded(
        work, settings, "contracts", rows(), file_name=name, by=BY, at=AT, load=recorder if recorder is not None else Recorder()
    )


def test_every_cell_of_a_file_comes_back_from_data_as_it_was_read():
    plain = data_platform.plain_rows(rows())
    sent = [data_platform.wire("contracts-1", n, c) for n, c in plain]
    assert len({key for key, _ in sent}) == len(plain) and sent[0][0] == "contracts-1:0000002"  # one key a row
    assert {"load", "row", "contract", "amount"} <= set(sent[0][1])
    assert [data_platform.unwire(values) for _, values in sent] == plain
    assert plain[0][1]["start"] == "2026-01-01" and plain[0][1]["amount"] == 1200.0  # as Data keeps them (JSON)


def test_each_kind_goes_to_its_source_named_by_the_settings(tmp_path):
    settings = make_settings(tmp_path)
    assert KINDS == ("contracts", "services", "budget", "recharges", "entities")  # recharges: lot 6; referential: lot 10
    assert [settings.source_of(k) for k in KINDS] == ["psm_contracts", "psm_services", "psm_budget", "psm_recharges", "psm_entities"]
    assert [settings.object_of(k) for k in KINDS] == ["psm_contracts", "psm_services", "psm_budget", "psm_recharges", "psm_entities"]
    named = make_settings(tmp_path, data_sources={"budget": "itops_budget"}, data_objects={"budget": "itops_budget_lines"})
    assert (named.source_of("budget"), named.object_of("budget"), named.source_of("services")) == (
        "itops_budget",
        "itops_budget_lines",
        "psm_services",
    )


@pytest.mark.exigence("EX-052")
def test_a_file_loaded_is_kept_in_data_and_loaded_here_from_what_it_gives_back(session, settings, data_store):
    recorder = Recorder()
    assert load_contracts(session, settings, recorder) == 3
    session.commit()
    (load,) = in_place(data_store, SOURCE)
    assert len(data_store.held[SOURCE][load]) == 3  # every row of the file
    ((row, given),) = recorder.calls
    assert given == data_platform.plain_rows(rows())  # what Data gave back, as it was sent
    (kept,) = LOADS.find(session)
    assert (kept.id, kept.kind, kept.file_name, kept.rows) == (row.id, "contracts", "contracts.xlsx", 3)
    assert (kept.loaded_by, kept.loaded_at) == (BY, AT)
    assert (kept.data_source, kept.data_load, kept.data_withdraw_due) == (SOURCE, load, False)
    assert data_store.origins[load].startswith("contracts-")


@pytest.mark.exigence("EX-053")
@pytest.mark.parametrize("failing", ["send", "load_rows"])
def test_data_that_does_not_answer_leaves_nothing_loaded_anywhere(session, settings, data_store, failing):
    data_store.failing.append(failing)
    recorder = Recorder()
    with pytest.raises(DataError, match="Data Platform did not .*nothing is loaded"):
        load_contracts(session, settings, recorder)
    session.rollback()
    assert in_place(data_store, SOURCE) == [] and recorder.calls == [] and LOADS.count(session) == 0
    assert len(data_store.withdrawn) == (1 if failing == "load_rows" else 0)
    # Data answers again: the same file loads
    load_contracts(session, settings, recorder)
    session.commit()
    assert len(in_place(data_store, SOURCE)) == 1 and LOADS.count(session) == 1


@pytest.mark.exigence("EX-053")
def test_rows_given_back_otherwise_than_sent_are_refused_and_withdrawn(session, settings, data_store):
    data_store.changed = lambda values: {**values, "amount": 0.5}
    recorder = Recorder()
    with pytest.raises(DataError, match="as it was sent"):
        load_contracts(session, settings, recorder)
    session.rollback()
    assert in_place(data_store, SOURCE) == [] and len(data_store.withdrawn) == 1 and recorder.calls == []
    assert LOADS.count(session) == 0


@pytest.mark.exigence("EX-053")
def test_a_load_that_fails_here_is_withdrawn_from_data(session, settings, data_store):
    with pytest.raises(ValueError, match="refused the file"):
        load_contracts(session, settings, Recorder(broken=True))
    assert in_place(data_store, SOURCE) == [] and data_store.withdrawn == [(SOURCE, 1)]


@pytest.mark.exigence("EX-054")
def test_an_undo_withdraws_the_load_from_data_and_tries_again_until_data_takes_it(session, settings, data_store):
    load_contracts(session, settings)
    session.commit()
    (load,) = in_place(data_store, SOURCE)
    (kept,) = LOADS.find(session)
    data_platform.undone(session, kept, AT, BY)
    assert session.info[data_platform.WITHDRAW_AFTER] is True
    kept = LOADS.get(session, kept.id)
    assert (kept.undone_at, kept.undone_by, kept.data_withdraw_due) == (AT, BY, True)  # in the same transaction as the undo
    session.commit()
    data_store.failing.append("withdraw")
    assert data_platform.withdraw_due(session, settings) == 1  # Data does not answer: still due
    session.commit()
    assert in_place(data_store, SOURCE) == [load]
    assert data_platform.withdraw_due(session, settings) == 0  # the next round of housekeeping
    session.commit()
    assert in_place(data_store, SOURCE) == [] and data_store.withdrawn == [(SOURCE, load)]
    assert LOADS.get(session, kept.id).data_withdraw_due is False


def test_an_undo_of_a_load_never_kept_in_data_has_nothing_to_withdraw(session):
    kept = LOADS.insert(session, Load(kind="budget", file_name="old.xlsx", loaded_at=AT, loaded_by=BY, rows=1))
    data_platform.undone(session, kept, AT, BY)
    assert LOADS.get(session, kept.id).data_withdraw_due is False and data_platform.WITHDRAW_AFTER not in session.info


def test_the_withdrawals_due_are_tried_once_the_request_has_ended(ctx, settings, data_store):
    from ito_production_service_management.services.context import database_session

    with database_session(ctx) as work:
        load_contracts(work, settings)
    with database_session(ctx) as work:
        data_platform.undone(work, LOADS.find(work)[0], AT, BY)
    data_platform.withdraw_after(ctx)
    assert in_place(data_store, SOURCE) == [] and len(data_store.withdrawn) == 1
    with database_session(ctx) as work:
        assert LOADS.find(work)[0].data_withdraw_due is False


@pytest.mark.exigence("EX-056")
def test_without_data_no_file_is_loaded_a_workstation_too(session, tmp_path):
    """Lot 96 (consigne du 30/11/2026): a workstation (ENVIRONMENT=DEV) without DATA_URL no longer loads here alone."""
    data_platform.use(None)
    try:
        for env in ("DEV", "UAT"):
            with pytest.raises(DataError, match="DATA_URL"):
                data_platform.store_of(make_settings(tmp_path, env=env))
        with pytest.raises(DataError, match="DATA_URL"):
            data_platform.keep(make_settings(tmp_path), "contracts", rows(), "contracts")
        recorder = Recorder()
        with pytest.raises(DataError, match="DATA_URL"):
            load_contracts(session, make_settings(tmp_path), recorder)
        assert recorder.calls == [] and LOADS.count(session) == 0
    finally:
        data_platform.use(MemoryStore())


@pytest.mark.exigence("EX-053")
def test_a_file_the_base_does_not_keep_is_withdrawn_from_data(ctx, settings, data_store):
    """The commit that fails after Data kept the file, or the request refused after it (context.roll_back)."""
    from ito_production_service_management.services.context import database_session, roll_back

    with pytest.raises(RuntimeError), database_session(ctx) as work:
        load_contracts(work, settings, name="first.xlsx")
        assert len(in_place(data_store, SOURCE)) == 1
        raise RuntimeError("the commit failed")
    assert in_place(data_store, SOURCE) == [] and len(data_store.withdrawn) == 1
    with database_session(ctx) as work:
        load_contracts(work, settings, name="second.xlsx")
        roll_back(work)
    assert in_place(data_store, SOURCE) == [] and len(data_store.withdrawn) == 2
    with database_session(ctx) as work:
        load_contracts(work, settings, name="third.xlsx")
    assert len(in_place(data_store, SOURCE)) == 1  # kept by both
    with database_session(ctx) as work:
        assert [f.file_name for f in LOADS.find(work)] == ["third.xlsx"]


@pytest.mark.exigence("EX-054")
def test_no_file_loads_while_a_file_undone_is_still_in_data(session, settings, data_store):
    load_contracts(session, settings)
    data_platform.undone(session, LOADS.find(session)[0], AT, BY)
    session.commit()
    data_store.failing.append("withdraw")  # Data still does not answer
    with pytest.raises(DataError, match="still in Data Platform"):
        load_contracts(session, settings)
    session.rollback()
    load_contracts(session, settings)  # Data answers: the undone one leaves, this one comes
    session.commit()
    assert len(in_place(data_store, SOURCE)) == 1 and len(data_store.withdrawn) == 1


def test_the_check_says_whether_data_holds_each_file_loaded_here(tmp_path, data_store):
    from ito_production_service_management import diagnostics

    settings = make_settings(tmp_path)
    load = data_store.send(SOURCE, [("k", {"row": 1})], "contracts-1")
    assert data_platform.missing(data_store, [(SOURCE, load), (SOURCE, load + 1)]) == [(SOURCE, load + 1)]
    assert diagnostics.data_platform(settings, [(SOURCE, load)], 0).state == diagnostics.OK
    assert "withdraw" in diagnostics.data_platform(settings, [(SOURCE, load)], 1).detail
    gone = diagnostics.data_platform(settings, [(SOURCE, load + 1)], 0)
    assert gone.state == diagnostics.FAIL and "%s %d" % (SOURCE, load + 1) in gone.detail
    data_store.failing.append("loads")
    assert "does not answer" in diagnostics.data_platform(settings, [(SOURCE, load)], 0).detail
    data_platform.use(None)
    assert diagnostics.data_platform(settings, [], 0).state == diagnostics.FAIL  # a workstation too (lot 96)
    assert diagnostics.data_platform(make_settings(tmp_path, env="UAT"), [], 0).state == diagnostics.FAIL


def test_data_of_the_settings_is_reached_through_the_client_of_bnp_data(tmp_path):
    from bnp_data.client import DataWriter

    data_platform.use(None)
    store = data_platform.store_of(make_settings(tmp_path, env="UAT", data_url="https://data.example.invalid", data_token="t"))
    assert isinstance(store, DataWriter) and all(hasattr(store, name) for name in ("send", "load_rows", "withdraw", "loads"))


@pytest.mark.exigence("EX-052")
def test_the_same_file_sent_twice_under_the_same_origin_holds_keys_of_its_own(settings, data_store):
    """A base rebuilt, or a copy put back: the numbers of the loads start again, the keys in Data never do."""
    first, back = data_platform.keep(settings, "contracts", rows(), "load-1")
    second, _ = data_platform.keep(settings, "contracts", rows(), "load-1")
    assert first.load != second.load and first.source == second.source == SOURCE and len(back) == 3
    keys = [{k for k, _ in data_store.held[SOURCE][s.load]} for s in (first, second)]
    assert not keys[0] & keys[1] and all(k.startswith("load-1-") for k in keys[0])


def test_a_withdrawal_data_refuses_is_said_and_left_due(settings, data_store, caplog):
    sent, _ = data_platform.keep(settings, "services", rows(), "services")
    data_store.failing.append("withdraw")
    assert data_platform.withdraw(settings, sent) is False and "could not be withdrawn" in caplog.text
    assert data_platform.withdraw(settings, sent) is True and in_place(data_store, "psm_services") == []
