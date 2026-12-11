"""The three files of the business read, checked and loaded (lot 2, services/business.py and the readers of each file):
fictive files with the shape of the real ones (tests/business_files.py), sent to the store of the tests for Data."""

from __future__ import annotations

import json
from datetime import date, datetime

import pytest

from ito_production_service_management.models import (
    BUDGET,
    CONTRACT_CHASES,
    CONTRACT_REVIEWS,
    CONTRACT_SERVICES,
    CONTRACTS,
    ENTITIES,
    LOAD_NOTES,
    LOADS,
    SERVICES,
)
from ito_production_service_management.services import business, files
from ito_production_service_management.services.business import LoadError
from ito_production_service_management.services.data_platform import DataError
from ito_production_service_management.services.files import FileError, Known
from tests import business_files as make

AT = datetime(2026, 12, 10, 9, 0)
BY = "BPE-LEAD"


def texts(notes):
    return [n.text for n in notes]


# ---------------------------------------------------------------- the cells


@pytest.mark.parametrize(
    ("raw", "read"),
    [
        ("1 227 €", (1227.0, False)),
        ("1 227,50 €", (1227.5, False)),
        ("1,227.50", (1227.5, False)),
        ("26%", (0.26, False)),
        ("(12)", (-12.0, False)),
        (12, (12.0, False)),
        ("", (None, False)),
        ("N/A", (None, False)),
        ("#REF!", (None, True)),
        ("many", (None, True)),
        (True, (None, True)),
    ],
)
def test_a_number_is_read_the_french_way_or_the_english_way(raw, read):
    assert files.number(raw) == read


@pytest.mark.parametrize(
    ("raw", "read"),
    [
        ("05/03/2026", (date(2026, 3, 5), False)),
        ("2026-03-05", (date(2026, 3, 5), False)),
        ("2026-03-05 00:00:00", (date(2026, 3, 5), False)),
        ("5.3.26", (date(2026, 3, 5), False)),
        (datetime(2026, 3, 5, 10, 0), (date(2026, 3, 5), False)),
        ("00/01/1900", (None, True)),
        (date(1899, 12, 30), (None, True)),
        ("31/02/2026", (None, True)),
        ("not started", (None, True)),
        ("", (None, False)),
    ],
)
def test_a_date_is_read_and_a_slip_said(raw, read):
    assert files.day(raw) == read


def test_a_share_a_yes_no_and_a_service_code():
    assert files.share("26%") == (0.26, False)
    assert files.share(0.26) == (0.26, False)
    assert files.share(26) == (0.26, False)
    assert files.yes_no("Oui") == (True, False)
    assert files.yes_no("no") == (False, False)
    assert files.yes_no("maybe") == (None, True)
    assert files.service_code("SC902-A - Fictive storage - Block") == ("SC902-A", "Fictive storage - Block")
    assert files.service_code("sc901 - Fictive") == ("SC901", "Fictive")
    assert files.service_code("Old fictive service") == ("", "Old fictive service")
    assert files.column_letter(0) == "A"
    assert files.column_letter(54) == "BC"
    assert files.column_letter(75) == "BX"


def test_a_csv_of_excel_keeps_its_long_texts_and_reads_a_decimal_comma(tmp_path):
    path = make.csv_of(tmp_path / "f.csv", [["a", "b"], ["line one\nline two; still", 12.5]])
    grid = files.workbook(path)[""]
    assert grid[1] == ["line one\nline two; still", "12,5"]
    assert files.number(grid[1][1]) == (12.5, False)


def test_a_file_that_is_neither_excel_nor_csv_is_refused(tmp_path):
    with pytest.raises(FileError, match="xlsx or .csv"):
        files.workbook(tmp_path / "file.pdf")
    broken = tmp_path / "broken.xlsx"
    broken.write_bytes(b"not a workbook")
    with pytest.raises(FileError, match="cannot be read"):
        files.workbook(broken)


# ---------------------------------------------------------------- the catalogue


@pytest.mark.exigence("EX-072")
def test_the_catalogue_is_read_from_the_sheet_of_the_activity(tmp_path, settings):
    rows = business.read(settings, "services", make.catalogue(tmp_path / "catalogue.xlsx"))
    parsed = business.parse("services", rows, Known())
    assert parsed.notes == []
    assert parsed.counts["Services"] == 4
    assert parsed.counts["Sub-services"] == 2
    assert parsed.counts["Status Retired"] == 1


def test_the_catalogue_names_its_sheet_and_its_titles(tmp_path, settings):
    with pytest.raises(FileError, match="no sheet ITO Production"):
        business.read(settings, "services", make.catalogue(tmp_path / "c.xlsx", sheet="Other"))
    with pytest.raises(FileError, match="not the catalogue"):
        business.read(settings, "services", make._book(tmp_path / "r.xlsx", {"ITO Production": [["Status", "Other"]]}))


