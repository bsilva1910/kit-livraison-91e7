"""The databases a stopped run of the tests left on the server are dropped by the next run (tests/pg.py, 07/12/2026):
on the shared test server of the bank as on the Mac, without touching a run still going."""

from __future__ import annotations

import time

from tests import pg

NOW = 1_800_000_000


def test_only_what_no_run_uses_is_left_over() -> None:
    old = "hct%d_4242_t3" % (NOW - pg.OLD_AFTER - 1)
    recent = "hct%d_4242_template" % (NOW - 60)
    assert pg.left_over(old, NOW, set())
    assert not pg.left_over(recent, NOW, set())  # a run still going, maybe on another machine
    assert pg.left_over("hct12665_carry49", NOW, set())  # a name of before, nobody on it
    assert not pg.left_over("hct12665_carry49", NOW, {"hct12665_carry49"})
    assert not pg.left_over("ito_production_service_management", NOW, set()) and not pg.left_over("hctx_1", NOW, set())


def test_the_next_run_drops_them() -> None:
    old = "hct%d_4242_t1" % (int(time.time()) - pg.OLD_AFTER - 60)
    before = "hct4242_carry1"
    recent = "hct%d_4242_t2" % int(time.time())
    for base in (old, before, recent):
        pg.create(base)
    try:
        dropped = pg.sweep()
        assert old in dropped and before in dropped and recent not in dropped
        assert pg.RUN + "_template" not in dropped  # this run's own databases stay
    finally:
        for base in (old, before, recent):
            pg.drop(base)
