"""An Excel workbook read as a stream (0.9.0, 20/11/2026, Bruno: "charger tout type de set de données, même des choses
assez volumineuses"), with the standard library only: the archive (zipfile) and its XML read as it comes (expat).

Why not openpyxl, which read the files until then: it builds every row as wide as the sheet says it is, so a format left
in the last column (XFD) made 16 384 cells of each line (a file of 0.3 MB and 2 000 lines: 49 s and 353 MB to read),
and it goes cell by cell through objects of its own (200 000 lines of 30 columns: 19 s, here 6 s). Here only the cells
that hold a value are read, a line stops at its last value, and the lines are given one at a time: nothing is kept but
the texts of the workbook (sharedStrings.xml), as Excel stores them.

A value comes out as openpyxl gave it (tests/test_xlsx.py compares them): a number as an int or a float, a cell
formatted as a date as a datetime (a time when it has no day, a timedelta for a duration format), a text, a boolean,
the result of a formula, never the formula. openpyxl still writes the extracts (common.write_rows)."""

from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import IO, Any, Callable, Dict, Iterator, List, Optional, Set, Tuple
from xml.parsers import expat

CHUNK = 256 * 1024
WORKBOOK = "xl/workbook.xml"
WINDOWS_EPOCH, MAC_EPOCH = datetime(1899, 12, 30), datetime(1904, 1, 1)
BUILTIN_DATES = {
    14: "mm-dd-yy",
    15: "d-mmm-yy",
    16: "d-mmm",
    17: "mmm-yy",
    18: "h:mm AM/PM",
    19: "h:mm:ss AM/PM",
    20: "h:mm",
    21: "h:mm:ss",
    22: "m/d/yy h:mm",
    45: "mm:ss",
    46: "[h]:mm:ss",
    47: "mmss.0",
}
# What a number format shows a date with, as openpyxl reads it: a d, m, h, y or s left once the texts in quotes and the
# brackets (a colour, a locale) are taken out; [h], [mm] or [ss] make it a duration.
_STRIP = re.compile(r'".*?"|\[(?!hh?\]|mm?\]|ss?\])[^\]]*\]')
_DATE = re.compile(r"(?<![_\\])[dmhysDMHYS]")
_DURATION = re.compile(r"\[hh?\](:mm(:ss(\.0*)?)?)?|\[mm?\](:ss(\.0*)?)?|\[ss?\](\.0*)?", re.IGNORECASE)
_ISO = re.compile(r"^(?:(\d{4})-(\d{2})-(\d{2}))?T?(?:(\d{2}):(\d{2})(?::(\d{2})(\.\d+)?)?)?Z?$")
Line = Tuple[int, List[Any]]  # the number of the line as Excel shows it, its values up to the last one


class Unreadable(ValueError):
    """The file is an archive but not a workbook that can be read (a part missing, XML cut short)."""


def is_date_format(code: str) -> bool:
    return _DATE.search(_STRIP.sub("", code.split(";")[0])) is not None


def is_duration_format(code: str) -> bool:
    return _DURATION.search(code.split(";")[0]) is not None