def test_a_service_without_a_code_or_twice_is_refused_and_odd_cells_flagged(tmp_path, settings):
    services = [
        make.service("SC901", "One"),
        make.service("SC901", "Again"),
        {**make.service("SC904", "Two"), "catalogue_name": "No code at all"},
        make.service("SC905", "Three", availability="#EMEA #MOON", allocation_key="per user", published="perhaps", updated_on="soon"),
    ]
    rows = business.read(settings, "services", make.catalogue(tmp_path / "c.xlsx", services))
    parsed = business.parse("services", rows, Known())
    assert [n.row_no for n in parsed.refused] == [4, 5]
    assert "already on row 3" in parsed.refused[0].text
    said = " ".join(texts(parsed.flagged))
    assert "MOON" in said and "Unit Rate" in said and "Published" in said and "Last time update" in said


# ---------------------------------------------------------------- the register of the contracts


@pytest.mark.exigence("EX-077")
def test_a_version_of_contract_its_services_chases_and_reviews(tmp_path, settings):
    rows = business.read(settings, "contracts", make.register(tmp_path / "register.xlsx"))
    parsed = business.parse("contracts", rows, Known(services=frozenset({"SC901", "SC902-A"}), entities=frozenset({"90000", "90001"})))
    assert parsed.refused == []
    assert parsed.counts["Contracts"] == 2
    assert parsed.counts["Versions"] == 3
    assert parsed.counts["Status Retired"] == 1
    assert parsed.counts["Status Active"] == 1
    assert parsed.counts["Status Sent to Client"] == 1
    assert parsed.counts["Services of the contracts"] == 4
    assert parsed.counts["Chases"] == 1
    assert parsed.counts["Annual reviews"] == 1
    said = texts(parsed.flagged)
    assert any("Old fictive service" in t and "by hand" in t for t in said)
    assert any("90002 of the beneficiary" in t for t in said)


@pytest.mark.exigence("EX-077")
def test_the_status_is_the_rule_of_the_register_cancelled_and_retired_kept():
    def status(**cells):
        rows = [(3, make.contract("SC_X_V01", **cells))]
        return business.parse("contracts", files_plain(rows), Known())

    flagged = status(written_status="To be Sent")  # signed by the provider: Active
    assert "the rule of the register gives Active" in flagged.flagged[0].text
    assert status(written_status="cancelled").flagged == []


def files_plain(rows):
    from ito_production_service_management.services import data_platform

    return data_platform.plain_rows([(n, {k: files.plain(v) for k, v in cells.items()}) for n, cells in rows])


def test_a_reference_carries_the_contract_and_its_version():
    from ito_production_service_management.services.contracts_file import contract_of

    assert contract_of("SC_ITO_90000_90001_V02") == ("SC_ITO_90000_90001", 2)
    assert contract_of("SLA_ITO_90000_90001 v1.1") == ("SLA_ITO_90000_90001", 1)
    assert contract_of("An old reference") == ("An old reference", None)


def test_a_row_of_the_register_without_reference_is_refused_its_slips_flagged():
    rows = [
        (3, make.contract("")),
        (
            4,
            make.contract(
                "SC_Y_V01",
                [("SC999 - Unknown", "Critical"), ("", ""), ("SC901 - Fictive", "Medium")],
                sent_on="00/01/1900",
                schedule_a="perhaps",
                services_said="SC901 - Fictive",
                chase_2="to send",
                review2_reviewed_on="later",
                beneficiary_code=None,
                service_002_criticality="Critical",
            ),
        ),
        (5, make.contract("SC_Y_V01")),
    ]
    parsed = business.parse("contracts", files_plain(rows), Known(services=frozenset({"SC901"})))
    assert [n.row_no for n in parsed.refused] == [3]
    said = " ".join(texts(parsed.flagged))
    for piece in (
        "SC999 is not in the catalogue",
        "Service #03 comes after the empty pair #02",
        "neither Critical nor Not Critical",
        "Contract Sent Date is not a date",
        "Schedule A is neither yes nor no",
        "does not name the same services",
        "Chase 2 (column BO)",
        "Annual review 2",
        "No Regent code of the beneficiary",
        "has a criticality and no service",
        "already on row 4",
    ):
        assert piece in said, piece


def test_the_register_names_its_titles(tmp_path, settings):
    with pytest.raises(FileError, match="not the register"):
        business.read(settings, "contracts", make.catalogue(tmp_path / "c.xlsx", sheet="Contracts Inventory"))


# ---------------------------------------------------------------- the budget file


