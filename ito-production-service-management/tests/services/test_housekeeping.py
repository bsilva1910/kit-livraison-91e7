"""The files tried and never validated are swept after a day (as in GovCo)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from ito_production_service_management.services import housekeeping


def _drop(folder: Path, name: str, age: int, now: float) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_bytes(b"x")
    os.utime(path, (now - age, now - age))
    return path


@pytest.mark.exigence("EX-035")
def test_old_pending_files_go_and_the_rest_stays(settings, tmp_path):
    now = 1_800_000_000.0
    data = Path(settings.data_dir)
    old_copy = _drop(data / housekeeping.LOADS, "pending-copy-0123456789abcdef", 2 * 86400, now)
    old_load = _drop(data / housekeeping.LOADS, "pending-file-0123456789abcdef", 90000, now)
    fresh = _drop(data / housekeeping.LOADS, "pending-file-fedcba9876543210", 3600, now)
    loaded = _drop(data / housekeeping.LOADS, "20261015-copy-01234567.json.gz", 10 * 86400, now)
    gone = housekeeping.sweep_pending(settings, now=now)
    assert gone == [old_copy, old_load]
    assert not old_copy.exists() and not old_load.exists()
    assert fresh.exists() and loaded.exists()


def test_nothing_to_sweep_without_the_folders(settings):
    assert housekeeping.sweep_pending(settings) == []