def from_serial(value: float, epoch: datetime, duration: bool) -> Any:
    """The date of an Excel serial number: a time when it has no day, a duration for a duration format."""
    if duration:
        span = timedelta(days=value)
        if span.microseconds:  # to the millisecond
            span = timedelta(seconds=span.total_seconds() // 1, microseconds=round(span.microseconds, -3))
        return span
    day, fraction = divmod(value, 1)
    rest = timedelta(milliseconds=round(fraction * 86400 * 1000))
    if 0 <= value < 1 and rest.days == 0:
        minutes, seconds = divmod(rest.seconds, 60)
        hours, minutes = divmod(minutes, 60)
        return time(hours, minutes, seconds, rest.microseconds)
    if 0 < value < 60 and epoch == WINDOWS_EPOCH:  # the 29/02/1900 Excel believes in
        day += 1
    return epoch + timedelta(days=day) + rest


def from_iso(text: str) -> Any:
    """A date cell written as ISO 8601 (the strict format of Excel): a date, a time or both; the text when neither."""
    found = _ISO.match(text)
    if not found or not any(found.groups()):
        return text
    year, month, day, hour, minute, second, fraction = found.groups()
    micro = int(float(fraction) * 1_000_000) if fraction else 0
    if year is None:
        return time(int(hour), int(minute), int(second or 0), micro)
    if hour is None:
        return date(int(year), int(month), int(day))
    return datetime(int(year), int(month), int(day), int(hour), int(minute), int(second or 0), micro)


def _local(name: str) -> str:
    return name.rpartition(":")[2] if ":" in name else name  # some writers prefix every element (x:row)


def _parse(
    stream: IO[bytes],
    start: Callable[[str, Dict[str, str]], None],
    end: Optional[Callable[[str], None]] = None,
    chars: Optional[Callable[[str], None]] = None,
) -> Iterator[None]:
    """The XML of a part read by pieces: gives the hand back after each piece, so that what was met can be given on."""
    parser = expat.ParserCreate()
    parser.buffer_text = True
    parser.StartElementHandler = start
    if end is not None:
        parser.EndElementHandler = end
    if chars is not None:
        parser.CharacterDataHandler = chars
    try:
        while True:
            piece = stream.read(CHUNK)
            if not piece:
                parser.Parse(b"", True)
                return
            parser.Parse(piece, False)
            yield
    except expat.ExpatError as exc:
        raise Unreadable("The workbook cannot be read: its content is not what Excel writes (%s)." % exc) from exc


@dataclass(frozen=True)
class Sheet:
    name: str
    part: str  # its file in the archive
    hidden: bool = False


class Workbook:
    """A workbook opened for reading: its sheets, and the lines of one of them as they come. To close (or with)."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._zip = zipfile.ZipFile(path)
        try:
            self._parts = set(self._zip.namelist())
            self.epoch = WINDOWS_EPOCH
            self.sheets = self._sheets()
            self._strings: Optional[List[str]] = None
            self._styles: Optional[Tuple[Set[int], Set[int]]] = None
        except BaseException:
            self._zip.close()
            raise

    def __enter__(self) -> Workbook:
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.close()

    def close(self) -> None:
        self._zip.close()

    def _open(self, part: str) -> IO[bytes]:
        if part not in self._parts:
            raise Unreadable("%s is not an Excel workbook that can be read (%s is missing)." % (self.path.name, part))
        return self._zip.open(part)

    def _read(
        self,
        part: str,
        start: Callable[[str, Dict[str, str]], None],
        end: Optional[Callable[[str], None]] = None,
        chars: Optional[Callable[[str], None]] = None,
    ) -> None:
        with self._open(part) as stream:
            for _piece in _parse(stream, start, end, chars):
                pass

    # ------------------------------------------------------------------ the sheets

    def _sheets(self) -> List[Sheet]:
        declared: List[Tuple[str, str, bool]] = []
        targets: Dict[str, str] = {}

        def in_book(name: str, attrs: Dict[str, str]) -> None:
            name = _local(name)
            if name == "sheet":
                link = next((v for k, v in attrs.items() if _local(k) == "id" and k != "sheetId"), "")
                declared.append((attrs.get("name", ""), link, attrs.get("state", "visible") != "visible"))
            elif name == "workbookPr" and attrs.get("date1904") in ("1", "true"):
                self.epoch = MAC_EPOCH

        def in_links(name: str, attrs: Dict[str, str]) -> None:
            if _local(name) == "Relationship" and str(attrs.get("Type", "")).endswith("/worksheet"):
                target = attrs.get("Target", "")
                targets[attrs.get("Id", "")] = target.lstrip("/") if target.startswith("/") else "xl/" + target

        self._read(WORKBOOK, in_book)
        self._read("xl/_rels/workbook.xml.rels", in_links)
        return [Sheet(name, targets[link], hidden) for name, link, hidden in declared if link in targets]  # no chart sheet

    def sheet(self, name: str = "") -> Sheet:
        """The sheet of that name; without a name, the first one."""
        found = next((s for s in self.sheets if not name or s.name == name), None)
        if found is None:
            raise Unreadable("%s has no sheet to read." % self.path.name)
        return found

    # ------------------------------------------------------------------ the texts and the date formats

    def strings(self) -> List[str]:
        """The texts of the workbook, by their number (a cell of text holds the number). Read once."""
        if self._strings is None:
            found: List[str] = []
            parts: List[str] = []
            state = {"text": False, "phonetic": 0}

            def start(name: str, _attrs: Dict[str, str]) -> None:
                name = _local(name)
                if name == "si":
                    parts.clear()
                elif name == "rPh":  # how a text is pronounced: not what the cell shows
                    state["phonetic"] += 1
                elif name == "t":
                    state["text"] = not state["phonetic"]

            def end(name: str) -> None:
                name = _local(name)
                if name == "t":
                    state["text"] = False
                elif name == "rPh":
                    state["phonetic"] -= 1
                elif name == "si":
                    found.append("".join(parts).replace("x005F_", ""))

            def chars(data: str) -> None:
                if state["text"]:
                    parts.append(data)

            if "xl/sharedStrings.xml" in self._parts:
                self._read("xl/sharedStrings.xml", start, end, chars)
            self._strings = found
        return self._strings

    def date_styles(self) -> Tuple[Set[int], Set[int]]:
        """The cell styles that show a date, and those of them that show a duration, by their number."""
        if self._styles is None:
            custom: Dict[int, str] = {}
            formats: List[int] = []
            inside = {"cellXfs": False}

            def start(name: str, attrs: Dict[str, str]) -> None:
                name = _local(name)
                if name == "numFmt":
                    custom[int(attrs.get("numFmtId", "0") or 0)] = attrs.get("formatCode", "")
                elif name == "cellXfs":
                    inside["cellXfs"] = True
                elif name == "xf" and inside["cellXfs"]:
                    formats.append(int(attrs.get("numFmtId", "0") or 0))

            def end(name: str) -> None:
                if _local(name) == "cellXfs":
                    inside["cellXfs"] = False

            if "xl/styles.xml" in self._parts:
                self._read("xl/styles.xml", start, end)
            codes = [custom.get(number, BUILTIN_DATES.get(number, "")) for number in formats]
            self._styles = (
                {i for i, code in enumerate(codes) if is_date_format(code)},
                {i for i, code in enumerate(codes) if is_duration_format(code)},
            )
        return self._styles

    # ------------------------------------------------------------------ the lines of a sheet

    def lines(self, sheet: str = "") -> Iterator[Line]:
        """The lines of a sheet that hold a value, in their order, each with its number and its values up to the last
        one (None where a cell is empty). A cell that only has a format is not a value."""
        part = self.sheet(sheet).part
        strings = self.strings()
        dates, durations = self.date_styles()
        epoch = self.epoch
        columns: Dict[str, int] = {}
        ready: List[Line] = []
        row: List[Any] = []
        parts: List[str] = []
        cell = ["", "n", ""]  # where it is, its type, its style
        state = {"line": 0, "text": False}

        def start(name: str, attrs: Dict[str, str]) -> None:
            if ":" in name:
                name = _local(name)
            if name == "c":
                cell[0], cell[1], cell[2] = attrs.get("r", ""), attrs.get("t", "n"), attrs.get("s", "")
                del parts[:]
            elif name == "v" or name == "t":
                state["text"] = True
            elif name == "row":
                given = attrs.get("r")
                state["line"] = int(given) if given else state["line"] + 1
                del row[:]

        def end(name: str) -> None:
            if ":" in name:
                name = _local(name)
            if name == "v" or name == "t":
                state["text"] = False
            elif name == "c":
                written = "".join(parts)
                if not written:
                    return
                kind = cell[1]
                value: Any
                if kind == "s":
                    value = strings[int(written)]
                elif kind == "n":
                    value = float(written) if "." in written or "E" in written or "e" in written else int(written)
                    if cell[2] and int(cell[2]) in dates:
                        try:
                            value = from_serial(value, epoch, int(cell[2]) in durations)
                        except (OverflowError, ValueError):
                            value = "#VALUE!"  # a serial number no date has, as openpyxl says it
                elif kind == "b":
                    value = bool(int(written))
                elif kind == "d":
                    value = from_iso(written)
                else:  # str (the text a formula gives), inlineStr, e (an error: #N/A)
                    value = written
                letters = cell[0].rstrip("0123456789")
                at = columns.get(letters, -1) if letters else len(row)
                if at < 0:
                    at = 0
                    for letter in letters:
                        at = at * 26 + ord(letter) - 64
                    at -= 1
                    columns[letters] = at
                if at == len(row):
                    row.append(value)
                elif at > len(row):
                    row.extend([None] * (at - len(row)))
                    row.append(value)
                else:
                    row[at] = value
            elif name == "row" and row:
                ready.append((state["line"], list(row)))

        def chars(data: str) -> None:
            if state["text"]:
                parts.append(data)

        with self._open(part) as stream:
            try:
                for _piece in _parse(stream, start, end, chars):
                    if ready:
                        yield from ready
                        del ready[:]
            except (IndexError, ValueError) as exc:
                if isinstance(exc, Unreadable):
                    raise
                raise Unreadable(
                    "The workbook cannot be read: a cell of line %d is not what Excel writes (%s)." % (state["line"], exc)
                ) from exc
            yield from ready
