"""The audit read as sentences (as in GovCo): every kind of line of the journal says who did what, on whom or what."""

from __future__ import annotations

from datetime import datetime

import pytest

from ito_production_service_management.services import audit_view, journal

AT = datetime(2026, 9, 29, 9, 0)


def _write(session, action, entity, entity_id, actor="BPE-LEAD", **details):
    journal.record(session, at=AT, actor=actor, action=action, entity=entity, entity_id=entity_id, details=details)


def _first(session, **kwargs):
    return audit_view.read(session, **kwargs)[0]


@pytest.mark.exigence("EX-023")
@pytest.mark.parametrize(
    "action, entity, entity_id, details, sentence",
    [
        ("person.update", "person", "SO-HOSTING", {"before": "no role", "after": "service_owner"}, "changed the access of Thomas BERNARD"),
        ("person.login", "person", "BEN-ENTITY", {"before": "E.ROSSI", "after": "BEN-ENTITY"}, "changed the login of Elena ROSSI"),
        ("journal.check", "journal", "ito_production_service_management", {"intact": True, "sealed": 3}, "checked the journal"),
        ("logs.download", "logs", "app.log", {}, "downloaded the technical journal app.log"),
        ("database.copy", "database", "copy.json.gz", {}, "replaced all the data with the copy exported from copy.json.gz"),
        ("file.load", "file", "contracts.xlsx", {}, "loaded the file contracts.xlsx"),
        ("file.unload", "file", "contracts.xlsx", {}, "undid the load of the file contracts.xlsx"),
        ("data.withdraw", "file", "", {}, "tried again to withdraw from Data Platform the loads of the files undone"),
        ("something.new", "other", "X", {}, "something.new X"),
        ("contract.validate", "contract", "SC_ITO_1_2", {}, "validated the contract SC_ITO_1_2"),  # the entries: lots 4 to 12
        ("budget.snapshot", "exercise", "2026-Estimate", {"name": "Before review"}, "took a snapshot of 2026-Estimate"),
        ("service.add", "service", "SC904", {"name": "Fictive backup"}, "added to the catalogue the service SC904"),
        (
            "recertification.open",
            "recertification",
            "1",
            {"name": "Recertification 2027"},
            "opened the recertification Recertification 2027",
        ),
        ("field.change", "field", "3", {"label": ["Tier", "Service tier"]}, "changed the field Service tier"),
        ("document.remove", "document", "4", {"of": "Fictive charter"}, "removed the common document Fictive charter"),
        ("review.add", "review", "SC_ITO_1_2", {}, "added a service review to the contract SC_ITO_1_2"),
    ],
)
def test_each_kind_of_line_reads_as_a_sentence(seeded, action, entity, entity_id, details, sentence):
    _write(seeded, action, entity, entity_id, **details)
    line = _first(seeded)
    assert line.who == "Lucie MOREAU" and line.sentence == sentence


@pytest.mark.exigence("EX-023")
def test_the_values_the_reason_and_the_origin_are_said_in_words(seeded):
    _write(
        seeded,
        "person.update",
        "person",
        "SO-HOSTING",
        before={"state": "Active"},
        after={"state": "Inactive"},
        reason="Left the team",
        origin="settings",
        on_behalf_of="BEN-ENTITY",
    )
    line = _first(seeded)
    assert (line.before, line.after) == ("state Active", "state Inactive")
    assert line.note == "Left the team - from settings" and line.on_behalf_of == "Elena ROSSI"
    _write(seeded, "person.update", "person", "SO-HOSTING", before=False, after=True)
    assert (_first(seeded).before, _first(seeded).after) == ("no", "yes")
    _write(seeded, "person.login", "person", "SO-HOSTING", before="A", after="SO-HOSTING", origin="sso")
    assert _first(seeded).note == "found by the SSO"
    _write(seeded, "session.refused", "session", "", actor="J.DOE", received="j.doe@bank", email="j.doe@example.invalid")
    assert _first(seeded).note == "j.doe@bank, j.doe@example.invalid"
    _write(seeded, "journal.check", "journal", "ito_production_service_management", intact=False, reason="line 3 changed")
    assert _first(seeded).note == "altered: line 3 changed"


