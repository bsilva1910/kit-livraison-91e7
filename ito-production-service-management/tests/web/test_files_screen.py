"""Business files (ui_web/routes/files.py): the BPE and the technical administrator try a file of the business, load it
through Data Platform after a copy of the database, and undo the last load of a kind; nobody else opens the screen."""

from __future__ import annotations

import pytest

from ito_production_service_management.models import LOADS, SERVICES
from tests import business_files as make
from tests.conftest import BPE_LOGIN, TECH, csrf_of, sign_in
from tests.web.screens import settled

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def tried(client, settings, login, kind, path, name=None):
    with path.open("rb") as handle:
        return client.post(
            "/admin/files/try",
            data={"csrf": csrf_of(settings, login), "kind": kind},
            files={"file": (name or path.name, handle, XLSX)},
        )


def field(page: str, name: str) -> str:
    return page.split('name="%s" value="' % name)[1].split('"')[0]


def loaded(client, settings, login, page):
    form = {name: field(page, name) for name in ("kind", "token", "suffix", "name")}
    return client.post("/admin/files/load", data={"csrf": csrf_of(settings, login), **form})


@pytest.mark.exigence("EX-071", "EX-074")
@pytest.mark.parametrize("login", (BPE_LOGIN, TECH))
def test_a_file_tried_then_loaded_then_undone(client, settings, seeded, tmp_path, data_store, login):
    settled(client, settings, seeded)
    sign_in(client, settings, login)
    page = client.get("/admin/files")
    assert page.status_code == 200
    assert page.text.count("Not loaded yet") == 5  # the recharges received: lot 6; the entity referential: lot 10
    menu = page.text.split('aria-label="Main"')[1].split("</nav>")[0]
    assert "Business files" in menu
    answer = tried(client, settings, login, "services", make.catalogue(tmp_path / "catalogue.xlsx"))
    assert answer.status_code == 200, answer.text[-3000:]
    assert "Tried, nothing written" in answer.text and "Nothing to look at" in answer.text
    assert LOADS.count(seeded) == 0 and data_store.held == {}
    done = loaded(client, settings, login, answer.text)
    assert done.status_code == 200
    assert "Catalogue of the services loaded: 4 row(s), kept in Data Platform" in done.text
    seeded.commit()
    assert SERVICES.count(seeded) == 4
    assert "catalogue.xlsx, loaded on" in done.text
    assert list((tmp_path / "loads").glob("*-load-*-services.xlsx"))
    again = loaded(client, settings, login, answer.text)  # the file waiting went with its load
    assert again.status_code == 409 and "no longer waiting" in again.text
    undone = client.post("/admin/files/undo", data={"csrf": csrf_of(settings, login), "kind": "services"})
    assert undone.status_code == 200 and "The load of catalogue.xlsx (catalogue of the services) is undone" in undone.text
    assert undone.text.count("Not loaded yet") == 5
    nothing = client.post("/admin/files/undo", data={"csrf": csrf_of(settings, login), "kind": "services"})
    assert nothing.status_code == 409 and "nothing to undo" in nothing.text


@pytest.mark.exigence("EX-071", "EX-073")
def test_a_file_with_rows_refused_says_why_and_cannot_be_loaded(bpe_client, settings, seeded, tmp_path):
    settled(bpe_client, settings, seeded)
    rows = [make.service("SC901", "One"), make.service("SC901", "Twice"), make.service("SC902", "Moon", availability="#MOON")]
    answer = tried(bpe_client, settings, BPE_LOGIN, "services", make.catalogue(tmp_path / "c.xlsx", rows))
    assert answer.status_code == 200
    assert "Cannot be loaded" in answer.text and "Refused" in answer.text and "To look at" in answer.text
    assert "The code SC901 is already on row 3" in answer.text
    assert 'name="token"' not in answer.text
    assert not list((tmp_path / "loads").glob("pending-*"))


def test_a_wrong_file_is_refused_with_its_reason(bpe_client, settings, seeded, tmp_path):
    settled(bpe_client, settings, seeded)
    register = make.register(tmp_path / "register.xlsx")
    wrong = tried(bpe_client, settings, BPE_LOGIN, "budget", register)
    assert wrong.status_code == 409 and "This is not the budget file" in wrong.text
    named = tried(bpe_client, settings, BPE_LOGIN, "budget", register, name="register.pdf")
    assert named.status_code == 409 and "A file .xlsx or .csv is expected, not .pdf" in named.text
    unknown = tried(bpe_client, settings, BPE_LOGIN, "people", register)
    assert unknown.status_code == 409 and "Unknown kind of file" in unknown.text
    empty = bpe_client.post("/admin/files/try", data={"csrf": csrf_of(settings, BPE_LOGIN), "kind": "budget"})
    assert empty.status_code == 409 and "Choose the file to try" in empty.text
    forged = bpe_client.post(
        "/admin/files/load",
        data={"csrf": csrf_of(settings, BPE_LOGIN), "kind": "budget", "token": "../../etc", "suffix": ".xlsx", "name": "x"},
    )
    assert forged.status_code == 409 and "no longer waiting" in forged.text


def test_data_refusing_the_file_loads_nothing(bpe_client, settings, seeded, tmp_path, data_store):
    settled(bpe_client, settings, seeded)
    answer = tried(bpe_client, settings, BPE_LOGIN, "budget", make.budget(tmp_path / "budget.xlsx"))
    data_store.failing.append("send")
    refused = loaded(bpe_client, settings, BPE_LOGIN, answer.text)
    assert refused.status_code == 409 and "Data Platform did not keep the file" in refused.text
    seeded.commit()
    assert LOADS.count(seeded) == 0


def test_a_reader_does_not_open_business_files(owner_client):
    assert owner_client.get("/admin/files").status_code == 403


def test_data_loading_opens_on_the_business_files(tech_client):
    answer = tech_client.get("/admin/loading", follow_redirects=False)
    assert answer.headers["location"].endswith("/admin/files")
