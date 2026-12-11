"""What a page reads once (services/page.py): read once for the page, kept from one page to the next as long as nothing
is written, forgotten as soon as something is."""

from __future__ import annotations

from datetime import date

import pytest

from ito_production_service_management.models import SETTINGS, Setting
from ito_production_service_management.services import page

TODAY = date(2026, 9, 29)


@pytest.fixture(autouse=True)
def nothing_kept(monkeypatch):
    monkeypatch.delenv("PAGE_CACHE", raising=False)
    page.forget()
    yield
    page.forget()


def counting():
    calls: list = []

    def make():
        calls.append(1)
        return len(calls)

    return calls, make


def test_a_session_that_reads_no_page_reads_each_time(seeded):
    calls, make = counting()
    assert page.once(seeded, ("fictive", ()), make) == 1
    assert page.once(seeded, ("fictive", ()), make) == 2
    assert len(calls) == 2


def test_one_page_reads_once_and_forgets_as_soon_as_something_is_written(seeded):
    page.one_page(seeded)
    calls, make = counting()
    assert page.once(seeded, ("fictive", ()), make) == page.once(seeded, ("fictive", ()), make) == 1
    assert page.once(seeded, ("fictive", ("TECHADMIN",)), make) == 2  # another key
    SETTINGS.insert(seeded, Setting(key="some.key", value="1"))
    assert page.once(seeded, ("fictive", ()), make) == 3  # written: read again
    assert len(calls) == 3


def test_what_a_page_read_is_kept_for_the_next_one_until_something_is_written(seeded):
    first, make = counting()
    page.one_page(seeded, "base", TODAY)
    page.once(seeded, ("fictive", ()), make)
    page.once(seeded, ("other", ()), make)  # not among the reads kept between pages
    page.keep(seeded)
    assert page.kept_count() == 1
    seeded.info.clear()
    page.one_page(seeded, "base", TODAY)
    assert page.once(seeded, ("fictive", ()), make) == 1 and len(first) == 2  # kept: not read again
    page.keep(seeded)
    SETTINGS.insert(seeded, Setting(key="some.key", value="1"))  # any write of the server throws it all away
    assert page.kept_count() == 0
    seeded.info.clear()
    page.one_page(seeded, "base", TODAY)
    assert page.once(seeded, ("fictive", ()), make) == 3


def test_a_page_that_failed_or_wrote_keeps_nothing(seeded):
    calls, make = counting()
    page.one_page(seeded, "base", TODAY)
    page.once(seeded, ("fictive", ()), make)
    page.drop(seeded)
    page.keep(seeded)
    assert page.kept_count() == 0
    seeded.info.clear()
    page.one_page(seeded, "base", TODAY)
    page.once(seeded, ("fictive", ()), make)
    SETTINGS.insert(seeded, Setting(key="some.key", value="1"))
    page.keep(seeded)
    assert page.kept_count() == 0


def test_page_cache_0_turns_it_off(seeded, monkeypatch):
    monkeypatch.setenv("PAGE_CACHE", "0")
    assert not page.enabled()
    calls, make = counting()
    page.one_page(seeded, "base", TODAY)
    page.once(seeded, ("fictive", ()), make)
    page.keep(seeded)
    assert page.kept_count() == 0 and page.STAMP not in seeded.info
