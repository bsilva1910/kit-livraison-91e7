"""Reading a SQL Server database: the same library and the same code on the workstation and on a server.

The driver is mssql-python (Microsoft, with its companion mssql-python-odbc): it carries the SQL
Server driver itself, so nothing ODBC is installed anywhere. A Linux server only needs three system libraries
(libltdl7, libkrb5-3, libgssapi-krb5-2), which an Ubuntu image installs with apt; Windows needs nothing.

The connection names the server: Server=host,port;Database=db;UID=...;PWD=... (or Trusted_Connection=yes). A string
written for ODBC is accepted: Driver= is dropped, Connect Timeout becomes the time allowed; a DSN (an ODBC name of
Windows) is refused with what to write instead. The application gives one SELECT and gets the rows back as
dictionaries, read only; its values travel apart from the SQL (? or %(name)s in the SQL, the values in params). The
password of the string never appears in an error.

Trusted_Connection=yes (or Integrated Security=SSPI) signs in with a Windows identity. On Windows, the session's. On
Linux (a container, a server) there is no session: the identity is a Kerberos ticket, which the driver reads itself
(libkrb5-3, libgssapi-krb5-2): kinit <login>@<REALM> before starting, the ticket cache shared with the container
(KRB5CCNAME), or KRB5_CLIENT_KTNAME naming the keytab of a service account, which Kerberos then uses on its own.
Without either, the connection is refused before any attempt, saying what to do; the Kerberos errors of the driver
are said the same way. windows_identity() and diagnose() tell check which identity this machine would use.
"""

from __future__ import annotations

import contextlib
import importlib
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, Iterator, List, Optional, Tuple

from bnp_shared import calls, interfaces
from bnp_shared.masking import hide

TIMEOUT = 30  # seconds to reach the server, unless the string says otherwise
TIMEOUT_KEYS = ("connect timeout", "connection timeout", "logintimeout", "timeout")
DRIVER = "mssql_python"
WINDOWS_AUTH = ("trusted_connection", "integrated security")  # the second is how .NET writes it, unknown to the driver
WINDOWS_YES = ("yes", "true", "sspi")
OK, ERROR = "ok", "error"  # the states of diagnostics, written here so that the connector needs nothing of it
KLIST_TIMEOUT = 5  # seconds for klist, which only reads the ticket cache
KERBEROS_HOW = (
    "on Linux the Windows identity is a Kerberos ticket: run kinit <login>@<REALM> before starting (and "
    "share the ticket cache with the container, KRB5CCNAME), or set KRB5_CLIENT_KTNAME to the keytab of a "
    "service account; otherwise ask the owner of the database for a SQL login (UID=...;PWD=...)"
)
# What the driver says when Windows authentication fails, and what to do about it; the first that matches is told.
KERBEROS_ERRORS = (
    (
        r"ticket expired|credentials? (?:have|has) expired",
        "the Kerberos ticket has expired: run kinit again, or use a keytab (KRB5_CLIENT_KTNAME), which renews itself",
    ),
    (
        r"no kerberos credentials|no credentials (?:cache|were supplied)|credentials cache .*not found",
        "no Kerberos ticket on this machine: " + KERBEROS_HOW,
    ),
    (
        r"server not found in kerberos database",
        "Kerberos does not know the server under this name: write its full name in Server= (not an address nor an "
        "alias), or name it with ServerSPN=MSSQLSvc/<full name>:<port>",
    ),
    (r"clock skew", "the clock of this machine is too far from the one of the domain: set the time of the host"),
    (
        r"cannot (?:find|contact any) kdc|cannot resolve network address for kdc|unknown realm",
        "the Kerberos realm cannot be reached: KRB5_CONFIG must name a krb5.conf that describes the realm and its domain controllers",
    ),
    (r"login failed for user '(?:nt authority\\anonymous logon)?'", "the server received no identity: " + KERBEROS_HOW),
    (r"login failed for user", "the server knows this identity, which has no access to the database: ask its owner to grant it"),
    (r"sspi|gssapi|kerberos", "Windows authentication failed: " + KERBEROS_HOW),
)


