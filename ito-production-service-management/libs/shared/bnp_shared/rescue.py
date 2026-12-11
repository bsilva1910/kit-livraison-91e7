"""The start of an application kept for whoever has to understand why it did not start (20/11/2026, Bruno: « tprm ne
démarre pas, et je n'ai aucun dev pour checker, donc je veux être autonome »).

An application that fails at start-up answers nothing: its error is only in the output of its container, which the
person who follows it cannot read. The start script of the image therefore launches the application through this
module:

    exec python -m bnp_shared.rescue -- sh -c 'my-app init-db && exec uvicorn ...'

The command runs as before and its output goes where it went (the output of the container). This module keeps its
first and its last lines, every one through hide() first, and writes the first ones in <DATA_DIR>/logs/startup.log,
which the running application serves at /health/logs (logs.report).

When the command ends on an error, the container stays up with a rescue page instead of stopping: /health and
/health/info answer 503 (the health check of the image fails, a monitoring reads an error, never a version in
service), /health/logs gives the kept output and the end of the technical journal to a call that presents
MONITORING_TOKEN (monitoring.read_logs, IA Project Hub), and any other address says in one sentence that the
application did not start, with nothing of the output. A stop asked from outside (SIGTERM) is passed to the command
and ends the container as before.

Standard library only, and no settings read through the application: wrong settings are the first reason not to start.
"""

from __future__ import annotations

import argparse
import hmac
import json
import os
import re
import signal
import subprocess
import sys
from collections import deque
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, BinaryIO, Deque, Dict, List, Optional, Sequence, Type

from bnp_shared.masking import hide

SCHEMA = 1  # the shape of what /health/logs answers, here and in logs.report
HEAD = 300  # first lines kept: the start, where a refusal of the settings or of the database is written
TAIL = 300  # last lines kept: the trace of what stopped an application that had started
JOURNAL_BYTES = 500_000  # the end of the technical journal given with them
TOKEN_HEADER = "X-Monitoring-Token"  # noqa: S105 (a header name; the same as monitoring.TOKEN_HEADER)
STARTUP_FILE = "startup.log"
STARTED_FILE = "startup.at"  # when the last start began (0.29.0): beside startup.log, on the volume of the application
JOURNAL_FILE = "app.log"
EXAMPLES = (".env.example", "env.example")  # where an application declares its settings, in its folder (/app)
DECLARED = re.compile(r"^#?\s*([A-Z][A-Z0-9_]*)=", re.M)
NOT_STARTED = "the application did not start"


class Kept:
    """The output of the command: its first lines and its last ones, the middle counted and let go."""

    def __init__(self, head: int = HEAD, tail: int = TAIL) -> None:
        self.head: List[str] = []
        self.tail: Deque[str] = deque(maxlen=tail)
        self.room = head
        self.count = 0

    def add(self, line: str) -> bool:
        """Keeps a line; true when it is one of the first ones (those written in the start-up file)."""
        self.count += 1
        if len(self.head) < self.room:
            self.head.append(line)
            return True
        self.tail.append(line)
        return False

    def lines(self) -> List[str]:
        gone = self.count - len(self.head) - len(self.tail)
        return self.head + (["... %d lines not kept ..." % gone] if gone else []) + list(self.tail)


SECRET_NAMES = ("PASSWORD", "PWD", "SECRET", "TOKEN", "KEY")


def secrets() -> List[str]:
    """The values of the environment a name says secret: taken out of every kept line, whatever wrote them."""
    return [value for name, value in os.environ.items() if len(value) >= 8 and secret_name(name)]


def secret_name(name: str) -> bool:
    return any(word in name.upper() for word in SECRET_NAMES)


