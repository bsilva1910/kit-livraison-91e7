"""The fields the BPE adds to a contract or a line of budget (lot 11): added, renamed, retired without a development;
their values checked by kind, never overwritten, and grouped by in the grids."""

from __future__ import annotations

from datetime import datetime

import pytest

from ito_production_service_management.models import CUSTOM_VALUES
from ito_production_service_management.services import custom_fields as cf
from ito_production_service_management.services.budget_entries import EntryError

AT = datetime(2026, 12, 11, 9, 0)
REF = "SC_ITO_90000_90001_V02"


@pytest.mark.exigence("EX-104")
def test_a_field_added_renamed_and_retired(seeded):
    made = cf.add(seeded, cf.CONTRACT, "  Sourcing   lead ", "text", "", by="BPE-LEAD", at=AT)
    assert made.label == "Sourcing lead" and [f.label for f in cf.fields(seeded, cf.CONTRACT)] == ["Sourcing lead"]
    with pytest.raises(EntryError, match="already there"):
        cf.add(seeded, cf.CONTRACT, "sourcing LEAD", "text", "", by="BPE-LEAD", at=AT)
    assert cf.add(seeded, cf.BUDGET_LINE, "Sourcing lead", "text", "", by="BPE-LEAD", at=AT).target == cf.BUDGET_LINE  # another kind
    tier = cf.add(seeded, cf.CONTRACT, "Tier", "choice", "Gold\nSilver; Gold\n", by="BPE-LEAD", at=AT)
    assert cf.choices(tier) == ["Gold", "Silver"]
    cf.fill(seeded, cf.CONTRACT, REF, {"f%d" % made.id: "Fictive lead"}, by="BPE-LEAD", at=AT)
    renamed = cf.change(seeded, made.id, "Lead of the sourcing", "", by="BPE-LEAD", at=AT)
    assert cf.values(seeded, cf.CONTRACT)[REF][renamed.id] == "Fictive lead"  # renamed, its values stay
    with pytest.raises(EntryError, match="Nothing changes"):
        cf.change(seeded, made.id, "Lead of the sourcing", "", by="BPE-LEAD", at=AT)
    cf.retire(seeded, made.id, by="BPE-LEAD", at=AT)
    assert [f.label for f in cf.fields(seeded, cf.CONTRACT)] == ["Tier"]
    assert [f.label for f in cf.fields(seeded, cf.CONTRACT, retired=True)] == ["Tier", "Lead of the sourcing"]
    assert CUSTOM_VALUES.count(seeded) == 1  # retired, its values stay in the base
    for refused, said in (
        (lambda: cf.retire(seeded, made.id, by="X", at=AT), "already retired"),
        (lambda: cf.change(seeded, made.id, "Back", "", by="X", at=AT), "is retired"),
        (lambda: cf.change(seeded, 999, "Back", "", by="X", at=AT), "no longer in the tool"),
        (lambda: cf.add(seeded, "invoice", "X", "text", "", by="X", at=AT), "contract or to a line"),
        (lambda: cf.add(seeded, cf.CONTRACT, "X", "colour", "", by="X", at=AT), "kind of a field"),
        (lambda: cf.add(seeded, cf.CONTRACT, " ", "text", "", by="X", at=AT), "has a label"),
        (lambda: cf.add(seeded, cf.CONTRACT, "X", "choice", "Only", by="X", at=AT), "two choices"),
    ):
        with pytest.raises(EntryError, match=said):
            refused()


def test_at_most_twenty_fields_in_use(seeded):
    for n in range(cf.MOST):
        cf.add(seeded, cf.BUDGET_LINE, "Field %d" % n, "text", "", by="BPE-LEAD", at=AT)
    with pytest.raises(EntryError, match="already has 20 fields"):
        cf.add(seeded, cf.BUDGET_LINE, "One more", "text", "", by="BPE-LEAD", at=AT)


@pytest.mark.exigence("EX-105")
def test_values_checked_by_kind_and_kept(seeded):
    amount = cf.add(seeded, cf.CONTRACT, "Amount", "number", "", by="BPE-LEAD", at=AT)
    due = cf.add(seeded, cf.CONTRACT, "Due", "date", "", by="BPE-LEAD", at=AT)
    tier = cf.add(seeded, cf.CONTRACT, "Tier", "choice", "Gold\nSilver", by="BPE-LEAD", at=AT)
    given = {"f%d" % amount.id: "1 200,50", "f%d" % due.id: "2027-03-31", "f%d" % tier.id: "Gold", "other": "ignored"}
    assert cf.fill(seeded, cf.CONTRACT, REF, given, by="BPE-LEAD", at=AT) == 3
    assert cf.values(seeded, cf.CONTRACT, [REF])[REF] == {amount.id: "1200.5", due.id: "2027-03-31", tier.id: "Gold"}
    for wrong, said in (
        ("f%d" % amount.id, "Amount is a number"),
        ("f%d" % due.id, "Due is a day"),
        ("f%d" % tier.id, "Tier is one of Gold, Silver"),
    ):
        with pytest.raises(EntryError, match=said):
            cf.fill(seeded, cf.CONTRACT, REF, {wrong: "abc"}, by="BPE-LEAD", at=AT)
    with pytest.raises(EntryError, match="Nothing changes"):
        cf.fill(seeded, cf.CONTRACT, REF, {"f%d" % tier.id: "Gold"}, by="BPE-LEAD", at=AT)
    with pytest.raises(EntryError, match="unknown"):
        cf.fill(seeded, cf.CONTRACT, "", {"f%d" % tier.id: "Gold"}, by="BPE-LEAD", at=AT)
    cf.change(seeded, tier.id, "Tier", "Silver\nBronze", by="BPE-LEAD", at=AT)  # Gold no longer offered: kept as it is
    assert cf.fill(seeded, cf.CONTRACT, REF, {"f%d" % tier.id: "Gold", "f%d" % amount.id: ""}, by="BPE-LEAD", at=AT) == 1
    assert amount.id not in cf.values(seeded, cf.CONTRACT)[REF]  # emptied
    rows = cf.annotate(seeded, cf.CONTRACT, [{"contract": REF}, {"contract": "other"}], lambda r: r["contract"])
    assert rows[0]["f%d" % tier.id] == "Gold" and "f%d" % tier.id not in rows[1]
    assert [d.label for d in cf.levels(seeded, cf.CONTRACT)] == ["Amount", "Due", "Tier"]
    assert cf.values(seeded, cf.BUDGET_LINE) == {}