class SqlServerError(interfaces.DatabaseError):
    """The database could not be read: connection, rights or query. The message never holds the password."""


class DriverMissing(SqlServerError):
    """mssql-python is not installed: the extra sqlserver of the application was left out."""

    def __init__(self, message: str = "") -> None:
        super().__init__(message, kind="driver")


class NoWindowsIdentity(SqlServerError):
    """Trusted_Connection=yes on a machine that has no Windows identity to give: no session, no ticket, no keytab."""


def _pairs(connection: str) -> List[Tuple[str, str]]:
    """key=value pairs of an ODBC string; a value in braces may hold ; and = ({pass;word})."""
    pairs: List[Tuple[str, str]] = []
    i, text = 0, connection.strip()
    while i < len(text):
        end = text.find("=", i)
        if end < 0:
            if text[i:].strip(" ;"):
                raise SqlServerError("Connection string: '%s' has no value (write key=value;key=value)." % text[i:].strip(" ;"))
            break
        key = text[i:end].strip(" ;")
        i = end + 1
        if text[i : i + 1] == "{":
            close = i + 1
            while True:
                close = text.find("}", close)
                if close < 0:
                    raise SqlServerError("Connection string: a value opened with { is never closed.")
                if text[close + 1 : close + 2] == "}":  # }} stands for one } inside the braces
                    close += 2
                    continue
                break
            value = text[i : close + 1]
            i = close + 1
        else:
            stop = text.find(";", i)
            stop = len(text) if stop < 0 else stop
            value = text[i:stop].strip()
            i = stop
        if key:
            pairs.append((key, value))
        i = text.find(";", i) + 1 if text.find(";", i) >= 0 else len(text)
    return pairs


def for_mssql(connection: str) -> Tuple[str, int]:
    """The string as mssql-python accepts it, and the time allowed to reach the server. Driver= is dropped (mssql-python
    brings its own), a timeout becomes the argument it expects, Integrated Security=SSPI becomes Trusted_Connection=yes
    (and a Windows authentication set to no is dropped); a DSN cannot be read without ODBC."""
    kept, timeout = [], TIMEOUT
    for key, value in _pairs(connection):
        low = key.lower()
        if low == "dsn":
            raise SqlServerError(
                "A DSN is an ODBC name of Windows, which this application does not use: write the "
                "connection as Server=<host>,<port>;Database=<database>;UID=<user>;PWD=<password>."
            )
        if low == "driver":
            continue
        if low in WINDOWS_AUTH:
            if value.strip("{}").lower() in WINDOWS_YES:
                kept.append("Trusted_Connection=yes")
            continue
        if low in TIMEOUT_KEYS:
            try:
                timeout = int(value)
            except ValueError as exc:
                raise SqlServerError("Connection string: %s must be a number of seconds." % key) from exc
            continue
        kept.append("%s=%s" % (key, value))
    return ";".join(kept), timeout


def windows_auth(connection: str) -> bool:
    """Whether the connection signs in with a Windows identity (Trusted_Connection=yes) rather than a SQL login."""
    return any(key.lower() in WINDOWS_AUTH and value.strip("{}").lower() in WINDOWS_YES for key, value in _pairs(connection))


def _windows() -> bool:
    return os.name == "nt"


def _klist(*options: str) -> Optional[Tuple[int, str]]:
    """klist of this machine (its exit code and what it says), None when there is none."""
    tool = shutil.which("klist")
    if tool is None:
        return None
    try:
        done = subprocess.run(  # noqa: S603  (klist itself, fixed options)
            [tool, *options],
            capture_output=True,
            text=True,
            timeout=KLIST_TIMEOUT,
            check=False,
        )
    except OSError, subprocess.SubprocessError:
        return None
    return done.returncode, done.stdout