def mark_start(folder: Optional[Path], at: datetime) -> None:
    """Writes when this start began (0.29.0, Bruno, 01/12/2026: « je vois même pas d'essai de démarrage »): the
    volume is shared by the containers of the application, so a start that failed or was replaced is still dated."""
    if folder is None:
        return
    try:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / STARTED_FILE).write_text(at.isoformat(timespec="seconds"), encoding="utf-8")
    except OSError:
        return


def start_of(folder: Optional[Path]) -> str:
    """When the last start began, as mark_start wrote it; empty when no start was dated (before 0.29.0)."""
    if folder is None:
        return ""
    try:
        return (folder / STARTED_FILE).read_text(encoding="utf-8").strip()[:40]
    except OSError:
        return ""


def variables(folder: Optional[Path] = None) -> List[Dict[str, Any]]:
    """The settings the application declares in its .env.example (0.29.0, Bruno, 01/12/2026: « visualiser les
    variables du .env ou du docker compose »), with what the container really has: a value whose name says secret is
    never given, only that it is set; every other one goes through hide(). Nothing when no example is found."""
    where = folder or Path.cwd()
    for name in EXAMPLES:
        try:
            written = (where / name).read_text(encoding="utf-8")
        except OSError:
            continue
        found: List[Dict[str, Any]] = []
        for key in dict.fromkeys(DECLARED.findall(written)):
            value = os.environ.get(key)
            if value is None:
                found.append({"name": key, "set": False, "secret": secret_name(key), "value": ""})
            elif secret_name(key):
                found.append({"name": key, "set": bool(value), "secret": True, "value": ""})
            else:
                found.append({"name": key, "set": True, "secret": False, "value": hide(value, *secrets())[:300]})
        return found
    return []


def logs_dir() -> Optional[Path]:
    """<DATA_DIR>/logs, where the application writes its technical journal; None when DATA_DIR is not set."""
    data = os.environ.get("DATA_DIR", "")
    return Path(data) / "logs" if data else None


def tail_of(path: Optional[Path], size: int = JOURNAL_BYTES) -> List[str]:
    """The last lines of a file, oldest first; nothing when it is not there."""
    if path is None:
        return []
    try:
        with path.open("rb") as file:
            file.seek(0, 2)
            start = max(0, file.tell() - size)
            file.seek(start)
            written = file.read().decode("utf-8", errors="replace").splitlines()
    except OSError:
        return []
    return written[1:] if start and written else written


class Runner:
    """The command of the application, its output relayed and kept, a stop asked from outside passed to it."""

    def __init__(
        self, command: Sequence[str], kept: Kept, out: BinaryIO, startup: Optional[Path] = None, secrets: Sequence[str] = ()
    ) -> None:
        self.command = list(command)
        self.kept = kept
        self.out = out
        self.startup = startup
        self.secrets = tuple(secrets)
        self.stopping = False
        self.child: Optional[subprocess.Popen[bytes]] = None

    def stop(self, *_: Any) -> None:
        """SIGTERM or SIGINT: the command is asked to stop, and no rescue page follows; once the command has ended
        (the rescue page is what runs), the container stops."""
        self.stopping = True
        if self.child is not None and self.child.poll() is None:
            self.child.terminate()
        else:
            raise SystemExit(143)

    def run(self) -> int:
        mark_start(self.startup.parent if self.startup else None, datetime.now())
        file = _opened(self.startup)
        try:
            self.child = subprocess.Popen(self.command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)  # noqa: S603
            assert self.child.stdout is not None  # noqa: S101 (asked just above)
            for raw in self.child.stdout:
                self.out.write(raw)
                self.out.flush()
                line = hide(raw.decode("utf-8", errors="replace").rstrip("\r\n"), *self.secrets)
                if self.kept.add(line) and file is not None:
                    file = _written(file, line)
            return self.child.wait()
        except OSError as exc:  # the command itself cannot be launched
            self.kept.add("%s: %s" % (type(exc).__name__, exc))
            return 127
        finally:
            if file is not None:
                file.close()


