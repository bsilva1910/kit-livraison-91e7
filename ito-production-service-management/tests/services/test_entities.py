"""The entity referential (lot 10): loaded as a file of the business, the one source of the Regent codes and of the
names of the legal entities once loaded; the legend of the budget file stands in for it until then."""

from __future__ import annotations

from datetime import datetime

import pytest

from ito_production_service_management.services import business, checks, contract_entries, entities, grids, invoice, rights
from ito_production_service_management.services.budget_entries import EntryError
from ito_production_service_management.services.business import LoadError
from tests import business_files as make

AT = datetime(2026, 12, 11, 9, 0)


def load(session, settings, kind, path):
    return business.load(session, settings, kind, path, file_name=path.name, by="BPE-LEAD", at=AT)


@pytest.fixture
def legend(tmp_path, seeded, settings, data_store):
    load(seeded, settings, "services", make.catalogue(tmp_path / "c.xlsx"))
    load(seeded, settings, "budget", make.budget(tmp_path / "b.xlsx"))
    seeded.commit()
    return seeded


@pytest.mark.exigence("EX-103")
def test_the_legend_until_the_referential_then_the_referential(legend, settings, tmp_path):
    assert entities.source(legend) == "legend" and entities.names(legend)["90001"] == "Fictive Entity A"
    assert entities.referential(legend) == {}
    done = load(legend, settings, "entities", make.entities(tmp_path / "e.xlsx"))
    assert done.kind == "entities" and entities.source(legend) == "referential"
    assert entities.names(legend)["90001"] == "Fictive Entity A SA"
    assert "90009" in entities.names(legend) and "90009" not in contract_entries.entities(legend)  # closed: not chosen
    assert [k for k in entities.known(legend) if k.code == "90002"][0].country == "Otherland"
    exercise = {e.key: e for e in grids.exercises(legend)}["2026-Budget"]
    rows = grids.budget_rows(legend, exercise)
    assert {r["recipient"] for r in rows if r["recipient_code"] == "90001"} == {"Fictive Entity A SA"}  # the name of the referential
    assert ("90001", "Fictive Entity A SA") in invoice.entities(legend, exercise)
    assert ("90001", "Fictive Entity A SA (90001)") in rights.known(legend, "entity")
    assert business.known(legend).referential and business.known(legend).where == "the entity referential"


@pytest.mark.exigence("EX-103")
def test_an_entity_is_chosen_never_typed(legend, settings, tmp_path):
    load(legend, settings, "entities", make.entities(tmp_path / "e.xlsx"))
    with pytest.raises(EntryError, match="chosen among the entities known"):
        contract_entries.create(legend, {"reference": "SC_ITO_1_2_V01", "beneficiary_code": "90009"}, by="BPE-LEAD", at=AT)
    made = contract_entries.create(legend, {"reference": "SC_ITO_1_2_V01", "beneficiary_code": "90001"}, by="BPE-LEAD", at=AT)
    assert made.beneficiary_entity == "Fictive Entity A SA"


def test_the_files_loaded_after_are_checked_against_the_referential(legend, settings, tmp_path):
    load(legend, settings, "entities", make.entities(tmp_path / "e.xlsx", make.ENTITIES[:2]))  # 90002 is not in it
    tried = business.tried(legend, settings, "budget", make.budget(tmp_path / "b2.xlsx"), "b2.xlsx")
    assert any("90002 of the recipient is not in the entity referential" in n.text for n in tried.parsed.flagged)
    tried = business.tried(legend, settings, "recharges", make.recharges(tmp_path / "r.xlsx"), "r.xlsx")
    assert any("90002 (column C) is not in the entity referential" in n.text for n in tried.parsed.flagged)
    exercise = {e.key: e for e in grids.exercises(legend)}["2026-Budget"]
    said = [a.said for a in checks.run(legend, exercise) if a.rule == "unknown_entity"]
    assert said and all("not in the entity referential" in s for s in said)


@pytest.mark.parametrize(
    "rows, said",
    [
        ([[None, "No code", "", "", ""]], "No Regent code"),
        ([[90001, "A", "", "", ""], [90001, "B", "", "", ""]], "already on row 3"),
        ([[90001, None, "", "", ""]], "No legal entity name"),
    ],
)
def test_a_referential_refused(seeded, settings, tmp_path, data_store, rows, said):
    with pytest.raises(LoadError, match=said):
        load(seeded, settings, "entities", make.entities(tmp_path / "e.xlsx", rows))


def test_a_status_not_understood_and_a_file_that_is_not_a_referential(seeded, settings, tmp_path, data_store):
    tried = business.tried(seeded, settings, "entities", make.entities(tmp_path / "e.xlsx", [[90001, "A", "", "", "Gone"]]), "e.xlsx")
    assert [n.text for n in tried.parsed.flagged] == ["Status (column E) is neither Active nor Closed: read as Active."]
    with pytest.raises(Exception, match="not the entity referential"):
        business.tried(seeded, settings, "entities", make.recharges(tmp_path / "r.xlsx"), "r.xlsx")
    assert entities.source(seeded) == "" and entities.names(seeded) == {}
