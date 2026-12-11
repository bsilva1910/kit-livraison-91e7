"""Check that an application follows the kit: python -m bnp_ui.audit <folder of the screens> [...]

Errors (blocking):
- colour-in-code: a colour written by hand (#hex, rgb(), rgba()) in the application's CSS, templates or scripts.
  Every colour comes from tokens.css (var(--x) in CSS; in a chart script, read the token with getComputedStyle).
- redefined-component: the application's CSS writes again a selector of components.css, or a token of tokens.css.
  It adds its own classes instead (a rule scoped under its own class is fine: .source-card .btn).
- missing-kit: no template loads tokens.css, components.css and theme.js from /static/ui/.
Warnings (to fix as well; blocking from v1.0):
- deprecated: a name of v0.1 kept as an alias (token of the Compatibilité group, class of the table below).
- size-in-code: a size written in px in the CSS where a token exists: any font-size and border-radius; a padding,
  margin, gap or height of 48 px or less (the scale of --space-* and of the controls; beyond, it is a layout
  measurement). 0 and 1px (a border) are fine.
- fixed-grid: a grid of cards whose columns have a fixed width (repeat(auto-fit, 440px)) or leave empty columns
  (auto-fill): the cards do not fill the width of the page. Use .card-grid of the kit, or
  repeat(auto-fit, minmax(min(100%, <width>), 1fr)).
- nowrap-cell: white-space: nowrap on every cell of a table (a rule whose selector ends on a bare td or th), or in the
  style attribute of a td or th of a template. Long texts then push the table out of its card. A chosen short cell (a
  date, an amount) keeps its nowrap through a class of its own (td.date, .table td.num); a rule that bounds the cell
  (max-width, or text-overflow: ellipsis) is fine too.
- wide-min-width: a min-width of 400 px or more on a table, its rows or its cells (td, th, tr, table, a class that
  names a table): the table cannot fit its card from 1280 px, nor a phone.
- misaligned-column (0.10.0): in a template, the cells of a column aligned otherwise than its title (a title without
  class over td.num, a th.center over cells of a number). The alignment comes from the type: data-type, the type or
  kind='number' of kit.col, or the aliases .num, .right (right) and .center (centre). A cell without any is not read:
  theme.js gives it the type of its title. A table whose first line of cells does not count as many cells as its head
  (a Jinja branch that writes two cells) is left out.
- centered-number: text-align: center on a cell of a number (.num, [data-type=number] or delta), or a cell that is
  both .num and .center: figures are at the right, the only centred column is a yes / no.
- font-under-12: a font-size under 12 px (--fs-10, or a size in px) in a table (td, th, a class that names a table or
  a grid): nothing under 12 px in a table.
A line that truly needs an exception carries the words bnp-ui-allow and the reason.
SVG files (logos, icons) are not read: they are pictures, not screens. A file that is a picture too (drawings in a
template, or a board whose format is imposed and stays out of the kit) says so with the words bnp-ui-picture in its
first lines: its colours, sizes and own values of variables are not read (its selectors still are).
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, Iterator, List, Optional, Set, Tuple

from bnp_ui import COMPONENTS_CSS, MOUNT, TOKENS_CSS
from bnp_ui import tokens as kit_tokens

ALLOW = "bnp-ui-allow"
PICTURE = "bnp-ui-picture"
SKIPPED_DIRS = {"vendor", "ui", "bnp_ui", "node_modules", "__pycache__", ".venv", ".venv39"}
READ = {".css", ".html", ".js"}
KIT_FILES = ("tokens.css", "components.css", "theme.js")
ERROR = "error"
WARNING = "warning"
WARNING_RULES = {
    "deprecated",
    "size-in-code",
    "fixed-grid",
    "nowrap-cell",
    "wide-min-width",
    "misaligned-column",
    "centered-number",
    "font-under-12",
}

# Classes of v0.1 and what replaces them (the Migration section of the reference page shows this table)
DEPRECATED_CLASSES: Dict[str, str] = {
    "banner": "alert",
    "banners": "alert (in the page)",
    "banner-amber": "alert-warning",
    "banner-red": "alert-danger",
    "banner-blue": "alert-info",
    "flash": "alert",
    "flash-ok": "alert-success",
    "flash-warn": "alert-warning",
    "flash-error": "alert-danger",
    "flash-info": "alert-info",
    "badge-green": "badge-success",
    "badge-amber": "badge-warning",
    "badge-red": "badge-danger",
    "badge-blue": "badge-info",
    "badge-grey": "badge-neutral",
    "dot-green": "badge-success",
    "dot-amber": "badge-warning",
    "dot-red": "badge-danger",
    "dot-blue": "badge-info",
    "btn-small": "btn-sm",
    "btn-head": "btn-secondary",
    "btn-foot": "btn-ghost",
    "btn-close": "btn-ghost",
    "btn-on": "btn-secondary",
    "tile-amber": "tile-warning",
    "tile-red": "tile-danger",
    "input-bad": "input-error",
    "head": "appbar",
    "head-inner": "appbar",
    "head-right": "appbar-user",
    "brand": "appbar-brand",
    "brand-logo": "appbar-logo",
    "brand-sep": "appbar-brand",
    "brand-title": "appbar-name",
    "who": "user-menu",
    "who-name": "user-menu-name",
    "who-role": "user-menu-role",
    "view-as": "user-menu-section",
    "menu": "appbar-nav",
    "menu-inner": "appbar-nav",
    "menu-count": "appbar-count",
    "menu-alert": "appbar-count",
    "foot-version": "user-menu-foot",
}

_COLOUR = re.compile(r"#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b|\brgba?\(")
_COMMENT = re.compile(r"/\*.*?\*/", re.S)
_NOT_A_COLOUR = re.compile(r"(?:href|src|action|hx-\w+|id|for|data-[\w-]+)\s*=\s*[\"'][^\"']*$|url\(\s*[\"']?$|&$")
_TOKEN_USE = re.compile(r"(?:var\(\s*|[\"'])(--[a-z0-9-]+)")
_CLASS_ATTR = re.compile(r"\bclass\s*=\s*\"([^\"]*)\"")
_JINJA = re.compile(r"\{\{.*?\}\}|\{%.*?%\}", re.S)
_CSS_CLASS = re.compile(r"\.([a-zA-Z][\w-]*)")
_JS_CLASSES = re.compile(r"(?:classList\.\w+\(\s*|className\s*[+]?=\s*)[\"']([\w -]+)[\"']")
_SIZE = re.compile(
    r"(?<![\w-])(font-size|height|min-height|max-height|border(?:-[a-z]+)*-radius|padding(?:-[a-z]+)?|"
    r"margin(?:-[a-z]+)?|gap|row-gap|column-gap)\s*:\s*([^;{}]+)"
)
_PX = re.compile(r"(-?\d*\.?\d+)px")
_ALWAYS = ("font-size", "radius")
_GRID = re.compile(r"grid-template-columns\s*:\s*([^;{}]+)")
_REPEAT = re.compile(r"repeat\(\s*(auto-fill|auto-fit)\s*,(.*)")
SCALE_MAX = 48.0
WIDE_MIN = 400.0
_COMBINATOR = re.compile(r"\s*[>+~]\s*|\s+")
_ELEMENT = re.compile(r"^[a-zA-Z][\w-]*")
_TABLE_PARTS = {"table", "thead", "tbody", "tfoot", "tr", "td", "th"}
_CELL_STYLE = re.compile(r"<t[dh]\b[^>]*\bstyle\s*=\s*[\"'][^\"']*white-space\s*:\s*nowrap", re.I)
_TABLE = re.compile(r"<table\b([^>]*)>(.*?)</table>", re.S | re.I)
_THEAD = re.compile(r"<thead\b[^>]*>(.*?)</thead>", re.S | re.I)
_ROW = re.compile(r"<tr\b[^>]*>(.*?)</tr>", re.S | re.I)
_CELL = re.compile(r"<(th|td)\b([^>]*)>(.*?)</\1>", re.S | re.I)
_SPAN = re.compile(r"\b(colspan|rowspan)\s*=\s*[\"']?(\d+)", re.I)
_DATA_TYPE = re.compile(r"\bdata-type\s*=\s*[\"']([a-z]+)[\"']")
_KIT_COL = re.compile(r"kit\.col\((.*?)\)\s*-?\}\}", re.S)
_TAG = re.compile(r"<[^>]+>")
RIGHT_TYPES = {"number", "delta", "actions"}
NUMBER_TYPES = {"number", "delta"}
_NUMBER_CELL = re.compile(r"\.num\b|\[data-type=[\"']?(?:number|delta)")
_TABLE_WORD = re.compile(r"(?:^|[\s>+~(,])(?:td|th|tr|table|thead|tbody|tfoot)\b|\.[\w-]*(?:table|datagrid)\b")
SMALLEST = 12.0


@dataclass(frozen=True)
class Finding:
    rule: str
    path: str
    line: int
    text: str

    @property
    def severity(self) -> str:
        return WARNING if self.rule in WARNING_RULES else ERROR

    def __str__(self) -> str:
        return "%s:%d  %s %s  %s" % (self.path, self.line, self.severity, self.rule, self.text)


def selectors(css: str) -> Iterator[Tuple[str, int]]:
    """Every selector of a style sheet with its line, inside @media too. @keyframes and @font-face are skipped."""
    css = _COMMENT.sub(lambda m: "\n" * m.group(0).count("\n"), css)
    depth_skip = 0
    depth = 0
    start = 0
    for index, char in enumerate(css):
        if char == "{":
            raw = css[start:index]
            head = raw.strip()
            depth += 1
            if depth_skip:
                pass
            elif head.startswith(("@keyframes", "@font-face", "@-webkit-keyframes")):
                depth_skip = depth
            elif not head.startswith("@") and head:
                line = css.count("\n", 0, start + len(raw) - len(raw.lstrip())) + 1
                for part in _split_selectors(head):
                    yield " ".join(part.split()), line
            start = index + 1
        elif char == "}":
            if depth_skip == depth:
                depth_skip = 0
            depth -= 1
            start = index + 1
        elif char == ";" and not depth_skip:
            start = index + 1


def _split_selectors(head: str) -> List[str]:
    """A selector list split on its commas, not on those inside :is(), :where(), :not() or :has()."""
    parts, depth, start = [], 0, 0
    for index, char in enumerate(head):
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
        elif char == "," and depth == 0:
            parts.append(head[start:index])
            start = index + 1
    parts.append(head[start:])
    return parts


def kit_selectors() -> Set[str]:
    return {selector for selector, _ in selectors(COMPONENTS_CSS.read_text(encoding="utf-8"))}


def kit_token_names() -> Set[str]:
    return set(kit_tokens.by_name(kit_tokens.load(TOKENS_CSS)))


def deprecated_tokens() -> Dict[str, str]:
    """The tokens of the Compatibilité group, with what replaces them (read in their comment)."""
    found: Dict[str, str] = {}
    for group in kit_tokens.load(TOKENS_CSS):
        if group.title == "Compatibilité":
            for token in group.tokens:
                found[token.name] = token.usage.split(":", 1)[-1].strip()
    return found


def _files(roots: Iterable[Path]) -> Iterator[Path]:
    for root in roots:
        if root.is_file():
            yield root
            continue
        for path in sorted(root.rglob("*")):
            if path.suffix in READ and path.is_file() and not SKIPPED_DIRS.intersection(path.relative_to(root).parts[:-1]):
                yield path


def _is_picture(text: str) -> bool:
    return PICTURE in "\n".join(text.splitlines()[:5])


def _lines(text: str) -> Iterator[Tuple[int, str]]:
    """The lines to read: comments blanked (their line numbers kept), the allowed lines left out."""
    clean = _COMMENT.sub(lambda m: "\n" * m.group(0).count("\n"), text)
    raw = text.splitlines()
    for number, line in enumerate(clean.splitlines(), start=1):
        if ALLOW not in (raw[number - 1] if number <= len(raw) else ""):
            yield number, line


def _colours(text: str, shown: str) -> Iterator[Finding]:
    for number, line in enumerate(text.splitlines(), start=1):
        if ALLOW in line:
            continue
        for found in _COLOUR.finditer(line):
            if _NOT_A_COLOUR.search(line[: found.start()]):
                continue
            yield Finding("colour-in-code", shown, number, line.strip()[:120])
            break


def _redefinitions(text: str, shown: str, kit: Set[str], names: Set[str], picture: bool) -> Iterator[Finding]:
    for selector, line in selectors(text):
        if selector in kit:
            yield Finding("redefined-component", shown, line, selector)
    if picture:
        return
    for number, line_text in enumerate(text.splitlines(), start=1):
        for name in re.findall(r"(--[a-z0-9-]+)\s*:", line_text):
            if name in names:
                yield Finding("redefined-component", shown, number, "token %s" % name)


def _deprecated(path: Path, text: str, shown: str, old_tokens: Dict[str, str]) -> Iterator[Finding]:
    for number, line in _lines(text):
        for name in _TOKEN_USE.findall(line):
            if name in old_tokens:
                yield Finding("deprecated", shown, number, "token %s -> %s" % (name, old_tokens[name]))
        classes: List[str] = []
        if path.suffix == ".html":
            for attr in _CLASS_ATTR.findall(line):
                classes.extend(_JINJA.sub(" ", attr).split())
        elif path.suffix == ".css":
            if "{" in line or line.rstrip().endswith(","):
                classes.extend(_CSS_CLASS.findall(line.split("{", 1)[0]))
        else:
            for literal in _JS_CLASSES.findall(line):
                classes.extend(literal.split())
        for name in sorted(set(classes)):
            if name in DEPRECATED_CLASSES:
                yield Finding("deprecated", shown, number, "class .%s -> .%s" % (name, DEPRECATED_CLASSES[name]))


def _sizes(text: str, shown: str) -> Iterator[Finding]:
    for number, line in _lines(text):
        for prop, value in _SIZE.findall(line):
            numbers = [abs(float(n)) for n in _PX.findall(value)]
            if not any(word in prop for word in _ALWAYS):
                numbers = [n for n in numbers if n <= SCALE_MAX]
            if any(n > 1 for n in numbers):
                yield Finding("size-in-code", shown, number, "%s: %s" % (prop, value.strip()[:80]))


def _grids(text: str, shown: str) -> Iterator[Finding]:
    for number, line in _lines(text):
        for value in _GRID.findall(line):
            found = _REPEAT.search(value)
            if found and (found.group(1) == "auto-fill" or "fr" not in found.group(2)):
                yield Finding("fixed-grid", shown, number, "grid-template-columns: %s" % value.strip()[:80])


def rules(css: str) -> Iterator[Tuple[List[str], List[Tuple[str, str, int]]]]:
    """Every rule of a style sheet (inside @media too): its selectors, and its declarations (property, value, line)."""
    css = _COMMENT.sub(lambda m: "\n" * m.group(0).count("\n"), css)
    stack: List[Tuple[Optional[List[str]], int]] = []
    start = 0
    for index, char in enumerate(css):
        if char == "{":
            head = css[start:index].strip()
            owner = None if not head or head.startswith("@") else [" ".join(p.split()) for p in _split_selectors(head)]
            stack.append((owner, index + 1))
            start = index + 1
        elif char == "}":
            if stack:
                owner, body = stack.pop()
                found: List[Tuple[str, str, int]] = []
                offset = body
                for part in css[body:index].split(";"):
                    prop, sep, value = part.partition(":")
                    if sep and prop.strip():
                        found.append((prop.strip().lower(), value.strip(), css.count("\n", 0, offset + len(part) - len(part.lstrip())) + 1))
                    offset += len(part) + 1
                if owner and found:
                    yield owner, found
            start = index + 1
        elif char == ";" and (not stack or stack[-1][0] is None):
            start = index + 1


def _last(selector: str) -> str:
    """The last compound of a selector: .table td:first-child -> td:first-child."""
    return _COMBINATOR.split(selector.strip())[-1]


def _is_bare_cell(selector: str) -> bool:
    return _last(selector).lower() in ("td", "th")


def _is_table_part(selector: str) -> bool:
    compound = _last(selector)
    element = _ELEMENT.match(compound)
    return bool(element and element.group(0).lower() in _TABLE_PARTS) or bool(re.search(r"\.[\w-]*table", compound))


def _tables(text: str, shown: str) -> Iterator[Finding]:
    raw = text.splitlines()
    for owner, found in rules(text):
        props = {prop: value for prop, value, _ in found}
        bounded = "max-width" in props or "ellipsis" in props.get("text-overflow", "")  # the cell cannot grow
        for prop, value, line in found:
            if line <= len(raw) and ALLOW in raw[line - 1]:
                continue
            if prop == "white-space" and "nowrap" in value and not bounded and any(_is_bare_cell(s) for s in owner):
                yield Finding("nowrap-cell", shown, line, "%s { white-space: %s }" % (", ".join(owner)[:60], value))
            if prop == "min-width" and any(float(n) >= WIDE_MIN for n in _PX.findall(value)) and any(_is_table_part(s) for s in owner):
                yield Finding("wide-min-width", shown, line, "%s { min-width: %s }" % (", ".join(owner)[:60], value))


def _cell_styles(text: str, shown: str) -> Iterator[Finding]:
    for number, line in enumerate(text.splitlines(), start=1):
        if ALLOW not in line and _CELL_STYLE.search(line):
            yield Finding("nowrap-cell", shown, number, line.strip()[:120])


def _alignment(type_: str) -> str:
    return "right" if type_ in RIGHT_TYPES else ("centre" if type_ == "bool" else "left")


def _classes(attrs: str) -> List[str]:
    found = _CLASS_ATTR.search(attrs)
    return _JINJA.sub(" ", found.group(1)).split() if found else []


def _aligned(attrs: str, content: str = "") -> Optional[str]:
    """How a cell is aligned by what is written on it, or None when nothing is (theme.js then gives the type of its
    title). The type wins over the aliases, as in components.css."""
    typed = _DATA_TYPE.search(attrs)
    if typed:
        return _alignment(typed.group(1))
    macro = _KIT_COL.search(content)
    if macro:
        args = macro.group(1)
        named = re.search(r"type\s*=\s*[\"'](\w+)", args)
        if named:
            return _alignment(named.group(1))
        if re.search(r"[\"']number[\"']", args):
            return "right"
    classes = _classes(attrs)
    if "num" in classes or "right" in classes:
        return "right"
    if "center" in classes:
        return "centre"
    return None


def _placed(rows: List[str]) -> List[Tuple[int, str, str, str]]:
    """The cells of rows with their column (colspan and rowspan counted): (column, tag, attributes, content) for the
    cells of one column only."""
    taken: Dict[Tuple[int, int], bool] = {}
    out: List[Tuple[int, str, str, str]] = []
    for r, row in enumerate(rows):
        c = 0
        for tag, attrs, content in _CELL.findall(row):
            while taken.get((r, c)):
                c += 1
            spans = {k.lower(): int(v) for k, v in _SPAN.findall(attrs)}
            across, down = spans.get("colspan", 1), spans.get("rowspan", 1)
            for y in range(r, r + down):
                for x in range(c, c + across):
                    taken[(y, x)] = True
            if across == 1:
                out.append((c, tag.lower(), attrs, content))
            c += across
    return out


def _columns(text: str, shown: str) -> Iterator[Finding]:
    """misaligned-column and the template half of centered-number."""
    clean = _COMMENT.sub(lambda m: "\n" * m.group(0).count("\n"), text)
    for number, line in enumerate(text.splitlines(), start=1):
        if ALLOW in line:
            continue
        for attr in _CLASS_ATTR.findall(line):
            classes = _JINJA.sub(" ", attr).split()
            if "num" in classes and "center" in classes:
                yield Finding("centered-number", shown, number, line.strip()[:120])
    for table in _TABLE.finditer(clean):
        if not set(_classes(table.group(1))) & {"table", "datagrid"}:
            continue
        inner = table.group(2)
        head = _THEAD.search(inner)
        head_rows = _ROW.findall(head.group(1)) if head else []
        rest = inner[head.end() :] if head else inner
        if not head_rows:
            continue
        titles: Dict[int, Tuple[str, bool]] = {}
        for col, _tag, attrs, content in _placed(head_rows):
            words = _TAG.sub(" ", _JINJA.sub(lambda m: m.group(0) if "kit.col" in m.group(0) else " ", content)).strip()
            titles[col] = (_aligned(attrs, content) or "left", bool(words))  # an empty title (actions) is not read
        body = next((row for row in _ROW.finditer(rest) if "<td" in row.group(1).lower()), None)
        if body is None:
            continue
        cells = _placed([body.group(1)])
        if len(cells) != len(titles):
            continue
        start = table.start(2) + (head.end() if head else 0) + body.start()
        at = clean.count("\n", 0, start) + 1
        if ALLOW in (text.splitlines()[at - 1] if at <= len(text.splitlines()) else ""):
            continue
        for col, _tag, attrs, _content in cells:
            title = titles.get(col)
            aligned = _aligned(attrs)
            if title is None or aligned is None or not title[1] or aligned == title[0]:
                continue
            yield Finding("misaligned-column", shown, at, "column %d: title at the %s, cells at the %s" % (col + 1, title[0], aligned))


def _in_table(selector: str, table_classes: Set[str]) -> bool:
    """A selector that reaches inside a table: a cell, a class with table or datagrid in its name, or a class that a
    template of the application puts on a <table> (.v2-grid)."""
    return bool(_TABLE_WORD.search(" " + selector)) or bool(set(_CSS_CLASS.findall(selector)) & table_classes)


def table_classes(texts: Iterable[str]) -> Set[str]:
    """The classes the templates put on their tables."""
    found: Set[str] = set()
    for text in texts:
        for table in _TABLE.finditer(text):
            found.update(_classes(table.group(1)))
    return found - {"table"}


def _table_rules(text: str, shown: str, on_tables: Set[str]) -> Iterator[Finding]:
    """centered-number and font-under-12 in a style sheet."""
    raw = text.splitlines()
    for owner, found in rules(text):
        for prop, value, line in found:
            if line <= len(raw) and ALLOW in raw[line - 1]:
                continue
            if prop == "text-align" and value.startswith("center") and any(_NUMBER_CELL.search(_last(s)) for s in owner):
                yield Finding("centered-number", shown, line, "%s { text-align: %s }" % (", ".join(owner)[:60], value))
            if prop == "font-size" and any(_in_table(s, on_tables) for s in owner):
                small = "--fs-10" in value or any(float(n) < SMALLEST for n in _PX.findall(value))
                if small:
                    yield Finding("font-under-12", shown, line, "%s { font-size: %s }" % (", ".join(owner)[:60], value))


def audit(roots: Iterable[Path], base: Optional[Path] = None) -> List[Finding]:
    """Findings of every rule on the files under roots (folders or files). Paths are shown relative to base."""
    roots = [Path(r) for r in roots]
    kit = kit_selectors()
    names = kit_token_names()
    old_tokens = deprecated_tokens()
    found: List[Finding] = []
    loads: Set[str] = set()
    templates = 0
    on_tables = table_classes(path.read_text(encoding="utf-8") for path in _files(roots) if path.suffix == ".html")
    for path in _files(roots):
        text = path.read_text(encoding="utf-8")
        shown = str(path.relative_to(base)) if base else str(path)
        picture = _is_picture(text)
        if not picture:
            found.extend(_colours(text, shown))
            found.extend(_deprecated(path, text, shown, old_tokens))
        if path.suffix == ".css":
            found.extend(_redefinitions(text, shown, kit, names, picture))
            if not picture:
                found.extend(_sizes(text, shown))
                found.extend(_grids(text, shown))
                found.extend(_tables(text, shown))
                found.extend(_table_rules(text, shown, on_tables))
        if path.suffix == ".html":
            templates += 1
            if not picture:
                found.extend(_cell_styles(text, shown))
                found.extend(_columns(text, shown))
            for sheet in KIT_FILES:
                if "%s/%s" % (MOUNT, sheet) in text:
                    loads.add(sheet)
    # Only templates load the kit: a style sheet audited alone (IA Project Hub, whose pages are written by a generator
    # that links the kit itself) has nothing to load.
    if templates and loads != set(KIT_FILES):
        found.append(
            Finding(
                "missing-kit",
                ", ".join(str(r) for r in roots),
                0,
                "no template loads %s" % ", ".join("%s/%s" % (MOUNT, f) for f in KIT_FILES),
            )
        )
    return found


def main(argv: Optional[List[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        print("usage: python -m bnp_ui.audit <folder of the screens> [...]")
        return 2
    findings = audit([Path(a) for a in args])
    for finding in findings:
        print(finding)
    errors = sum(1 for f in findings if f.severity == ERROR)
    print("%d error(s), %d warning(s)" % (errors, len(findings) - errors))
    return 1 if errors else 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
