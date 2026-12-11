"""What the application tidies on its own, once an hour (app.py): the files tried and never validated, and the files
checked on Data (lot 23) after 90 days.

A file of Data loading (routes/admin.py) is tried first and kept in the data folder, under pending-..., until the
person validates or cancels. Somebody who closes the browser instead leaves the file there, with the data in it: it
is swept away after a day (as in GovCo).
"""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import List, Optional

from ito_production_service_management.settings import Settings

LOG = logging.getLogger("ito_production_service_management.housekeeping")

LOADS = "loads"  # <data>/loads/pending-<kind>-<token>, Data loading and Data copy
PENDING = "pending-"
PENDING_SECONDS = 24 * 3600  # a file tried and left waiting longer than this is removed
RUN = "run-"  # <data>/loads/run-<id>.xlsx: a file checked on Data (runs.py), its rows in error read again from it
RUN_SECONDS = 90 * 24 * 3600  # kept 90 days (consigne du 30/10/2026); its report stays for good


def sweep_pending(settings: Settings, now: Optional[float] = None) -> List[Path]:
    """Removes the files left waiting for more than a day, and the files checked on Data for more than 90 days; says
    which ones."""
    moment = time.time() if now is None else now
    gone: List[Path] = []
    for folder in (LOADS,):
        place = Path(settings.data_dir) / folder
        if not place.is_dir():
            continue
        for prefix, seconds in ((PENDING, PENDING_SECONDS), (RUN, RUN_SECONDS)):
            for waiting in sorted(place.glob(prefix + "*")):
                if not waiting.is_file() or moment - waiting.stat().st_mtime <= seconds:
                    continue
                waiting.unlink()
                gone.append(waiting)
    if gone:
        LOG.info("Files left waiting removed: %s", ", ".join(p.name for p in gone))
    return gone
