"""Readers: one per storage format. A reader only returns raw rows (column name -> value); what the columns mean is the
job of the get_* service of the source. The reader of a source is chosen by a setting:

    demo            fictive rows given by the caller (tests, demonstration)
    file:<path>     Excel (.xlsx, first sheet or file:<path>#<sheet>, read as a stream: bnp_data.xlsx) or CSV (separator
                    ; , tab or | detected, UTF-8, UTF-16 or Windows-1252; a title above the column names is passed over)
    api:<URL>       HTTP GET returning a JSON list, or an object with an "items" list (internal network only)
    db:<NAME>#<what>  a table, a SELECT, or a query file <name>.sql of config/queries/, read in a database. NAME is the
                    name of an environment variable (.env of the workstation) holding the connection: a SQL Server
                    connection (Server=...;Database=...;UID=...;PWD=...) or a PostgreSQL address (postgresql://...),
                    opened by bnp_shared.databases (the library of the CTO Office once it provides them). The setting
                    itself never holds the password, so it can be shown on a screen.
    data:<object>[#<name>]  a business object of the Data application, as the subscription of the application gives it
                    (bnp_data.client.DataReader; DATA_URL and DATA_TOKEN in the .env of the workstation).

Another direct access to a source is one more reader here; the get_* services and the application do not change.
"""

from __future__ import annotations

import codecs
import csv
import io
import itertools
import json
import os
import re
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, Generator, Iterator, List, Mapping, Optional, Protocol, Sequence, Tuple

from bnp_data import app, xlsx
from bnp_shared import calls, databases, interfaces  # every read is recorded for the monitoring screen (same contract in every application)
from bnp_shared.masking import hide  # noqa: F401  (the applications import it from here: one place to take a password out)

Row = Dict[str, Any]
TABLE = re.compile(r"^[A-Za-z_][\w$]{0,62}(\.[A-Za-z_][\w$]{0,62}){0,2}$")  # [base.]schema.table, nothing else
SELECT = re.compile(r"^\s*select\s", re.IGNORECASE)
QUERY_FILE = re.compile(r"^[A-Za-z0-9_-]{1,60}\.sql$")  # a file of config/queries/, by its name only
QUERY_START = re.compile(r"^\s*(select|with)\s", re.IGNORECASE)  # a query of a file: SELECT, or WITH ... SELECT
QUERIES_DIR = app.config("queries")


class SourceUnavailable(Exception):
    """The source cannot be read (missing file, API down, unknown setting): nothing is loaded, the previous load stays."""


class Reader(Protocol):
    @property
    def origin(self) -> str:
        """What is read, shown to the technical administrator (never a password)."""

    def rows(self) -> List[Row]: ...


@dataclass
class MemoryReader:
    data: Sequence[Row]
    origin: str = "demo data"

    def rows(self) -> List[Row]:
        return [dict(r) for r in self.data]


DELIMITERS = (";", ",", "\t", "|")
HEADER_SEARCH = 20  # the header is searched in the first lines: an export may put a title or a date above it
BOMS = ((b"\xef\xbb\xbf", "utf-8-sig"), (b"\xff\xfe", "utf-16"), (b"\xfe\xff", "utf-16"))


def decoded(data: bytes) -> str:
    """The text of a file: UTF-8 (with or without BOM), UTF-16 (the "Unicode text" of Excel), else Windows-1252."""
    for bom, encoding in BOMS:
        if data.startswith(bom):
            return data.decode(encoding, errors="replace")
    even, odd = data[:1000:2].count(0), data[1:1000:2].count(0)
    if max(even, odd) * 3 > min(len(data), 1000) // 2:  # UTF-16 written without its BOM: one byte in two is zero
        return data.decode("utf-16-le" if odd > even else "utf-16-be", errors="replace")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


SNIFFED = 1000  # the first bytes say whether a file is UTF-16
PIECE = 1024 * 1024


def encoding_of(path: Path) -> str:
    """The encoding of a text file, as decoded() finds it, without holding the file: its first bytes for UTF-16 and a
    BOM, then the whole file gone through once, a piece at a time, to tell UTF-8 from Windows-1252."""
    with path.open("rb") as stream:
        start = stream.read(SNIFFED)
        for bom, encoding in BOMS:
            if start.startswith(bom):
                return encoding
        even, odd = start[::2].count(0), start[1::2].count(0)
        if max(even, odd) * 3 > len(start) // 2:
            return "utf-16-le" if odd > even else "utf-16-be"
        check = codecs.getincrementaldecoder("utf-8")()
        try:
            piece = start
            while piece:
                check.decode(piece)
                piece = stream.read(PIECE)
            check.decode(b"", final=True)
        except UnicodeDecodeError:
            return "cp1252"
    return "utf-8"


