"""The screens follow the kit UI BNP: no colour written by hand, no component of the kit written again, kit loaded."""

from __future__ import annotations

from pathlib import Path

from bnp_ui import audit, icon

UI = Path(__file__).resolve().parents[2] / "apps" / "ito_production_service_management" / "ito_production_service_management" / "ui_web"


def test_the_screens_follow_the_kit():
    assert [str(f) for f in audit.audit([UI], base=UI)] == []


def test_the_tab_icon_is_the_one_the_kit_draws():
    assert icon.check(Path(__file__).resolve().parents[2]) == []
