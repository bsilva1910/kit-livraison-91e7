"""Check that the screens of an application fit every width: python -m bnp_ui.responsive <application folder>

    uv run --with playwright python -m bnp_ui.responsive ../govco [--captures DIR] [--capture-paths FILE] [--limit N] [--json OUT]

The application is started on a free port, in a fresh temporary folder, with its fictive data, by the recipe written
in its pyproject.toml; every page reachable from its menus is opened, for every fictive person (the buttons of
/dev/login, or the View as list of the user menu), at 1440, 1280 and 1024 px wide (computer screens only, 12/11/2026).
The server is always
stopped and the folder removed at the end, even after an error. Exit code 1 when something is found.

    [tool.bnp-ui.demo]
    env = ["ENVIRONMENT=DEV", "DATABASE_URL=sqlite:///{data}/app.db"]   # KEY=value, set for every command below
    setup = ["myapp seed-demo"]                                     # run in order before the server, must succeed
    start = "uvicorn myapp.ui_web.app:create_app --factory --host 127.0.0.1 --port {port}"
    captures = ["/", "/suppliers", "/admin"]                         # 3 key pages, for --captures
    allow = ["div.pano"]                                             # accepted exceptions (CSS selectors)
    ready = "/health"                                                # answers 200 once started (the default)

{port}, {data} (the temporary folder, which is also the working folder) and {app} (the application folder) are
replaced; the commands run without a shell, with <application>/.venv/bin first on the PATH.

What is reported (the rule of the kit: the page never scrolls sideways, and from 1280 px a table fits its card):
- page-overflow: an element sticks out of the page (the page scrolls sideways);
- page-scroll: the page scrolls sideways and no element could be named;
- clipped: an element is cut off by a box that hides what overflows;
- spill: an element crosses the border of its card (.card, .table-card, .tile) while nothing clips it;
- header: the appbar is wider than the screen;
- inner-scroll: from 1280 px, a table (or another box) scrolls inside its card;
- error: a page could not be opened.
A slide of a carousel out of view is inert and not measured.
An element with a negative right margin (the bleed of .module-compact) is measured by its margin box.

--captures DIR saves, for each page of `captures`, one picture of the screen (not of the whole page), desktop and
light, at half its size (720 x 450), as <slug>-desktop-light.webp: they travel in the hub's install blocks.
--capture-paths FILE takes the pages to capture from FILE (one address per line) instead of `captures`: the screens
named by the requirements of the application (livrer-tout.sh, before / after pictures, 22/10/2026).

Playwright is a tool of this check only (the kit has no dependency): it drives the Chrome installed on the
development workstation (channel "chrome"), no browser is downloaded.
"""

from __future__ import annotations

import json
import re
import shlex
import sys
import tomllib
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Deque, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple
from urllib.parse import urlparse

# Computer screens only (12/11/2026, kit owner: the bank's applications never go on a phone, nor surely on a tablet):
# 1024 is a window on half of a wide screen.
WIDTHS = (1440, 1280, 1024)
TABLE_FITS_FROM = 1280  # below, a table that scrolls in its card is fine
TABLE = "tool.bnp-ui.demo"
THEME_KEY = "bnp-ui-theme"  # read by theme.js
# One view per key page, at half its size: the pictures travel in the hub's install blocks, copied by hand on the
# workstation (kit owner, 26/09: 14 blocks is not manageable). A 1440 x 900 screen becomes a 720 x 450 picture.
SHOTS = (("desktop-light", 1440, 900, "light"),)
SCALE = 0.5
QUALITY = 60
SKIP = re.compile(
    r"logout|sign-?out|delete|remove|purge|export|download|\.csv|\.xlsx|\.zip|\.pdf|\.json|/static/|/brand/|"
    r"format=|/word|/dev/reset|/health|/docs|/openapi|mailto:|javascript:|/api/",
    re.I,
)
# The links followed from a page: a download is never opened as a page. Since 0.17.0 the screens mark theirs with
# data-no-busy (or download), as theme.js reads them; SKIP above only catches the addresses that say what they are
# (GovCo, 19/11/2026: /admin/logs/app.log was opened as a page and reported).
LINKS = (
    "els => els.filter(e => !e.hasAttribute('download') && !e.closest('[data-no-busy]'))"
    ".map(e => new URL(e.getAttribute('href'), location.href).href)"
)