@pytest.mark.exigence("EX-023", "EX-025")
def test_the_automatic_lines_are_left_out_unless_asked_for(seeded):
    _write(seeded, "session.sign_in", "person", "BPE-LEAD", mode="choose")
    _write(seeded, "session.view_as", "person", "SO-HOSTING", actor="SO-HOSTING", **{"from": "BPE-LEAD"})
    assert all(line.action not in audit_view.AUTOMATIC for line in audit_view.read(seeded))
    shown = audit_view.read(seeded, automatic=True)
    assert shown[0].sentence == "handed the workstation to Thomas BERNARD" and shown[0].who == "Lucie MOREAU"
    _write(seeded, "session.view_as", "person", "BPE-LEAD", actor="BPE-LEAD", **{"from": "TECHADMIN", "signed_in": "TECHADMIN"})
    assert audit_view.read(seeded, automatic=True)[0].note == ""
    _write(seeded, "session.view_as", "person", "BPE-LEAD", actor="BPE-LEAD", **{"from": "SO-HOSTING", "signed_in": "TECHADMIN"})
    assert audit_view.read(seeded, automatic=True)[0].note == "signed in through the SSO as Morgan PETIT"


@pytest.mark.exigence("EX-023")
def test_a_topic_a_person_a_search_and_a_limit_narrow_the_lines(seeded):
    _write(seeded, "person.update", "person", "SO-HOSTING", before="a", after="b")
    _write(seeded, "database.export", "database", "dev", actor="TECHADMIN")
    assert {line.action for line in audit_view.read(seeded, topic="database")} == {"database.export"}
    assert audit_view.read(seeded, search="thomas")[0].action == "person.update"
    assert [line.action for line in audit_view.read(seeded, actor="TECHADMIN")] == ["database.export"]
    assert len(audit_view.read(seeded, automatic=True, limit=1)) == 1
    assert list(audit_view.topic_labels()) == ["contracts", "budget", "catalogue", "fields", "documents", "people", "views", "database"]


@pytest.mark.exigence("EX-017", "EX-023")
def test_a_person_is_found_under_the_logins_they_had(seeded):
    _write(seeded, "person.update", "person", "OLD.LOGIN", actor="OLD.LOGIN", before="a", after="b")
    _write(seeded, "person.login", "person", "MID.LOGIN", before="OLD.LOGIN", after="MID.LOGIN")
    _write(seeded, "person.login", "person", "SO-HOSTING", before="MID.LOGIN", after="SO-HOSTING")
    lines = audit_view.read(seeded, actor="SO-HOSTING")
    assert [line.who for line in lines] == ["Thomas BERNARD"]


@pytest.mark.exigence("EX-023")
def test_a_file_loaded_and_a_withdrawal_say_their_details(seeded):
    _write(seeded, "file.load", "file", "contracts.xlsx", actor="TECHADMIN", kind="contracts", rows=3, data_load=7)
    line = _first(seeded, topic="database")
    assert (line.who, line.sentence) == ("Morgan PETIT", "loaded the file contracts.xlsx")
    assert line.note == "kind contracts - rows 3 - data load 7"
    _write(seeded, "data.withdraw", "database", "", actor="TECHADMIN", withdrawn=1, left=0)
    assert _first(seeded, topic="database").note == "1 withdrawn, 0 still due"


@pytest.mark.exigence("EX-023")
def test_an_entry_of_the_business_says_what_changed_and_why(seeded):
    write = journal.record  # "action" is a detail of an entry: written whole
    why = {"requested_by": "A fictive budget owner", "action": "Volume confirmed", "mail_link": "https://mail.example.invalid/1"}
    write(
        seeded,
        at=AT,
        actor="BPE-LEAD",
        action="budget.change",
        entity="budget_line",
        entity_id="2026-Budget EMEA-2026-001",
        details=dict(
            volume=[100, 120],
            unit_cost=[10.0, None],
            **why,
        ),
    )
    line = _first(seeded, topic="budget")
    assert line.sentence == "changed the budget line 2026-Budget EMEA-2026-001"
    assert line.note == "volume 100 -> 120 - unit cost 10.0 -> - - asked by A fictive budget owner - Volume confirmed"
    changed = {"changed": {"domain": ["Fictive domain", "Other"]}, "requested_by": "", "action": "Review"}
    write(seeded, at=AT, actor="BPE-LEAD", action="service.change", entity="service", entity_id="SC901", details=changed)
    assert _first(seeded, topic="catalogue").note == "domain Fictive domain -> Other - Review"
    _write(seeded, "field.add", "field", "1", target="contract", label="Tier", kind="choice", empty={})
    assert _first(seeded, topic="fields").note == "target contract - label Tier - kind choice"
    _write(seeded, "field.change", "field", "1", label=["Tier", "Service tier"], choices=[["Gold"], ["Gold", "Silver"]])
    assert _first(seeded, topic="fields").note == "label Tier -> Service tier - choices Gold -> Gold, Silver"
    assert [line.action for line in audit_view.read(seeded, topic="contracts")] == []
