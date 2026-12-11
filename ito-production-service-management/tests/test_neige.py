"""Snow on demand (kit 0.21.0, door 4 of the advent calendar): the two words, on every screen. The fall itself is tried
in a real browser by hand, as in the kit."""

from __future__ import annotations

from pathlib import Path

import bnp_ui
import pytest

import ito_production_service_management

TEMPLATES = Path(ito_production_service_management.__file__).parent / "ui_web" / "templates"


@pytest.mark.exigence("EX-012")
def test_both_words_let_snow_fall_above_windows_and_full_screen():
    theme = (bnp_ui.STATIC_DIR / "theme.js").read_text(encoding="utf-8")
    assert 'WORDS = ["neige", "snow"]' in theme and 'canvas.setAttribute("popover", "manual")' in theme


@pytest.mark.exigence("EX-012")
def test_every_whole_page_of_the_application_loads_the_script():
    whole = [path for path in TEMPLATES.rglob("*.html") if "<html" in path.read_text(encoding="utf-8")]
    assert whole
    for path in whole:
        assert "/static/ui/theme.js" in path.read_text(encoding="utf-8"), path.name
