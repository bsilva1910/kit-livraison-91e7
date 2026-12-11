"""Data loading > Data Platform (as HC Monitoring, its lot 94): the link with Data, its sources and objects, each file
loaded here. No loader of the business exists yet: the files are loaded by data_platform.loaded with a load of the test."""

from __future__ import annotations

import dataclasses
import json
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Iterator

import pytest

from ito_production_service_management.models import LOADS
from ito_production_service_management.services import data_link, data_platform
from tests.conftest import BPE_LOGIN, TECH, csrf_of, sign_in
from tests.services.test_data_platform import in_place, rows
from tests.web.screens import page, settled

ADDRESS = "/admin/loading/data-platform"
SOURCE = "psm_contracts"
AT = datetime(2026, 9, 29, 9, 0)


def loaded(client, settings, seeded, kind: str = "contracts", name: str = "contracts.xlsx") -> None:
    """A file loaded through Data, once the start of the application has settled (its round writes beside the test)."""
    settled(client, settings, seeded)
    data_platform.loaded(seeded, settings, kind, rows(), file_name=name, by=TECH, at=AT, load=lambda load, given: len(given))
    seeded.commit()


def file_cell(text: str) -> str:
    return text[text.index('aria-label="Each file loaded here') :]


@pytest.mark.exigence("EX-055")
def test_the_technical_administrator_sees_the_link_mapped_and_in_sync(client, settings, seeded, data_store):
    text = page(client, settings, TECH, ADDRESS)
    assert '<span class="badge badge-success">Linked</span>' in text and "accepts the token of the application" in text
    assert all(name in text for name in ("psm_contracts", "psm_services", "psm_budget", "psm_recharges", "psm_entities"))
    assert "No file loaded yet." in text
    loaded(client, settings, seeded)
    text = page(client, settings, TECH, ADDRESS)
    assert '<span class="badge badge-success">Mapped</span>' in text
    files = file_cell(text)
    assert "contracts.xlsx" in files and "Contracts" in files and "In sync" in files and "In Data and in psm_contracts" in files
    assert '<span class="badge badge-success">1 of 1 held by Data</span>' in text
    data_store.unbuilt = 1  # Data has not built the object again yet
    text = page(client, settings, TECH, ADDRESS)
    assert "not built again yet, or its mapping changed in Data" in text and "Linked, to look at" in text
    assert "In Data, 2 row(s) of 3 in psm_contracts" in file_cell(text)
    data_store.held[SOURCE].clear()  # taken out of Data by hand
    text = page(client, settings, TECH, ADDRESS)
    assert "Not linked" in text and "No longer in Data: load 1 of psm_contracts is not in place" in text
    sign_in(client, settings, BPE_LOGIN)
    assert client.get(ADDRESS).status_code == 403
    sign_in(client, settings, TECH)
    moved = client.get("/admin/loading", follow_redirects=False)
    assert moved.status_code in (302, 303, 307) and moved.headers["location"].endswith("/admin/files")
    for gone in (ADDRESS + "/send", ADDRESS + "/data-loaded"):
        assert client.get(gone).status_code in (404, 405)


@pytest.mark.exigence("EX-055")
def test_a_data_that_does_not_answer_or_refuses_is_said(client, settings, seeded, data_store):
    loaded(client, settings, seeded)
    data_store.failing.append("loads")
    text = page(client, settings, TECH, ADDRESS)
    assert "Not linked" in text and "Data Platform does not answer" in text and "Data does not answer: not checked" in text
    data_store.feeds = {
        "psm_services": "psm_services",
        "psm_budget": "psm_budget",
        "psm_recharges": "psm_recharges",
        "psm_entities": "psm_entities",
    }  # the source of the contracts unknown to Data
    text = page(client, settings, TECH, ADDRESS)
    assert (
        "Source psm_contracts is not sent by ito-production-service-management" in text
        and "Not checked: Data did not give the loads of psm_contracts" in text
    )
    data_store.feeds = {}
    text = page(client, settings, TECH, ADDRESS)
    assert "Data answers but refuses the application" in text
    data_store.feeds = {name: name for name in ("psm_contracts", "psm_services", "psm_budget", "psm_recharges", "psm_entities")}
    data_store.failing.append("count")
    text = page(client, settings, TECH, ADDRESS)
    assert "Not read: Data Platform does not answer" in text


@pytest.mark.exigence("EX-055")
def test_a_withdrawal_due_is_tried_again_now(client, settings, seeded, data_store):
    loaded(client, settings, seeded)
    [load] = LOADS.find(seeded, "data_load IS NOT NULL")
    data_platform.undone(seeded, load, AT, TECH)
    seeded.commit()
    text = page(client, settings, TECH, ADDRESS)
    assert "Withdrawals due" in text and "Undone here, still to withdraw from Data" in text and ">Retry now</button>" in text
    data_store.failing.append("withdraw")
    sign_in(client, settings, TECH)
    form = {"csrf": csrf_of(settings, TECH)}
    tried = client.post(ADDRESS + "/withdraw", data=form)
    assert tried.status_code == 200 and "0 load(s) withdrawn from Data, 1 still due." in tried.text
    done = client.post(ADDRESS + "/withdraw", data=form)
    assert "1 load(s) withdrawn from Data, 0 still due." in done.text and in_place(data_store, SOURCE) == []
    assert "No file loaded yet." in done.text and ">Retry now</button>" not in done.text
    audit = page(client, settings, TECH, "/admin/audit?topic=database")
    assert "tried again to withdraw from Data Platform" in audit and "1 withdrawn, 0 still due" in audit
    assert client.post(ADDRESS + "/withdraw", data={"csrf": "wrong"}).status_code in (400, 403)