class ConfigError(ValueError):
    """The [tool.bnp-ui.demo] table is missing or wrong."""


@dataclass
class Demo:
    """The recipe that starts an application with its fictive data."""

    start: str
    setup: List[str] = field(default_factory=list)
    env: List[str] = field(default_factory=list)
    captures: List[str] = field(default_factory=list)
    allow: List[str] = field(default_factory=list)
    venv: str = ".venv"
    ready: str = "/health"


# ---------------------------------------------------------------- reading the recipe


def _tables(text: str) -> Dict[str, Any]:
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError("pyproject.toml not understood: %s" % exc) from exc


def _find(node: Any, table: str) -> Optional[Dict[str, Any]]:
    for part in table.split("."):
        node = node.get(part) if isinstance(node, dict) else None
    return node if isinstance(node, dict) else None


def parse_table(text: str, table: str = TABLE) -> Dict[str, Any]:
    """The keys of one table of a TOML file ({} when the table is absent)."""
    return _find(_tables(text), table) or {}


def _load_table(text: str) -> Optional[Dict[str, Any]]:
    return _find(_tables(text), TABLE)


def _strings(values: Mapping[str, Any], key: str) -> List[str]:
    value = values.get(key, [])
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ConfigError("[%s] %s: a list of strings is expected" % (TABLE, key))
    return list(value)


def read_demo(app: Path) -> Demo:
    """The recipe of [tool.bnp-ui.demo] in <app>/pyproject.toml."""
    project = app / "pyproject.toml"
    if not project.is_file():
        raise ConfigError("%s: no pyproject.toml" % app)
    values = _load_table(project.read_text(encoding="utf-8"))
    if values is None:
        raise ConfigError("%s: no [%s] table in pyproject.toml" % (app, TABLE))
    start = values.get("start")
    if not isinstance(start, str) or "{port}" not in start:
        raise ConfigError("[%s] start: a command with {port} is expected" % TABLE)
    for entry in _strings(values, "env"):
        if "=" not in entry:
            raise ConfigError("[%s] env: KEY=value expected, not %r" % (TABLE, entry))
    return Demo(
        start=start,
        setup=_strings(values, "setup"),
        env=_strings(values, "env"),
        captures=_strings(values, "captures"),
        allow=_strings(values, "allow"),
        venv=str(values.get("venv", ".venv")),
        ready=str(values.get("ready", "/health")),
    )


def expand(template: str, **names: object) -> str:
    """{port}, {data}, {app} replaced; any other brace is left alone."""
    for name, value in names.items():
        template = template.replace("{%s}" % name, str(value))
    return template


def command(template: str, **names: object) -> List[str]:
    return [expand(part, **names) for part in shlex.split(template)]


def environment(demo: Demo, base: Mapping[str, str], app: Path, **names: object) -> Dict[str, str]:
    """The environment of the commands: the venv of the application first on the PATH, then the env of the recipe."""
    env = dict(base)
    env["PATH"] = "%s:%s" % (app / demo.venv / "bin", env.get("PATH", ""))
    env.pop("VIRTUAL_ENV", None)
    for entry in demo.env:
        key, _, value = entry.partition("=")
        env[key.strip()] = expand(value, app=app, **names)
    return env


# ---------------------------------------------------------------- pages and findings


def pattern(url: str) -> str:
    """The shape of an address: ids and codes replaced, the query reduced to its keys (and its tab)."""
    parts = urlparse(url)
    path = re.sub(r"/[0-9a-f-]{6,}|/\d+", "/{id}", parts.path)
    path = re.sub(r"/(bb|ibb|sc|app|ctr|prov|obj|item|ac|ba|ct|ia)-[\w-]+", "/{id}", path)
    pairs = [k for k in parts.query.split("&") if k]
    keys = sorted(k.split("=")[0] for k in pairs)
    tabs = sorted(k for k in pairs if k.split("=")[0] in ("tab", "sub", "view", "kind", "type"))
    return path + "?" + "&".join(keys) + "|" + "&".join(tabs)


def slug(path: str) -> str:
    """File name of a captured page: / -> home, /admin/sources?tab=x -> admin-sources-tab-x."""
    name = re.sub(r"[^A-Za-z0-9]+", "-", path).strip("-").lower()
    return name or "home"


