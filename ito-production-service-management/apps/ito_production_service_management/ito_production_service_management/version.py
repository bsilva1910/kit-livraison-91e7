"""Which delivery is running: the state written by the delivery script on the workstation, otherwise the last
delivery recorded on the development machine. Shown in the footer, so that every screenshot says what it shows."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parents[3]


def delivery_label(root: Optional[Path] = None) -> str:
    base = root or ROOT
    state = base / ".iaprojecthub" / "state.json"
    if not state.is_file():
        state = base / ".caravelio" / "state.json"  # workstation installed before 25/09/2026, until its next update
    try:
        saved = json.loads(state.read_text(encoding="utf-8-sig"))
        return "Delivery %s (%s)" % (saved["delivery"], saved.get("date", ""))
    except OSError, ValueError, KeyError, TypeError:
        pass
    recorded = sorted((base / "tools" / "delivery" / "history").glob("[0-9][0-9][0-9][0-9].json"))
    if recorded:
        return "Development, after delivery %d" % int(recorded[-1].stem)
    return "Development"
