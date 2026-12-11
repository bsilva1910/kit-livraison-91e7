"""Copy the shared layer into an application: python -m bnp_shared.sync <application folder> [...] [--check]
Write the public library: python -m bnp_shared.sync --public [folder] [--check]

bnp-shared travels with each application (the workstation of the bank downloads nothing): it lives in
<application>/libs/shared/bnp_shared, an exact copy of this package. The copy is never edited by hand: a change is made
here, released with a new version, then copied into the applications that need it (and only those). --check only says
whether the copy is exactly this version (exit 1 if not), so that no local change hides in an application.

--public writes the part of bnp-shared that can live anywhere, under a neutral name (PUBLIC_NAME): the interfaces, the
calls of the connectors, the masking, and the connectors in their own folder. It goes to public/ by default, or to the
clone of the public repository. Its README and pyproject are written by hand in public/; the rest is never edited by
hand and comes from here. Nothing internal may go out: a text that names the company, its tools, its applications or
its people is refused (INTERNAL), and the sources are written so that none does.
"""

from __future__ import annotations

import filecmp
import re
import shutil
import sys
from pathlib import Path
from typing import Dict, List, Optional

from bnp_shared import __version__

PACKAGE = Path(__file__).resolve().parent
TARGET = Path("libs") / "shared" / "bnp_shared"
IGNORED = shutil.ignore_patterns("__pycache__", "*.pyc")

PUBLIC = PACKAGE.parent / "public"
PUBLIC_NAME = "shared_connectors"  # the neutral name of the public library
PUBLIC_MODULES = ("calls", "interfaces", "masking")
PUBLIC_CONNECTORS = ("fileshare", "postgres", "s3", "sharepoint", "sqlserver")
PUBLIC_KEPT = ("README.md", "pyproject.toml")  # written by hand in public/
INTERNAL = re.compile(
    r"(?i)(bnp[\w-]*|\bbank\b|\bbanque\b|sso_cib|cto office|artifactory|\bbruno\b|lamarck|\btprm\b|govco|"
    r"snow certif|e2e mapping|project hub|risk 360|servicenow|\beurope\\)"
)
PUBLIC_INIT = '''"""Connectors that keep one interface: files on a share, S3 or SharePoint; SQL Server and PostgreSQL databases.

Code against the interfaces (%(name)s.interfaces); only the line that makes a store or a database names a connector
(%(name)s.connectors). Each connector loads its driver only when used, and tells its calls through %(name)s.calls.
"""

__version__ = "%(version)s"
'''
PUBLIC_CONNECTORS_INIT = '''"""The connectors, one module each: %(names)s."""
'''


def _neutral(text: str) -> str:
    return re.sub(r"\bbnp_shared\b", PUBLIC_NAME, text)


def public_texts() -> Dict[str, str]:
    """The generated files of the public library, by their path in it."""
    texts = {
        "%s/__init__.py" % PUBLIC_NAME: PUBLIC_INIT % {"name": PUBLIC_NAME, "version": __version__},
        "%s/connectors/__init__.py" % PUBLIC_NAME: PUBLIC_CONNECTORS_INIT % {"names": ", ".join(PUBLIC_CONNECTORS)},
    }
    for name in PUBLIC_MODULES:
        texts["%s/%s.py" % (PUBLIC_NAME, name)] = _neutral((PACKAGE / ("%s.py" % name)).read_text(encoding="utf-8"))
    for name in PUBLIC_CONNECTORS:
        texts["%s/connectors/%s.py" % (PUBLIC_NAME, name)] = _neutral((PACKAGE / ("%s.py" % name)).read_text(encoding="utf-8"))
    return texts


def leaks(texts: Dict[str, str]) -> List[str]:
    """What would say something internal, file: word."""
    return ["%s: %s" % (path, found.group(0)) for path, text in sorted(texts.items()) for found in INTERNAL.finditer(text)]


def _public_all() -> Dict[str, str]:
    texts = public_texts()
    for name in PUBLIC_KEPT:
        texts[name] = (PUBLIC / name).read_text(encoding="utf-8")
    return texts


def public_differences(folder: Path) -> List[str]:
    """Files of the public library that are missing, different or extra in folder."""
    expected = _public_all()
    found = [
        path for path, text in expected.items() if not (folder / path).is_file() or (folder / path).read_text(encoding="utf-8") != text
    ]
    package = folder / PUBLIC_NAME
    if package.is_dir():
        found += [
            str(path.relative_to(folder))
            for path in package.rglob("*")
            if path.is_file() and "__pycache__" not in path.parts and str(path.relative_to(folder)) not in expected
        ]
    return sorted(found)


def publish(folder: Path) -> Path:
    """Writes the public library in folder, refused when any of it says something internal."""
    texts = _public_all()
    found = leaks(texts)
    if found:
        raise ValueError("internal words in the public library: " + ", ".join(found))
    if (folder / PUBLIC_NAME).exists():
        shutil.rmtree(folder / PUBLIC_NAME)
    for path, text in texts.items():
        if (folder / path).resolve() != (PUBLIC / path).resolve() or path not in PUBLIC_KEPT:
            (folder / path).parent.mkdir(parents=True, exist_ok=True)
            (folder / path).write_text(text, encoding="utf-8")
    return folder


def main_public(args: List[str]) -> int:
    check = "--check" in args
    folders = [Path(a) for a in args if a not in ("--check", "--public")] or [PUBLIC]
    status = 0
    for folder in folders:
        if check:
            diff = public_differences(folder)
            print("  %s: %s" % (folder, "up to date (%s)" % __version__ if not diff else "differs: " + ", ".join(diff)))
            status = status or (1 if diff else 0)
            continue
        try:
            print("  public library -> %s" % publish(folder))
        except ValueError as problem:
            print("  %s: %s" % (folder, problem))
            status = 2
    return status


def differences(app: Path) -> List[str]:
    """Files that differ between this package and the copy in the application (relative paths)."""
    target = app / TARGET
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


def sync(app: Path) -> Path:
    target = app / TARGET
    if target.resolve() == PACKAGE:
        raise ValueError("run the copy from bnp-shared, not from the application: the copy would erase itself")
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(PACKAGE, target, ignore=IGNORED)
    return target


def main(argv: Optional[List[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if "--public" in args:
        return main_public(args)
    check = "--check" in args
    folders = [Path(a) for a in args if a != "--check"]
    if not folders:
        print(
            "usage: python -m bnp_shared.sync <application folder> [...] [--check]\n"
            "       python -m bnp_shared.sync --public [folder] [--check]"
        )
        return 2
    status = 0
    for app in folders:
        if not (app / "pyproject.toml").is_file():
            print("  %s: not an application (no pyproject.toml)" % app)
            status = 2
            continue
        if check:
            diff = differences(app)
            print("  %s: %s" % (app.name, "up to date (%s)" % __version__ if not diff else "differs: " + ", ".join(diff)))
            status = status or (1 if diff else 0)
        else:
            try:
                print("  %s -> %s" % (app.name, sync(app)))
            except ValueError as problem:
                print("  %s: %s" % (app.name, problem))
                status = 2
    return status


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