@dataclass(frozen=True)
class Finding:
    kind: str
    element: str
    over: int


def findings(width: int, measure: Mapping[str, Any]) -> List[Finding]:
    """What one measure of a page at one width breaks. An element listed in `allow` is accepted; below 1280 px a box
    that scrolls inside its card is fine; a page that scrolls sideways with no element named is reported as such."""
    found: List[Finding] = []
    named = False
    for issue in measure.get("issues", []):
        if issue.get("allowed"):
            named = named or issue["kind"] == "page-overflow"
            continue
        if issue["kind"] == "inner-scroll" and width < TABLE_FITS_FROM:
            continue
        element = re.sub(r' \[in "(.*?)\s*\d*"\]', r' [in "\1"]', issue["el"])
        found.append(Finding(issue["kind"], element, int(issue["over"])))
        named = named or issue["kind"] == "page-overflow"
    if measure.get("appbar", 0) > 1:
        found.append(Finding("header", "appbar", int(measure["appbar"])))
    scroll = max(measure.get("main", 0), measure.get("doc", 0))
    if scroll > 1 and not named:
        found.append(Finding("page-scroll", "(no element found)", int(scroll)))
    return found


@dataclass
class Group:
    kind: str
    element: str
    widths: Set[int] = field(default_factory=set)
    pages: Set[str] = field(default_factory=set)
    over: int = 0

    def line(self) -> str:
        pages = sorted(self.pages)
        more = " (+%d)" % (len(pages) - 3) if len(pages) > 3 else ""
        return "  %-12s %-70s w=%s +%dpx  %s%s" % (self.kind, self.element[:70], sorted(self.widths), self.over, ", ".join(pages[:3]), more)


def summarize(report: Mapping[str, Any]) -> List[Group]:
    """The findings of a crawl grouped by element: one line per thing to fix, with its widths and pages."""
    groups: Dict[Tuple[str, str], Group] = {}

    def add(kind: str, element: str, width: int, page: str, over: int) -> None:
        group = groups.setdefault((kind, element), Group(kind, element))
        if width:
            group.widths.add(width)
        group.pages.add(page)
        group.over = max(group.over, over)

    for page in report.get("pages", []):
        url = re.sub(r"\?.*", "", page["url"])
        if page.get("error"):
            add("error", page["error"][:60], 0, url, 0)
        for width, measure in page.get("widths", {}).items():
            for finding in findings(int(width), measure):
                add(finding.kind, finding.element, int(width), url, finding.over)
    return sorted(groups.values(), key=lambda g: (g.kind, -len(g.pages), g.element))


def render(name: str, report: Mapping[str, Any], groups: Sequence[Group]) -> str:
    pages = report.get("pages", [])
    people = len(report.get("people") or {p.get("who") for p in pages})
    head = "%s: %d page(s), %d person(s), widths %s" % (name, len(pages), people, ", ".join(str(w) for w in WIDTHS))
    if not groups:
        return head + "\n  nothing sticks out"
    return "\n".join([head] + [g.line() for g in groups] + ["%d thing(s) to fix" % len(groups)])


# ---------------------------------------------------------------- the browser (Playwright, run by hand)

