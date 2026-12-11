"""The technical journal read on a screen, by the technical administrator (the kit owner, 15/10/2026: "un écran d'accès
aux logs dans un menu dédié, avec la possibilité de trier sur des fonctionnalités spécifiques genre sso, data load").

The journal is the one bnp_shared.logs writes (<data>/logs/app.log, a rotating file, passwords hidden before any
line is written): nothing is written here. Each line is cut into its date, level, logger and message, and the
logger says which feature of the application wrote it (FEATURES). The lines of a trace, which have no date, stay
with the error they belong to. The screen reads one file at a time: the current one, or one of the older files of
the rotation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple

from bnp_shared import logs
from ito_production_service_management.services import journal
from ito_production_service_management.services.context import ServiceContext, Work
from ito_production_service_management.settings import Settings

# The start of a logger name, and the feature a person looks for. The first match wins; a new logger of the
# application enters here, otherwise its lines read as "Other".
FEATURES: Tuple[Tuple[str, str], ...] = (
    ("bnp_shared.sso", "SSO"),
    (
        "ito_production_service_management.web",
        "Web",
    ),  # the start of the application, the arrivals, the unexpected errors with their reference
    ("ito_production_service_management.loading", "Data loading"),
    ("ito_production_service_management.people", "People"),
    ("ito_production_service_management.backup", "Backups"),
    ("ito_production_service_management.housekeeping", "Housekeeping"),
    ("ito_production_service_management.carry_over", "Carry-over from SQLite"),
    ("uvicorn", "Server"),
    ("bnp_shared.postgres", "Database"),
    ("bnp_shared.migrations", "Migrations"),
    ("bnp_shared.monitoring", "Monitoring"),
)
OTHER = "Other"
FEATURE_LABELS = tuple(label for _, label in FEATURES) + (OTHER,)
CURRENT = "app.log"  # the file being written; the older ones of the rotation are app.log.1, app.log.2...
DEFAULT_LINES = 500
COUNTS = (200, 500, 1000, 5000)  # what the screen offers; the last one is the most a screen shows
CONTENT_TYPE = "text/plain; charset=utf-8"


class TechLogError(ValueError):
    """A file that is not one of the journal: the screen answers 404."""


@dataclass(frozen=True)
class LogFile:
    name: str
    path: Path
    size: int  # bytes

    @property
    def current(self) -> bool:
        return self.name == CURRENT


@dataclass
class Entry:
    """One line of the journal, with the lines of its trace when it is an error."""

    when: str
    level: str
    logger: str
    message: str
    trace: List[str] = field(default_factory=list)

    @property
    def feature(self) -> str:
        return feature_of(self.logger)

    @property
    def view(self) -> str:
        """What the screen filters on: error, warning or info (logs.VIEWS)."""
        return {"ERROR": "error", "CRITICAL": "error", "WARNING": "warning"}.get(self.level, "info")

    @property
    def tone(self) -> str:
        return {"error": "danger", "warning": "warning"}.get(self.view, "neutral")


def feature_of(logger: str) -> str:
    """The feature a logger writes for: SSO, Web, Data loading... Other when nobody declared it."""
    for start, label in FEATURES:
        if logger == start or logger.startswith(start + "."):
            return label
    return OTHER


def files(settings: Settings) -> List[LogFile]:
    """The current file first, then the older ones of the rotation that exist."""
    current = logs.file_of(settings)
    found: List[LogFile] = []
    for name in (CURRENT, *("%s.%d" % (CURRENT, number) for number in range(1, logs.KEPT_FILES + 1))):
        path = current.parent / name
        if path.is_file():
            found.append(LogFile(name, path, path.stat().st_size))
    return found


def file_named(settings: Settings, name: str) -> LogFile:
    """One file of the journal by its name, and nothing else (no path, no other file of the data folder)."""
    for held in files(settings):
        if held.name == (name or CURRENT):
            return held
    raise TechLogError("The journal has no file named %r." % name)


def count_of(raw: str) -> int:
    """How many lines the screen shows: one of COUNTS, the default otherwise."""
    try:
        wanted = int(raw or "")
    except ValueError:
        return DEFAULT_LINES
    return wanted if wanted in COUNTS else DEFAULT_LINES


def parse(text: str) -> List[Entry]:
    """The lines of a file, oldest first; a line without a date (a trace, a message on several lines) goes with the
    entry before it."""
    entries: List[Entry] = []
    for line in text.splitlines():
        parts = line.split(None, 3)
        if len(parts) == 4 and parts[2] in logs.LEVELS:
            logger, _, message = parts[3].partition(" ")
            entries.append(Entry("%s %s" % (parts[0], parts[1]), parts[2], logger, message))
        elif entries and line.strip():
            entries[-1].trace.append(line)
    return entries


def read(settings: Settings, name: str = CURRENT, count: int = DEFAULT_LINES) -> List[Entry]:
    """The last entries of one file of the journal, newest first."""
    held = file_named(settings, name)
    try:
        text = held.path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    entries = parse(text)
    return list(reversed(entries[-count:])) if count > 0 else []


def download(session: Work, ctx: ServiceContext, actor: str, settings: Settings, name: str) -> Tuple[bytes, LogFile]:
    """One file of the journal as it is, for whoever has to look further; the download is in the audit journal
    (the file names people and what they did)."""
    held = file_named(settings, name)
    data = held.path.read_bytes()
    journal.record(
        session, at=ctx.clock.now(), actor=actor, action="logs.download", entity="logs", entity_id=held.name, details={"bytes": len(data)}
    )
    return data, held


def describe(held: Optional[LogFile]) -> str:
    """ "app.log, 301 KB" for the head of the screen."""
    if held is None:
        return "no journal yet"
    size = held.size
    shown = "%d B" % size if size < 1024 else ("%.0f KB" % (size / 1024) if size < 1024 * 1024 else "%.1f MB" % (size / 1048576))
    return "%s, %s" % (held.name, shown)