def _cache() -> str:
    """Where Kerberos keeps the ticket: KRB5CCNAME, else the default_ccache_name of krb5.conf, else the file of MIT."""
    named = os.environ.get("KRB5CCNAME", "")
    if named:
        return named
    with contextlib.suppress(OSError):
        conf = Path(os.environ.get("KRB5_CONFIG", "/etc/krb5.conf")).read_text(encoding="utf-8")
        found = re.search(r"^\s*default_ccache_name\s*=\s*(\S+)", conf, re.MULTILINE)
        if found:
            return found.group(1).replace("%{uid}", str(os.getuid()))
    return "FILE:/tmp/krb5cc_%d" % os.getuid()  # noqa: S108  (where MIT Kerberos keeps it, only looked at)


def windows_identity() -> Tuple[bool, str]:
    """Whether this machine has a Windows identity for Trusted_Connection=yes, and which (never connects): the session on
    Windows; on Linux, the keytab of KRB5_CLIENT_KTNAME, else a valid Kerberos ticket."""
    if _windows():
        return True, "the Windows session"
    keytab = os.environ.get("KRB5_CLIENT_KTNAME", "")
    if keytab:
        path = keytab.split(":", 1)[1] if keytab.upper().startswith(("FILE:", "WRFILE:")) else keytab
        if os.path.isfile(path):
            return True, "the keytab %s (KRB5_CLIENT_KTNAME)" % path
        return False, "KRB5_CLIENT_KTNAME names %s, which does not exist" % path
    tested = _klist("-s")
    if tested is not None:
        if tested[0] != 0:
            return False, "no valid Kerberos ticket (never obtained, or expired)"
        listed = _klist()
        found = re.search(r"principal:\s*(\S+)", listed[1] if listed else "", re.IGNORECASE)
        return True, "the Kerberos ticket of %s" % (found.group(1) if found else "an unnamed principal")
    cache = _cache()
    kind, _, place = cache.partition(":") if ":" in cache else ("FILE", "", cache)
    if kind.upper() not in ("FILE", "DIR"):  # a keyring or a daemon: only klist could look inside
        return True, "the Kerberos ticket cache %s (not checked: klist is not installed)" % cache
    if os.path.exists(place.lstrip(":")):  # DIR::<file> names the ticket file of a collection
        return True, "the Kerberos ticket cache %s" % cache
    return False, "no Kerberos ticket (%s does not exist)" % cache


IDENTITY_SECONDS = 60  # how long a Windows identity found is trusted before klist is asked again, for a connection
_IDENTITY: Dict[Tuple[str, ...], Tuple[str, float]] = {}  # the variables of Kerberos -> the identity found, until


def _identity_for_connection() -> Tuple[bool, str]:
    """windows_identity() for a connection: an identity found is trusted IDENTITY_SECONDS (0.26.0, audit of performance
    of the shared layer, P7: klist ran twice before each read). None found is asked again each time (a kinit may follow);
    check and diagnose always ask."""
    key = tuple(os.environ.get(name, "") for name in ("KRB5_CLIENT_KTNAME", "KRB5CCNAME", "KRB5_CONFIG"))
    held = _IDENTITY.get(key)
    if held is not None and held[1] > time.monotonic():
        return True, held[0]
    found, which = windows_identity()
    if found:
        _IDENTITY[key] = (which, time.monotonic() + IDENTITY_SECONDS)
    return found, which


def _explained(message: str) -> str:
    """What to do about a Windows authentication that failed, from what the driver said; empty when nothing matches."""
    for pattern, advice in KERBEROS_ERRORS:
        if re.search(pattern, message, re.IGNORECASE):
            return advice
    return ""


def _module(name: str) -> Optional[Any]:
    try:
        return importlib.import_module(name)
    except ImportError:
        return None


def _connect(connection: str) -> Any:
    driver = _module(DRIVER)
    if driver is None:
        raise DriverMissing("The SQL Server driver (mssql-python) is not installed: install the extra sqlserver of the application.")
    string, timeout = for_mssql(connection)
    if windows_auth(string):
        found, which = _identity_for_connection()
        if not found:
            raise NoWindowsIdentity(
                "Trusted_Connection=yes, but this machine has no Windows identity to give (%s): %s." % (which, KERBEROS_HOW)
            )
    return driver.connect(string, autocommit=True, timeout=timeout)