MEASURE = r"""
(allow) => {
  const W = window.innerWidth;
  const BOXES = '.card, .table-card, .tile';
  const main = document.querySelector('.module-body') || document.querySelector('main.page') || document.querySelector('main')
    || document.querySelector('.content') || document.body;
  const name = el => {
    let s = el.tagName.toLowerCase();
    if (el.id) s += '#' + el.id;
    const cls = [...el.classList].slice(0, 3);
    if (cls.length) s += '.' + cls.join('.');
    const card = el.closest('.card, .table-card, section');
    const title = card && card.querySelector('h1, h2, h3, .card-title');
    return s + (title ? ' [in "' + title.textContent.trim().slice(0, 40) + '"]' : '');
  };
  const allowed = el => allow.some(sel => { try { return !!el.closest(sel); } catch (e) { return false; } });
  const scrollerOf = el => {
    for (let e = el.parentElement; e && e !== document.documentElement; e = e.parentElement) {
      const o = getComputedStyle(e).overflowX;
      if (o !== 'visible') return {el: e, mode: o};
    }
    return null;
  };
  const out = {doc: document.documentElement.scrollWidth - W, main: main.scrollWidth - main.clientWidth, appbar: 0, issues: []};
  const bar = document.querySelector('.appbar');
  if (bar) {
    out.appbar = bar.scrollWidth - bar.clientWidth;
    // An entry of the header squeezed under another one (the More pill over a selector): the header does not
    // overflow, but two of its pieces overlap. Pieces: the brand, each shown entry of the navigation, each tool, the user.
    const pieces = [];
    const add = e => { if (!e) return; const cs = getComputedStyle(e); const r = e.getBoundingClientRect();
      if (cs.display !== 'none' && cs.visibility !== 'hidden' && r.width > 1 && r.height > 1) pieces.push(r); };
    add(bar.querySelector('.appbar-brand'));
    bar.querySelectorAll('.appbar-nav > *').forEach(add);
    bar.querySelectorAll('.appbar-tools > *').forEach(add);
    add(bar.querySelector('.appbar-user'));
    pieces.sort((a, b) => a.left - b.left);
    for (let i = 1; i < pieces.length; i++) {
      const a = pieces[i - 1], b = pieces[i];
      if (a.bottom > b.top + 1 && b.bottom > a.top + 1) out.appbar = Math.max(out.appbar, Math.round(a.right - b.left));
    }
  }
  const seen = new Set();
  for (const el of main.querySelectorAll('*')) {
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden' || cs.position === 'fixed' || cs.position === 'absolute') continue;
    if (el.closest('details:not([open])') && el.tagName !== 'SUMMARY' && !el.closest('summary')) continue;
    if (el.closest('[inert]')) continue;  // a slide of a carousel out of view: hidden on purpose
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) continue;
    const sc = scrollerOf(el);
    if (!sc) continue;
    const b = sc.el.getBoundingClientRect();
    const limit = b.right - (sc.el === main ? (parseFloat(getComputedStyle(sc.el).paddingRight) || 0) : 0);
    const bleed = Math.min(0, parseFloat(cs.marginRight) || 0);  // an intended bleed (.module-compact): its margin box
    const over = Math.round(r.right + bleed - limit);
    if (over <= 1) continue;
    const p = el.parentElement;
    if (p && p !== sc.el && p.getBoundingClientRect().right - limit > 1) continue;
    let kind;
    if (sc.el === main) kind = 'page-overflow';
    else if (sc.mode === 'auto' || sc.mode === 'scroll') kind = 'inner-scroll';
    else if (cs.textOverflow === 'ellipsis') continue;
    else kind = 'clipped';
    const key = kind + name(el);
    if (seen.has(key)) continue;
    seen.add(key);
    out.issues.push({kind, el: name(el), width: Math.round(r.width), over, allowed: allowed(el)});
  }
  // A button or a table that sticks out of its card while nothing clips it: the page does not scroll, nothing is cut,
  // but the element crosses the border of its card (a card of fixed height, a table wider than its card).
  const boxes = main.querySelectorAll(BOXES);
  for (const box of boxes) {
    const bs = getComputedStyle(box);
    if (bs.display === 'none' || bs.visibility === 'hidden') continue;
    const b = box.getBoundingClientRect();
    for (const el of box.querySelectorAll('*')) {
      if (el.closest(BOXES) !== box && el.parentElement.closest(BOXES) !== box) continue;  // checked in its own box
      const cs = getComputedStyle(el);
      if (cs.display === 'none' || cs.visibility === 'hidden' || cs.position === 'fixed' || cs.position === 'absolute') continue;
      if (el.closest('details:not([open])') && el.tagName !== 'SUMMARY' && !el.closest('summary')) continue;
      const r = el.getBoundingClientRect();
      if (r.width < 2 || r.height < 2) continue;
      const sc = scrollerOf(el);
      if (sc && box.contains(sc.el)) continue;  // clipped or scrolled inside the card (or by it): see above
      const outOf = q => Math.round(Math.max(q.right - b.right, b.left - q.left, q.bottom - b.bottom));
      const over = outOf(r);
      if (over <= 1) continue;
      const p = el.parentElement;
      if (p !== box && outOf(p.getBoundingClientRect()) > 1) continue;  // its parent already sticks out
      const key = 'spill' + name(el);
      if (seen.has(key)) continue;
      seen.add(key);
      out.issues.push({kind: 'spill', el: name(el), width: Math.round(r.width), over, allowed: allowed(el)});
    }
  }
  return out;
}
"""

