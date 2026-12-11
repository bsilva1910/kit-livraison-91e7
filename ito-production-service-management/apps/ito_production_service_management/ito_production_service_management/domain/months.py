"""Months: a month is (year, month); a key year * 100 + month orders them."""

from __future__ import annotations

from typing import List, Tuple

NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
LONG = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
MONTHS = list(range(1, 13))


def key(year: int, month: int) -> int:
    return year * 100 + month


def at(year: int, index: int) -> int:
    """The key of a month counted from January of the year: 13 is January of the next year (a period of the budget file
    that goes beyond the year, lot 22)."""
    return key(year + (index - 1) // 12, (index - 1) % 12 + 1)


def split(value: int) -> Tuple[int, int]:
    return value // 100, value % 100


def label(year: int, month: int) -> str:
    return "%s %d" % (NAMES[month - 1], year)


def long_label(year: int, month: int) -> str:
    return "%s %d" % (LONG[month - 1], year)


def following(year: int, month: int) -> Tuple[int, int]:
    return (year + 1, 1) if month == 12 else (year, month + 1)


def previous(year: int, month: int) -> Tuple[int, int]:
    return (year - 1, 12) if month == 1 else (year, month - 1)


def remaining(month: int) -> List[int]:
    """The months of the year after this one."""
    return list(range(month + 1, 13))


def fte(value: float) -> str:
    """0, 1, 0.5, -1: as short as possible, never -0."""
    if abs(value) < 0.005:
        return "0"
    text = ("%.2f" % value).rstrip("0").rstrip(".")
    return text


def signed(value: float) -> str:
    text = fte(value)
    return "+" + text if value > 0.005 else text


MINUS = "\u2212"  # the true minus sign of a figure in a grid of the kit


def figure(value: float) -> str:
    """A figure of a grid (design review of 13/10/2026): one decimal, two when the value needs them (0.25), never -0.0,
    the true minus sign, so that the figures of a column line up."""
    if abs(value) < 0.005:
        return "0.0"
    text = "%.2f" % value
    if text.endswith("0"):
        text = text[:-1]
    return text.replace("-", MINUS)


def delta(value: float) -> str:
    """A gap: its sign always written (+1.0, \u22121.0)."""
    return ("+" if value > 0 else MINUS) + figure(abs(value))
