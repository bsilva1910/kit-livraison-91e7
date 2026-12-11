"""The technical journal: what the application writes for whoever has to understand a failure on a workstation or a server.

It is not the audit journal (bnp_shared.journal), which holds the business events and is sealed: here go the start of
the application, the result of each load, and the errors nobody expected, with their trace. One file that rotates,
<data dir>/logs/app.log, never delivered; every line goes through hide() first, so a connection string written by a
driver in its error never reaches the file.

An unexpected error is given a reference (six characters): the screen shows the reference, the file holds the trace.
Reading back the reference is enough to find what happened.
"""

from __future__ import annotations

import logging
import logging.handlers
import re
import uuid
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple

from bnp_shared.config import CoreSettings
from bnp_shared.masking import hide

KEPT_BYTES = 1_000_000  # one file of a megabyte, plus three older ones: enough for days, small enough to send
KEPT_FILES = 3
READ_BYTES = 200_000  # what the state screen reads at the end of the file to find the last errors
WHEN = "%d/%m/%Y %H:%M:%S"
LINE = "%(asctime)s %(levelname)s %(name)s %(message)s"
LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")


@dataclass(frozen=True)
class Line:
    """One line of the journal, cut in three so a screen can show it as a table."""

    when: str
    level: str
    text: str

    @property
    def tone(self) -> str:
        return {"ERROR": "danger", "WARNING": "warning"}.get(self.level, "neutral")  # tones of the kit UI BNP


BREAKS = re.compile(r"\s*[\r\n\v\f\x1c-\x1e\x85\u2028\u2029]+\s*")


