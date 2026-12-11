"""Copy the kit into an application: python -m bnp_ui.sync <application folder> [--check]

The kit travels with each application (the workstation of the bank downloads nothing): it lives in
<application>/libs/ui/bnp_ui, an exact copy of this package. The copy is never edited by hand; a change is made here,
then copied again. --check only says whether the copy is up to date (exit 1 if not).
"""

from __future__ import annotations

import filecmp
import shutil
import sys
from pathlib import Path
from typing import List, Optional

PACKAGE = Path(__file__).resolve().parent
TARGET = Path("libs") / "ui" / "bnp_ui"
IGNORED = shutil.ignore_patterns("__pycache__", "*.pyc")


def differences(app: Path) -> List[str]:
    """Files that differ between the kit and the copy in the application (relative paths)."""
    target = app / TARGET
    if not target.is_dir():
        return ["(no copy)"]
    found: List[str] = []

    def walk(compare: filecmp.dircmp, prefix: str) -> None:
        for name in compare.left_only + compare.right_only + compare.diff_files + compare.funny_files:
            if name != "__pycache__":
                found.append(prefix + name)
        for name, sub in compare.subdirs.items():
            if name != "__pycache__":
                walk(sub, prefix + name + "/")

    walk(filecmp.dircmp(str(PACKAGE), str(target), ignore=["__pycache__"]), "")
    return sorted(found)


def sync(app: Path) -> Path:
    target = app / TARGET
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(PACKAGE, target, ignore=IGNORED)
    return target


def main(argv: Optional[List[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    check = "--check" in args
    folders = [Path(a) for a in args if a != "--check"]
    if not folders:
        print("usage: python -m bnp_ui.sync <application folder> [...] [--check]")
        return 2
    status = 0
    for app in folders:
        if not (app / "pyproject.toml").is_file():
            print("  %s: not an application (no pyproject.toml)" % app)
            status = 2
            continue
        if check:
            diff = differences(app)
            print("  %s: %s" % (app.name, "up to date" if not diff else "differs: " + ", ".join(diff)))
            status = status or (1 if diff else 0)
        else:
            print("  %s -> %s" % (app.name, sync(app)))
    return status


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
