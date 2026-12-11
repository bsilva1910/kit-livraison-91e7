"""Lot 89: the time of each answer in Server-Timing, counted for that request alone (ui_web/timing.py, EX-051)."""

from __future__ import annotations

import re
import threading

import pytest

from bnp_shared import queries
from tests.conftest import BPE_LOGIN, sign_in
from tests.web.screens import settled

TIMING = re.compile(r'^app;dur=(\d+\.\d);desc="Server", db;dur=(\d+\.\d);desc="(\d+) statements"$')


@pytest.mark.exigence("EX-051")
def test_each_answer_says_the_time_of_the_server_and_of_the_base(client, settings, seeded) -> None:
    settled(client, settings, seeded)  # a first opening and the check of the journal of the start: not counted
    sign_in(client, settings, BPE_LOGIN)
    with queries.counted() as count:
        answer = client.get("/contracts")
    found = TIMING.match(answer.headers["Server-Timing"])
    assert found, answer.headers["Server-Timing"]
    server, base, statements = float(found.group(1)), float(found.group(2)), int(found.group(3))
    assert statements == count.total > 0 and 0 < base <= server
    health = TIMING.match(client.get("/health").headers["Server-Timing"])
    assert health and int(health.group(3)) < statements


def test_two_requests_at_the_same_time_count_their_own_statements(client, settings, seeded, monkeypatch) -> None:
    """Each answer counts its own statements, never those of a page served at the same time (a sum would show)."""
    monkeypatch.setenv("PAGE_CACHE", "0")  # every opening reads the same: what one page keeps does not lighten the other
    settled(client, settings, seeded)  # the check of the journal of the start: not one of the two pages
    sign_in(client, settings, BPE_LOGIN)
    alone = {}
    for address in ("/contracts", "/admin/people"):
        client.get(address)
        alone[address] = int(TIMING.match(client.get(address).headers["Server-Timing"]).group(3))
    together, ready = {}, threading.Barrier(2)

    def get(address: str) -> None:
        ready.wait()
        together[address] = int(TIMING.match(client.get(address).headers["Server-Timing"]).group(3))

    for _ in range(2):  # the first pair opens the second connection of the pool, which then is checked as the first one
        threads = [threading.Thread(target=get, args=(a,)) for a in alone]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    assert together == alone
