"""Copy the data layer into an application: python -m bnp_data.sync <application folder> [...] [--check]

bnp-data travels with each application (the workstation of the bank downloads nothing), as bnp-shared does: it lives in
<application>/libs/datalayer/bnp_data, an exact copy of this package. The copy is never edited by hand: a change is made
here, released with a new version, then copied into the applications that need it (and only those). --check only says
whether the copy is exactly this version (exit 1 if not), so that no local change hides in an application.

An application says its table prefix in its pyproject.toml ([tool.bnp-data] prefix, bnp_data.app): the copy is refused
without it, so that a copy never starts on tables it does not own.
"""

from __future__ import annotations

import filecmp
import shutil
import sys
from pathlib import Path
from typing import List, Optional

from bnp_data import __version__, app

PACKAGE = Path(__file__).resolve().parent
TARGET = Path("libs") / "datalayer" / "bnp_data"
IGNORED = shutil.ignore_patterns("__pycache__", "*.pyc")


def differences(folder: Path) -> List[str]:
    """Files that differ between this package and the copy in the application (relative paths)."""
    target = folder / TARGET
    if not target.is_dir():
        return ["(no copy)"]
    found: List[str] = []

    def walk(compare: filecmp.dircmp[str], prefix: str) -> None:
        for name in compare.left_only + compare.right_only + compare.diff_files + compare.funny_files:
            if name != "__pycache__":
                found.append(prefix + name)
        for name, sub in compare.subdirs.items():
            if name != "__pycache__":
                walk(sub, prefix + name + "/")

    walk(filecmp.dircmp(str(PACKAGE), str(target), ignore=["__pycache__"]), "")
    return sorted(found)


def sync(folder: Path) -> Path:
    """Replaces the copy of the application by this package; refused without the prefix of the application."""
    target = folder / TARGET
    if target.resolve() == PACKAGE:
        raise ValueError("run the copy from bnp-data, not from the application: the copy would erase itself")
    try:
        app.prefix(folder)
    except app.SettingMissing as problem:
        raise ValueError(str(problem)) from problem
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(PACKAGE, target, ignore=IGNORED)
    return target


def main(argv: Optional[List[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    check = "--check" in args
    folders = [Path(a) for a in args if a != "--check"]
    if not folders:
        print("usage: python -m bnp_data.sync <application folder> [...] [--check]")
        return 2
    status = 0
    for folder in folders:
        if not (folder / "pyproject.toml").is_file():
            print("  %s: not an application (no pyproject.toml)" % folder)
            status = 2
            continue
        if check:
            diff = differences(folder)
            print("  %s: %s" % (folder.name, "up to date (%s)" % __version__ if not diff else "differs: " + ", ".join(diff)))
            status = status or (1 if diff else 0)
        else:
            try:
                print("  %s -> %s" % (folder.name, sync(folder)))
            except ValueError as problem:
                print("  %s: %s" % (folder.name, problem))
                status = 2
    return status


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
