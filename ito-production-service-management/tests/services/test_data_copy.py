"""The data of an installation copied into another (as in GovCo): exported, then loaded in place of everything."""

from __future__ import annotations

import gzip
import json
from dataclasses import replace
from datetime import datetime

import pytest

from ito_production_service_management.models import LOADS, PEOPLE, ROLES, Load, Person
from ito_production_service_management.services import data_copy, journal
from ito_production_service_management.services.context import ServiceContext

TECH = "TECHADMIN"


def counts(session):
    return {t.name: t.count(session) for t in data_copy.tables()}


@pytest.mark.exigence("EX-030")
def test_a_copy_puts_back_every_table_as_it_was_exported(seeded, ctx):
    seeded.execute("UPDATE psm_people SET name = 'morgan petit' WHERE login = 'TECHADMIN'")  # typed so, kept so
    LOADS.insert(seeded, Load(kind="contracts", file_name="contracts.xlsx", loaded_at=datetime(2026, 9, 1, 8, 30), loaded_by=TECH, rows=3))
    seeded.commit()
    exported = counts(seeded)
    made = data_copy.export(seeded, ctx, TECH)
    assert made.name.startswith("ito-production-service-management-data-DEV-") and made.name.endswith(".json.gz")
    assert made.rows == sum(exported.values())
    assert "psm_journal_seals" not in json.loads(gzip.decompress(made.data))["tables"]  # the sealed trail never travels
    person = PEOPLE.get(seeded, "BPE-LEAD")
    person.email = "changed@example.invalid"
    PEOPLE.update(seeded, person, "email")
    ROLES.delete(seeded, ROLES.first(seeded, "login = %s", ["BEN-ENTITY"], order="id"))
    PEOPLE.insert(seeded, Person(login="ONLY.HERE", name="Only Here", email="", active=True))
    LOADS.delete_where(seeded, "kind = %s", ["contracts"])
    seeded.commit()
    copy = data_copy.read(seeded, made.data)
    assert copy.environment == "dev" and copy.made_by == TECH and copy.people == exported["psm_people"]
    assert next(c for c in copy.counts if c.table == "psm_people").now == exported["psm_people"] + 1
    assert [label for label, _, _ in data_copy.counts_said(copy.counts)][:2] == ["People", "Roles of the people"]
    written, _again = data_copy.replace(seeded, ctx, TECH, copy, "ito_production_service_management-before-copy.db")
    seeded.commit()
    assert written == sum(exported.values()) and counts(seeded) == exported
    assert PEOPLE.get(seeded, "BPE-LEAD").email == "bpe-lead@example.invalid" and PEOPLE.get(seeded, "ONLY.HERE") is None
    (load,) = LOADS.find(seeded)
    assert (load.file_name, load.loaded_at) == ("contracts.xlsx", datetime(2026, 9, 1, 8, 30))  # a time read back from its text
    raw = seeded.read("SELECT name FROM psm_people WHERE login = %s", [TECH])[0]["name"]
    assert raw == "morgan petit"  # the name as it was typed, not as the screens write it
    actions = [e.action for e in journal.read(seeded, entity="database", limit=10)]
    assert "database.copy" in actions and "database.export" in actions
    # the numbering goes on after the rows of the copy
    assert LOADS.insert(seeded, Load(kind="budget", loaded_at=datetime(2026, 9, 2), loaded_by=TECH)).id == load.id + 1


@pytest.mark.exigence("EX-030")
def test_a_copy_is_never_loaded_in_production_nor_from_another_version(seeded, ctx):
    made = data_copy.export(seeded, ctx, TECH)
    production = ServiceContext(replace(ctx.settings, env="prod"), ctx.clock)
    with pytest.raises(data_copy.CopyError, match="never loaded in production"):
        data_copy.replace(seeded, production, TECH, data_copy.read(seeded, made.data))
    document = json.loads(gzip.decompress(made.data))
    document["revision"] = "another"
    with pytest.raises(data_copy.CopyError, match="version another"):
        data_copy.read(seeded, gzip.compress(json.dumps(document).encode()))
    with pytest.raises(data_copy.CopyError, match="not a copy"):
        data_copy.read(seeded, b"UID;name")
    document["revision"] = data_copy.revision(seeded)
    document["format_version"] = 0
    with pytest.raises(data_copy.CopyError, match="another version"):
        data_copy.read(seeded, gzip.compress(json.dumps(document).encode()))
    document["format_version"] = data_copy.FORMAT_VERSION
    document["tables"]["psm_unknown"] = {"columns": [], "rows": []}
    with pytest.raises(data_copy.CopyError, match="does not know: psm_unknown"):
        data_copy.read(seeded, gzip.compress(json.dumps(document).encode()))
    del document["tables"]["psm_unknown"]
    document["tables"]["psm_loads"]["columns"].append("slot")
    with pytest.raises(data_copy.CopyError, match="psm_loads of this copy does not have the columns"):
        data_copy.read(seeded, gzip.compress(json.dumps(document).encode()))
    del document["tables"]["psm_roles"]
    with pytest.raises(data_copy.CopyError, match="lacks the table psm_roles"):
        data_copy.read(seeded, gzip.compress(json.dumps(document).encode()))


@pytest.mark.exigence("EX-030")
def test_the_technical_administrators_of_the_settings_keep_their_access(seeded, ctx):
    made = data_copy.export(seeded, ctx, TECH)
    with_tech = ServiceContext(replace(ctx.settings, tech_admins=("SSO.TECH",)), ctx.clock)
    _written, again = data_copy.replace(seeded, with_tech, TECH, data_copy.read(seeded, made.data))
    assert again == ["SSO.TECH"] and PEOPLE.get(seeded, "SSO.TECH") is None  # nothing in the base needed (01/12/2026)


def test_emptying_the_database_keeps_the_one_who_empties_it_and_the_audit(seeded, ctx):
    held = dict(data_copy.held(seeded))
    assert held["People"] == 5 and held["Roles of the people"] == 4
    with pytest.raises(data_copy.CopyError, match="Type EMPTY"):
        data_copy.empty(seeded, ctx, TECH, "Morgan PETIT", "", "empty")
    assert data_copy.empty(seeded, ctx, TECH, "Morgan PETIT", "m@example.invalid", " EMPTY ") == sum(held.values())
    seeded.commit()
    assert [p.login for p in PEOPLE.find(seeded)] == [TECH] and ROLES.count(seeded) == 0
    assert data_copy.held(seeded) == [("People", 1)]
    (line,) = journal.read(seeded, action="database.empty", limit=5)
    assert line.actor == TECH and line.details["rows"] == sum(held.values()) and journal.verify(seeded).intact
