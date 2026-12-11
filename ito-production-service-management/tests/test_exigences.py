"""The list of requirements (docs/exigences.md) and the tests that prove them stay consistent.

IA Project Hub reads both to show how far the implementation has come: a requirement is ticked once a test carries its
number (every delivery passes all the tests), then validated by hand in the Suivi column, or cancelled there.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List

ROOT = Path(__file__).resolve().parents[1]
ROW = re.compile(r"^\| (EX-\d{3}) \|(.*)\|$")
TAG = re.compile(r"mark\.exigence\(([^)]*)\)")
DAY = r"\d{2}/\d{2}/\d{4}"
ORIGIN = re.compile(r"^(prototype|prototype, mise à jour du %s|ajoutée le %s par .+)$" % (DAY, DAY))
FOLLOW = re.compile(r"^(|validée le %s par .+|annulée le %s par .+ : .+)$" % (DAY, DAY))
READ = re.compile(r"^Prototype relu : [A-Za-z0-9._-]+@[0-9a-f]{7,40}(?::\S+)? le %s$" % DAY, re.M)


def requirements() -> Dict[str, List[str]]:
    rows: Dict[str, List[str]] = {}
    for line in (ROOT / "docs" / "exigences.md").read_text(encoding="utf-8").splitlines():
        found = ROW.match(line)
        if found:
            assert found.group(1) not in rows, "%s appears twice" % found.group(1)
            rows[found.group(1)] = [cell.strip() for cell in found.group(2).split("|")]
    return rows


def tagged() -> Dict[str, List[str]]:
    """Requirement number -> the test files that declare proving it."""
    proofs: Dict[str, List[str]] = {}
    for path in sorted((ROOT / "tests").rglob("test_*.py")):
        for call in TAG.findall(path.read_text(encoding="utf-8")):
            for number in re.findall(r"EX-\d{3}", call):
                proofs.setdefault(number, []).append(path.name)
    return proofs


def test_the_list_is_numbered_without_gaps_and_every_row_is_whole() -> None:
    """A requirement added later takes the next number but is filed under its persona: the order of the file is free,
    the numbers are not (none reused, none removed: a cancelled one stays, struck out)."""
    rows = requirements()
    assert sorted(rows) == ["EX-%03d" % n for n in range(1, len(rows) + 1)]
    for number, cells in rows.items():
        assert len(cells) == 6 and all(cells[:5]), number  # en tant que, je veux, pour, écran, origine, suivi
        assert ORIGIN.match(cells[4]), "%s: Origine is 'prototype', 'prototype, mise à jour du ...' or 'ajoutée le ... par ...'" % number
        assert FOLLOW.match(cells[5]), "%s: Suivi is empty, 'validée le ... par ...' or 'annulée le ... par ... : raison'" % number


def test_the_list_says_which_state_of_the_prototype_it_was_read_from() -> None:
    """caravelio/tools/exigences-proto.py starts from this line to tell what changed in the prototype since."""
    assert READ.search((ROOT / "docs" / "exigences.md").read_text(encoding="utf-8"))


def test_every_tag_names_a_requirement_of_the_list() -> None:
    unknown = set(tagged()) - set(requirements())
    assert not unknown, "tests tagged with a number absent from docs/exigences.md: %s" % sorted(unknown)