TO_WEBP = """async ([src, quality, scale]) => { const img = new Image(); img.src = src; await img.decode();
  const c = document.createElement('canvas'); c.width = Math.round(img.naturalWidth * scale);
  c.height = Math.round(img.naturalHeight * scale); const g = c.getContext('2d'); g.imageSmoothingQuality = 'high';
  g.drawImage(img, 0, 0, c.width, c.height); return c.toDataURL('image/webp', quality); }"""


def _playwright() -> Any:  # pragma: no cover - needs Playwright, which the kit does not install
    import importlib

    try:
        return importlib.import_module("playwright.sync_api")
    except ImportError:
        raise SystemExit(
            "Playwright is missing. Run the check with it, nothing is installed in the project:\n"
            "  uv run --with playwright python -m bnp_ui.responsive <application folder>\n"
            "(it drives the Chrome of the development workstation, no browser is downloaded)"
        ) from None


_BUTTONS = "main form button, main button[type=submit], .page form button"


def _identities(page: Any, base: str) -> Tuple[str, List[Any]]:  # pragma: no cover - drives a real browser
    page.goto(base + "/", wait_until="networkidle")
    if "/dev/login" in page.url:
        buttons = page.locator(_BUTTONS)
        return "login", [(buttons.nth(i).text_content() or "").strip().split("\n")[0].strip() or str(i) for i in range(buttons.count())]
    select = page.locator(".user-menu select")
    if select.count():
        options = select.first.locator("option")
        people = []
        for i in range(options.count()):  # text_content: the list sits in a closed menu, where inner_text is empty
            value = options.nth(i).get_attribute("value")
            people.append((value, (options.nth(i).text_content() or "").strip() or value))
        return "viewas", people
    return "none", [None]


def _become(page: Any, base: str, how: str, who: Any, index: int) -> None:  # pragma: no cover - drives a real browser
    if how == "login":
        page.goto(base + "/dev/login", wait_until="networkidle")
        page.locator(_BUTTONS).nth(index).click()
        page.wait_for_load_state("networkidle")
    elif how == "viewas":
        page.goto(base + "/", wait_until="networkidle")
        page.evaluate(
            """v => { const s = document.querySelector('.user-menu select'); s.value = v;
            s.dispatchEvent(new Event('change', {bubbles: true}));
            if (s.form) { s.form.requestSubmit ? s.form.requestSubmit() : s.form.submit(); } }""",
            who[0],
        )
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(300)


