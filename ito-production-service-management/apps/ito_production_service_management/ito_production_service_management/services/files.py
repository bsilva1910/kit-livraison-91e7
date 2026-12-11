"""Reading the files of the business (lot 2, 10/12/2026): an Excel workbook, or the CSV export of one of its sheets.

The three files are read by the position of their columns, never by their titles: the register of the contracts repeats
the same titles in its blocks, and the titles that name internal tools of the bank stay out of this code (the formats are
in docs/format-*.md). A few titles that name nothing internal are checked, to refuse a file that is not the one expected.

A cell is first made plain (a text stripped, a whole number, a date as YYYY-MM-DD): what is sent to Data Platform and
what is read back from it are then the same thing, read by the same rules (services/business.py).
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

Grid = List[List[Any]]
BROKEN = ("#REF!", "#N/A", "#VALUE!", "#DIV/0!", "#NAME?", "#NULL!", "#NUM!")
EMPTY = ("", "N/A", "NA", "-")
SPACES = re.compile(r"[\s  ]+")
FIRST_DAY = date(1901, 1, 1)  # before it, a date is an empty cell of Excel (00/01/1900) or a slip


class FileError(Exception):
    """The file cannot be read as the one expected: nothing is loaded, the message says why."""


@dataclass(frozen=True)
class Note:
    """What reading said of a row: refused (nothing of the file is loaded until it is put right) or flagged (loaded)."""

    sheet: str
    row_no: int
    level: str
    text: str


REFUSED, FLAGGED = "refused", "flagged"


# ---------------------------------------------------------------- the workbook


def workbook(path: Path) -> Dict[str, Grid]:
    """Every sheet of the file, its cells as found: an .xlsx (the values Excel computed, not the formulas), or a .csv
    (one sheet with no name, ';' or ',' as Excel writes it, in UTF-8 or the encoding of Windows)."""
    suffix = path.suffix.lower()
    if suffix in (".xlsx", ".xlsm"):
        return _excel(path)
    if suffix in (".csv", ".txt"):
        return {"": _csv(path.read_bytes())}
    raise FileError("A file .xlsx or .csv is expected, not %s." % (suffix or "a file without extension"))


def _excel(path: Path) -> Dict[str, Grid]:
    from openpyxl import load_workbook

    try:
        book = load_workbook(path, read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001  any file openpyxl cannot open is refused, its reason said
        raise FileError("This file cannot be read as an Excel workbook (%s)." % (str(exc) or type(exc).__name__)) from exc
    try:
        return {sheet.title: [list(row) for row in sheet.iter_rows(values_only=True)] for sheet in book.worksheets}
    finally:
        book.close()


def _csv(raw: bytes) -> Grid:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    first = text.split("\n", 1)[0]
    delimiter = ";" if first.count(";") >= first.count(",") else ","
    # the long texts of the catalogue hold line breaks and ';' between quotes: the reader of csv keeps them in their cell
    return [list(row) for row in csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)]


def sheet_named(book: Dict[str, Grid], wanted: str) -> Tuple[str, Grid]:
    """The sheet of that name (case and spaces ignored); a CSV is its only sheet."""
    if list(book) == [""]:
        return "", book[""]
    for name, grid in book.items():
        if _plain_title(name) == _plain_title(wanted):
            return name, grid
    raise FileError("The workbook has no sheet %s (it has: %s)." % (wanted, ", ".join(book) or "none"))


def header_row(grid: Grid, checks: Dict[int, str], within: int = 10) -> Optional[int]:
    """The index of the row of titles: the first of the top rows whose columns hold the titles checked (their position,
    the beginning of their text, case ignored); None when there is none."""
    for index, row in enumerate(grid[:within]):
        if all(_plain_title(cell(row, at)).startswith(_plain_title(title)) for at, title in checks.items()):
            return index
    return None


def cell(row: Sequence[Any], at: int) -> Any:
    return row[at] if at < len(row) else None


def _plain_title(value: Any) -> str:
    return SPACES.sub(" ", str(value or "")).strip().lower()


def column_letter(at: int) -> str:
    """The letter of a column of Excel from its position (0: A, 26: AA)."""
    letters = ""
    at += 1
    while at:
        at, rest = divmod(at - 1, 26)
        letters = chr(65 + rest) + letters
    return letters


# ---------------------------------------------------------------- a cell made plain, then read


def plain(value: Any) -> Any:
    """A cell as Data keeps it: a date as YYYY-MM-DD, a whole float as a whole number, a text stripped, nothing as ''."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, bool):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, (int, float)):
        return value
    return str(value).strip()


def blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and value.strip() == "")


def text(value: Any) -> str:
    """A cell as text: '' for nothing or N/A, the text of a number without a useless .0."""
    if blank(value):
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    said = str(value).strip()
    return "" if said.upper() in EMPTY else said