@pytest.mark.exigence("EX-076")
def test_the_budget_its_exercises_headcount_derogations_and_legend(tmp_path, settings):
    rows = business.read(settings, "budget", make.budget(tmp_path / "budget.xlsx"))
    parsed = business.parse("budget", files_plain(rows), Known(services=frozenset({"SC901", "SC902-B"})))
    assert parsed.refused == []
    assert parsed.counts == {
        "Lines of budget": 7,
        "Exercise 2026 Budget": 5,
        "Exercise 2026 Forecast": 1,
        "Exercise 2027 Budget": 1,
        "Lines of headcount": 1,
        "Derogations": 2,
        "Entities of the legend": 3,
    }
    assert texts(parsed.flagged) == ["Service type « Fictive hardware recharged » has no code SCnnn: kept as out of the catalogue."]


@pytest.mark.exigence("EX-076")
def test_a_budget_line_is_checked_never_put_right():
    lines = [
        make.line("L1", 2026, "Budget", "SC901 - A", 10, 10.0, initial_charge=120.0, charge=120.0),
        make.line("L2", 2026, "Budget", "SC901 - A", 10, 10.0, charge=50.0),
        make.line("L2", 2026, "Budget", "SC901 - A", 10, 10.0),
        make.line("L3", 2026, "Budget", "SC901 - A", "#REF!", 10.0, discount="lots", declared_on="soon", to_declare="?", comment="#N/A"),
        make.line("L4", "next year", "Budget", "SC901 - A", 1, 1.0),
        make.line("L5", 2026, "Plan", "SC901 - A", 1, 1.0),
        make.line("L6", 2026, "Budget", "SC901 - A", 1, 1.0, recipient_code=99999, provider_code=99998, beneficiary_code=99997),
    ]
    rows = files_plain([(n + 2, cells) for n, cells in enumerate(lines)])
    parsed = business.parse("budget", rows, Known(services=frozenset({"SC901"}), entities=frozenset({"90000", "90001"})))
    assert [n.row_no for n in parsed.refused] == [6, 7]
    said = " ".join(texts(parsed.flagged))
    for piece in (
        "Initial charge 120.00 EUR is not volumes x unit cost = 100.00 EUR",
        "Charge 50.00 EUR is not initial charge x (1 - discount) = 100.00 EUR",
        "Same Line ID, year, category, recipient, beneficiary, service and variant as row 3",
        "Volumes (column W) « #REF! » is not a number",
        "Discount (column AA)",
        "date of declaration",
        "To declare (column AI)",
        "Comment holds #N/A",
        "99999 of the recipient",
        "99998 of the provider",
        "99997 of the beneficiary",
    ):
        assert piece in said, piece


def test_a_budget_without_legend_says_its_codes_are_not_checked():
    rows = files_plain([(2, make.line("L1", 2026, "Budget", "SC901 - A", 1, 1.0))])
    parsed = business.parse("budget", rows, Known())
    assert "Regent codes are not checked" in parsed.flagged[0].text
    assert "not in the catalogue" not in " ".join(texts(parsed.flagged))


def test_a_budget_in_csv_is_read_from_its_master_sheet(tmp_path, settings):
    names = list(make.budget_file.COLUMNS)
    head = [make.BUDGET_TITLES.get(at, "") for at in range(38)]
    cells = make.line("L1", 2026, "Budget", "SC901 - A", 3, 1.5)
    path = make.csv_of(tmp_path / "budget.csv", [head, [cells.get(n, "") if n else "" for n in names]])
    rows = business.read(settings, "budget", path)
    parsed = business.parse("budget", rows, Known())
    assert parsed.counts["Lines of budget"] == 1
    assert parsed.refused == []


def test_the_budget_names_its_titles(tmp_path, settings):
    with pytest.raises(FileError, match="not the budget file"):
        business.read(settings, "budget", make.catalogue(tmp_path / "c.xlsx"))


# ---------------------------------------------------------------- the loads


def load(session, settings, kind, path):
    return business.load(session, settings, kind, path, file_name=path.name, by=BY, at=AT)


