"""The kit side of a new application: python -m bnp_ui.new <application folder> --name "<App name>" [--package <name>]

Writes, in an application that has its pyproject.toml but no screen yet:
- libs/ui/bnp_ui, the copy of the kit (as python -m bnp_ui.sync does);
- apps/<package>/<package>/ui_web/templates/base.html, the frame of every screen, as in the applications of the kit:
  the appbar (the two logos, the name beside them, the menu, the account menu with the theme and View as), the
  {% block module %} of a module bar, main.page, the footer;
- apps/<package>/<package>/ui_web/static/app.css, the style sheet of the application, empty;
- tests/web/test_design_system.py, the test that runs the audit of the kit on the screens;
- a [tool.bnp-ui.demo] table at the end of pyproject.toml, to fill in (python -m bnp_ui.responsive reads it).
Nothing is overwritten: when one of these files exists, nothing is written. The steps left by hand are printed.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Dict, List, Optional

from bnp_ui import sync

BASE_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{{ env_mark.title("__NAME__") }}{% if self.title() %} - {% block title %}{% endblock %}{% endif %}</title>
  <link rel="icon" href="{{ base }}/static/{{ env_mark.icon }}?v={{ stamp }}">
  {% if season_source %}<meta name="bnp-ui-season-source" content="{{ season_source }}">{% endif %}
  <script src="{{ base }}/static/ui/theme.js?v={{ stamp }}"></script>
  <link rel="stylesheet" href="{{ base }}/static/ui/tokens.css?v={{ stamp }}">
  <link rel="stylesheet" href="{{ base }}/static/ui/components.css?v={{ stamp }}">
  <link rel="stylesheet" href="{{ base }}/static/app.css?v={{ stamp }}">
</head>
<body>
{% if env_mark.banner %}<div class="env-banner {{ env_mark.css }}"><strong>{{ env_mark.label }}</strong> {{ env_mark.banner }}</div>{% endif %}
<header class="appbar">
  <a class="appbar-brand" href="{{ base }}/">
    <img src="{{ base }}/brand/logo" alt="Logo" class="appbar-logo appbar-logo-light">
    <img src="{{ base }}/brand/logo-dark" alt="Logo" class="appbar-logo appbar-logo-dark">
    <span class="appbar-name">__NAME__</span>
  </a>
  <nav class="appbar-nav" aria-label="Main">
    {% for label, href, prefixes in menu %}
    <a href="{{ base }}{{ href }}" class="{{ 'active' if path_matches(path, prefixes) }}">{{ label }}</a>
    {% endfor %}
    <details class="appbar-more" hidden><summary>More</summary><div class="appbar-menu"></div></details>
  </nav>
  <div class="appbar-user">
    {% if env_mark.label %}<span class="env-badge {{ env_mark.css }}">{{ env_mark.label }}</span>{% endif %}
    {% if user %}
    {% set initials = (user.name.split()|map('first')|join)[:2]|upper %}
    <details class="user-menu">
      <summary aria-label="{{ initials }}: {{ user.name }}, {{ user.role_label }} - account menu" aria-haspopup="menu"><span class="avatar">{{ initials }}</span></summary>
      <div class="appbar-menu" role="menu">
        <div class="user-menu-id"><span class="avatar avatar-lg">{{ initials }}</span>
          <div><span class="user-menu-name">{{ user.name }}</span><span class="user-menu-role">{{ user.role_label }}</span></div></div>
        <div class="user-menu-section"><span class="user-menu-label">Theme</span>
          <div class="segmented" role="radiogroup" aria-label="Theme">
            <button type="button" role="radio" data-theme-value="light">Light</button>
            <button type="button" role="radio" data-theme-value="dark">Dark</button>
            <button type="button" role="radio" data-theme-value="seasonal">Seasonal</button></div></div>
        {% if view_as_choices %}
        <div class="user-menu-section">
          <form method="post" action="{{ base }}/view-as">
            <input type="hidden" name="csrf" value="{{ csrf }}">
            <label class="user-menu-label" for="view-as-select">View as</label>
            <select id="view-as-select" name="login" onchange="this.form.submit()">
              {% for value, label in view_as_choices %}<option value="{{ value }}"{% if value == user.login %} selected{% endif %}>{{ label }}</option>{% endfor %}
            </select>
            <noscript><button class="btn btn-secondary btn-sm">Show</button></noscript>
          </form>
        </div>
        {% endif %}
        <div class="user-menu-links">
          <a href="mailto:{{ contact_mail }}">Contact the team</a>
          {% if can_sign_out %}<form method="post" action="{{ base }}/logout"><input type="hidden" name="csrf" value="{{ csrf }}"><button class="menu-item">Sign out</button></form>{% endif %}
        </div>
        <div class="user-menu-foot">bnp-ui {{ ui_version }} - version {{ app_version }}<br>{{ delivery }}</div>
      </div>
    </details>
    {% endif %}
  </div>
</header>
{% block module %}{% endblock %}
<main class="page">
  {% if flash %}<div class="alert alert-success">{{ flash }}</div>{% endif %}
  {% if flash_error %}<div class="alert alert-danger">{{ flash_error }}</div>{% endif %}
  {% block content %}{% endblock %}
</main>
<footer class="foot">
  <div class="foot-inner">
    <span class="foot-date">Data as of {{ today|date }}</span>
    <div class="foot-actions"><a href="mailto:{{ contact_mail }}">Contact the team</a></div>
  </div>
</footer>
</body>
</html>
"""