def _secrets(connection: str) -> List[str]:
    """What must never be shown: the whole string, and the password alone, with and without its braces (a password in
    braces may hold a ; that the usual PWD=... rule would cut)."""
    found = [connection]
    with contextlib.suppress(SqlServerError):  # a string that cannot be read is still hidden as a whole
        found += [value for key, value in _pairs(connection) if key.lower() in ("pwd", "password")]
    return found + [value[1:-1].replace("}}", "}") for value in found[1:] if value.startswith("{")]


def read(
    connection: str, query: str, limit: Optional[int] = None, target: str = "SQL Server", params: interfaces.Params = None
) -> List[Dict[str, Any]]:
    """The rows of one SELECT, as {column: value}; with a limit, only the first rows are brought back; params, the
    values of its ? or %(name)s. The call is recorded by the monitoring under target, a label chosen by the
    application (never the connection string)."""
    with calls.watch("sqlserver", target) as call:
        rows = _read(connection, query, limit, params)
        call.rows = len(rows)
    return rows


def _read(connection: str, query: str, limit: Optional[int], params: interfaces.Params = None) -> List[Dict[str, Any]]:
    secrets = _secrets(connection)
    link = _opened(connection, secrets)
    try:
        return _rows(link, query, params, limit, secrets)
    finally:
        link.close()


def _rows(link: Any, query: str, params: interfaces.Params, limit: Optional[int], secrets: List[str]) -> List[Dict[str, Any]]:
    cursor = _sent(link, query, params, secrets)
    columns = [column[0] for column in cursor.description or ()]
    try:
        rows = cursor.fetchall() if limit is None else cursor.fetchmany(limit)
    except Exception as exc:  # noqa: BLE001  (rights, query)
        raise SqlServerError("Database not readable: %s" % hide(str(exc), *secrets)) from exc
    return [dict(zip(columns, row, strict=True)) for row in rows]


