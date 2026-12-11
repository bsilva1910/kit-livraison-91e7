"""Reading and writing files on a network share, with the standard library only: nothing to install.

The application names the root of the share, and only that changes between the workstation and the server, never the
code: \\\\server\\share\\folder on the workstation (Windows reads it as it is), the folder where the integrator mounted
the share on a Linux server (/mnt/share/folder). A path is written from the root (Imports/2026/a.xlsx, with / or \\);
a path that would leave the root is refused.

- A file written appears whole or not at all: it is written beside its place under a hidden name, then put in place.
  Those files being written, and the lock files Office leaves beside an open document (~$name.xlsx), are never listed.
- A share that does not answer is said within timeout seconds, instead of holding the application: the root is looked
  at first, and only then is the file read or written (a large copy is not cut by the timeout).
- A missing file, a refused access, a file opened in another program (Excel) are each said in their own words.

    share = fileshare.Share(root=settings.imports_root)   # \\\\srv\\data\\in on the workstation, /mnt/data/in on the server
    for found in fileshare.files(share, "2026", "*.xlsx", target="Imports"):
        data = fileshare.read(share, found.path, target="Imports")
"""

from __future__ import annotations

import contextlib
import fnmatch
import os
import shutil
import tempfile
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, BinaryIO, Callable, Dict, List, Tuple

from bnp_shared import calls, interfaces
from bnp_shared.masking import hide

TIMEOUT = 15  # seconds for the share to answer before the application is told it is not reachable
PART = ".part"  # the end of the hidden name of a file being written
LOCKED = 32  # the Windows error of a file opened by another program (ERROR_SHARING_VIOLATION)
OK, ERROR = "ok", "error"  # the states of diagnostics, written here so that the connector needs nothing of it


class FileShareError(interfaces.StoreError):
    """The share could not be used: not reachable, rights, path. Says which share and what to do."""


class FileShareNotFound(FileShareError, interfaces.NotFound):
    """No file at this path."""


@dataclass(frozen=True)
class Share:
    """The root of a share: \\\\server\\share\\folder on the workstation, the mount point on the server."""

    root: str
    timeout: int = TIMEOUT


ShareFile = interfaces.StoredFile  # path from the root, folder/name, what read() and download() take


def _windows() -> bool:
    return os.name == "nt"


def _probe(root: str) -> bool:
    return os.path.isdir(root)


def _reach(share: Share) -> Path:
    """The root, once it has answered: a share that is not mounted, or a server that is down, is said in timeout seconds
    at most (the look stays behind in the background if the network holds it)."""
    root = share.root.strip()
    if not root:
        raise FileShareError("No root given for the share.")
    if root.startswith(("\\\\", "//")) and not _windows():
        raise FileShareError(
            "%s is a Windows path, read on the workstation only: on a server the share is mounted by "
            "the integrator, and the root is the folder where it is mounted (/mnt/...)." % root
        )
    answer: Dict[str, bool] = {}
    look = threading.Thread(target=lambda: answer.update(found=_probe(root)), daemon=True, name="fileshare-probe")
    look.start()
    look.join(share.timeout)
    if look.is_alive():
        raise FileShareError("The share %s did not answer in %d seconds (server down, or network)." % (root, share.timeout))
    if not answer.get("found"):
        raise FileShareError(
            "The share %s is not reachable: not mounted, not shared with this account, or the folder does not exist." % root
        )
    return Path(root)


def _parts(path: str) -> List[str]:
    parts = [part for part in path.replace("\\", "/").split("/") if part not in ("", ".")]
    if ".." in parts or any(":" in part for part in parts):
        raise FileShareError("The path %s leaves the share: write it from its root (folder/name)." % path)
    return parts


def _place(root: Path, path: str, file: bool = True) -> Path:
    parts = _parts(path)
    if file and not parts:
        raise FileShareError("A file path is needed (folder/name), not '%s'." % path)
    return root.joinpath(*parts)


def _relative(parts: List[str], name: str) -> str:
    return "/".join([*parts, name])


def _hidden(name: str) -> bool:
    """A file being written by us, or the lock file Office leaves beside an open document."""
    return (name.startswith(".") and name.endswith(PART)) or name.startswith("~$")


def _failed(exc: OSError, share: Share, path: str) -> FileShareError:
    """The error of the system said in our words."""
    detail = hide(str(exc))[:300]
    if isinstance(exc, FileNotFoundError):
        return FileShareNotFound("No file %s on the share %s." % (path, share.root))
    if isinstance(exc, IsADirectoryError):
        return FileShareError("%s is a folder, not a file." % path)
    if getattr(exc, "winerror", None) == LOCKED:
        return FileShareError("%s is open in another program (Excel?): close it and try again." % path)
    if isinstance(exc, PermissionError):
        return FileShareError(
            "The share %s refused the access to %s (rights of the account, or the file is open in "
            "another program): %s" % (share.root, path, detail)
        )
    return FileShareError("The share %s could not be used for %s: %s" % (share.root, path, detail))