APP_CSS = """/* __NAME__: what the screens add to the kit UI BNP (libs/ui/bnp_ui).
   Colours, sizes and spacings come from the tokens (var(--x)); a component of the kit is never written again here:
   the application adds its own classes, or scopes a rule under one of them (.source-card .btn).
   Checked by tests/web/test_design_system.py (python -m bnp_ui.audit). */
"""

DESIGN_TEST = '''"""The screens follow the kit UI BNP: no colour written by hand, no component of the kit written again, kit loaded."""

from __future__ import annotations

from pathlib import Path

from bnp_ui import audit

UI = Path(__file__).resolve().parents[2] / "apps" / "__PACKAGE__" / "__PACKAGE__" / "ui_web"


def test_the_screens_follow_the_kit():
    assert [str(f) for f in audit.audit([UI], base=UI)] == []
'''

DEMO = """
# The screens checked at every width with their fictive data (bnp-ui): uv run --with playwright python -m bnp_ui.responsive .
# {port}, {data} (a fresh temporary folder, the working folder) and {app} are replaced; commands run from .venv/bin.
[tool.bnp-ui.demo]
env = [
    "ENVIRONMENT=DEV",
    "APP_BASE_URL=http://127.0.0.1:{port}",
    "SECRET_KEY=demonstration",
    "DATABASE_URL=sqlite:///{data}/__PACKAGE__.db",
]
setup = ["__SCRIPT__ seed-demo"]
start = "uvicorn __PACKAGE__.ui_web.app:create_app --factory --host 127.0.0.1 --port {port}"
captures = ["/"]
"""