@pytest.mark.exigence("EX-057", "EX-063", "EX-072")
def test_the_three_files_loaded_in_place_through_data(tmp_path, seeded, settings, data_store):
    catalogue = load(seeded, settings, "services", make.catalogue(tmp_path / "catalogue.xlsx"))
    budget = load(seeded, settings, "budget", make.budget(tmp_path / "budget.xlsx"))
    contracts = load(seeded, settings, "contracts", make.register(tmp_path / "register.xlsx"))
    seeded.commit()
    assert sorted(data_store.held) == ["psm_budget", "psm_contracts", "psm_services"]
    assert SERVICES.count(seeded, "load_id = %s", [catalogue.id]) == 4
    assert ENTITIES.count(seeded, "load_id = %s", [budget.id]) == 3
    assert BUDGET.count(seeded, "load_id = %s", [budget.id]) == 8
    versions = CONTRACTS.find(seeded, "load_id = %s", [contracts.id], order="row_no")
    assert [v.status for v in versions] == ["Retired", "Active", "Sent to Client"]
    assert CONTRACT_SERVICES.count(seeded, "version_id = %s", [versions[1].id]) == 2
    assert CONTRACT_CHASES.count(seeded, "load_id = %s", [contracts.id]) == 1
    assert CONTRACT_REVIEWS.count(seeded, "load_id = %s", [contracts.id]) == 1
    workplace = SERVICES.first(seeded, "code = %s", ["SC901"])
    assert workplace.unit == "users"
    assert json.loads(workplace.kpis) == [["KPI91", "Fictive satisfaction", "Main"], ["KPI92", "Fictive speed", "Secondary"]]
    assert "\n" in workplace.description
    # the register checked against the catalogue and the legend in place: the old name and nothing else
    notes = LOAD_NOTES.find(seeded, "load_id = %s", [contracts.id])
    assert [n.text for n in notes] == ["Service #01 « Old fictive service » has no code SCnnn: kept, to attach to the catalogue by hand."]
    # the journal says it, the standing of each kind reads it back
    assert contracts.journal_id
    standing = {s.kind: s for s in business.standing(seeded)}
    assert standing["contracts"].current.id == contracts.id
    assert standing["contracts"].counts["Versions"] == 3
    assert standing["budget"].counts["Derogations"] == 2


@pytest.mark.exigence("EX-073")
def test_a_file_with_a_row_refused_is_not_loaded_at_all(tmp_path, seeded, settings, data_store):
    path = make.catalogue(tmp_path / "c.xlsx", [make.service("SC901", "One"), {**make.service("SC9", "x"), "catalogue_name": "none"}])
    with pytest.raises(LoadError, match="1 row\\(s\\) refused, nothing is loaded: row 4"):
        load(seeded, settings, "services", path)
    assert data_store.held == {}
    assert LOADS.count(seeded) == 0


def test_a_load_data_refuses_leaves_nothing(tmp_path, seeded, settings, data_store):
    data_store.failing.append("send")
    with pytest.raises(DataError):
        load(seeded, settings, "services", make.catalogue(tmp_path / "c.xlsx"))
    assert SERVICES.count(seeded) == 0


@pytest.mark.exigence("EX-074")
def test_every_load_is_kept_the_last_one_read_and_an_undo_goes_back(tmp_path, seeded, settings, data_store):
    first = load(seeded, settings, "services", make.catalogue(tmp_path / "c1.xlsx"))
    second = load(seeded, settings, "services", make.catalogue(tmp_path / "c2.xlsx", make.SERVICES[:2]))
    seeded.commit()
    assert business.current(seeded, "services").id == second.id
    assert business.known(seeded).services == frozenset({"SC901", "SC902-A"})
    undone = business.undo(seeded, "services", by=BY, at=AT)
    seeded.commit()
    assert undone.id == second.id
    assert business.current(seeded, "services").id == first.id
    assert SERVICES.count(seeded, "load_id = %s", [second.id]) == 2  # its rows stay: what was loaded
    assert undone.data_withdraw_due
    business.undo(seeded, "services", by=BY, at=AT)
    with pytest.raises(LoadError, match="No catalogue of the services is loaded"):
        business.undo(seeded, "services", by=BY, at=AT)
    with pytest.raises(LoadError, match="Unknown kind"):
        business.undo(seeded, "people", by=BY, at=AT)


@pytest.mark.exigence("EX-071")
def test_a_try_writes_nothing(tmp_path, seeded, settings, data_store):
    tried = business.tried(seeded, settings, "budget", make.budget(tmp_path / "b.xlsx"), "b.xlsx")
    assert tried.loadable
    assert tried.rows == 11
    assert data_store.held == {}
    assert LOADS.count(seeded) == 0
    empty = make.budget(tmp_path / "empty.xlsx", lines=[], legend=None)
    with pytest.raises(FileError, match="no row"):
        business.tried(seeded, settings, "budget", empty, "empty.xlsx")
    with pytest.raises(FileError, match="no row"):
        load(seeded, settings, "budget", empty)


@pytest.mark.exigence("EX-073")
def test_the_notes_of_a_load_are_kept_to_a_point(tmp_path, seeded, settings, monkeypatch):
    monkeypatch.setattr(business, "SHOWN_NOTES", 1)
    services = [make.service("SC9%02d" % n, "S", availability="#MOON") for n in range(3)]
    done = load(seeded, settings, "services", make.catalogue(tmp_path / "c.xlsx", services))
    notes = LOAD_NOTES.find(seeded, "load_id = %s", [done.id], order="id")
    assert [n.text for n in notes][-1] == "2 more row(s) to look at, not written one by one."
