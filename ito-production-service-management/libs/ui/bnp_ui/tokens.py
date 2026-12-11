"""Read tokens.css: the groups, and for each token its value and what it is used for.

tokens.css stays the only place where a value is written; this module only reads it, for the reference page and the
audit. Colour maths (luminance, contrast) follow WCAG 2.1.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from bnp_ui import TOKENS_CSS

_GROUP = re.compile(r"/\*\s*@group\s+(?P<title>[^|]+?)\s*\|\s*(?P<text>.*?)\s*\*/")
_TOKEN = re.compile(r"^\s*(?P<name>--[a-z0-9-]+)\s*:\s*(?P<value>.+?);\s*(?:/\*\s*(?P<usage>.*?)\s*\*/)?\s*$")
_VAR = re.compile(r"^var\(\s*(--[a-z0-9-]+)\s*\)$")
_DARK = '[data-theme="dark"]'
_SEASON = re.compile(r'\[data-season="([a-z0-9-]+)"\]\s*\{')
_HEX = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")


@dataclass
class Token:
    name: str
    value: str
    usage: str

    @property
    def is_colour(self) -> bool:
        return bool(_HEX.match(self.value)) or self.value.startswith(("rgb", "linear-gradient("))

    @property
    def rgb(self) -> Optional[Tuple[int, int, int]]:
        return hex_to_rgb(self.value) if _HEX.match(self.value) else None

    @property
    def alias(self) -> Optional[str]:
        """The token this one reads, when its value is var(--x)."""
        found = _VAR.match(self.value.strip())
        return found.group(1) if found else None


@dataclass
class Group:
    title: str
    text: str
    tokens: List[Token] = field(default_factory=list)
    dark: bool = False  # written under [data-theme="dark"]: it redefines tokens of the light groups
    season: str = ""  # written under [data-season="..."] (0.13.0), dark too under [data-theme="dark"][data-season="..."]


def parse(css: str) -> List[Group]:
    """Groups of tokens in the order of the file. A token written before any group is refused: it would be invisible
    on the reference page."""
    groups: List[Group] = []
    dark = False
    season = ""
    for number, line in enumerate(css.splitlines(), start=1):
        if "{" in line and (_DARK in line or _SEASON.search(line)):
            opened = _SEASON.search(line)
            dark, season = _DARK in line, opened.group(1) if opened else ""
        found = _GROUP.search(line)
        if found:
            groups.append(Group(found.group("title").strip(), found.group("text").strip(), dark=dark, season=season))
            continue
        token = _TOKEN.match(line)
        if token:
            if not groups:
                raise ValueError("line %d: token %s is outside any @group" % (number, token.group("name")))
            groups[-1].tokens.append(Token(token.group("name"), token.group("value").strip(), (token.group("usage") or "").strip()))
    return groups


def load(path: Path = TOKENS_CSS) -> List[Group]:
    return parse(path.read_text(encoding="utf-8"))


def by_name(groups: List[Group]) -> Dict[str, Token]:
    """The tokens of the light theme (the page as it opens). The dark group and the seasons only redefine some of them."""
    return {token.name: token for group in groups if not group.dark and not group.season for token in group.tokens}


def dark_values(groups: List[Group]) -> Dict[str, str]:
    return {token.name: token.value for group in groups if group.dark and not group.season for token in group.tokens}


def season_values(groups: List[Group], dark: bool = False) -> Dict[str, Dict[str, str]]:
    """For each season of the Seasonal theme, in the order of the file, the tokens it redefines; dark: on the dark
    background, over those (a season gives its light and its dark values)."""
    seasons: Dict[str, Dict[str, str]] = {}
    for group in groups:
        if group.season and (not group.dark or dark):
            seasons.setdefault(group.season, {}).update({token.name: token.value for token in group.tokens})
    return seasons


def resolve(value: str, names: Dict[str, Token], depth: int = 0) -> str:
    """The value a var(--x) stands for, followed through the roles down to the primitive."""
    found = _VAR.match(value.strip())
    if not found or depth > 10 or found.group(1) not in names:
        return value
    return resolve(names[found.group(1)].value, names, depth + 1)


def hex_to_rgb(value: str) -> Tuple[int, int, int]:
    digits = value.lstrip("#")
    if len(digits) == 3:
        digits = "".join(c * 2 for c in digits)
    return int(digits[0:2], 16), int(digits[2:4], 16), int(digits[4:6], 16)


def luminance(rgb: Tuple[int, int, int]) -> float:
    def channel(c: int) -> float:
        s = c / 255
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = (channel(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: Tuple[int, int, int], b: Tuple[int, int, int]) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def rating(ratio: float) -> str:
    """WCAG level for normal text: AAA from 7, AA from 4.5, 'large' (large text only) from 3."""
    if ratio >= 7:
        return "AAA"
    if ratio >= 4.5:
        return "AA"
    if ratio >= 3:
        return "large"
    return "fail"