def _guard[T](share: Share, path: str, run: Callable[[Path], T]) -> T:
    root = _reach(share)
    try:
        return run(root)
    except OSError as exc:
        raise _failed(exc, share, path) from exc


def _store(place: Path, fill: Callable[[BinaryIO], None]) -> None:
    """Writes beside the place under a hidden name, then puts the file in place: never half a file under its name."""
    place.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=str(place.parent), prefix="." + place.name + ".", suffix=PART)
    try:
        with os.fdopen(handle, "wb") as out:
            fill(out)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temporary, place)
    except BaseException:
        with contextlib.suppress(OSError):
            os.remove(temporary)
        raise


def files(share: Share, folder: str = "", pattern: str = "*", target: str = "File share") -> List[ShareFile]:
    """The files of one folder (its sub-folders are not entered) whose name matches pattern (*.xlsx), by name. The
    call is recorded by the monitoring under target, a label chosen by the application."""

    def run(root: Path) -> List[ShareFile]:
        parts = _parts(folder)
        found: List[ShareFile] = []
        with os.scandir(root.joinpath(*parts)) as entries:
            for entry in entries:
                if _hidden(entry.name) or not entry.is_file() or not fnmatch.fnmatch(entry.name.lower(), pattern.lower()):
                    continue
                facts = entry.stat()
                found.append(
                    ShareFile(entry.name, _relative(parts, entry.name), facts.st_size, datetime.fromtimestamp(facts.st_mtime, tz=UTC))
                )
        return sorted(found, key=lambda f: f.name.lower())

    with calls.watch("fileshare", target) as call:
        listed = _guard(share, folder or "/", run)
        call.rows = len(listed)
    return listed


def read(share: Share, path: str, target: str = "File share") -> bytes:
    """The content of one file (folder/name); FileShareNotFound when there is none."""
    with calls.watch("fileshare", target):
        return _guard(share, path, lambda root: _place(root, path).read_bytes())


def write(share: Share, path: str, data: bytes, target: str = "File share") -> None:
    """Stores data at folder/name, replacing the file already there, the missing folders made."""

    def fill(out: BinaryIO) -> None:
        out.write(data)

    with calls.watch("fileshare", target):
        _guard(share, path, lambda root: _store(_place(root, path), fill))


def upload(share: Share, source: Path, path: str, target: str = "File share") -> None:
    """Copies a file of the machine to folder/name on the share, whole or not at all."""
    if not Path(source).is_file():
        raise FileShareError("Nothing to copy: %s is not a file." % source)

    def run(root: Path) -> None:
        with open(source, "rb") as given:
            _store(_place(root, path), lambda out: shutil.copyfileobj(given, out))

    with calls.watch("fileshare", target):
        _guard(share, path, run)


def download(share: Share, path: str, destination: Path, target: str = "File share") -> None:
    """Copies folder/name of the share to destination on the machine, whole or not at all; the folder is made."""

    def run(root: Path) -> None:
        with open(_place(root, path), "rb") as given:
            _store(Path(destination), lambda out: shutil.copyfileobj(given, out))

    with calls.watch("fileshare", target):
        _guard(share, path, run)


@dataclass(frozen=True)
class Store:
    """A share as an interfaces.FileStore."""

    share: Share
    target: str = "File share"

    def files(self, folder: str = "", pattern: str = "*") -> List[interfaces.StoredFile]:
        return files(self.share, folder, pattern, self.target)

    def read(self, path: str) -> bytes:
        return read(self.share, path, self.target)

    def write(self, path: str, data: bytes) -> None:
        write(self.share, path, data, self.target)


def diagnose(share: Share, writes: bool = False) -> Tuple[str, str]:
    """For check: whether the share answers, and whether this account may write in it (nothing is written); writes:
    the application writes there, so a share it may only read is an error."""
    try:
        root = _reach(share)
    except FileShareError as exc:
        return ERROR, str(exc)
    if os.access(root, os.W_OK):
        return OK, "%s answers, writable" % share.root
    return ERROR if writes else OK, "%s answers, read only for this account" % share.root


if TYPE_CHECKING:  # pragma: no cover - mypy proves the interface is kept
    _kept: interfaces.FileStore = Store(Share(""))
