"""The amounts and the volumes of the screens Contracts and Budget (lot 3): euros without cents, the thousands
separated, the true minus sign, so that the figures of a column line up."""

from __future__ import annotations

from typing import Optional

from ito_production_service_management.domain.months import MINUS


def amount(value: Optional[float]) -> str:
    """An amount in euros, rounded to the euro: 1,234,567 or −250; a dash when there is none."""
    if value is None:
        return "–"
    rounded = round(value)
    text = f"{abs(rounded):,}"
    return MINUS + text if rounded < 0 else text


def gap(value: Optional[float]) -> str:
    """A difference of amounts, its sign always written (+1,200, −300, 0)."""
    if value is None:
        return "–"
    rounded = round(value)
    return amount(value) if rounded == 0 else ("+" if rounded > 0 else "") + amount(value)


def volume(value: Optional[float]) -> str:
    """A volume: whole when it is (12), two decimals at most otherwise (0.5, 2.25); a dash when it means nothing."""
    if value is None:
        return "–"
    if abs(value - round(value)) < 0.005:
        return amount(value)
    text = ("%.2f" % abs(value)).rstrip("0")
    whole, part = text.split(".")
    return (MINUS if value < 0 else "") + f"{int(whole):,}" + "." + part


def change(value: Optional[float]) -> str:
    """A change in percent, one decimal, its sign written (+4.2 %); a dash when there was nothing before."""
    if value is None:
        return "–"
    text = "%.1f" % abs(value * 100)
    if text == "0.0":
        return "0.0 %"
    return ("+" if value > 0 else MINUS) + text + " %"