class Session:
    """Several reads of one SQL Server on one connection (0.26.0, audit of performance of the shared layer, P7: each
    read opened its own, with its sign-in). Opened at the first read, closed at the end of the block; a read that fails
    closes it, the next one opens a new one. Each read is recorded by the monitoring, as read() is."""

    def __init__(self, connection: str, target: str) -> None:
        self._connection, self._target = connection, target
        self._secrets = _secrets(connection)
        self._link: Any = None
        self.opened = 0  # connections opened by this session (for check and the tests)

    def read(self, query: str, params: interfaces.Params = None, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        with calls.watch("sqlserver", self._target) as call:
            if self._link is None:
                self._link = _opened(self._connection, self._secrets)
                self.opened += 1
            try:
                rows = _rows(self._link, query, params, limit, self._secrets)
            except BaseException:
                self.close()  # a lost link, a refused query: the next read starts on a new connection
                raise
            call.rows = len(rows)
        return rows

    def close(self) -> None:
        link, self._link = self._link, None
        if link is not None:
            with contextlib.suppress(Exception):  # gone already: nothing more to let go of
                link.close()


def _opened(connection: str, secrets: List[str]) -> Any:
    try:
        return _connect(connection)
    except SqlServerError:
        raise
    except Exception as exc:  # noqa: BLE001  (network, login, driver that does not load: all reported the same way)
        said = hide(str(exc), *secrets)
        advice = _explained(said) if windows_auth(connection) else ""
        if advice:
            raise SqlServerError("Database not reachable with Windows authentication: %s. Driver: %s" % (advice, said)) from exc
        raise SqlServerError("Database not reachable: %s" % said) from exc


def _sent(link: Any, query: str, params: interfaces.Params, secrets: List[str]) -> Any:
    """The cursor of a query sent to the database."""
    try:
        cursor = link.cursor()
        if params is None:
            cursor.execute(query)
        else:
            cursor.execute(query, params)
        return cursor
    except Exception as exc:  # noqa: BLE001  (rights, query)
        raise SqlServerError("Database not readable: %s" % hide(str(exc), *secrets)) from exc


class _Stream:
    """The rows of one query as they come (interfaces.Stream): size rows taken from the driver at a time, which reads
    the answer of the server as it is asked for it, on a connection of its own closed when the rows are all taken, when
    reading fails, or at close(). Recorded by the monitoring once it ends, with the rows taken."""

    def __init__(self, connection: str, query: str, params: interfaces.Params, size: int, target: str) -> None:
        if size < 1:
            raise SqlServerError("A stream reads at least one row at a time, not %s." % size)
        self._size = size
        self._secrets = _secrets(connection)
        self._link: Any = None
        self._cursor: Any = None
        self._ended = False
        self.columns: List[str] = []
        self._watch = calls.watch("sqlserver", target)
        self._call = self._watch.__enter__()
        self._taken = 0
        try:
            self._link = _opened(connection, self._secrets)
            self._cursor = _sent(self._link, query, params, self._secrets)
            self.columns = [column[0] for column in self._cursor.description or ()]
        except BaseException as exc:
            self._end(exc)
            raise

    def __iter__(self) -> Iterator[Dict[str, Any]]:
        try:
            while not self._ended:
                try:
                    page = self._cursor.fetchmany(self._size)
                except Exception as exc:  # noqa: BLE001  (a lost link, a value the driver cannot read)
                    raise SqlServerError("Database not readable: %s" % hide(str(exc), *self._secrets)) from exc
                if not page:
                    break
                for row in page:
                    self._taken += 1
                    yield dict(zip(self.columns, row, strict=True))
        except GeneratorExit:  # the caller stopped taking rows: not a failure
            self.close()
            raise
        except BaseException as exc:
            self._end(exc)
            raise
        self.close()

    def close(self) -> None:
        self._end(None)

    def _end(self, exc: Optional[BaseException]) -> None:
        if self._ended:
            return
        self._ended = True
        if self._link is not None:
            with contextlib.suppress(Exception):  # gone already: nothing more to let go of
                self._link.close()
        self._call.rows = self._taken
        if exc is None:
            self._watch.__exit__(None, None, None)
        else:
            self._watch.__exit__(type(exc), exc, exc.__traceback__)


@dataclass(frozen=True)
class Database:
    """A SQL Server database as an interfaces.Database (read only)."""

    connection: str = field(repr=False)
    target: str = "SQL Server"

    def read(self, query: str, params: interfaces.Params = None, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        return read(self.connection, query, limit, self.target, params)

    def stream(self, query: str, params: interfaces.Params = None, size: int = interfaces.STREAM_ROWS) -> _Stream:
        """The rows of a query as they come (interfaces.Streamable): a result of any size."""
        return _Stream(self.connection, query, params, size, self.target)

    @contextlib.contextmanager
    def session(self) -> Iterator[Session]:
        """Several reads on one connection, closed at the end of the block (a load that reads several tables)."""
        found = Session(self.connection, self.target)
        try:
            yield found
        finally:
            found.close()

    def close(self) -> None:
        """Nothing kept open: each read has its own connection."""


def status() -> str:
    """Whether this machine can read SQL Server, for the diagnostic (never connects)."""
    return "mssql-python" if _module(DRIVER) is not None else "no SQL Server driver (extra sqlserver not installed)"


def diagnose(connection: str) -> Tuple[str, str]:
    """For check: whether this machine can sign in as the connection asks, and as whom (never connects): the driver, then
    the Windows identity for Trusted_Connection=yes, or the SQL login."""
    if _module(DRIVER) is None:
        return ERROR, status()
    try:
        string, _ = for_mssql(connection)
    except SqlServerError as exc:
        return ERROR, hide(str(exc), *_secrets(connection))
    if not windows_auth(string):
        login = next((value for key, value in _pairs(string) if key.lower() == "uid"), "")
        return OK, "mssql-python, SQL login %s" % (login or "(no UID given)")
    found, which = windows_identity()
    if found:
        return OK, "mssql-python, Windows authentication as %s" % which
    return ERROR, "mssql-python, Windows authentication impossible here (%s): %s" % (which, KERBEROS_HOW)


if TYPE_CHECKING:  # pragma: no cover - mypy proves the interface is kept
    _database: interfaces.Database = Database("")
    _streamable: interfaces.Streamable = Database("")
    _stream: interfaces.Stream = _Stream("", "", None, 1, "")