@pytest.mark.exigence("EX-055", "EX-056")
def test_without_data_the_page_says_no_file_is_loaded(client, settings, seeded, data_store):
    loaded(client, settings, seeded)
    data_platform.use(None)  # a workstation without DATA_URL: refused there too (lot 96)
    text = page(client, settings, TECH, ADDRESS)
    assert "Data Platform is not set (DATA_URL, DATA_TOKEN): no file is loaded until it is." in text
    assert "Not set (DATA_URL empty)" in text and "Not in Data: Data Platform is not set" in file_cell(text)


def test_data_not_set_outside_a_workstation(seeded, settings):
    data_platform.use(None)
    found = data_link.link(seeded, dataclasses.replace(settings, env="UAT", data_url=""))
    assert found.state == data_link.FAIL and "Data Platform is not set" in found.said and not found.connected
    assert [s.label for s in found.sources] == ["Contracts", "Services", "Budget", "Recharges", "Entities"]
    assert data_link.worst() == data_link.NONE and data_link.worst(data_link.OK, data_link.WARN) == data_link.WARN


def test_the_kinds_loaded_are_those_of_the_files_not_undone(seeded, settings):
    assert data_link.loaded_kinds(seeded) == set()
    for kind in ("contracts", "budget"):
        data_platform.loaded(seeded, settings, kind, rows(), file_name=kind + ".xlsx", by=TECH, at=AT, load=lambda load, given: None)
    assert data_link.loaded_kinds(seeded) == {"contracts", "budget"}
    data_platform.undone(seeded, LOADS.first(seeded, "kind = %s", ["budget"]), AT, TECH)
    assert data_link.loaded_kinds(seeded) == {"contracts"}


# ---------------------------------------------------------------- the calls of the page, against a server of the test


class _Data(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/health/info":
            self._json(200, {"app": "bnp-data", "version": "0.46.0"})
        elif self.path.startswith("/gone/"):  # where a gateway sends what it redirects
            self._json(404, {"error": "Not found"})
        elif "Bearer moved" in self.headers.get("Authorization", "") and "/sources/" in self.path:
            self.send_response(302)
            self.send_header("Location", "/gone" + self.path)
            self.end_headers()
        elif self.path == "/api/v1/objects" and "Bearer good" in self.headers.get("Authorization", ""):
            self._json(200, {"application": "ito-production-service-management", "objects": []})
        elif "Bearer good" not in self.headers.get("Authorization", ""):
            self._json(401, {"error": "unknown token"})
        elif "/objects/" in self.path:
            self._json(200, {"total": 7})
        elif self.path.endswith("/plain"):
            self.send_response(500)
            self.end_headers()
        else:
            self._json(200, {"loads": [{"load": 3, "status": "loaded", "rows": 7, "origin": "x", "in_place": True}]})

    def _json(self, status: int, body: Any) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args: Any) -> None:
        """Quiet."""


@pytest.fixture()
def data_server() -> Iterator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Data)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield "http://127.0.0.1:%d" % server.server_address[1]
    server.shutdown()
    server.server_close()


def test_the_page_asks_data_once_and_quickly(seeded, settings, data_server):
    from bnp_data.client import DataUnavailable

    data_platform.use(None)
    good = dataclasses.replace(settings, data_url=data_server, data_token="good")
    found = data_link.link(seeded, good)
    assert found.state == data_link.OK and found.connected and found.ms is not None
    assert [(s.loads, s.rows, s.object_rows, s.object_state) for s in found.sources] == [(1, 7, 7, "ok")] * 5
    refused = data_link.link(seeded, dataclasses.replace(good, data_token="bad"))
    assert refused.state == data_link.FAIL and "Data refused: 401 unknown token" in refused.said
    with pytest.raises(DataUnavailable, match="500"):
        data_link._call("GET", data_server + "/plain", "good")
    with pytest.raises(DataUnavailable, match="http or https"):
        data_link._call("GET", "ftp://somewhere", "good")
    with pytest.raises(DataUnavailable, match="did not answer"):
        data_link._call("GET", "http://127.0.0.1:9/", "good")
    data_link._no_wait(1.0)
    assert found.data_version == "bnp-data 0.46.0" and found.data_app == "ito-production-service-management" and not found.redirected


@pytest.mark.exigence("EX-055")
def test_the_page_says_what_this_server_reaches(client, settings, seeded, data_server, monkeypatch):
    """30/11/2026: Data 0.46 answers a browser, the server of the application reads a 404: the page says where it ended."""
    data_platform.use(None)
    moved = dataclasses.replace(settings, data_url=data_server, data_token="moved")
    found = data_link.link(seeded, moved)
    assert found.state == data_link.FAIL and "reaches bnp-data 0.46.0" in found.said and "after a redirection" in found.said
    assert found.redirected[0].final.endswith("/gone/api/v1/sources/psm_contracts/loads")
    assert "Its token (/api/v1/objects): Data refused: 401" in found.probe_said
    monkeypatch.setattr("ito_production_service_management.ui_web.deps.settings_of", lambda request: moved)
    text = page(client, settings, TECH, ADDRESS)
    assert "Reached from this server" in text and "redirected to" in text and "bnp-data 0.46.0" in text
    nowhere = data_link.link(seeded, dataclasses.replace(settings, data_url="http://127.0.0.1:9", data_token="x"))
    assert "Its card (/health/info): Data did not answer" in nowhere.probe_said and nowhere.hops[0].status == 0
    assert data_link._shown("https://u:p@data.example/api/v1/objects/x/count?where=a") == "https://data.example/api/v1/objects/x/count"