def crawl(
    base: str, limit: int, allow: Sequence[str], captures: Sequence[str] = (), capture_dir: Optional[Path] = None, optional: bool = False
) -> Dict[str, Any]:  # pragma: no cover - browser
    """Every page reachable from the menus, for every fictive person, measured at every width. optional: a page to
    capture that nobody may open is only noted (report["skipped"]): the pages named by the requirements of the
    application (--capture-paths) include screens still to build, and exports that are not pages."""
    api = _playwright()
    report: Dict[str, Any] = {"pages": [], "captures": []}
    with api.sync_playwright() as driver:
        browser = driver.chromium.launch(channel="chrome", headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        how, people = _identities(page, base)
        report["people"] = [who if isinstance(who, str) else (who[1] if who else "-") for who in people]
        measured: Set[str] = set()
        for index, who in enumerate(people):
            _become(page, base, how, who, index)
            label = who if isinstance(who, str) else (who[1] if who else "-")
            queue: Deque[str] = deque([page.url, base + "/"])
            seen: Set[str] = set()
            per_pattern: Dict[str, int] = {}
            count = 0
            while queue and count < limit:
                url = queue.popleft().split("#")[0]
                if url in seen or not url.startswith(base) or SKIP.search(url):
                    continue
                seen.add(url)
                shape = pattern(url)
                per_pattern[shape] = per_pattern.get(shape, 0) + 1
                if per_pattern[shape] > 2:
                    continue
                try:
                    response = page.goto(url, wait_until="networkidle", timeout=20000)
                except api.Error as exc:
                    report["pages"].append({"who": label, "url": url.replace(base, ""), "error": str(exc)[:120]})
                    continue
                if not response or response.status >= 400 or "text/html" not in (response.headers.get("content-type") or ""):
                    continue
                count += 1
                links = page.eval_on_selector_all("a[href]", LINKS)
                queue.extend(link for link in links if link.startswith(base) and link.split("#")[0] not in seen)
                if pattern(page.url) + label in measured:
                    continue
                measured.add(pattern(page.url) + label)
                entry: Dict[str, Any] = {"who": label, "url": page.url.replace(base, ""), "widths": {}}
                for width in WIDTHS:
                    page.set_viewport_size({"width": width, "height": 900})
                    page.wait_for_timeout(150)
                    measure = page.evaluate(MEASURE, list(allow))
                    if measure["doc"] > 1 or measure["main"] > 1 or measure["appbar"] > 1 or measure["issues"]:
                        entry["widths"][str(width)] = measure
                page.set_viewport_size({"width": 1440, "height": 900})
                report["pages"].append(entry)
        if capture_dir is not None and captures:
            states: Dict[str, Any] = {}
            for index, who in enumerate(people):  # each page seen by the first person who may open it
                left = [path for path in captures if path not in states]
                if not left:
                    break
                _become(page, base, how, who, index)
                for path in left:
                    try:
                        response = page.goto(base + path, wait_until="networkidle")
                    except api.Error:
                        continue  # a download, not a page
                    if (
                        response
                        and response.status == 200
                        and "login" not in urlparse(page.url).path
                        and "text/html" in (response.headers.get("content-type") or "")
                    ):
                        states[path] = context.storage_state()
            for path in captures:
                if path in states:
                    continue
                if optional:
                    report.setdefault("skipped", []).append(path)
                else:
                    report["pages"].append({"who": "-", "url": path, "error": "capture: no fictive person may open this page"})
            report["captures"] = _capture(browser, states, base, capture_dir)
        browser.close()
    return report


def _capture(browser: Any, states: Mapping[str, Any], base: str, folder: Path) -> List[str]:  # pragma: no cover
    """Pictures of the screen (not the whole page) of the key pages, each with the session of a person who may open
    it; WebP made by the browser itself."""
    import base64

    folder.mkdir(parents=True, exist_ok=True)
    blank = browser.new_page()
    written: List[str] = []
    for path, state in states.items():
        for shot, width, height, theme in SHOTS:
            context = browser.new_context(storage_state=state, viewport={"width": width, "height": height})
            context.add_init_script("try { localStorage.setItem(%r, %r); } catch (e) {}" % (THEME_KEY, theme))
            page = context.new_page()
            page.goto(base + path, wait_until="networkidle")
            page.wait_for_timeout(200)
            png = base64.b64encode(page.screenshot(type="png")).decode("ascii")
            data = blank.evaluate(TO_WEBP, ["data:image/png;base64," + png, QUALITY / 100, SCALE])
            if data.startswith("data:image/webp"):
                target = folder / ("%s-%s.webp" % (slug(path), shot))
                target.write_bytes(base64.b64decode(data.split(",", 1)[1]))
            else:
                target = folder / ("%s-%s.jpg" % (slug(path), shot))
                target.write_bytes(page.screenshot(type="jpeg", quality=QUALITY))
            written.append(target.name)
            context.close()
    blank.close()
    return written


# ---------------------------------------------------------------- the server


def free_port() -> int:
    import socket

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def wait_ready(url: str, seconds: float, alive: Any = lambda: True) -> bool:
    """True once the address answers 200 (redirects followed); False after `seconds` or when the server died."""
    import time
    import urllib.error
    import urllib.request

    end = time.monotonic() + seconds
    while time.monotonic() < end and alive():
        try:
            with urllib.request.urlopen(url, timeout=2) as answer:  # noqa: S310 - a local address built here
                if answer.status == 200:
                    return True
        except (urllib.error.URLError, OSError):
            pass
        time.sleep(0.3)
    return False


def _tail(path: Path, lines: int = 15) -> str:
    if not path.is_file():
        return ""
    return "\n".join(path.read_text(encoding="utf-8", errors="replace").splitlines()[-lines:])


def run(
    app: Path, limit: int = 60, capture_dir: Optional[Path] = None, paths: Optional[Sequence[str]] = None
) -> Dict[str, Any]:  # pragma: no cover - server + browser
    """Start the application with its fictive data, crawl it, and always stop it and remove its folder. paths: the
    pages to capture instead of those of the pyproject.toml."""
    import os
    import shutil
    import signal
    import subprocess  # noqa: S404 - the commands come from the pyproject.toml of the application
    import tempfile

    demo = read_demo(app)
    _playwright()  # say it is missing before starting anything
    data = Path(tempfile.mkdtemp(prefix="bnp-ui-responsive-"))
    port = free_port()
    names = {"port": port, "data": data, "app": app}
    env = environment(demo, os.environ, app, port=port, data=data)
    log = data / "server.log"
    server = None
    try:
        for step in demo.setup:
            with open(data / "setup.log", "a", encoding="utf-8") as out:
                done = subprocess.run(  # noqa: S603
                    command(step, **names),
                    cwd=data,
                    env=env,
                    stdout=out,
                    stderr=subprocess.STDOUT,
                    check=False,
                )
            if done.returncode:
                raise SystemExit("setup failed: %s\n%s" % (step, _tail(data / "setup.log")))
        with open(log, "w", encoding="utf-8") as out:
            server = subprocess.Popen(  # noqa: S603
                command(demo.start, **names),
                cwd=data,
                env=env,
                stdout=out,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        base = "http://127.0.0.1:%d" % port
        if not wait_ready(base + demo.ready, 60, alive=lambda: server is not None and server.poll() is None):
            raise SystemExit("the application did not answer 200 on %s%s\n%s" % (base, demo.ready, _tail(log)))
        report = crawl(base, limit, demo.allow, demo.captures if paths is None else paths, capture_dir, optional=paths is not None)
        report["app"] = app.resolve().name
        return report
    finally:
        if server is not None and server.poll() is None:
            os.killpg(server.pid, signal.SIGTERM)
            try:
                server.wait(10)
            except subprocess.TimeoutExpired:
                os.killpg(server.pid, signal.SIGKILL)
                server.wait(5)
        shutil.rmtree(data, ignore_errors=True)


def result(report: Mapping[str, Any], groups: Sequence[Group]) -> Dict[str, Any]:
    """What --json writes: the counts read by the delivery (pages, widths, things to fix), then the details."""
    return {
        "app": report.get("app", ""),
        "pages": len(report.get("pages", [])),
        "widths": list(WIDTHS),
        "findings": len(groups),
        "captures": list(report.get("captures", [])),
        "skipped": list(report.get("skipped", [])),
        "groups": [
            {"kind": g.kind, "element": g.element, "widths": sorted(g.widths), "pages": sorted(g.pages), "over": g.over} for g in groups
        ],
    }


def _arguments(argv: Iterable[str]) -> Tuple[Optional[Path], Dict[str, str]]:
    args = list(argv)
    options: Dict[str, str] = {}
    folder: Optional[Path] = None
    while args:
        arg = args.pop(0)
        if arg in ("--captures", "--capture-paths", "--limit", "--json"):
            if not args:
                raise ConfigError("%s needs a value" % arg)
            options[arg[2:]] = args.pop(0)
        elif arg.startswith("--") or folder is not None:
            raise ConfigError("unknown argument: %s" % arg)
        else:
            folder = Path(arg)
    return folder, options


def main(argv: Optional[List[str]] = None, crawler: Any = None) -> int:
    try:
        folder, options = _arguments(sys.argv[1:] if argv is None else argv)
        if folder is None:
            raise ConfigError(
                "usage: python -m bnp_ui.responsive <application folder> [--captures DIR] [--capture-paths FILE] [--limit N] [--json OUT]"
            )
        limit = int(options.get("limit", "60"))
        read_demo(folder)
    except (ConfigError, ValueError) as exc:
        print(exc)
        return 2
    captures = Path(options["captures"]).resolve() if "captures" in options else None
    paths = (
        [line.strip() for line in Path(options["capture-paths"]).read_text(encoding="utf-8").splitlines() if line.strip()]
        if "capture-paths" in options
        else None
    )
    report = (crawler or run)(folder.resolve(), limit, captures, **({"paths": paths} if paths is not None else {}))
    groups = summarize(report)
    print(render(folder.resolve().name, report, groups))
    if "json" in options:
        Path(options["json"]).write_text(json.dumps(result(report, groups), indent=1) + "\n", encoding="utf-8")
    return 1 if groups else 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