def _opened(path: Optional[Path]) -> Optional[Any]:
    """The start-up file, emptied at each start; None when it cannot be written (no volume): the output is still kept
    here and relayed."""
    if path is None:
        return None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        return path.open("w", encoding="utf-8")
    except OSError:
        return None


def _written(file: Any, line: str) -> Optional[Any]:
    try:
        file.write(line + "\n")
        file.flush()
    except OSError:
        file.close()
        return None
    return file


def answer(kept: Kept, code: int, at: datetime, journal: Optional[Path]) -> Dict[str, Any]:
    """What /health/logs answers for an application that did not start (logs.report: the same shape, running true)."""
    return {
        "schema": SCHEMA,
        "running": False,
        "exit": code,
        "at": at.isoformat(timespec="seconds"),
        "startup": kept.lines(),
        "journal": tail_of(journal),
        "startup_at": start_of(journal.parent if journal else None),
        "variables": variables(),
    }


def handler_of(kept: Kept, code: int, at: datetime, token: str, journal: Optional[Path]) -> Type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def _send(self, status: int, body: bytes, kind: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _json(self, status: int, found: Dict[str, Any]) -> None:
            self._send(status, json.dumps(found).encode("utf-8"), "application/json")

        def do_GET(self) -> None:  # noqa: N802 (the name http.server calls)
            path = self.path.split("?", 1)[0].rstrip("/")
            if path.endswith("/health/logs"):
                given = self.headers.get(TOKEN_HEADER, "")
                if not token or not hmac.compare_digest(given.encode(), token.encode()):
                    self._json(403, {"detail": "monitoring token"})
                else:
                    self._json(200, answer(kept, code, at, journal))
            elif path.endswith(("/health", "/health/info", "/health/details")):
                self._json(503, {"status": "error", "rescue": True, "problem": NOT_STARTED})
            else:
                self._send(
                    503,
                    (
                        "This application did not start (%s). Its technical administrator reads why in IA "
                        "Project Hub, Tech admin > Logs." % at.strftime("%d/%m/%Y %H:%M")
                    ).encode("utf-8"),
                    "text/plain; charset=utf-8",
                )

        do_HEAD = do_GET  # noqa: N815
        do_POST = do_GET  # noqa: N815

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 (the name of http.server)
            """Nothing: a monitoring that reads every minute would fill the output of the container."""

    return Handler


def server(port: int, kept: Kept, code: int, at: datetime, token: str, journal: Optional[Path]) -> ThreadingHTTPServer:
    return ThreadingHTTPServer(("0.0.0.0", port), handler_of(kept, code, at, token, journal))  # noqa: S104 (a container)


def main(argv: Optional[Sequence[str]] = None, out: Optional[BinaryIO] = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m bnp_shared.rescue", description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=8000, help="where the application listens (the rescue page too)")
    parser.add_argument("command", nargs=argparse.REMAINDER, help="-- the command that starts the application")
    args = parser.parse_args(argv)
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        parser.error("no command given")
    token = os.environ.get("MONITORING_TOKEN", "").strip()
    folder = logs_dir()
    kept = Kept()
    runner = Runner(command, kept, out or sys.stdout.buffer, folder / STARTUP_FILE if folder else None, secrets())
    signal.signal(signal.SIGTERM, runner.stop)
    signal.signal(signal.SIGINT, runner.stop)
    code = runner.run()
    if code == 0 or runner.stopping:
        return code if code >= 0 else 128 - code  # ended by a signal: the code a shell gives (143 for SIGTERM)
    sys.stderr.write(
        "bnp_shared.rescue: the command ended with code %d; the rescue page answers on port %d "
        "(/health/logs with the monitoring token).\n" % (code, args.port)
    )
    sys.stderr.flush()
    found = server(args.port, kept, code, datetime.now(), token, folder / JOURNAL_FILE if folder else None)
    try:
        found.serve_forever()
    finally:
        found.server_close()
    return code


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