def broken(value: Any) -> bool:
    return isinstance(value, str) and value.strip().upper() in BROKEN


DAY = re.compile(r"^(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})$")
ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?:[ T].*)?$")


def day(value: Any) -> Tuple[Optional[date], bool]:
    """A date and whether the cell held something that is not one (a text, 00/01/1900): (None, True) then."""
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        return (value, False) if value >= FIRST_DAY else (None, True)
    said = text(value)
    if not said:
        return None, False
    found = ISO.match(said)
    if found:
        year, month, dd = (int(part) for part in found.groups())
    else:
        found = DAY.match(said)
        if not found:
            return None, True
        dd, month, year = (int(part) for part in found.groups())
        if year < 100:
            year += 2000
    try:
        read = date(year, month, dd)
    except ValueError:
        return None, True
    return (read, False) if read >= FIRST_DAY else (None, True)


def number(value: Any) -> Tuple[Optional[float], bool]:
    """A number written the French way or the English way (1 227 €, 1.227,50, 26%), and whether the cell held something
    that is not one (#REF!, a word): (None, True) then. A percentage is given as a share (26% -> 0.26)."""
    if isinstance(value, bool):
        return None, True
    if isinstance(value, (int, float)):
        return float(value), False
    said = text(value)
    if not said:
        return None, False
    share = said.endswith("%")
    said = SPACES.sub("", said.replace("€", "").replace("EUR", "").rstrip("%"))
    negative = said.startswith("(") and said.endswith(")")
    said = said.strip("()")
    if "," in said and "." in said:
        said = said.replace(".", "").replace(",", ".") if said.rfind(",") > said.rfind(".") else said.replace(",", "")
    elif "," in said:
        said = said.replace(",", ".")
    try:
        read = float(said)
    except ValueError:
        return None, True
    read = -read if negative else read
    return (read / 100 if share else read), False


def share(value: Any) -> Tuple[Optional[float], bool]:
    """A percentage as a share: 26% or 0.26 -> 0.26; a bare number above 1 is read as a percentage (26 -> 0.26)."""
    read, bad = number(value)
    if read is None or bad:
        return read, bad
    if isinstance(value, str) and value.strip().endswith("%"):
        return read, False
    return (read / 100 if read > 1 else read), False


YES = ("yes", "y", "oui", "true", "1", "x")
NO = ("no", "n", "non", "false", "0")


def yes_no(value: Any) -> Tuple[Optional[bool], bool]:
    """Yes or no, and whether the cell held something else: (None, True) then."""
    if isinstance(value, bool):
        return value, False
    said = text(value).lower()
    if not said:
        return None, False
    if said in YES:
        return True, False
    if said in NO:
        return False, False
    return None, True


SERVICE_CODE = re.compile(r"^\s*(SC\d{3}(?:-[A-Z0-9]{1,3})?)\b(?:\s*[-:]\s*|\s+|$)", re.IGNORECASE)


def service_code(value: Any) -> Tuple[str, str]:
    """The code at the head of a service written « SCnnn - Name » or « SCnnn-X - Name - Sub-name », and the rest: ('', the
    text) for an old name without a code."""
    said = text(value)
    found = SERVICE_CODE.match(said)
    if not found:
        return "", said
    return found.group(1).upper(), said[found.end() :].strip()


# ---------------------------------------------------------------- what a file gives


Row = Tuple[int, Dict[str, Any]]  # a row of a file: its number there (as Excel numbers it), its cells by name


@dataclass(frozen=True)
class Known:
    """What a file is checked against: the codes of the services of the catalogue and the Regent codes of the entities
    loaded (None: nothing loaded yet, not checked)."""

    services: Optional[frozenset[str]] = None
    entities: Optional[frozenset[str]] = None
    referential: bool = False  # lot 10: the entities come from the entity referential, not from a legend

    @property
    def where(self) -> str:
        return "the entity referential" if self.referential else "the legend of the entities"


@dataclass
class Parsed:
    """A file read: what reading said, how many of each thing it holds, and how to write them for a load."""

    notes: List[Note]
    counts: Dict[str, int]
    write: Any  # (work, load_id) -> None

    @property
    def refused(self) -> List[Note]:
        return [n for n in self.notes if n.level == REFUSED]

    @property
    def flagged(self) -> List[Note]:
        return [n for n in self.notes if n.level == FLAGGED]


def cells_of(row: Sequence[Any], names: Sequence[str]) -> Dict[str, Any]:
    """The cells of a row of the file by their names (position i: names[i]), made plain; a name '' is not read."""
    return {name: plain(cell(row, at)) for at, name in enumerate(names) if name}


def empty_row(row: Sequence[Any]) -> bool:
    return all(blank(value) for value in row)
