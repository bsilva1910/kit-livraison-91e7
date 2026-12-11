"""The browser-tab icon of an application: python -m bnp_ui.icon <application folder> [...] [--check]

Two letters in white on a rounded square: green for an application, violet for its prototype, so the two tabs look
alike and never get mixed up. Since 0.12.0 an application also has a blue icon for its development (and demonstration)
servers and an orange one for its acceptance servers; bnp_ui.env.mark says which one a screen links to, from the
ENVIRONMENT of the server. Each application says which kind it is in its pyproject.toml:

    [tool.bnp-ui]
    icon = "TP"          # the two letters, the same in the prototype and the application
    kind = "proto"       # "proto" or "app"

The command writes apps/<package>/<package>/ui_web/static/favicon.svg, and for an application favicon-dev.svg and
favicon-uat.svg beside it; --check only says whether those files are up to date (exit 1 if not). The colours are the
tokens of the group Environnements of tokens.css, never written here.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from bnp_ui import tokens
from bnp_ui.responsive import ConfigError, parse_table

TABLE = "tool.bnp-ui"
KINDS = ("app", "proto")
# The colour of each icon: the kind gives favicon.svg, an application also has one per environment outside production
TONES = {"app": "--env-prod", "proto": "--env-proto", "dev": "--env-dev", "uat": "--env-uat"}
_LETTERS = re.compile(r"^[A-Z0-9]{1,2}$")
FAVICON = "favicon.svg"


def colour(name: str) -> str:
    names = tokens.by_name(tokens.load())
    return tokens.resolve(names[name].value, names)


def svg(letters: str, tone: str) -> str:
    """The icon, 40 x 40 drawn to be read at 16 px: bold letters as large as the square allows. `tone` is a kind (app,
    proto) or an environment outside production (dev, uat)."""
    if not _LETTERS.match(letters):
        raise ConfigError("[%s] icon: one or two capital letters or digits are expected, not %r" % (TABLE, letters))
    if tone not in TONES:
        raise ConfigError("[%s] kind: %s is expected, not %r" % (TABLE, " or ".join(KINDS), tone))
    size = 26 if len(letters) == 1 else 21
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40" role="img" aria-label="%s">'
        '<rect width="40" height="40" rx="8" fill="%s"/>'
        '<text x="20" y="%s" text-anchor="middle" font-family="Segoe UI, Arial, Helvetica, sans-serif" '
        'font-size="%d" font-weight="700" letter-spacing="-0.5" fill="%s">%s</text></svg>\n'
        % (letters, colour(TONES[tone]), "29" if len(letters) == 1 else "27.5", size, colour("--white"), letters)
    )


def read(app: Path) -> Tuple[str, str]:
    """The letters and the kind declared in <app>/pyproject.toml."""
    project = app / "pyproject.toml"
    if not project.is_file():
        raise ConfigError("%s: no pyproject.toml" % app)
    values: Dict[str, object] = parse_table(project.read_text(encoding="utf-8"), TABLE)
    letters, kind = values.get("icon"), values.get("kind")
    if not isinstance(letters, str) or not isinstance(kind, str):
        raise ConfigError('%s: [%s] needs icon = "XY" and kind = "app" or "proto"' % (app, TABLE))
    if kind not in KINDS:
        raise ConfigError("%s: [%s] kind: %s is expected, not %r" % (app, TABLE, " or ".join(KINDS), kind))
    return letters, kind


def icons(letters: str, kind: str) -> Dict[str, str]:
    """The files of the static folder and their drawing: favicon.svg, and the dev and uat ones of an application."""
    drawn = {FAVICON: svg(letters, kind)}
    if kind == "app":
        drawn.update({"favicon-%s.svg" % env: svg(letters, env) for env in ("dev", "uat")})
    return drawn


def target(app: Path) -> Path:
    """apps/<package>/<package>/ui_web/static/favicon.svg: the only static folder of the application."""
    found = sorted(app.glob("apps/*/*/ui_web/static"))
    if len(found) != 1:
        raise ConfigError("%s: expected one apps/<package>/<package>/ui_web/static folder, found %d" % (app, len(found)))
    return found[0] / FAVICON


def check(app: Path) -> List[str]:
    """What is wrong with the icons of the application; empty when they are the ones the kit draws."""
    try:
        letters, kind = read(app)
        path = target(app)
        drawn = icons(letters, kind)
    except ConfigError as exc:
        return [str(exc)]
    problems = []
    for name, drawing in drawn.items():
        file = path.parent / name
        if not file.is_file():
            problems.append("%s is missing (python -m bnp_ui.icon %s)" % (file, app))
        elif file.read_text(encoding="utf-8") != drawing:
            problems.append("%s is not the icon of the kit (python -m bnp_ui.icon %s)" % (file, app))
    return problems


def write(app: Path) -> Path:
    letters, kind = read(app)
    path = target(app)
    for name, drawing in icons(letters, kind).items():
        (path.parent / name).write_text(drawing, encoding="utf-8")
    return path


def main(argv: Optional[List[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    only_check = "--check" in args
    folders = [Path(a) for a in args if a != "--check"]
    if not folders:
        print("usage: python -m bnp_ui.icon <application folder> [...] [--check]")
        return 2
    status = 0
    for app in folders:
        if only_check:
            problems = check(app)
            print("  %s: %s" % (app.name, "up to date" if not problems else "; ".join(problems)))
            status = status or (1 if problems else 0)
            continue
        try:
            print("  %s -> %s" % (app.name, write(app)))
        except ConfigError as exc:
            print("  %s: %s" % (app.name, exc))
            status = 2
    return status


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