STEPS = """Left to do by hand in {app}:
  1. pyproject.toml: add "libs/ui/bnp_ui" to the packages of the wheel, "libs/ui" to the pythonpath of pytest and to
     the mypy_path of mypy.
  2. The web application: mount the kit BEFORE /static, or /static/ui is never reached:
       app.mount(bnp_ui.MOUNT, StaticFiles(directory=bnp_ui.static_dir()), name="ui")
       app.mount("/static", StaticFiles(directory=str(HERE / "static")), name="static")
     a stamped static file kept by the browser for good, and the answers compressed (0.18.1):
       app.add_middleware(bnp_ui.StaticCache)
       app.add_middleware(GZipMiddleware, minimum_size=1024)  # from starlette.middleware.gzip
     and the macros of the kit next to the templates of the application (grid, windows, file button):
       Jinja2Templates(directory=[str(HERE / "templates"), bnp_ui.templates_dir()])  ->  {{% import "bnp_ui/kit.html" as kit %}}
  3. The context of every page: base, stamp, menu (label, href, prefixes), path, path_matches, user (name, login,
     role_label), view_as_choices, csrf, contact_mail, can_sign_out, ui_version (bnp_ui.__version__), app_version
     (bnp_ui.app_version(__file__)), env_mark (bnp_ui.env.mark(kind of [tool.bnp-ui], settings.env)), season_source
     (bnp_ui.season.source(HUB_URL), the season of IA Project Hub for the Seasonal theme), delivery, flash,
     flash_error, today (and a date filter of Jinja); and the routes /brand/logo and /brand/logo-dark (config/branding/, logo.* and logo-dark.*).
  4. Fill in [tool.bnp-ui.demo] (the seed command, 3 key pages in captures), then:
       uv run --with playwright python -m bnp_ui.responsive {app}
  5. Add the application to the list of CLAUDE.md of bnp-ui, and check: python -m bnp_ui.audit <its ui_web folder>
     gives 0 error(s), 0 warning(s)."""


def package_of(folder: Path) -> str:
    """The Python name of an application folder: e2e-mapping -> e2e_mapping."""
    return re.sub(r"\W", "_", folder.resolve().name.replace("-", "_")).lower()


def plan(app: Path, name: str, package: str) -> Dict[Path, str]:
    """The files to write (the copy of the kit aside) and their text."""
    ui = app / "apps" / package / package / "ui_web"
    fill = {"__NAME__": name, "__PACKAGE__": package}

    def text(template: str) -> str:
        for key, value in fill.items():
            template = template.replace(key, value)
        return template

    return {
        ui / "templates" / "base.html": text(BASE_HTML),
        ui / "static" / "app.css": text(APP_CSS),
        app / "tests" / "web" / "test_design_system.py": text(DESIGN_TEST),
    }


def scaffold(app: Path, name: str, package: Optional[str] = None) -> List[Path]:
    """Write the kit side of a new application. Refuses (ValueError) when any file to write already exists."""
    project = app / "pyproject.toml"
    if not project.is_file():
        raise ValueError("%s: not an application (no pyproject.toml)" % app)
    package = package or package_of(app)
    files = plan(app, name, package)
    existing = [p for p in list(files) + [app / sync.TARGET] if p.exists()]
    pyproject = project.read_text(encoding="utf-8")
    if "[tool.bnp-ui.demo]" in pyproject:
        existing.append(project)
    if existing:
        raise ValueError("already there, nothing written: %s" % ", ".join(str(p.relative_to(app)) for p in existing))
    written = [sync.sync(app)]
    for path, content in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        written.append(path)
    script = app.resolve().name
    demo = DEMO.replace("__PACKAGE__", package).replace("__SCRIPT__", script)
    project.write_text(pyproject.rstrip("\n") + "\n" + demo, encoding="utf-8")
    written.append(project)
    return written


def main(argv: Optional[List[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    options = {"--name": "", "--package": ""}
    folders: List[str] = []
    while args:
        arg = args.pop(0)
        if arg in options and args:
            options[arg] = args.pop(0)
        else:
            folders.append(arg)
    if len(folders) != 1 or not options["--name"]:
        print('usage: python -m bnp_ui.new <application folder> --name "<App name>" [--package <python name>]')
        return 2
    app = Path(folders[0])
    try:
        written = scaffold(app, options["--name"], options["--package"] or None)
    except ValueError as exc:
        print(exc)
        return 1
    for path in written:
        print("  wrote %s" % path)
    print(STEPS.format(app=app))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