class _Hiding(logging.Filter):
    """No password reaches the file, whoever wrote the message, and a message is one line: what a person typed never
    writes a line of its own (audit of 02/12/2026)."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = BREAKS.sub(" | ", hide(str(record.getMessage())))
        record.args = ()
        return True


def file_of(settings: CoreSettings) -> Path:
    return Path(settings.data_dir) / "logs" / "app.log"


def setup(settings: CoreSettings) -> Path:
    """Starts the journal, once: calling it again (the tests, a second application) changes nothing."""
    path = file_of(settings)
    root = logging.getLogger()
    for existing in list(root.handlers):
        if getattr(existing, "_bnp_shared", "") == str(path):
            return path
        if hasattr(existing, "_bnp_shared"):  # the journal moved (another data dir): only one file is written at a time
            root.removeHandler(existing)
            existing.close()
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(path, maxBytes=KEPT_BYTES, backupCount=KEPT_FILES, encoding="utf-8")
    handler.setFormatter(logging.Formatter(LINE, datefmt=WHEN))
    handler.addFilter(_Hiding())
    handler._bnp_shared = str(path)  # type: ignore[attr-defined]
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    return path


def reference() -> str:
    """The few characters shown to the person and written beside the trace, to tie the screen to the file."""
    return uuid.uuid4().hex[:6].upper()


def failed(logger: logging.Logger, what: str, exc: BaseException) -> str:
    """Writes an unexpected error with its trace and returns the reference to show."""
    mark = reference()
    logger.error("%s - reference %s - %s: %s", what, mark, type(exc).__name__, exc, exc_info=exc)
    return mark


def _cut(line: str) -> Line:
    """A written line back into its three parts; a line of a trace, which has no date, keeps the level of the error."""
    parts = line.split(None, 3)
    if len(parts) == 4 and parts[2] in LEVELS:
        return Line("%s %s" % (parts[0], parts[1]), parts[2], parts[3])
    return Line("", "", line)


def read(settings: CoreSettings, count: int = 200, only_errors: bool = False, path: Optional[Path] = None) -> List[Line]:
    """The end of the journal, newest first. Only the end: the file rotates, and nobody reads a megabyte on a screen."""
    where = path or file_of(settings)
    try:
        with where.open("rb") as file:
            file.seek(0, 2)
            start = max(0, file.tell() - READ_BYTES)
            file.seek(start)
            text = file.read().decode("utf-8", errors="replace")
    except OSError:
        return []
    written = text.splitlines()
    if start and written:
        written = written[1:]  # the first line was cut in two by the jump into the file
    found: List[Line] = []
    for line in reversed(written):
        cut = _cut(line)
        if only_errors and cut.level != "ERROR":
            continue
        found.append(cut)
        if len(found) >= count:
            break
    return found


WINDOW_LINES = 2000  # lines looked at to find the ones written while something ran


def between(settings: CoreSettings, start: datetime, end: datetime, path: Optional[Path] = None) -> List[Line]:
    """What the journal wrote while something ran, newest first. The file rotates, so an old moment has nothing left:
    an empty answer means the lines are gone, not that nothing happened."""
    found: List[Line] = []
    inside = False
    for line in reversed(read(settings, WINDOW_LINES, path=path)):  # read from the oldest: a trace follows its error
        when = _moment(line.when)
        if when is not None:
            inside = start <= when <= end
        if inside:
            found.append(line)
    found.reverse()
    return found


def _moment(written: str) -> Optional[datetime]:
    try:
        return datetime.strptime(written, WHEN)
    except ValueError:
        return None


REPORT_SCHEMA = 1  # the shape of report(), the same as what the rescue page answers (rescue.answer)
STARTUP_FILE = "startup.log"  # written by bnp_shared.rescue beside the journal: the first lines of the start
REPORT_BYTES = 100_000  # the output of the start
JOURNAL_BYTES = 500_000  # the end of the technical journal, over two files when the rotation has just happened (0.33.0)


def _end(path: Path, size: int = REPORT_BYTES) -> List[str]:
    try:
        with path.open("rb") as file:
            file.seek(0, 2)
            start = max(0, file.tell() - size)
            file.seek(start)
            written = file.read().decode("utf-8", errors="replace").splitlines()
    except OSError:
        return []
    return written[1:] if start and written else written


def _journal_end(path: Path, size: int = JOURNAL_BYTES) -> List[str]:
    """The end of the journal, the files of the rotation before it when the current one is short: a file that has just
    turned says nothing of this morning."""
    found: List[str] = []
    left = size
    for where in (path, *(path.with_name("%s.%d" % (path.name, n)) for n in range(1, KEPT_FILES + 1))):
        if left <= 0:
            break
        try:
            held = where.stat().st_size
        except OSError:
            continue
        found = _end(where, left) + found
        left -= held
    return found


def report(settings: CoreSettings, version: str = "", started: Optional[datetime] = None) -> Dict[str, Any]:
    """What /health/logs serves to a call that presents the monitoring token (20/11/2026): the output of the start
    kept by bnp_shared.rescue and the end of the technical journal, oldest first, every line already through hide().
    An application that did not start answers the same shape from its rescue page, running false. Since 0.29.0 also
    when the last start began (startup_at, written by the rescue runner on the volume: later than started_at, another
    start was tried and is not the one answering), the version and start of this process, and the declared settings
    with their values, secrets never given (rescue.variables)."""
    from bnp_shared import monitoring, rescue  # here: monitoring is heavy, and neither is needed by the journal

    folder = file_of(settings).parent
    return {
        "schema": REPORT_SCHEMA,
        "running": True,
        "startup": _end(folder / STARTUP_FILE),
        "journal": _journal_end(file_of(settings)),
        "startup_at": rescue.start_of(folder),
        "version": version,
        "started_at": (started or monitoring.STARTED).isoformat(timespec="seconds"),
        "variables": rescue.variables(),
    }


def cut(line: str) -> Line:
    """A line of a report back into its three parts, for a screen that shows it as a table."""
    return _cut(line)


def last_failures(settings: CoreSettings, count: int = 5, path: Optional[Path] = None) -> List[Line]:
    """The last errors only: the state screen shows them, so a photograph of it says what went wrong."""
    return read(settings, count, only_errors=True, path=path)


# The journal on a screen (0.33.0, Bruno, 03/12/2026: « facilement checker les warnings et les erreurs »): the same in
# each application and on the Logs page of IA Project Hub.

VIEWS = ("error", "warning", "info")  # what a screen filters on; CRITICAL reads with the errors, DEBUG with the rest
SHOWN = 500  # entries on one screen


@dataclass(frozen=True)
class Entry:
    """One entry of the journal, with the lines that follow it (its trace)."""

    when: str
    level: str
    logger: str
    message: str
    trace: Tuple[str, ...] = ()

    @property
    def view(self) -> str:
        return {"ERROR": "error", "CRITICAL": "error", "WARNING": "warning"}.get(self.level, "info")

    @property
    def tone(self) -> str:
        return {"error": "danger", "warning": "warning"}.get(self.view, "neutral")

    def says(self, words: str) -> bool:
        """Every word is somewhere in the entry, its trace included, whatever the case."""
        text = " ".join((self.when, self.level, self.logger, self.message, *self.trace)).lower()
        return all(word in text for word in words.lower().split())


@dataclass(frozen=True)
class View:
    """What a screen shows of the journal: the entries of one level that say the words searched, newest first."""

    entries: Tuple[Entry, ...]  # SHOWN at most
    found: int  # how many there are, shown or not
    counts: Mapping[str, int]  # "" every entry, then each of VIEWS: those that say the words searched
    level: str
    query: str


def entries(lines: Iterable[str]) -> List[Entry]:
    """The lines of a journal, oldest first, as entries; the lines without a date go with the entry before them."""
    found: List[Entry] = []
    trace: List[str] = []
    for line in lines:
        parts = line.split(None, 3)
        if len(parts) == 4 and parts[2] in LEVELS:
            if found and trace:
                found[-1] = replace(found[-1], trace=tuple(trace))
            trace = []
            logger, _, message = parts[3].partition(" ")
            found.append(Entry("%s %s" % (parts[0], parts[1]), parts[2], logger, message))
        elif line.strip():
            trace.append(line)
    if found and trace:
        found[-1] = replace(found[-1], trace=tuple(trace))
    return found


def view(lines: Iterable[str], level: str = "", query: str = "", shown: int = SHOWN) -> View:
    level, query = level if level in VIEWS else "", query.strip()
    said = [x for x in entries(lines) if not query or x.says(query)]
    counts = {"": len(said), **{v: sum(1 for x in said if x.view == v) for v in VIEWS}}
    kept = [x for x in reversed(said) if not level or x.view == level]
    return View(tuple(kept[:shown]), len(kept), counts, level, query)


def view_of(settings: CoreSettings, level: str = "", query: str = "", shown: int = SHOWN) -> View:
    """The journal of this application, for its own screen."""
    return view(_journal_end(file_of(settings)), level, query, shown)


def no_rights(logger: logging.Logger, uid: str, login: str, name: str, why: str) -> None:
    """Somebody the SSO vouches for came without any right here: expected (links are shared), so an information, with
    all that finds the person again (0.33.0, Bruno, 03/12/2026)."""
    logger.info("Came without rights: %s (UID %s, user name %s) - %s", name or login or uid, uid or "none", login or "none", why)