def separator(text: str) -> str:
    """The separator that cuts the first lines in the most cells, quotes respected (; first when tied)."""
    head = "\n".join(text.splitlines()[:HEADER_SEARCH])
    return max(DELIMITERS, key=lambda d: sum(len(line) for line in csv.reader(io.StringIO(head), delimiter=d)))


def _filled(line: Sequence[Any]) -> int:
    return sum(1 for v in line if v is not None and str(v).strip())


def header_index(lines: Sequence[Sequence[Any]]) -> int:
    """The line of the column names: the first of the first lines that is at least half as full as the fullest, so
    that a title, a date or an empty line above the names is passed over."""
    first = list(lines[:HEADER_SEARCH])
    widest = max((_filled(line) for line in first), default=0)
    return next((i for i, line in enumerate(first) if widest and _filled(line) * 2 >= widest), 0)


def extra(header: Sequence[str], line: Sequence[Any]) -> Row:
    """The cells past the last column name, kept under None as the csv module does."""
    return {None: list(line[len(header) :])} if len(line) > len(header) else {}  # type: ignore[dict-item]


def _empty(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


@dataclass
class FileReader:
    """An Excel or CSV file. 0.9.0: read as a stream (stream: the column names, then the rows one at a time, nothing
    kept), an Excel file by bnp_data.xlsx; header is the line of the column names as Excel numbers it (1 is the first),
    0 when it is to be found in the first lines."""

    path: Path
    sheet: str = ""
    header: int = 0

    @property
    def origin(self) -> str:
        return "file %s%s" % (self.path.name, " (sheet %s)" % self.sheet if self.sheet else "")

    @property
    def is_excel(self) -> bool:
        return self.path.suffix.lower() in (".xlsx", ".xlsm")

    def rows(self) -> List[Row]:
        with calls.watch("file", self.origin) as call:
            found = list(self._stream()[1])
            call.rows = len(found)
        return found

    def stream(self) -> Tuple[List[str], Iterator[Row]]:
        """The column names, read at once, and the rows as they come: each as rows() gives it. The file is read while
        the rows are taken, and recorded for the monitoring screen once they all are (or when it cannot be opened)."""
        try:
            names, rows = self._stream()
        except Exception:
            with calls.watch("file", self.origin):  # recorded as the read that failed
                raise
        return names, self._watched(rows)

    def _watched(self, rows: Iterator[Row]) -> Iterator[Row]:
        with calls.watch("file", self.origin) as call:
            call.rows = 0
            for row in rows:
                call.rows += 1
                yield row

    def _stream(self) -> Tuple[List[str], Iterator[Row]]:
        lines = self._lines()
        try:
            names, first = self._names(lines)
        except BaseException:
            lines.close()
            raise
        return names, self._rows(names, first, lines)

    def sheets(self) -> List[str]:
        """The sheets of an Excel file that can be read, in their order (none for a CSV)."""
        if not self.is_excel:
            return []
        self._found()
        with xlsx.Workbook(self.path) as book:
            return [s.name for s in book.sheets if not s.hidden]

    def head(self, count: int = HEADER_SEARCH) -> List[Tuple[int, List[Any]]]:
        """The first lines as they are, each with its number: what is shown to choose the line of the column names."""
        lines = self._lines()
        try:
            return [(number, list(line)) for number, line in itertools.islice(lines, count)]
        finally:
            lines.close()

    def header_line(self) -> int:
        """The number of the line of the column names: the one given, else the one found (0 for a file without a line)."""
        if self.header:
            return self.header
        first = self.head()
        return first[header_index([line for _number, line in first])][0] if first else 0

    def _found(self) -> None:
        if not self.path.is_file():
            raise SourceUnavailable("Extract not found: %s" % self.path)

    def _lines(self) -> Generator[Tuple[int, Sequence[Any]]]:
        """The lines of the file, each with its number from 1 (an Excel file: those that hold a value only)."""
        self._found()
        if self.is_excel:
            with xlsx.Workbook(self.path) as book:
                if self.sheet and self.sheet not in [s.name for s in book.sheets]:
                    raise SourceUnavailable("Sheet %s not found in %s" % (self.sheet, self.path.name))
                yield from book.lines(self.sheet)
            return
        with self.path.open(encoding=encoding_of(self.path), errors="replace", newline="") as stream:  # 0.9.0: never whole
            head = "".join(itertools.islice(stream, HEADER_SEARCH))
            stream.seek(0)
            yield from enumerate(csv.reader(stream, delimiter=separator(head)), start=1)

    def _names(self, lines: Iterator[Tuple[int, Sequence[Any]]]) -> Tuple[List[str], List[Sequence[Any]]]:
        """The column names, and the lines already read under them (the header is searched in the first lines)."""
        if self.header:
            line = next((line for number, line in lines if number >= self.header), None)
            first: List[Sequence[Any]] = []
        else:
            read = [line for _number, line in itertools.islice(lines, HEADER_SEARCH)]
            at = header_index(read)
            line, first = (read[at] if read else None), read[at + 1 :]
        return [str(h if h is not None else "").strip() for h in line or []], first

    def _rows(self, names: List[str], first: List[Sequence[Any]], lines: Generator[Tuple[int, Sequence[Any]]]) -> Iterator[Row]:
        count, excel = len(names), self.is_excel
        try:
            for line in itertools.chain(first, (line for _number, line in lines)):
                if all(_empty(v) for v in line):
                    continue
                row: Row = dict(zip(names, line, strict=False))
                if len(line) < count:
                    row.update((h, None) for h in names[len(line) :])
                elif len(line) > count:  # values past the last name: a column without a name ("" in Excel, as before)
                    row.update({"": line[-1]} if excel else extra(names, line))
                yield row
        finally:
            lines.close()


def _http_get(url: str) -> Any:
    if urllib.parse.urlparse(url).scheme not in ("http", "https"):
        raise SourceUnavailable("An api: source must be an http or https address")
    request = urllib.request.Request(url, headers={"Accept": "application/json"})  # noqa: S310 (scheme checked above)
    with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310 (scheme checked above)
        return json.loads(response.read().decode("utf-8"))


@dataclass
class ApiReader:
    url: str
    fetch: Callable[[str], Any] = _http_get

    @property
    def origin(self) -> str:
        if "@" in self.url and "://" in self.url:  # never show a password written in a URL
            scheme, rest = self.url.split("://", 1)
            return scheme + "://***@" + rest.split("@", 1)[1]
        return self.url

    def rows(self) -> List[Row]:
        with calls.watch("api", self.origin) as call:
            found = self._rows()
            call.rows = len(found)
        return found

    def _rows(self) -> List[Row]:
        try:
            data = self.fetch(self.url)
        except Exception as exc:  # noqa: BLE001  (network, format: reported to the technical administrator)
            raise SourceUnavailable("API not reachable: %s" % exc) from exc
        items = data.get("items", []) if isinstance(data, dict) else data
        if not isinstance(items, list):
            raise SourceUnavailable("Unexpected answer of the API: a list of objects is expected")
        return [dict(i) for i in items]


@dataclass
class DbReader:
    """A table or a SELECT read in a database. The connection is named by an environment variable, never written in the
    setting: the screens and the load history show only the name of that variable and what is read."""

    variable: str
    what: str
    environ: Mapping[str, str] = field(default_factory=lambda: os.environ)  # read at each load, on purpose
    queries: Path = QUERIES_DIR

    @property
    def origin(self) -> str:
        return "db:%s#%s" % (self.variable, self.what)

    @property
    def query(self) -> str:
        """What is sent to the database. It never carries a value coming from a user or from a row: the setting is
        written in the .env file of the workstation by the technical administrator, who also holds the account of the
        connection. A table name is checked against TABLE ([base.]schema.table, nothing else) before being written in
        the query; a file name ending with .sql is read in config/queries/ (written by the administrator too, with
        comments allowed); anything else must be a SELECT the administrator wrote."""
        if self.what.strip().lower().endswith(".sql"):
            return read_query(self.what.strip(), self.queries)
        if SELECT.match(self.what):
            return self.what.strip()
        if not TABLE.match(self.what.strip()):
            raise SourceUnavailable("After # write a table (schema.table), a query starting with SELECT, or a file <name>.sql.")
        return "SELECT * FROM %s" % self.what.strip()  # noqa: S608 (name checked against TABLE just above)

    def first_row(self) -> Optional[Row]:
        """The first row only, to see the columns without bringing the whole table back."""
        found = self.sample(1)
        return found[0] if found else None

    def sample(self, limit: int) -> List[Row]:
        """The first rows only: enough to check a source without reading the whole table."""
        return self._read(limit)

    def rows(self) -> List[Row]:
        return self._read(None)

    def stream(self) -> Tuple[List[str], Iterator[Row]]:
        """0.13.0: the column names at once, then the rows as the database gives them, a page at a time
        (databases.stream), so that a query of hundreds of thousands of rows is never held whole, as a file since
        0.9.0. The query is sent here (its error raised now); the connection is let go once the rows are all taken,
        when reading fails, or when the rows are left. Each row as rows() gives it; recorded for the monitoring screen
        by the connector itself."""
        query = self.query
        database = self._database()
        try:
            found = databases.stream(database, query)
        except interfaces.DatabaseError as exc:
            raise self._unavailable(exc) from exc
        return list(found.columns), self._taken(found)

    def _taken(self, found: interfaces.Stream) -> Iterator[Row]:
        try:
            yield from found
        except interfaces.DatabaseError as exc:  # a lost link or a timeout in the middle of the rows
            raise self._unavailable(exc) from exc
        finally:
            found.close()

    def _read(self, limit: Optional[int]) -> List[Row]:
        query = self.query
        database = self._database()
        try:
            return database.read(query, limit=limit)  # records itself
        except interfaces.DatabaseError as exc:  # its message never holds the password
            raise self._unavailable(exc) from exc

    def _database(self) -> interfaces.Database:
        connection_string = str(self.environ.get(self.variable, "") or "").strip()
        if not connection_string:
            raise SourceUnavailable(
                "The setting names %s, which must hold the connection: write the line %s=... in "
                "the .env file of the workstation, then start the application again." % (self.variable, self.variable)
            )
        engine = interfaces.engine_of(connection_string)
        if not engine:
            scheme = connection_string.partition("://")[0].lower().split("+")[0] if "://" in connection_string else ""
            raise SourceUnavailable(
                "Database %s: a source is read in SQL Server (Server=...;Database=...) or PostgreSQL "
                "(postgresql://...)." % ("%s://..." % scheme if scheme else "of an unknown kind")
            )
        try:  # 0.7.0: opened by bnp_shared.databases, the library of the CTO Office the day it provides the engine
            return databases.connect(connection_string, target=self.origin)
        except interfaces.DatabaseError as exc:
            raise self._unavailable(exc) from exc

    def _unavailable(self, exc: interfaces.DatabaseError) -> SourceUnavailable:
        if exc.kind == "driver":
            return SourceUnavailable(DRIVER_HINTS[interfaces.engine_of(str(self.environ.get(self.variable, "")))])
        return SourceUnavailable(str(exc))


DRIVER_HINTS = {
    "sqlserver": "Driver missing for SQL Server: run the launcher again with -Sql, which installs it (on a server: the "
    "extra sqlserver of the image).",
    "postgresql": "Driver missing for PostgreSQL: install the extra postgres of the application.",
}


def read_query(name: str, folder: Path = QUERIES_DIR) -> str:
    """The query of a file of config/queries/: its comment lines (--) are dropped, what is left must be one SELECT (a
    WITH ... SELECT is accepted). The name is a plain file name: no folder can be reached from the setting."""
    if not QUERY_FILE.match(name):
        raise SourceUnavailable("Query file %s: a plain name ending with .sql, in config/queries/." % name)
    path = folder / name
    if not path.is_file():
        raise SourceUnavailable("Query file not found: config/queries/%s" % name)
    lines = [line for line in path.read_text(encoding="utf-8-sig").splitlines() if not line.strip().startswith("--")]
    query = "\n".join(lines).strip().rstrip(";").strip()
    if not QUERY_START.match(query):
        raise SourceUnavailable("Query file %s: the query must start with SELECT (or WITH)." % name)
    if ";" in query:
        raise SourceUnavailable("Query file %s: one query only (no ; inside)." % name)
    return query


def reader_for(spec: str, demo: Optional[Sequence[Row]] = None, connections: Optional[Mapping[str, str]] = None) -> Reader:
    """The reader named by a setting (demo, file:<path>[#sheet], api:<URL>, db:<NAME>#<table or SELECT>, data:<object>). connections =
    the variables of the .env file that hold a connection, given by the application (the .env file is not the
    environment of the process); without it, the environment of the process is read."""
    spec = (spec or "demo").strip()
    if spec == "demo":
        return MemoryReader(list(demo or []))
    if spec.startswith("file:"):
        path, _sep, sheet = spec[5:].partition("#")
        return FileReader(Path(path), sheet)
    if spec.startswith("api:"):
        return ApiReader(spec[4:])
    if spec.startswith("db:"):
        variable, _sep, what = spec[3:].partition("#")
        if not variable.strip() or not what.strip():
            raise SourceUnavailable("Database setting: db:<name of the variable of the .env>#<table or SELECT>")
        return DbReader(variable.strip(), what.strip(), os.environ if connections is None else connections)
    if spec.startswith("data:"):
        from bnp_data import client  # the client reads through this module: imported when a data: setting is met

        return client.data_reader(spec[5:], os.environ if connections is None else connections)
    raise SourceUnavailable("Unknown source setting: use demo, file:<path>, api:<URL>, db:<NAME>#<table> or data:<object>")
