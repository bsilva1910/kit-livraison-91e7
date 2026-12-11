/* Kit UI BNP - the behaviour of the shell, shared by every application. No colour here: everything is in tokens.css.
   Loaded in <head> WITHOUT defer, so that the theme the user chose is set before the first paint (no flash):
     <script src="{{ base }}/static/ui/theme.js?v={{ stamp }}"></script>
   1. Theme: localStorage["bnp-ui-theme"] = "light" | "dark" | "seasonal" (default light), set as <html data-theme="...">.
      It is the choice of the user, per browser; a screen never forces it. The buttons [data-theme-value] of the user
      menu write it. Seasonal (0.13.0, 16 seasons since 0.15.0) dresses the header for a season: <html data-season="..."
      data-season-level="festif|marque|discret" data-season-header="light|dark">, data-theme then being the background
      the season advises; the scene, the chip and the badge of the avatar are drawn by seasons.js, loaded next to this
      file. The season is the one chosen for everyone in IA Project Hub, read at <meta name="bnp-ui-season-source"
      content="..."> ({"season": "auto" | "none" | a season}) and kept in localStorage["bnp-ui-season"] so that the next
      page opens with it, or else the calendar of the kit ("auto"). ?season=<key> or ?season=none shows a season on one
      page; <html data-season-off> turns the theme down (Seasonal is then Light), data-season-level sets its strength.
   2. Menus of the header (<details>): opening one closes the others; Escape or a click outside closes them and gives
      the focus back to the parent; arrows up / down move between the entries; choosing an entry closes the menu.
   3. "More": the entries of .appbar-nav that do not fit are hidden and shown in .appbar-more, measured on the real
      widths. Simple links form a first group; a parent that does not fit becomes titled groups ("Settings", or
      "Settings · Access" when it has groups of its own), each after a separator. Never a <details> inside "More".
   4. Tables: a .table that is not inside a .table-scroll gets one, so that a table wider than its card scrolls
      sideways inside the card instead of pushing the page (also for the tables a fragment brings later).
   5. Carousel ([data-carousel]): one slide at a time; previous / next buttons, named dots, arrows left / right when the
      carousel has the focus, a swipe on a touch screen, and any [data-carousel-go="n"] inside it (a line of an overview)
      opens slide n. The slide shown is kept in the address (#slide-n), so a link opens the right slide.
   6. From GovCo (0.8.0): windows ([data-dialog-open], [data-dialog-close], the veil, data-open-on-load,
      data-close-url), the confirmation window ([data-confirm], never window.confirm), the file button (.file-pick), the
      bar of filters that applies at once (form[data-autosubmit]) and the data grid (table[data-datagrid]); its headers
      sort in one click, filter by their funnel, move and resize by dragging (0.9.0); each function an option, several
      sorts, a menu per column, pinned columns, filters as chips, density (0.10.0).
   7. The type of each column (0.10.0): a th[data-type] gives it to the cells of its column, which align by it.
   8. The screen at work (0.17.0): a form sent, a link followed or an htmx request covers the page with dialog.busy (a
      wheel and what happens) and disables every button until the answer, so that nothing is clicked twice. Left out:
      [data-no-busy] (a download), a[download], a link or a form for another tab, method="dialog". data-busy="..." on
      the form, the button or the link says what happens ("Loading the files..."). bnpUi.busy(text) / bnpUi.idle().
   9. Snow on demand (0.19.0, door 4 of the advent calendar of the IA Factory): typing "neige" or "snow" outside a field
      lets snow fall over the page for ten seconds, from 4 to 24 December only; before, ?neige=1 or <html
      data-neige-apercu> (the tech admin) arms it to try it. Nothing with prefers-reduced-motion; no sound, no request.
  10. The survey of the month (0.22.0): <meta name="bnp-ui-survey">, before the snow at the end of this file.
  11. IA Project Hub on every screen (0.23.0): <meta name="bnp-ui-hub">, help, news, preferences, head; before the snow. */
(function () {
  "use strict";
  var KEY = "bnp-ui-theme";
  var SEASON_KEY = "bnp-ui-season";
  var THEMES = ["light", "dark", "seasonal"];
  // The 16 seasons (0.15.0, the ones of bnp_ui.season.SEASONS): [key, label, level, background of the page, tone of its
  // header, icon of seasons.js]. The level settles an overlap, the higher wins: 3 an event, 2 a month, 1 a season.
  var SEASONS = [
    ["rentree", "Back to school", 1, "light", "dark", "backpack"],
    ["octobre-rose", "Pink October", 2, "light", "dark", "ribbon-health"],
    ["halloween", "Halloween", 3, "dark", "dark", "pumpkin-scary"],
    ["movember", "Movember", 2, "dark", "dark", "moustache"],
    ["noel", "Christmas", 2, "light", "dark", "christmas-tree"],
    ["nouvel-an", "New Year", 3, "dark", "dark", "confetti"],
    ["hiver", "Winter", 1, "light", "dark", "snowman"],
    ["chandeleur", "Candlemas", 3, "light", "dark", "chef-hat"],
    ["ski", "Ski", 1, "light", "dark", "ski-jumping"],
    ["printemps", "Spring", 1, "light", "light", "flower"],
    ["paques", "Easter", 3, "light", "light", "egg"],
    ["rg", "Roland-Garros", 3, "light", "dark", "ball-tennis"],
    ["ete", "Summer", 1, "light", "dark", "sun"],
    ["fete-musique", "Music Day", 3, "dark", "dark", "music"],
    ["14-juillet", "Bastille Day", 3, "light", "dark", "flag"],
    ["tour", "Tour de France", 2, "light", "light", "bike"]
  ];
  var DAY = 864e5;
  var MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  var root = document.documentElement;
  var here = document.currentScript ? document.currentScript.src : "";  // seasons.js lies next to theme.js
  var drawing = false;

  function stored() {
    var theme = "light";
    try { theme = window.localStorage.getItem(KEY) || "light"; } catch (e) { /* private window */ }
    return THEMES.indexOf(theme) < 0 ? "light" : theme;
  }

  function find(key) {
    for (var i = 0; i < SEASONS.length; i++) { if (SEASONS[i][0] === key) { return SEASONS[i]; } }
    return null;
  }

  function known(season) { return season === "auto" || season === "none" || !!find(season); }

  // Easter Sunday (Gregorian computation), as a UTC day.
  function easter(y) {
    var a = y % 19, b = Math.floor(y / 100), c = y % 100, d = Math.floor(b / 4), e = b % 4, f = Math.floor((b + 8) / 25);
    var g = Math.floor((b - f + 1) / 3), h = (19 * a + b - d - g + 15) % 30, i = Math.floor(c / 4), k = c % 4;
    var l = (32 + 2 * e + 2 * i - h - k) % 7, m = Math.floor((a + 11 * h + 22 * l) / 451), n = h + l - 7 * m + 114;
    return Date.UTC(y, Math.floor(n / 31) - 1, n % 31 + 1);
  }

  // The periods of a year, [season, first day, last day] as UTC days, both included (bnp_ui.season.periods): Easter,
  // Roland-Garros (the last Sunday of May, a week either side) and the Tour de France (from the first Saturday of July,
  // 22 days) move every year; New Year runs into the next one.
  function periods(y) {
    function d(month, day) { return Date.UTC(y, month - 1, day); }
    var may = d(5, 31), sundayOfMay = may - new Date(may).getUTCDay() * DAY;
    var july = d(7, 1), saturdayOfJuly = july + (6 - new Date(july).getUTCDay()) % 7 * DAY, sunday = easter(y);
    return [["rentree", d(9, 1), d(9, 30)], ["octobre-rose", d(10, 1), d(10, 24)], ["halloween", d(10, 25), d(11, 1)],
      ["movember", d(11, 2), d(11, 30)], ["noel", d(12, 1), d(12, 25)], ["nouvel-an", d(12, 26), Date.UTC(y + 1, 0, 6)],
      ["hiver", d(1, 7), d(2, 5)], ["ski", d(2, 6), d(3, 7)], ["printemps", d(3, 8), d(6, 20)],
      ["paques", sunday - 7 * DAY, sunday + DAY], ["rg", sundayOfMay - 7 * DAY, sundayOfMay + 7 * DAY],
      ["ete", d(6, 21), d(8, 31)], ["tour", saturdayOfJuly, saturdayOfJuly + 22 * DAY],
      ["chandeleur", d(2, 1), d(2, 3)], ["fete-musique", d(6, 19), d(6, 22)], ["14-juillet", d(7, 12), d(7, 15)]];
  }

  // The season of "auto" on a day: the highest level whose period holds it. Every day has one.
  function calendar(date) {
    var t = Date.UTC(date.getFullYear(), date.getMonth(), date.getDate()), best = null;
    [date.getFullYear() - 1, date.getFullYear()].forEach(function (y) {
      periods(y).forEach(function (p) {
        if (t >= p[1] && t <= p[2] && (!best || find(p[0])[2] > best[2])) { best = find(p[0]); }
      });
    });
    return best ? best[0] : "";
  }

  // The last day the season of that day is shown.
  function until(date) {
    var season = calendar(date), end = new Date(date.getFullYear(), date.getMonth(), date.getDate());
    for (var i = 0; i < 366; i++) {
      var next = new Date(end.getFullYear(), end.getMonth(), end.getDate() + 1);
      if (calendar(next) !== season) { break; }
      end = next;
    }
    return end;
  }

  // The season of the Seasonal theme: ?season= on this page, else the choice of the hub, else the calendar.
  // {key, auto}: auto when it follows the calendar.
  function season() {
    var asked = /[?&]season=([a-z0-9-]+)/.exec(window.location.search);
    var chosen = asked && known(asked[1]) ? asked[1] : "auto";
    if (!asked) {
      try {
        var kept = JSON.parse(window.localStorage.getItem(SEASON_KEY) || "{}");
        if (known(kept.season)) { chosen = kept.season; }
      } catch (e) { /* nothing kept */ }
    }
    if (chosen === "none") { return null; }
    return chosen === "auto" ? {key: calendar(new Date()), auto: true} : {key: chosen, auto: false};
  }

  // Asks the hub for its choice, at most every 15 minutes (at once when the meta says data-fresh: the hub, right after
  // its tech admin changed it); a page that does not name it, or a hub that does not answer, keeps what was kept (or
  // the calendar).
  function askHub() {
    var meta = document.querySelector('meta[name="bnp-ui-season-source"]');
    if (!meta || !meta.content || !window.fetch) { return; }
    var kept = {};
    try { kept = JSON.parse(window.localStorage.getItem(SEASON_KEY) || "{}"); } catch (e) { kept = {}; }
    if (kept.at && !meta.hasAttribute("data-fresh") && Date.now() - kept.at < 15 * 60 * 1000) { return; }
    window.fetch(meta.content, {credentials: "omit", cache: "no-store"}).then(function (response) {
      return response.ok ? response.json() : null;
    }).then(function (answer) {
      if (!answer || !known(answer.season)) { return; }
      try { window.localStorage.setItem(SEASON_KEY, JSON.stringify({season: answer.season, at: Date.now()})); } catch (e) { return; }
      apply(stored());
    }).catch(function () { /* the hub is away: the kept choice stays */ });
  }

  // seasons.js (the scenes and their icons), loaded next to theme.js the first time a season is shown; a page that
  // writes it in (the reference page) has it already.
  function art() {
    if (window.BnpSeasons || drawing || !here || !document.head) { return; }
    drawing = true;
    var script = document.createElement("script");
    script.src = here.replace(/theme\.js(?=[?#]|$)/, "seasons.js");
    script.onload = function () { dress(document); };
    document.head.appendChild(script);
  }

  function part(tag, name) {
    var el = document.createElement(tag);
    el.className = name;
    el.setAttribute("data-season-part", "");
    el.setAttribute("aria-hidden", "true");
    return el;
  }

  // The header of a season (every .appbar under a [data-season]: the page, or an example of the reference page): the
  // grounds under it, the scene between the menu and the user, the chip that names the season, the badge of the avatar
  // (the hat of Santa at Christmas), and --season-icon for the principal buttons. Festif animates the scene, Marque keeps
  // it still, Discret draws none.
  function dress(scope) {
    Array.prototype.forEach.call(scope.querySelectorAll(".appbar"), function (bar) {
      var holder = bar.closest("[data-season]"), meta = holder ? find(holder.getAttribute("data-season")) : null;
      var level = meta ? (bar.closest("[data-season-level]") || root).getAttribute("data-season-level") || "festif" : "";
      var drawn = meta ? [meta[0], level, window.BnpSeasons ? "drawn" : ""].join(" ") : "";
      if ((bar.getAttribute("data-season-dressed") || "") === drawn) { return; }
      Array.prototype.forEach.call(bar.querySelectorAll("[data-season-part]"), function (el) { el.parentNode.removeChild(el); });
      bar.removeAttribute("data-season-dressed");
      if (!meta) { return; }
      bar.setAttribute("data-season-dressed", drawn);
      holder.setAttribute("data-season-header", meta[4]);
      var icons = window.BnpSeasons, user = bar.querySelector(":scope > .appbar-tools, :scope > .appbar-user");
      var ground = part("div", "appbar-ground"), scene = part("div", "appbar-scene"), chip = part("span", "season-chip");
      bar.insertBefore(ground, bar.firstChild);
      bar.insertBefore(scene, user);
      if (icons) { chip.appendChild(icons.icon(meta[5], 16)); }
      chip.appendChild(document.createTextNode(meta[1]));
      var place = bar.querySelector(":scope > .appbar-user");
      if (place) { place.insertBefore(chip, place.firstChild); } else { bar.insertBefore(chip, scene.nextSibling); }
      Array.prototype.forEach.call(bar.querySelectorAll(".appbar-user .avatar"), function (avatar) {
        if (avatar.closest(".appbar-menu")) { return; }
        var mark = part("span", meta[0] === "noel" ? "season-hat" : "season-badge");
        if (meta[0] !== "noel" && icons) { mark.appendChild(icons.icon(meta[5], 12)); }
        avatar.appendChild(mark);
      });
      if (!icons) { art(); return; }
      if (level !== "discret") { icons.render(scene, ground, meta[0], level === "festif", false); }
      var picture = new XMLSerializer().serializeToString(icons.icon(meta[5], 24));
      holder.style.setProperty("--season-icon", 'url("data:image/svg+xml,' + encodeURIComponent(picture) + '")');
      holder.setAttribute("data-season-icon", meta[5]);
    });
  }

  // "Now: Halloween, until 1 Nov" under the choice of the theme of the user menu, while Seasonal is on.
  function now(shown) {
    Array.prototype.forEach.call(document.querySelectorAll(".segmented"), function (group) {
      if (!group.querySelector("[data-theme-value]") || !group.closest(".user-menu-section")) { return; }
      var line = group.parentNode.querySelector(".season-now");
      if (!shown) { if (line) { line.parentNode.removeChild(line); } return; }
      if (!line) { line = document.createElement("span"); line.className = "season-now"; group.parentNode.insertBefore(line, group.nextSibling); }
      var end = shown.auto ? until(new Date()) : null;
      line.textContent = "Now: " + find(shown.key)[1] + (end ? ", until " + end.getDate() + " " + MONTHS[end.getMonth()] : "");
    });
  }

  // Light, Dark, or Seasonal: the season of the day, on the background it advises (data-theme), unless the page
  // turns it down (<html data-season-off>: then the light theme). ?season=<key> shows a season on one page.
  function apply(theme) {
    var preview = /[?&]season=([a-z0-9-]+)/.exec(window.location.search);
    if (preview && preview[1] !== "none" && known(preview[1])) { theme = "seasonal"; }  // shown on this page, not kept
    var shown = theme === "seasonal" && !root.hasAttribute("data-season-off") ? season() : null;
    var meta = shown ? find(shown.key) : null;
    root.setAttribute("data-theme", meta ? meta[3] : theme === "dark" ? "dark" : "light");
    if (meta) {
      root.setAttribute("data-season", meta[0]);
      root.setAttribute("data-season-header", meta[4]);
      if (!root.hasAttribute("data-season-level")) { root.setAttribute("data-season-level", "festif"); }
      art();
    } else {
      root.removeAttribute("data-season");
      root.removeAttribute("data-season-header");
      root.style.removeProperty("--season-icon");
      root.removeAttribute("data-season-icon");
    }
    var buttons = document.querySelectorAll("[data-theme-value]");
    Array.prototype.forEach.call(buttons, function (button) {
      var on = button.getAttribute("data-theme-value") === theme;
      button.setAttribute("aria-checked", on ? "true" : "false");
      button.classList.toggle("active", on);
    });
    if (document.body) { now(meta ? shown : null); dress(document); }
  }

  function choose(theme) {
    try { window.localStorage.setItem(KEY, theme); } catch (e) { /* private window: the choice lasts the page */ }
    apply(theme);
    if (theme === "seasonal") { askHub(); }
  }

  // The theme the hub remembers for the person (0.23.0): kept and shown, nothing told back.
  function showTheme(theme) {
    if (THEMES.indexOf(theme) >= 0 && theme !== stored()) { choose(theme); }
  }

  apply(stored());

  function menus() { return document.querySelectorAll(".appbar details"); }

  function closeAll(except) {
    Array.prototype.forEach.call(menus(), function (menu) {
      if (menu !== except && !menu.contains(except)) { menu.open = false; }
    });
  }

  function syncExpanded(menu) {
    var summary = menu.querySelector(":scope > summary");
    if (summary) { summary.setAttribute("aria-expanded", menu.open ? "true" : "false"); }
  }

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) { node.className = cls; }
    if (text) { node.textContent = text; }
    return node;
  }

  function clone(link) {
    var copy = link.cloneNode(true);
    copy.removeAttribute("data-appbar-entry");
    copy.removeAttribute("data-appbar-hidden");
    return copy;
  }

  // The entries that did not fit, flattened in "More": links first, then each parent as titled groups
  function fillMore(list, hidden) {
    list.textContent = "";
    hidden.forEach(function (entry) {
      if (entry.tagName !== "DETAILS") { list.appendChild(clone(entry)); }
    });
    hidden.forEach(function (entry) {
      if (entry.tagName !== "DETAILS") { return; }
      var summary = entry.querySelector(":scope > summary");
      var parent = summary ? summary.textContent.trim() : "";
      var panel = entry.querySelector(":scope > .appbar-menu");
      var titled = false;
      if (list.firstChild) { list.appendChild(el("hr", "appbar-menu-sep")); }
      if (panel && panel.querySelector(":scope > .appbar-menu-group")) {
        Array.prototype.forEach.call(panel.children, function (child) {
          if (child.classList.contains("appbar-menu-group")) {
            if (titled) { list.appendChild(el("hr", "appbar-menu-sep")); }
            list.appendChild(el("div", "appbar-menu-group", parent + " \u00B7 " + child.textContent.trim()));
            titled = true;
          } else if (child.tagName === "A") {
            if (!titled) { list.appendChild(el("div", "appbar-menu-group", parent)); titled = true; }
            list.appendChild(clone(child));
          }
        });
      } else {
        list.appendChild(el("div", "appbar-menu-group", parent));
        Array.prototype.forEach.call(panel ? panel.querySelectorAll(":scope > a") : [], function (link) {
          list.appendChild(clone(link));
        });
      }
    });
  }

  function fitNav(nav) {
    var more = nav.querySelector(":scope > .appbar-more");
    if (!more) { return; }
    var list = more.querySelector(".appbar-menu");
    var entries = Array.prototype.slice.call(nav.querySelectorAll(":scope > [data-appbar-entry]"));
    entries.forEach(function (entry) { entry.removeAttribute("data-appbar-hidden"); });
    more.hidden = true;
    list.textContent = "";
    if (nav.scrollWidth <= nav.clientWidth) { more.classList.remove("active"); return; }
    more.hidden = false;
    var hidden = [];
    for (var i = entries.length - 1; i >= 0 && nav.scrollWidth > nav.clientWidth; i -= 1) {
      if (entries[i].tagName === "DETAILS") { entries[i].open = false; }
      entries[i].setAttribute("data-appbar-hidden", "");
      hidden.unshift(entries[i]);
    }
    fillMore(list, hidden);
    more.classList.toggle("active", !!list.querySelector(".active"));
  }

  // Arrows up / down move between the entries of the open menu that holds the focus (or whose parent has it)
  function arrows(event) {
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") { return; }
    var focused = document.activeElement;
    if (!focused || /^(SELECT|INPUT|TEXTAREA)$/.test(focused.tagName)) { return; }  // their arrows are theirs
    var menu = focused.closest(".appbar details[open]");
    if (!menu) { return; }
    var panel = menu.querySelector(":scope > .appbar-menu");
    var items = panel ? Array.prototype.slice.call(panel.querySelectorAll("a, button")) : [];
    if (!items.length) { return; }
    var at = items.indexOf(document.activeElement);
    var next = event.key === "ArrowDown" ? (at + 1) % items.length : (at <= 0 ? items.length - 1 : at - 1);
    items[next].focus();
    event.preventDefault();
  }

  function scrollTables(scope) {
    Array.prototype.forEach.call(scope.querySelectorAll("table.table"), function (table) {
      if (table.closest(".table-scroll, .table-tall")) { return; }
      var box = el("div", "table-scroll");
      table.parentNode.insertBefore(box, table);
      box.appendChild(table);
    });
  }

  /* The type of each column (0.10.0): the th that has one (data-type, or the data-type of its kit.col button, or the
     alias .num) gives it to every td of its column that has none, so that a column is aligned in one place. A head of
     two levels counts its colspan and rowspan; a cell over several columns takes nothing. Again for each table a
     fragment brings (htmx). */
  function typeOf(th) {
    var own = th.getAttribute("data-type");
    if (own) { return own; }
    var button = th.querySelector(".datagrid-col[data-type]");
    if (button) { return button.getAttribute("data-type"); }
    return th.classList.contains("num") ? "number" : "";
  }
  function places(rows, each) {  // each(cell, column) for every cell of rows, with its column through colspan and rowspan
    var taken = [];
    Array.prototype.forEach.call(rows, function (row, r) {
      var c = 0;
      taken[r] = taken[r] || [];
      Array.prototype.forEach.call(row.cells, function (cell) {
        while (taken[r][c]) { c += 1; }
        var span = cell.colSpan || 1, down = cell.rowSpan || 1;
        for (var y = r; y < r + down; y += 1) {
          taken[y] = taken[y] || [];
          for (var x = c; x < c + span; x += 1) { taken[y][x] = true; }
        }
        if (span === 1) { each(cell, c); }
        c += span;
      });
    });
  }
  function typeColumns(scope) {
    var tables = scope.matches && scope.matches("table.table") ? [scope] : scope.querySelectorAll("table.table");
    Array.prototype.forEach.call(tables, function (table) {
      if (!table.tHead) { return; }
      var types = [];
      places(table.tHead.rows, function (th, c) {
        var type = typeOf(th);
        if (type) { types[c] = type; if (!th.getAttribute("data-type")) { th.setAttribute("data-type", type); } }
      });
      if (!types.length) { return; }
      Array.prototype.forEach.call(table.tBodies, function (body) {
        places(body.rows, function (td, c) {
          if (td.tagName === "TD" && types[c] && !td.hasAttribute("data-type")) { td.setAttribute("data-type", types[c]); }
        });
      });
      if (table.tFoot) {
        places(table.tFoot.rows, function (td, c) {
          if (types[c] && !td.hasAttribute("data-type")) { td.setAttribute("data-type", types[c]); }
        });
      }
    });
  }
  window.bnpUi = window.bnpUi || {};
  window.bnpUi.typeColumns = typeColumns;

  function start() {
    typeColumns(document);
    scrollTables(document);
    if (typeof MutationObserver !== "undefined") {
      new MutationObserver(function (changes) {
        var typed = [];  // once per table and per batch: a grid that sorts moves every line
        changes.forEach(function (change) {
          Array.prototype.forEach.call(change.addedNodes, function (node) {
            if (node.nodeType !== 1) { return; }
            // a line or a cell the grid moves (a sort, the columns put in order): nothing to wrap nor to type (0.18.1)
            if (node.matches("tr[data-datagrid-row], tr.datagrid-group-row") ||
                ((node.tagName === "TD" || node.tagName === "TH") && node.closest("table[data-datagrid-ready]"))) { return; }
            if (node.matches("table.table")) { scrollTables(node.parentNode); } else { scrollTables(node); }
            var table = node.closest("table.table");
            if (table && !node.matches("tr[data-datagrid-row], tr.datagrid-group-row")) { if (typed.indexOf(table) < 0) { typed.push(table); } }
            else if (!table) { Array.prototype.forEach.call(node.querySelectorAll("table.table"), function (t) { if (typed.indexOf(t) < 0) { typed.push(t); } }); }
          });
        });
        typed.forEach(typeColumns);
      }).observe(document.body, {childList: true, subtree: true});
    }
    apply(stored());
    if (stored() === "seasonal") { askHub(); }
    window.bnpUi = window.bnpUi || {};
    window.bnpUi.seasonOf = calendar;
    window.bnpUi.seasonUntil = until;
    window.bnpUi.showTheme = showTheme;
    Array.prototype.forEach.call(document.querySelectorAll("[data-theme-value]"), function (button) {
      button.addEventListener("click", function () {
        choose(button.getAttribute("data-theme-value"));
        document.dispatchEvent(new CustomEvent("bnp-ui:theme", {detail: stored()}));
      });
    });
    Array.prototype.forEach.call(menus(), function (menu) {
      syncExpanded(menu);
      menu.addEventListener("toggle", function () {
        if (menu.open) { closeAll(menu); }
        syncExpanded(menu);
      });
    });
    document.addEventListener("click", function (event) {
      var chosen = event.target.closest && event.target.closest(".appbar-menu a");
      Array.prototype.forEach.call(menus(), function (menu) {
        if (menu.open && (chosen || !menu.contains(event.target))) { menu.open = false; }
      });
    });
    document.addEventListener("keydown", arrows);
    document.addEventListener("keydown", function (event) {
      if (event.key !== "Escape") { return; }
      Array.prototype.forEach.call(menus(), function (menu) {
        if (menu.open) {
          menu.open = false;
          var summary = menu.querySelector(":scope > summary");
          if (summary) { summary.focus(); }
        }
      });
    });
    Array.prototype.forEach.call(document.querySelectorAll(".appbar-nav"), function (nav) {
      Array.prototype.forEach.call(nav.children, function (child) {
        if (!child.classList.contains("appbar-more")) { child.setAttribute("data-appbar-entry", ""); }
      });
      fitNav(nav);
      if (typeof ResizeObserver !== "undefined") {
        new ResizeObserver(function () { fitNav(nav); }).observe(nav.closest(".appbar") || nav);
      } else {
        window.addEventListener("resize", function () { fitNav(nav); });
      }
    });
    Array.prototype.forEach.call(document.querySelectorAll("[data-carousel]"), carousel);
  }

  function carousel(box) {
    var track = box.querySelector(".carousel-track");
    var slides = track ? track.children : [];
    var dots = box.querySelectorAll(".carousel-dots button");
    var prev = box.querySelector(".carousel-prev");
    var next = box.querySelector(".carousel-next");
    var index = 0;
    if (!track || !slides.length) { return; }
    function go(target, remember) {
      index = Math.max(0, Math.min(slides.length - 1, target));
      track.style.transform = "translateX(" + (-100 * index) + "%)";
      Array.prototype.forEach.call(slides, function (slide, i) {
        slide.setAttribute("aria-hidden", i === index ? "false" : "true");
        slide.inert = i !== index;
      });
      Array.prototype.forEach.call(dots, function (dot, i) { dot.setAttribute("aria-current", i === index ? "true" : "false"); });
      if (prev) { prev.disabled = index === 0; }
      if (next) { next.disabled = index === slides.length - 1; }
      if (remember && window.history && window.history.replaceState) { window.history.replaceState(null, "", "#slide-" + (index + 1)); }
    }
    if (prev) { prev.addEventListener("click", function () { go(index - 1, true); }); }
    if (next) { next.addEventListener("click", function () { go(index + 1, true); }); }
    Array.prototype.forEach.call(dots, function (dot, i) { dot.addEventListener("click", function () { go(i, true); }); });
    box.addEventListener("click", function (event) {
      var link = event.target.closest ? event.target.closest("[data-carousel-go]") : null;
      if (link && box.contains(link)) {
        event.preventDefault();
        go(parseInt(link.getAttribute("data-carousel-go"), 10) || 0, true);
      }
    });
    box.addEventListener("keydown", function (event) {
      if (event.key === "ArrowLeft") { go(index - 1, true); event.preventDefault(); }
      if (event.key === "ArrowRight") { go(index + 1, true); event.preventDefault(); }
    });
    var startX = null;
    box.addEventListener("touchstart", function (event) { startX = event.touches[0].clientX; }, { passive: true });
    box.addEventListener("touchend", function (event) {
      if (startX === null) { return; }
      var moved = event.changedTouches[0].clientX - startX;
      startX = null;
      if (Math.abs(moved) > 40) { go(index + (moved < 0 ? 1 : -1), true); }
    }, { passive: true });
    var wanted = /^#slide-(\d+)$/.exec(window.location.hash);
    go(wanted ? parseInt(wanted[1], 10) - 1 : 0, false);
  }

  if (document.readyState === "loading") { document.addEventListener("DOMContentLoaded", start); } else { start(); }
}());

/* The People screen of rights (0.24.0, bnp_ui/droits.html, contract of bnp-shared 0.39.0): select[data-droits-role] shows the
   fields of the role chosen (the others hidden and disabled, so that they are not sent); input[data-droits-search] asks
   data-droits-url?dimension=..&q=.. from 2 characters and shows each value found as a button; a value picked becomes a
   chip with its hidden field in [data-droits-picked], removed by its button. Nothing is ever picked in advance. */
(function () {
  "use strict";
  var MIN = 2, WAIT = 250, timers = {};
  function field(input) { return input.closest(".field"); }
  function chip(picked, code, label) {
    var name = picked.getAttribute("data-droits-name");
    if (picked.querySelector('input[value="' + (window.CSS && CSS.escape ? CSS.escape(code) : code) + '"]')) { return; }
    var span = document.createElement("span"), hidden = document.createElement("input"), remove = document.createElement("button");
    span.className = "chip";
    span.appendChild(document.createTextNode(label));
    hidden.type = "hidden"; hidden.name = name; hidden.value = code;
    remove.type = "button"; remove.setAttribute("data-droits-remove", ""); remove.setAttribute("aria-label", "Remove " + label);
    remove.textContent = "\u00d7";
    span.appendChild(hidden); span.appendChild(remove);
    picked.appendChild(span);
  }
  function show(input, values) {
    var found = field(input).querySelector("[data-droits-found]"), picked = field(input).querySelector("[data-droits-picked]");
    found.textContent = "";
    if (!values.length && input.value.trim().length >= MIN) { found.textContent = "Nothing found."; return; }
    values.forEach(function (v) {
      var b = document.createElement("button");
      b.type = "button"; b.className = "btn btn-secondary btn-sm"; b.textContent = v.label + " (" + v.code + ")";
      b.addEventListener("click", function () { chip(picked, v.code, v.label); found.textContent = ""; input.value = ""; input.focus(); });
      found.appendChild(b);
    });
  }
  function ask(input) {
    var q = input.value.trim(), code = input.getAttribute("data-droits-search");
    if (q.length < MIN) { show(input, []); return; }
    var url = input.getAttribute("data-droits-url") + "?dimension=" + encodeURIComponent(code) + "&q=" + encodeURIComponent(q);
    fetch(url, { credentials: "same-origin", headers: { Accept: "application/json" } })
      .then(function (r) { return r.ok ? r.json() : { values: [] }; })
      .then(function (data) { if (input.value.trim() === q) { show(input, Array.isArray(data.values) ? data.values : []); } })
      .catch(function () { show(input, []); });
  }
  document.addEventListener("input", function (event) {
    var input = event.target;
    if (!input.matches || !input.matches("input[data-droits-search]")) { return; }
    var key = input.id || input.getAttribute("data-droits-search");
    clearTimeout(timers[key]);
    timers[key] = setTimeout(function () { ask(input); }, WAIT);
  });
  document.addEventListener("keydown", function (event) {  // Enter in a search never sends the form
    if (event.key === "Enter" && event.target.matches && event.target.matches("input[data-droits-search]")) { event.preventDefault(); }
  });
  document.addEventListener("click", function (event) {
    var remove = event.target.closest ? event.target.closest("[data-droits-remove]") : null;
    if (remove) { remove.closest(".chip").remove(); }
  });
  document.addEventListener("change", function (event) {
    var select = event.target;
    if (!select.matches || !select.matches("select[data-droits-role]") || !select.form) { return; }
    Array.prototype.forEach.call(select.form.querySelectorAll("fieldset[data-droits-dims]"), function (set) {
      var off = set.getAttribute("data-droits-dims") !== select.value;
      set.hidden = off; set.disabled = off;
    });
  });
}());

/* From GovCo (0.8.0, 10/10/2026): windows, confirmation, file button, filters and the data grid, written once here
   instead of in every app.js. Screen texts in English, like the applications. */
(function () {
  "use strict";
  function each(list, fn) { Array.prototype.forEach.call(list, fn); }
  function closest(el, selector) { return el && el.closest ? el.closest(selector) : null; }

  /* Windows: [data-dialog-open=id] opens the <dialog>; [data-dialog-close], the Escape key or a click on the veil
     close it (never dialog.busy, 0.17.1); dialog[data-open-on-load] opens by itself (a form that comes back with what was refused); closed, a
     dialog[data-close-url] puts that address back, so that a reload does not open it again. */
  function back(dialog) {
    if (dialog.hasAttribute("data-reopen")) { return; }  // closed by the browser, opened again at once (0.11.0)
    var url = dialog.getAttribute("data-close-url");
    if (url && window.history && window.history.replaceState) { try { window.history.replaceState(null, "", url); } catch (e) { /* kept */ } }
  }
  /* What was changed and not saved (0.11.0): a field that is sent (it has a name) and differs from what the page gave,
     in a form or in a window (the fields of the window, those of a window inside it left out). A script that changes
     what the browser does not compare (a hidden field) sets data-changed on the form, and removes it when it puts the
     form back. bnpUi.changed(form or window) is the same test for the scripts of an application. */
  function differs(el) {
    if (!el.name || el.disabled || !el.tagName) { return false; }
    var type = (el.type || "").toLowerCase();
    if (["submit", "button", "reset", "hidden", "image"].indexOf(type) >= 0) { return false; }
    if (type === "checkbox" || type === "radio") { return el.checked !== el.defaultChecked; }
    if (type === "file") { return !!(el.files && el.files.length); }
    if (el.tagName === "SELECT") {
      var given = Array.prototype.filter.call(el.options, function (o) { return o.defaultSelected; });
      if (!given.length && !el.multiple) { return el.options.length > 0 && el.selectedIndex !== 0; }
      return Array.prototype.some.call(el.options, function (o) { return o.selected !== o.defaultSelected; });
    }
    return el.value !== el.defaultValue;
  }
  function changed(root) {
    if (!root) { return false; }
    if (root.tagName === "FORM") { return root.hasAttribute("data-changed") || Array.prototype.some.call(root.elements, differs); }
    if (root.querySelector("form[data-changed]")) { return true; }
    return Array.prototype.some.call(root.querySelectorAll("input, select, textarea"), function (el) {
      return closest(el, "dialog") === root && differs(el);
    });
  }
  window.bnpUi = window.bnpUi || {};
  window.bnpUi.changed = changed;
  /* A window with changes not saved asks before it closes by the veil, the Escape key or the Close of its head
     (EX-265 of GovCo, 23/10/2026); its Cancel closes it as asked. In another language: data-discard-title,
     data-discard-text, data-discard-ok, data-discard-cancel on the dialog. */
  function shut(dialog) { dialog.close(); back(dialog); }
  function leave(dialog) {
    if (!changed(dialog)) { shut(dialog); return; }
    var confirm = box(), text = confirm.querySelector("[data-kit-confirm-text]"), ok = confirm.querySelector("[data-kit-confirm-ok]");
    confirm.querySelector("h2").textContent = dialog.getAttribute("data-discard-title") || "Discard your changes?";
    text.innerHTML = "";
    var p = document.createElement("p");
    p.textContent = dialog.getAttribute("data-discard-text") || "What you changed in this window is not saved.";
    text.appendChild(p);
    confirm.querySelector("[data-kit-confirm-close]").textContent = "Close";
    confirm.querySelector("[data-kit-confirm-cancel]").textContent = dialog.getAttribute("data-discard-cancel") || "Keep editing";
    ok.className = "btn btn-danger";
    ok.textContent = dialog.getAttribute("data-discard-ok") || "Discard";
    pending = function () { shut(dialog); };
    confirm.showModal();
  }
  document.addEventListener("click", function (event) {
    var opener = closest(event.target, "[data-dialog-open]");
    if (opener) {
      var target = document.getElementById(opener.getAttribute("data-dialog-open"));
      if (target && typeof target.showModal === "function") { event.preventDefault(); target.showModal(); }
      return;
    }
    var dialog = closest(event.target, "dialog"), closer = closest(event.target, "[data-dialog-close]");
    if (!dialog || !(event.target === dialog || closer)) { return; }
    if (dialog.classList.contains("busy")) { return; }  // the screen at work: a click on its veil leaves it (0.17.1)
    if (event.target === dialog || closest(closer, ".drawer-head")) { leave(dialog); } else { shut(dialog); }
  });
  document.addEventListener("cancel", function (event) {  // the Escape key; "cancel" does not bubble, hence the capture
    var dialog = event.target;
    if (!dialog || dialog.tagName !== "DIALOG" || !changed(dialog)) { return; }
    event.preventDefault();
    if (event.cancelable) { leave(dialog); return; }
    // Escape twice without a click between: the browser closes the window whatever the page says. It opens again at
    // once, its address kept (data-reopen), then the question is asked
    dialog.setAttribute("data-reopen", "");
    setTimeout(function () {
      if (!dialog.open && typeof dialog.showModal === "function") { dialog.showModal(); }
      dialog.removeAttribute("data-reopen");
      leave(dialog);
    }, 30);
  }, true);
  function openOnLoad() {
    each(document.querySelectorAll("dialog[data-open-on-load]"), function (dialog) {
      if (typeof dialog.showModal === "function" && !dialog.open) { dialog.showModal(); }
      dialog.addEventListener("close", function () { back(dialog); });
    });
  }

  /* Confirmation in a window of the kit, never the box of the browser: [data-confirm="what happens"] on a button, a
     link or a form. A red button (.btn-danger) or [data-confirm-danger] warns that it cannot be undone (the kit owner,
     08/10/2026). data-confirm-title and data-confirm-ok change the title and the button; a page in another language
     gives data-confirm-warning, data-confirm-cancel and data-confirm-close (IA Project Hub, in French). */
  var confirmBox = null, pending = null;
  function box() {
    if (confirmBox) { return confirmBox; }
    confirmBox = document.createElement("dialog");
    confirmBox.className = "modal";
    confirmBox.id = "kit-confirm";
    confirmBox.setAttribute("aria-labelledby", "kit-confirm-title");
    confirmBox.innerHTML = '<div class="drawer-head"><h2 id="kit-confirm-title"></h2>' +
      '<button type="button" class="btn btn-ghost" data-dialog-close data-kit-confirm-close>Close</button></div>' +
      '<div class="drawer-body stack-form"><div data-kit-confirm-text></div>' +
      '<div class="form-actions"><button type="button" class="btn btn-secondary" data-dialog-close data-kit-confirm-cancel>Cancel</button>' +
      '<button type="button" data-kit-confirm-ok></button></div></div>';
    document.body.appendChild(confirmBox);
    confirmBox.querySelector("[data-kit-confirm-ok]").addEventListener("click", function () {
      var el = pending;
      confirmBox.close();
      if (!el) { return; }
      if (typeof el === "function") { pending = null; el(); return; }  // a window left without its changes (0.11.0)
      el.setAttribute("data-confirmed", "1");
      if (el.tagName === "FORM") { if (el.requestSubmit) { el.requestSubmit(); } else { el.submit(); } } else { el.click(); }
    });
    return confirmBox;
  }
  function ask(el) {
    var danger = el.classList.contains("btn-danger") || el.hasAttribute("data-confirm-danger") ||
      !!(el.tagName === "FORM" && el.querySelector(".btn-danger"));
    var dialog = box(), text = dialog.querySelector("[data-kit-confirm-text]"), ok = dialog.querySelector("[data-kit-confirm-ok]");
    dialog.querySelector("h2").textContent = el.getAttribute("data-confirm-title") || (danger ? "Delete for good?" : "Are you sure?");
    text.innerHTML = "";
    var message = el.getAttribute("data-confirm") || "";
    if (danger) {
      var alert = document.createElement("div");
      alert.className = "alert alert-danger";
      var strong = document.createElement("strong");
      strong.textContent = el.getAttribute("data-confirm-warning") || "Warning: this cannot be undone.";
      alert.appendChild(strong);
      if (message) { alert.appendChild(document.createTextNode(" " + message)); }
      text.appendChild(alert);
    } else if (message) {
      var p = document.createElement("p");
      p.textContent = message;
      text.appendChild(p);
    }
    dialog.querySelector("[data-kit-confirm-close]").textContent = el.getAttribute("data-confirm-close") || "Close";
    dialog.querySelector("[data-kit-confirm-cancel]").textContent = el.getAttribute("data-confirm-cancel") || "Cancel";
    ok.className = danger ? "btn btn-danger" : "btn";
    ok.textContent = el.getAttribute("data-confirm-ok") || (danger ? "Delete for good" : "Confirm");
    pending = el;
    dialog.showModal();
  }
  document.addEventListener("click", function (event) {
    var el = closest(event.target, "[data-confirm]");
    if (!el || el.tagName === "FORM") { return; }
    if (el.getAttribute("data-confirmed") === "1") { el.removeAttribute("data-confirmed"); return; }
    event.preventDefault();
    event.stopImmediatePropagation();
    ask(el);
  }, true);
  document.addEventListener("submit", function (event) {
    var form = event.target;
    if (!form.hasAttribute || !form.hasAttribute("data-confirm")) { return; }
    if (form.getAttribute("data-confirmed") === "1") { form.removeAttribute("data-confirmed"); return; }
    event.preventDefault();
    ask(form);
  }, true);

  /* Choose a file (label.btn.file-pick around input[type=file]): one click, the file chosen sends its form; with
     [data-file-name] the form waits and .file-pick-name of the form shows the name of the file (the names, when several). */
  document.addEventListener("change", function (event) {
    var input = event.target;
    if (!input.matches || !input.matches(".file-pick input[type=file]") || !input.files || !input.files.length) { return; }
    var pick = closest(input, ".file-pick"), form = input.form;
    if (pick.hasAttribute("data-file-name")) {
      var name = (form || document).querySelector(".file-pick-name");
      if (name) { name.textContent = Array.prototype.map.call(input.files, function (f) { return f.name; }).join(", "); }
      return;
    }
    if (form) { if (form.requestSubmit) { form.requestSubmit(); } else { form.submit(); } }
  });

  /* A bar of filters read by the server (form.filters[data-autosubmit]): a list chosen or a box ticked applies at once */
  document.addEventListener("change", function (event) {
    var form = event.target.form, kind = event.target.type;
    if (form && form.hasAttribute("data-autosubmit") &&
        (event.target.tagName === "SELECT" || kind === "checkbox" || kind === "radio")) {
      if (form.requestSubmit) { form.requestSubmit(); } else { form.submit(); }
    }
  });

  /* Data grid (GovCo, 30/09 to 08/10/2026; headers like AG Grid in 0.9.0, review of GovCo, 12/10/2026; closer to AG
     Grid in 0.10.0, 13/10/2026): everything in the page, the server sends every line once. The title of a column
     (button.datagrid-col) gets its sort icon and, beside it, a funnel that opens the filter of the column and a menu
     (pin, fit to the content, group, hide); a click on the title sorts (ascending, descending, none), Shift + click adds
     the column to the sort; dragging a title moves its column, dragging its right edge resizes it (a double click fits
     it to its content). Keyboard: Enter on the title sorts, Alt + arrow left / right moves the column, Shift + arrow
     left / right resizes it. Above it, the bar: search, a list per column, Group by, the filters as chips, Clear
     filters, Compact / Comfortable, Columns. A line being edited (tr.row-edit) follows the line above it.
     Each function is an option (0.10.0): data-datagrid="list", "work" or "full", then +function or -function; empty, the
     functions of 0.9 (no application changes without wanting to). sort is always there.
     Kept: sort, filters, grouping and folded groups for the tab (sessionStorage "grid:"), the columns shown, their order
     and the pinned ones (localStorage "grid-columns:"), their widths ("grid-widths:") and the density ("grid-density:")
     in the browser, per address and table. Clear filters clears the sort too, never the order, the pins, the widths nor
     the density: they are preferences. */
  var SORT_ICON = '<svg viewBox="0 0 12 14" aria-hidden="true" focusable="false">' +
    '<path class="datagrid-up" d="M3 12.5V1.5M.8 3.9 3 1.5l2.2 2.4" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>' +
    '<path class="datagrid-down" d="M9 1.5v11M6.8 10.1 9 12.5l2.2-2.4" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>';
  var FUNNEL_ICON = '<svg viewBox="0 0 16 16" aria-hidden="true" focusable="false">' +
    '<path d="M2 2.75h12L9.4 8.3v4.6l-2.8 1.35V8.3z" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/></svg>';
  var LEVELS = {
    list: ["sort"],
    work: ["sort", "filter", "quick", "chips", "resize", "columns"],
    full: ["sort", "multisort", "filter", "quick", "chips", "move", "resize", "menu", "pin", "group", "columns", "density"]
  };
  var FORMER = ["sort", "filter", "quick", "move", "resize", "group", "columns"];  // data-datagrid without a value: 0.9
  var MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"];
  function slice(list) { return Array.prototype.slice.call(list); }
  // The children of parent are exactly these nodes, in this order: nothing to move (0.18.1)
  function inPlace(parent, nodes) {
    var now = parent.children;
    if (now.length !== nodes.length) { return false; }
    for (var k = 0; k < nodes.length; k += 1) { if (now[k] !== nodes[k]) { return false; } }
    return true;
  }
  function cellOf(row, col) { return (row.gridCells || row.children)[col]; }
  function read(row, col) {
    var td = cellOf(row, col);
    if (!td) { return ""; }
    var v = td.getAttribute("data-sort");
    return v === null ? td.textContent.trim() : v;
  }
  function many(row, col) {
    var td = cellOf(row, col), v = read(row, col);
    return td && td.hasAttribute("data-many") ? v.split(",").map(function (x) { return x.trim(); }).filter(Boolean) : [v];
  }
  function nameOf(th) { var b = th.querySelector(".datagrid-col"); return b ? b.textContent.trim() : th.textContent.trim(); }
  /* A figure as the screens write it: 1,240,000 or +4.2% or the true minus sign (U+2212); NaN when there is none */
  function numeric(v) {
    var found = String(v).replace(/\u2212/g, "-").replace(/[\s\u00a0\u202f,]/g, "").match(/[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?/);
    return found ? parseFloat(found[0]) : NaN;
  }
  function decimals(v) { var found = /\.(\d+)/.exec(String(v).replace(/,/g, "")); return found ? found[1].length : 0; }
  /* A date in its order: DD/MM/YYYY, YYYY-MM-DD or Mar 2027 */
  function dateKey(v) {
    var d = /^(\d{1,2})\/(\d{1,2})\/(\d{4})/.exec(v);
    if (d) { return d[3] + ("0" + d[2]).slice(-2) + ("0" + d[1]).slice(-2); }
    d = /^(\d{4})-(\d{2})-(\d{2})/.exec(v);
    if (d) { return d[1] + d[2] + d[3]; }
    d = /^([A-Za-z]{3})[a-z]*\.? (\d{4})$/.exec(v);
    if (d && MONTHS.indexOf(d[1].toLowerCase()) >= 0) { return d[2] + ("0" + (MONTHS.indexOf(d[1].toLowerCase()) + 1)).slice(-2) + "00"; }
    return v;
  }
  function yes(v) { return /^(yes|y|true|1|oui|x|✓)$/i.test(String(v).trim()); }
  function features(table, bar) {
    var said = (table.getAttribute("data-datagrid") || (bar ? bar.getAttribute("data-datagrid-features") || "" : "")).trim();
    var words = said ? said.split(/\s+/) : [];
    var base = words.length && LEVELS[words[0]] ? LEVELS[words.shift()] : FORMER, on = {};
    base.forEach(function (k) { on[k] = true; });
    words.forEach(function (w) {
      if (w.charAt(0) === "-") { delete on[w.slice(1)]; } else { on[w.replace(/^\+/, "")] = true; }
    });
    on.sort = true;
    if (!on.filter) { on.chips = false; }
    on.said = !!said;
    return on;
  }
  /* The th of each column: the head of one line, or the cells of one column of a head of two levels */
  function columnHeads(thead) {
    var heads = [];
    places(thead.rows, function (th, c) { heads[c] = th; });
    return heads;
  }
  function places(rows, each) {  // each(cell, column) for the cells of one column, colspan and rowspan counted
    var taken = [];
    slice(rows).forEach(function (row, r) {
      var c = 0;
      taken[r] = taken[r] || [];
      slice(row.cells).forEach(function (cell) {
        if (cell.hidden) { return; }
        while (taken[r][c]) { c += 1; }
        var span = cell.colSpan || 1, down = cell.rowSpan || 1;
        for (var y = r; y < r + down; y += 1) { taken[y] = taken[y] || []; for (var x = c; x < c + span; x += 1) { taken[y][x] = true; } }
        if (span === 1) { each(cell, c); }
        c += span;
      });
    });
  }

  /* Pinned columns (th[data-pin], or pinned by the menu of a column) stick at the left as the table scrolls sideways,
     each after the one before it, the last with a rule; the heads of two levels stick at the top one under the other
     (in a frame that scrolls: .table-tall, or a frame of the application). Again after a move, a resize, a window
     resized. For every table.datagrid, a grid or not (HC Monitoring builds its own lines). */
  function frame(table) {
    var head = table.tHead;
    if (!head) { return; }
    var top = 0;
    slice(head.rows).forEach(function (row, r) {
      slice(row.cells).forEach(function (th) { th.style.top = r ? top + "px" : ""; });
      top += row.getBoundingClientRect().height;
    });
    var lefts = {}, last = -1, at = 0;
    places(head.rows, function (th, c) {
      if (th.hasAttribute("data-pin") && !th.hidden) { lefts[c] = true; }
    });
    var widths = {};
    places(head.rows, function (th, c) { widths[c] = th.getBoundingClientRect().width; });
    Object.keys(lefts).map(Number).sort(function (a, b) { return a - b; }).forEach(function (c) {
      lefts[c] = at; at += widths[c] || 0; last = c;
    });
    // no column pinned, now or before: the cells stay as they are (0.18.1: every cell was rewritten at each sort)
    var pinned = last >= 0;
    if (!pinned && !table.gridPinned) { return; }
    table.gridPinned = pinned;
    [head].concat(slice(table.tBodies), table.tFoot ? [table.tFoot] : []).forEach(function (section) {
      slice(section.rows).forEach(function (row) {
        slice(row.cells).forEach(function (cell) { cell.classList.remove("datagrid-pinned", "datagrid-pinned-last"); cell.style.left = ""; });
      });
      places(section.rows, function (cell, c) {
        if (lefts[c] === undefined) { return; }
        cell.classList.add("datagrid-pinned");
        cell.classList.toggle("datagrid-pinned-last", c === last);
        cell.style.left = lefts[c] + "px";
      });
    });
  }
  var framed = [];
  function reframe() { framed.forEach(frame); }
  window.addEventListener("resize", function () { if (window.requestAnimationFrame) { window.requestAnimationFrame(reframe); } else { reframe(); } });

  /* One panel open at a time (the filter or the menu of a column), placed under its title in position: fixed so that
     a table that scrolls in its card does not cut it; at the right edge of the title for a column at the right, at the
     left edge otherwise, never out of the screen (8 px). A click beside it, a scroll, Escape or a resize closes it. */
  var panel = null;
  function closePanel(focus) {
    if (!panel) { return; }
    var was = panel;
    panel = null;
    was.box.remove();
    was.opener.setAttribute("aria-expanded", "false");
    if (focus) { was.opener.focus(); }
  }
  function openPanel(box, opener, th, atRight) {
    closePanel(false);
    box.classList.add("datagrid-panel");
    box.addEventListener("click", function (e) { e.stopPropagation(); });
    document.body.appendChild(box);
    var r = th.getBoundingClientRect(), w = box.offsetWidth, gap = 4, edge = 8;
    var left = atRight ? r.right - w : r.left;
    box.style.left = Math.max(edge, Math.min(left, window.innerWidth - w - edge)) + "px";
    box.style.top = (r.bottom + gap) + "px";
    opener.setAttribute("aria-expanded", "true");
    panel = { box: box, opener: opener };
  }
  document.addEventListener("pointerdown", function (e) {
    if (panel && !panel.box.contains(e.target) && !panel.opener.contains(e.target)) { closePanel(false); }
  }, true);
  window.addEventListener("scroll", function (e) { if (panel && !(e.target.nodeType === 1 && panel.box.contains(e.target))) { closePanel(false); } }, true);
  window.addEventListener("resize", function () { closePanel(false); });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape" && panel) { closePanel(true); } });

  /* The head of each titled column: .datagrid-head (the title, its .datagrid-label, then .datagrid-icons: the sort
     icon .datagrid-sort with the rank of a sort on several columns, the funnel .datagrid-filter and the menu button
     .datagrid-menu-button, which go under the title together when the column is short of room, 0.9.1) and the edge
     .datagrid-resize. A click anywhere on the title sorts (the listener is on the th). The markup of the page stays
     kit.col: an older page works. */
  function dress(heads, on, menuFor) {
    heads.forEach(function (th, i) {
      var button = th && th.querySelector(".datagrid-col");
      if (!button || th.querySelector(".datagrid-head")) { return; }
      var name = button.textContent.trim();
      var label = document.createElement("span");
      label.className = "datagrid-label";
      while (button.firstChild) { label.appendChild(button.firstChild); }
      label.addEventListener("mouseenter", function () { label.title = label.scrollWidth > label.clientWidth ? name : ""; });
      var sort = document.createElement("span");
      sort.className = "datagrid-sort";
      sort.innerHTML = SORT_ICON + '<span class="datagrid-rank"></span>';
      button.appendChild(label);
      var head = document.createElement("div");
      head.className = "datagrid-head";
      button.parentNode.insertBefore(head, button);
      head.appendChild(button);
      var icons = document.createElement("span");
      icons.className = "datagrid-icons";
      icons.appendChild(sort);
      head.appendChild(icons);
      if (on.filter) {
        var funnel = document.createElement("button");
        funnel.type = "button";
        funnel.className = "datagrid-filter";
        funnel.setAttribute("aria-haspopup", "dialog");
        funnel.setAttribute("aria-expanded", "false");
        funnel.setAttribute("aria-label", "Filter " + name);
        funnel.innerHTML = FUNNEL_ICON;
        icons.appendChild(funnel);
      }
      if (on.menu && menuFor(i).length) {
        var dots = document.createElement("button");
        dots.type = "button";
        dots.className = "datagrid-menu-button";
        dots.setAttribute("aria-haspopup", "menu");
        dots.setAttribute("aria-expanded", "false");
        dots.setAttribute("aria-label", name + ": column menu");
        dots.textContent = "⋮";
        icons.appendChild(dots);
      }
      if (on.resize) {
        var grip = document.createElement("span");
        grip.className = "datagrid-resize";
        grip.setAttribute("aria-hidden", "true");
        grip.title = "Drag to resize, double-click to fit the content";
        th.appendChild(grip);
      }
      if (!on.move) { th.setAttribute("draggable", "false"); th.classList.add("datagrid-fixed"); }
    });
  }

  /* Widths chosen by dragging the right edge of a title, kept per address and table: on the col of the colgroup when
     the table has one (table-layout: fixed reads it), else on the th. Fit to the content (a double click on the edge,
     or the menu): the longest cell and the title, between --grid-col-fit-min and --grid-autosize-max. */
  function widths(table, heads, rowsOf) {
    var group = table.querySelector("colgroup");
    var cols = group ? slice(group.children) : [];
    var key = "grid-widths:" + location.pathname + ":" + table.id, saved = {};
    try { saved = JSON.parse(localStorage.getItem(key) || "{}") || {}; } catch (e) { saved = {}; }
    var style = getComputedStyle(document.documentElement);
    var least = parseFloat(style.getPropertyValue("--grid-col-min-w")) || 56;
    var fitLeast = parseFloat(style.getPropertyValue("--grid-col-fit-min")) || 72;
    var fitMost = parseFloat(style.getPropertyValue("--grid-autosize-max")) || 360;
    function target(i) { return cols[i] || heads[i]; }
    function set(i, px) {
      var t = target(i);
      if (!t) { return; }
      if (t.tagName === "TH") { t.style.boxSizing = px === null ? "" : "border-box"; t.style.minWidth = px === null ? "" : px + "px"; }
      t.style.width = px === null ? "" : px + "px";
    }
    function save() { try { localStorage.setItem(key, JSON.stringify(saved)); } catch (e) { /* this page only */ } }
    function inner(el) {  // the width of what a cell holds, a text cut by an ellipsis (.cell-line) counted whole
      var range = document.createRange();
      range.selectNodeContents(el);
      var w = range.getBoundingClientRect().width, cs = getComputedStyle(el);
      slice(el.children).forEach(function (child) { w = Math.max(w, child.scrollWidth); });
      return w + (parseFloat(cs.paddingLeft) || 0) + (parseFloat(cs.paddingRight) || 0);
    }
    Object.keys(saved).forEach(function (i) { if (typeof saved[i] === "number") { set(+i, saved[i]); } });
    var sizes = {
      size: function (i) { return heads[i].getBoundingClientRect().width; },
      resize: function (i, px, keep) {
        px = Math.max(least, Math.round(px));
        saved[i] = px;
        set(i, px);
        if (keep !== false) { save(); frame(table); }
      },
      save: function () { save(); frame(table); },
      fit: function (i) {
        var th = heads[i], label = th.querySelector(".datagrid-label"), icons = th.querySelector(".datagrid-icons");
        var cs = getComputedStyle(th);
        var want = (label ? label.scrollWidth : 0) + (icons ? icons.getBoundingClientRect().width : 0) +
          (parseFloat(cs.paddingLeft) || 0) + (parseFloat(cs.paddingRight) || 0) + (parseFloat(cs.columnGap) || 4);
        rowsOf().forEach(function (row) { var td = cellOf(row, i); if (td && !row.hidden) { want = Math.max(want, inner(td)); } });
        sizes.resize(i, Math.max(fitLeast, Math.min(fitMost, Math.ceil(want))));
      },
      reset: function (i) { delete saved[i]; set(i, null); save(); frame(table); },
      resetAll: function () { Object.keys(saved).forEach(function (i) { set(+i, null); }); saved = {}; save(); frame(table); }
    };
    return sizes;
  }

  function findBar(table) {
    var bar = document.querySelector('[data-datagrid-bar="' + table.id + '"]');
    if (bar) { return bar; }
    var inside = document.querySelector('[data-datagrid-clear="' + table.id + '"], [data-datagrid-filter="' + table.id + '"], [data-datagrid-group="' + table.id + '"]');
    return inside ? inside.closest(".datagrid-bar") : null;
  }

  function grid(table) {
    if (table.getAttribute("data-datagrid-ready")) { return; }
    table.setAttribute("data-datagrid-ready", "1");
    var body = table.tBodies[0];
    if (!body || !table.tHead || !table.tHead.rows.length) { return; }
    if (window.bnpUi && window.bnpUi.typeColumns) { window.bnpUi.typeColumns(table); }
    var bar = findBar(table), on = features(table, bar);
    var twoLevels = table.tHead.rows.length > 1;
    if (twoLevels) { on.move = false; on.columns = false; on.pin = false; }  // a head of two levels keeps its columns where they are
    var heads = twoLevels ? columnHeads(table.tHead) : slice(table.tHead.rows[0].cells);  // an index is a column for good
    var rows = slice(body.querySelectorAll("tr[data-datagrid-row]"));
    rows.forEach(function (r) { r.gridCells = slice(r.children); });
    var feet = table.tFoot ? slice(table.tFoot.rows) : [];
    feet.forEach(function (r) { r.gridCells = slice(r.children); });
    function kindOf(i) { var b = heads[i] && heads[i].querySelector(".datagrid-col"); return b ? b.getAttribute("data-kind") : "text"; }
    function typeOf(i) {
      var th = heads[i];
      return (th && th.getAttribute("data-type")) || (kindOf(i) === "number" ? "number" : "text");
    }
    function filterOf(i) {  // what the funnel offers: boxes, At least / At most, or Contains
      var kind = kindOf(i), type = typeOf(i);
      if (kind === "list") { return "list"; }
      return kind === "number" || type === "number" || type === "delta" ? "range" : "text";
    }
    var fresh = function () { return { sorts: [], filters: {}, group: -1, folded: [] }; };
    var state = fresh();
    var key = "grid:" + location.pathname + ":" + table.id;  // the name GovCo gave it: what a tab kept stays
    try {
      var saved = JSON.parse(sessionStorage.getItem(key) || "null");
      if (saved && saved.filters) {
        state = { sorts: saved.sorts || (saved.col >= 0 ? [{ col: saved.col, dir: saved.dir || 1 }] : []),  // 0.9: {col, dir}
                  filters: saved.filters, group: saved.group === undefined ? -1 : saved.group, folded: saved.folded || [] };
      }
    } catch (e) { /* no storage: the grid starts plain */ }
    /* A link that names what to show (a tile, a figure of a cockpit: ?status=Draft): the page puts it in
       data-datagrid-preset, {"column": "value"} or {"column": ["value", "value"]}. The grid starts from it, not from
       what the tab kept, and the address loses its parameters so that a reload keeps what was done next. */
    var preset = table.getAttribute("data-datagrid-preset");
    if (preset) {
      try {
        var asked = JSON.parse(preset);
        state = fresh();
        Object.keys(asked).forEach(function (col) {
          var values = [].concat(asked[col]).filter(function (v) { return v !== null && v !== ""; }).map(String);
          if (values.length) { state.filters[col] = { list: values }; }
        });
      } catch (e) { /* a preset that cannot be read: the grid as the tab kept it */ }
      // data-datagrid-preset-keys="status owner": only these parameters leave the address (the others are read by
      // the server, ?at= or ?when=past); without it, all of them leave
      var keys = table.getAttribute("data-datagrid-preset-keys"), query = "";
      if (keys !== null && window.URLSearchParams) {
        var params = new URLSearchParams(location.search);
        keys.split(/\s+/).filter(Boolean).forEach(function (k) { params.delete(k); });
        query = params.toString() ? "?" + params.toString() : "";
      }
      if (window.history.replaceState && location.search) { window.history.replaceState(null, "", location.pathname + query + location.hash); }
    }
    var grouping = document.querySelector('[data-datagrid-group="' + table.id + '"]');
    var clear = document.querySelector('[data-datagrid-clear="' + table.id + '"]');
    var barFields = slice(document.querySelectorAll('[data-datagrid-filter="' + table.id + '"]'));
    if (!on.quick) { barFields.forEach(function (el) { if (el.tagName !== "SELECT") { el.hidden = true; } }); }
    if (!on.group && grouping) { grouping.hidden = true; }
    if (clear && !(on.filter || on.quick || on.group)) { clear.hidden = true; }
    if (!on.group) { state.group = -1; }
    if (!on.multisort && state.sorts.length > 1) { state.sorts = state.sorts.slice(0, 1); }
    var chipBox = null, barLists = [];  // barLists: the lists of the bar, each a button that opens its filter (0.11.0)
    if (bar && on.chips) {
      chipBox = bar.querySelector(".datagrid-chips");
      if (!chipBox) {
        chipBox = document.createElement("div");
        chipBox.className = "datagrid-chips";
        bar.insertBefore(chipBox, clear && clear.parentNode === bar ? clear : null);
      }
    }
    function followers(row) {
      var out = [], next = row.nextElementSibling;
      while (next && next.classList.contains("row-edit")) { out.push(next); next = next.nextElementSibling; }
      return out;
    }
    var attached = rows.map(function (r) { return { row: r, more: followers(r) }; });
    function anywhere(row) {  // the search of the bar on every column (data-col="*"), and data-search of the line
      return row.gridCells.map(function (td, i) { return read(row, i); }).join(" ") + " " + (row.getAttribute("data-search") || "");
    }
    function given(x) { return x !== undefined && x !== null && String(x).trim() !== "" && !isNaN(numeric(x)); }
    function kept(row, except) {  // except: the column whose own filter is left out (the values it still offers)
      return Object.keys(state.filters).every(function (col) {
        if (col === except) { return true; }
        var f = state.filters[col];
        if (f.list) { return many(row, +col).some(function (one) { return f.list.indexOf(one) >= 0; }); }
        if (f.min !== undefined || f.max !== undefined) {
          var v = numeric(read(row, +col)), low = given(f.min), high = given(f.max);
          if ((low || high) && isNaN(v)) { return false; }  // a line without a value goes as soon as a bound is set
          return (!low || v >= numeric(f.min)) && (!high || v <= numeric(f.max));
        }
        var text = col === "*" ? anywhere(row) : read(row, +col);
        return text.toLowerCase().indexOf(f.text) >= 0;
      });
    }
    /* The values a column still offers, Excel's way (0.11.0): those of the lines the other filters keep, the search
       of the bar included, read again each time a list opens */
    function offered(i) {
      var values = [];
      attached.forEach(function (a) {
        if (!kept(a.row, String(i))) { return; }
        many(a.row, i).forEach(function (v) { if (values.indexOf(v) < 0) { values.push(v); } });
      });
      return values.sort(function (x, y) { return x.localeCompare(y); });
    }
    function compare(a, b) {
      for (var s = 0; s < state.sorts.length; s += 1) {
        var col = state.sorts[s].col, dir = state.sorts[s].dir, type = typeOf(col);
        var x = read(a.row, col), y = read(b.row, col);
        if (x === y) { continue; }
        if (x === "" || y === "") { return x === "" ? 1 : -1; }  // empty last, both ways
        var out;
        if (type === "number" || type === "delta" || kindOf(col) === "number") {
          var nx = numeric(x), ny = numeric(y);
          out = isNaN(nx) || isNaN(ny) ? x.localeCompare(y, undefined, { numeric: true, sensitivity: "base" }) : nx - ny;
        } else if (type === "date") {
          out = dateKey(x) < dateKey(y) ? -1 : (dateKey(x) > dateKey(y) ? 1 : 0);
        } else if (type === "bool") {
          out = (yes(x) ? 0 : 1) - (yes(y) ? 0 : 1);  // Yes, then No
        } else {
          out = x.localeCompare(y, undefined, { numeric: true, sensitivity: "base" });
        }
        if (out) { return out * dir; }
      }
      return 0;
    }
    function shownColumns() {  // the columns of the page in the order shown, by their index
      if (twoLevels) { return heads.map(function (th, i) { return th && !th.hidden ? i : -1; }).filter(function (i) { return i >= 0; }); }
      return slice(table.tHead.rows[0].cells).filter(function (th) { return !th.hidden; }).map(function (th) { return heads.indexOf(th); });
    }
    function filterLabel(col) {
      var f = state.filters[col], name = col === "*" ? "Search" : nameOf(heads[+col]);
      if (f.list) { return name + ": " + (f.list.length ? f.list.map(function (v) { return v || "(empty)"; }).join(", ") : "none"); }
      if (f.min !== undefined || f.max !== undefined) {
        var parts = [];
        if (given(f.min)) { parts.push("≥ " + numeric(f.min).toLocaleString("en-US")); }
        if (given(f.max)) { parts.push("≤ " + numeric(f.max).toLocaleString("en-US")); }
        return name + " " + parts.join(" and ");
      }
      return name + ' contains "' + f.text + '"';
    }
    function apply() {
      try { sessionStorage.setItem(key, JSON.stringify(state)); } catch (e) { /* kept in the page only */ }
      each(body.querySelectorAll("tr.datagrid-group-row"), function (r) { r.remove(); });
      var order = attached.slice();
      if (state.sorts.length) {
        var at = order.map(function (item, i) { return [item, i]; });
        at.sort(function (a, b) { return compare(a[0], b[0]) || a[1] - b[1]; });
        order = at.map(function (x) { return x[0]; });
      }
      if (state.group >= 0) {
        var by = order.map(function (item, i) { return [read(item.row, state.group), i, item]; });
        by.sort(function (a, b) {
          if (a[0] !== b[0]) { return a[0] === "" ? 1 : (b[0] === "" ? -1 : a[0].localeCompare(b[0], undefined, { numeric: true, sensitivity: "base" })); }
          return a[1] - b[1];
        });
        order = by.map(function (x) { return x[2]; });
      }
      var shown = shownColumns(), sums = shown.filter(function (i) { return heads[i] && heads[i].hasAttribute("data-agg"); });
      var groupHead = null, count = 0, current = null, totals = {}, digits = {};
      function closeGroup() {
        if (!groupHead) { return; }
        groupHead.hidden = !count;
        groupHead.querySelector(".datagrid-group-count").textContent = count + (count === 1 ? " line" : " lines");
        sums.forEach(function (i) {
          var cell = groupHead.gridCells[i];
          if (cell) { cell.textContent = totals[i] === undefined ? "" : totals[i].toLocaleString("en-US", { minimumFractionDigits: digits[i] || 0, maximumFractionDigits: digits[i] || 0 }); }
        });
      }
      function openGroup(value) {
        var folded = state.folded.indexOf(value) >= 0, label = nameOf(heads[state.group]) + ": " + (value || "(empty)");
        groupHead = document.createElement("tr");
        groupHead.className = "datagrid-group-row";
        groupHead.gridCells = [];
        var toggle = document.createElement("button");
        toggle.type = "button";
        toggle.className = "datagrid-group-toggle";
        toggle.setAttribute("aria-expanded", folded ? "false" : "true");
        toggle.innerHTML = '<span class="datagrid-chevron" aria-hidden="true">' + (folded ? "▸" : "▾") + "</span>";
        toggle.appendChild(document.createTextNode(label));
        toggle.addEventListener("click", function () {
          var at = state.folded.indexOf(value);
          if (at >= 0) { state.folded.splice(at, 1); } else { state.folded.push(value); }
          apply();
        });
        var n = document.createElement("span");
        n.className = "datagrid-group-count";
        var title = document.createElement("th");
        title.setAttribute("scope", "rowgroup");
        title.appendChild(toggle);
        title.appendChild(n);
        // the name of the group over every column before the first total, each total in its column
        var lead = sums.length ? Math.max(1, shown.indexOf(sums[0])) : shown.length;
        title.colSpan = lead;
        groupHead.appendChild(title);
        if (sums.length) {
          shown.slice(lead).forEach(function (i) {
            var cell = document.createElement("td");
            if (heads[i].getAttribute("data-type")) { cell.setAttribute("data-type", heads[i].getAttribute("data-type")); }
            if (sums.indexOf(i) >= 0) { cell.className = "datagrid-group-sum"; }
            groupHead.gridCells[i] = cell;
            groupHead.appendChild(cell);
          });
        }
        body.appendChild(groupHead);
        totals = {}; digits = {}; count = 0;
        return folded;
      }
      // Not grouped, the lines move only when their order changes (0.18.1, audit of performance: every line moved at
      // each opening, and the observer of theme.js saw them all); grouped, the heads of the groups go between them.
      var folded = false, wanted = [];
      order.forEach(function (item) {
        var visible = kept(item.row);
        if (state.group >= 0) {
          var value = read(item.row, state.group);
          if (groupHead === null || value !== current) { closeGroup(); current = value; folded = openGroup(value); }
          if (visible) {
            count += 1;
            sums.forEach(function (i) {
              var raw = read(item.row, i), v = numeric(raw);
              if (!isNaN(v)) { totals[i] = (totals[i] || 0) + v; digits[i] = Math.max(digits[i] || 0, decimals(raw)); }
            });
          }
        }
        [item.row].concat(item.more).forEach(function (r) {
          r.hidden = !visible || (state.group >= 0 && folded);
          if (state.group >= 0) { body.appendChild(r); } else { wanted.push(r); }
        });
      });
      if (!inPlace(body, wanted)) { wanted.forEach(function (r) { body.appendChild(r); }); }
      closeGroup();
      each(table.querySelectorAll(".datagrid-col"), function (b) {
        var col = +b.getAttribute("data-col"), th = b.closest("th"), name = b.textContent.trim();
        var rank = -1;
        state.sorts.forEach(function (s, at) { if (s.col === col) { rank = at; } });
        var sorted = rank >= 0, dir = sorted ? state.sorts[rank].dir : 1, filtered = !!state.filters[col];
        th.classList.toggle("sorted", sorted);
        th.classList.toggle("filtered", filtered);
        th.setAttribute("aria-sort", sorted ? (dir > 0 ? "ascending" : "descending") : "none");
        var shownRank = th.querySelector(".datagrid-rank");
        if (shownRank) { shownRank.textContent = sorted && state.sorts.length > 1 ? String(rank + 1) : ""; }
        b.setAttribute("aria-label", name + ": " + (!sorted ? "sort ascending" : (dir > 0 ? "sort descending" : "remove the sort")) +
          (on.multisort ? ". Shift + click: add to the sort" : ""));
        var funnel = th.querySelector(".datagrid-filter");
        if (funnel) { funnel.setAttribute("aria-label", "Filter " + name + (filtered ? " (filtered)" : "")); }
      });
      if (chipBox) {
        chipBox.textContent = "";
        Object.keys(state.filters).filter(function (col) { return col !== "*"; }).forEach(function (col) {
          var chip = document.createElement("span"), remove = document.createElement("button"), text = filterLabel(col);
          chip.className = "datagrid-chip";
          chip.appendChild(document.createTextNode(text));
          remove.type = "button";
          remove.className = "datagrid-chip-remove";
          remove.setAttribute("aria-label", "Remove the filter " + text);
          remove.textContent = "×";
          remove.addEventListener("click", function () {
            delete state.filters[col];
            barFields.forEach(function (el) { if (el.getAttribute("data-col") === col) { el.value = ""; } });
            apply();
          });
          chip.appendChild(remove);
          chipBox.appendChild(chip);
        });
        chipBox.hidden = !chipBox.firstChild;
      }
      if (clear) { clear.disabled = !Object.keys(state.filters).length && !state.sorts.length && state.group < 0; }
      if (grouping) { grouping.value = state.group >= 0 ? String(state.group) : ""; }
      barLists.forEach(function (b) {  // the name of the column alone (greyed), or what is chosen
        var f = state.filters[b.col], list = f && f.list ? f.list : null;
        b.text.textContent = !list ? b.name : (list.length === 1 ? b.name + ": " + (list[0] || "(empty)") :
          (list.length ? b.name + ": " + list.length + " chosen" : b.name + ": none"));
        b.button.classList.toggle("datagrid-list-chosen", !!list);
        b.button.title = list && list.length > 1 ? list.join(", ") : "";
        b.select.value = list && list.length === 1 && b.select.querySelector('option[value="' + list[0].replace(/"/g, '\\"') + '"]') ? list[0] : "";
      });
      frame(table);
    }
    function sortBy(col, add) {  // ascending, descending, then back to the order of the page; Shift adds the column
      var list = state.sorts.slice(), at = -1;
      list.forEach(function (s, i) { if (s.col === col) { at = i; } });
      if (add && on.multisort) {
        if (at < 0) { list.push({ col: col, dir: 1 }); } else if (list[at].dir > 0) { list[at] = { col: col, dir: -1 }; } else { list.splice(at, 1); }
      } else if (at < 0 || list.length > 1) {
        list = [{ col: col, dir: 1 }];
      } else if (list[at].dir > 0) {
        list = [{ col: col, dir: -1 }];
      } else {
        list = [];
      }
      state.sorts = list;
      apply();
    }
    function groupBy(col) {
      state.group = col;
      state.folded = [];
      if (grouping && col >= 0 && !grouping.querySelector('option[value="' + col + '"]')) {
        var o = document.createElement("option");
        o.value = String(col);
        o.textContent = "Group by " + nameOf(heads[col]);
        grouping.appendChild(o);
      }
      apply();
    }
    /* The filter of a column, opened by its funnel or, for a list, by its button in the bar (anchor, 0.11.0). A list
       offers the values the other filters leave (offered), with a search above Select all, as Excel does. */
    function filterPanel(i, opener, anchor) {
      var th = heads[i], name = anchor ? anchor.getAttribute("data-name") : nameOf(th), col = String(i);
      var mode = anchor ? "list" : filterOf(i);
      var box = document.createElement("div");
      box.className = "datagrid-menu datagrid-filter-panel";
      box.setAttribute("role", "dialog");
      box.setAttribute("aria-label", "Filter " + name);
      var first = null;
      if (mode === "list") {
        var values = offered(i);
        var chosen = state.filters[col] && state.filters[col].list ? state.filters[col].list : values.slice();
        var find = document.createElement("input");
        find.className = "input datagrid-menu-search";
        find.type = "search";
        find.placeholder = "Search";
        find.setAttribute("aria-label", "Search the values of " + name);
        box.appendChild(find);
        var all = document.createElement("label"), every = document.createElement("input");
        all.className = "datagrid-menu-all";
        every.type = "checkbox";
        all.appendChild(every);
        all.appendChild(document.createTextNode(" Select all"));
        box.appendChild(all);
        /* 0.16.0 (EX-284 of GovCo, 18/11/2026): Invert, and with a search typed, Add matches / Remove matches; Only on
           each value; Shift + click for a range. Select all with a search typed keeps the matches only, as Excel does. */
        var tools = document.createElement("div");
        tools.className = "datagrid-menu-tools";
        var tool = function (text, title, act) {
          var b = document.createElement("button");
          b.type = "button";
          b.className = "btn btn-ghost btn-sm";
          b.textContent = text;
          b.title = title;
          b.addEventListener("click", function () { act(); take(); });
          tools.appendChild(b);
          return b;
        };
        var list = document.createElement("div");
        list.className = "datagrid-menu-list";
        var boxes = [], last = null;
        var seen = function () { return boxes.filter(function (x) { return !x.parentNode.hidden; }); };
        var searching = function () { return !!find.value.trim(); };
        tool("Invert", "Check what is not checked and the other way round, among the values shown", function () {
          seen().forEach(function (x) { x.checked = !x.checked; });
        });
        var adding = tool("Add matches", "Add the values the search finds to what is checked", function () {
          seen().forEach(function (x) { x.checked = true; });
        });
        var removing = tool("Remove matches", "Remove the values the search finds from what is checked", function () {
          seen().forEach(function (x) { x.checked = false; });
        });
        box.appendChild(tools);
        var sync = function () {  // Select all speaks of the values the search shows
          var shown = seen(), n = shown.filter(function (x) { return x.checked; }).length;
          every.checked = shown.length > 0 && n === shown.length;
          every.indeterminate = n > 0 && n < shown.length;
          adding.hidden = removing.hidden = !searching();
        };
        var take = function () {
          var picked = boxes.filter(function (x) { return x.checked; }).map(function (x) { return x.parentNode.getAttribute("data-value"); });
          if (picked.length === values.length) { delete state.filters[col]; } else { state.filters[col] = { list: picked }; }
          sync(); apply(); clearButton();
        };
        values.forEach(function (v) {
          var label = document.createElement("label"), input = document.createElement("input");
          input.type = "checkbox";
          input.checked = chosen.indexOf(v) >= 0;
          input.addEventListener("click", function (e) {  // Shift + click: the values shown between the last click and this one
            var shown = seen(), from = shown.indexOf(last), to = shown.indexOf(input);
            if (e.shiftKey && from >= 0 && to >= 0) {
              shown.slice(Math.min(from, to), Math.max(from, to) + 1).forEach(function (x) { x.checked = input.checked; });
            }
            last = input;
          });
          input.addEventListener("change", take);
          boxes.push(input);
          label.setAttribute("data-value", v);
          label.appendChild(input);
          label.appendChild(document.createTextNode(" " + (v || "(empty)")));
          var only = document.createElement("button");
          only.type = "button";
          only.className = "datagrid-menu-only";
          only.textContent = "Only";
          only.setAttribute("aria-label", "Only " + (v || "(empty)"));
          only.addEventListener("click", function (e) {  // this value and no other, hidden by the search or not
            e.preventDefault();
            boxes.forEach(function (x) { x.checked = x === input; });
            last = input;
            take();
          });
          label.appendChild(only);
          list.appendChild(label);
        });
        every.addEventListener("change", function () {
          if (every.checked && searching()) { boxes.forEach(function (x) { x.checked = false; }); }  // the matches only
          seen().forEach(function (x) { x.checked = every.checked; });
          take();
        });
        find.addEventListener("input", function () {
          var text = find.value.trim().toLowerCase();
          boxes.forEach(function (x) {
            var v = x.parentNode.getAttribute("data-value") || "(empty)";
            x.parentNode.hidden = !!text && v.toLowerCase().indexOf(text) < 0;
          });
          sync();
        });
        sync();
        box.appendChild(list);
        first = find;
      } else if (mode === "range") {
        var held = state.filters[col] || {}, pair = document.createElement("div");
        pair.className = "datagrid-range";
        [["min", "At least"], ["max", "At most"]].forEach(function (bound) {
          var field = document.createElement("label"), input = document.createElement("input");
          field.className = "field";
          field.appendChild(document.createTextNode(bound[1]));
          input.className = "input";
          input.type = "text";
          input.setAttribute("inputmode", "decimal");
          input.value = held[bound[0]] === undefined ? "" : held[bound[0]];
          input.setAttribute("data-bound", bound[0]);
          input.addEventListener("input", function () {
            var now = { min: pair.querySelector('[data-bound="min"]').value.trim(), max: pair.querySelector('[data-bound="max"]').value.trim() };
            if (given(now.min) || given(now.max)) { state.filters[col] = now; } else { delete state.filters[col]; }
            apply(); clearButton();
          });
          field.appendChild(input);
          pair.appendChild(field);
          if (!first) { first = input; }
        });
        box.appendChild(pair);
      } else {
        var input = document.createElement("input");
        input.className = "input";
        input.type = "search";
        input.placeholder = "Contains";
        input.setAttribute("aria-label", "Filter " + name);
        input.value = state.filters[col] && state.filters[col].text ? state.filters[col].text : "";
        input.addEventListener("input", function () {
          var text = input.value.trim().toLowerCase();
          if (text) { state.filters[col] = { text: text }; } else { delete state.filters[col]; }
          apply(); clearButton();
        });
        box.appendChild(input);
        first = input;
      }
      var off = document.createElement("button");
      off.type = "button";
      off.className = "btn btn-ghost btn-sm datagrid-filter-clear";
      off.textContent = "Clear this filter";
      off.addEventListener("click", function () {
        delete state.filters[col];
        barFields.forEach(function (el) { if (el.getAttribute("data-col") === col) { el.value = ""; } });
        apply();
        filterPanel(i, opener, anchor);
      });
      box.appendChild(off);
      function clearButton() { off.hidden = !state.filters[col]; }
      clearButton();
      openPanel(box, opener, anchor || th, anchor ? false : atRight(th));
      if (first) { setTimeout(function () { first.focus(); }, 0); }
    }
    function atRight(th) {
      return th.classList.contains("datagrid-end") || ["number", "delta", "actions"].indexOf(th.getAttribute("data-type")) >= 0 ||
        th.classList.contains("num") || th.classList.contains("right");
    }
    function menuFor(i) {  // the entries of the menu of a column, those of the functions on only
      var out = [];
      if (on.pin) { out.push(heads[i].hasAttribute("data-pin") ? ["Unpin", function () { layout.pin(i, false); }] : ["Pin to the left", function () { layout.pin(i, true); }]); }
      if (on.resize) { out.push(["Fit to the content", function () { sizes.fit(i); }]); }
      if (on.group && kindOf(i) === "list") { out.push(state.group === i ? ["Ungroup", function () { groupBy(-1); }] : ["Group by " + nameOf(heads[i]), function () { groupBy(i); }]); }
      if (on.hide) { out.push(["Hide the column", function () { layout.hide(i); }]); }
      return out;
    }
    function columnMenu(i, opener) {
      var th = heads[i], box = document.createElement("div");
      box.className = "datagrid-menu datagrid-colmenu";
      box.setAttribute("role", "menu");
      box.setAttribute("aria-label", nameOf(th) + ": column menu");
      menuFor(i).forEach(function (entry) {
        var item = document.createElement("button");
        item.type = "button";
        item.className = "datagrid-colmenu-item";
        item.setAttribute("role", "menuitem");
        item.textContent = entry[0];
        item.addEventListener("click", function () { closePanel(false); entry[1](); });
        box.appendChild(item);
      });
      openPanel(box, opener, th, atRight(th));
      var firstItem = box.querySelector("button");
      if (firstItem) { setTimeout(function () { firstItem.focus(); }, 0); }
    }
    var chooser = document.querySelector('[data-datagrid-columns="' + table.id + '"]');
    if (!chooser && on.columns && on.said && bar) {  // asked for by the table: the bar gets its Columns button
      var end = document.createElement("span");
      end.className = "datagrid-columns";
      end.innerHTML = '<button type="button" class="btn btn-secondary" aria-haspopup="dialog">Columns</button>';
      chooser = end.firstChild;
      chooser.setAttribute("data-datagrid-columns", table.id);
      bar.appendChild(end);
    }
    if (chooser && !on.columns) { (chooser.closest(".datagrid-columns") || chooser).hidden = true; chooser = null; }
    on.hide = on.columns && !!chooser;  // a column hidden by its menu comes back by Columns only
    var layout = { pin: function () {}, hide: function () {}, move: function () {}, step: function () {} };
    dress(heads, on, menuFor);
    var sizes = widths(table, heads, function () { return rows; });
    layout = columns(table, heads, rows.concat(feet), apply, sizes, on, twoLevels);
    if (on.density && bar) { density(table, bar); }
    heads.forEach(function (th, i) {
      var button = th && th.querySelector(".datagrid-col");
      if (!button) { return; }
      var funnel = th.querySelector(".datagrid-filter"), dots = th.querySelector(".datagrid-menu-button"), grip = th.querySelector(".datagrid-resize");
      th.addEventListener("click", function (e) {
        if (closest(e.target, ".datagrid-filter, .datagrid-menu-button, .datagrid-resize")) { return; }
        if (th.datagridDragged) { th.datagridDragged = false; return; }
        sortBy(+button.getAttribute("data-col"), e.shiftKey);
      });
      if (funnel) {
        funnel.addEventListener("click", function (e) {
          e.stopPropagation();
          if (panel && panel.opener === funnel) { closePanel(false); return; }
          filterPanel(i, funnel);
        });
      }
      if (dots) {
        dots.addEventListener("click", function (e) {
          e.stopPropagation();
          if (panel && panel.opener === dots) { closePanel(false); return; }
          columnMenu(i, dots);
        });
      }
      button.addEventListener("keydown", function (e) {
        if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") { return; }
        var step = e.key === "ArrowLeft" ? -1 : 1;
        if (e.altKey && on.move) { e.preventDefault(); layout.step(i, step); button.focus(); }
        else if (e.shiftKey && on.resize) { e.preventDefault(); sizes.resize(i, sizes.size(i) + 16 * step); }
      });
      if (grip) {
        grip.addEventListener("click", function (e) { e.stopPropagation(); });
        grip.addEventListener("dblclick", function (e) { e.stopPropagation(); sizes.fit(i); });
        grip.addEventListener("pointerdown", function (e) {
          if (e.button !== 0) { return; }
          e.preventDefault();
          e.stopPropagation();
          var from = sizes.size(i), x0 = e.clientX;
          th.classList.add("datagrid-resizing");
          if (grip.setPointerCapture) { try { grip.setPointerCapture(e.pointerId); } catch (err) { /* the move still follows */ } }
          function follow(ev) { sizes.resize(i, from + ev.clientX - x0, false); }
          function done() {
            th.classList.remove("datagrid-resizing");
            sizes.save();
            grip.removeEventListener("pointermove", follow);
            grip.removeEventListener("pointerup", done);
            grip.removeEventListener("pointercancel", done);
          }
          grip.addEventListener("pointermove", follow);
          grip.addEventListener("pointerup", done);
          grip.addEventListener("pointercancel", done);
        });
      }
      if (on.move) { drag(th, i, heads, layout); }
    });
    barFields.forEach(function (el) {
      var col = el.getAttribute("data-col"), held = state.filters[col];
      if (el.tagName === "SELECT") {
        var values = [];
        attached.forEach(function (a) { many(a.row, +col).forEach(function (v) { if (v && values.indexOf(v) < 0) { values.push(v); } }); });
        values.sort(function (x, y) { return x.localeCompare(y); }).forEach(function (v) {
          var o = document.createElement("option"); o.value = v; o.textContent = v; el.appendChild(o);
        });
        if (held && held.list && held.list.length === 1) { el.value = held.list[0]; }
        el.addEventListener("change", function () {
          if (el.value) { state.filters[col] = { list: [el.value] }; } else { delete state.filters[col]; }
          apply();
        });
        /* One or several values (0.11.0, EX-264 of GovCo): the list of the page stays, hidden, and a button in its
           place opens the filter of the column, the values the other filters leave, a search, Select all. Without
           the filters of the grid (data-datagrid="list"), the list of the page as it was. */
        if (on.filter) {
          var pick = document.createElement("button"), named = el.options.length ? el.options[0].textContent.trim() : "";
          pick.type = "button";
          pick.className = "input datagrid-list" + (el.classList.contains("filter-wide") ? " filter-wide" : "");
          pick.setAttribute("aria-haspopup", "dialog");
          pick.setAttribute("aria-expanded", "false");
          pick.setAttribute("data-name", named || (heads[+col] ? nameOf(heads[+col]) : "Filter"));
          pick.setAttribute("data-col", col);
          var said = document.createElement("span");
          said.className = "datagrid-list-text";
          pick.appendChild(said);
          el.parentNode.insertBefore(pick, el);
          el.hidden = true;
          barLists.push({ select: el, button: pick, text: said, col: col, name: pick.getAttribute("data-name") });
          pick.addEventListener("click", function (e) {
            e.stopPropagation();
            if (panel && panel.opener === pick) { closePanel(false); return; }
            filterPanel(+col, pick, pick);
          });
        }
      } else {
        if (held && held.text) { el.value = held.text; }
        el.addEventListener("input", function () {
          var text = el.value.trim().toLowerCase();
          if (text) { state.filters[col] = { text: text }; } else { delete state.filters[col]; }
          apply();
        });
      }
    });
    if (grouping) {
      if (state.group >= 0 && !grouping.querySelector('option[value="' + state.group + '"]')) { groupBy(state.group); }
      grouping.addEventListener("change", function () { groupBy(grouping.value === "" ? -1 : +grouping.value); });
    }
    if (clear) {
      clear.addEventListener("click", function () {
        state = fresh();
        barFields.forEach(function (el) { el.value = ""; });
        if (grouping) { grouping.value = ""; }
        closePanel(false); apply();
      });
    }
    framed.push(table);
    apply();
  }

  /* Compact (36 px lines, the default) or Comfortable (44 px, .table-comfortable), at the right of the bar, kept in the
     browser per address and table */
  function density(table, bar) {
    var key = "grid-density:" + location.pathname + ":" + table.id, roomy = false;
    try { roomy = localStorage.getItem(key) === "comfortable"; } catch (e) { /* compact */ }
    var box = document.createElement("div");
    box.className = "segmented datagrid-density";
    box.setAttribute("role", "radiogroup");
    box.setAttribute("aria-label", "Density");
    var buttons = [["Compact", false], ["Comfortable", true]].map(function (choice) {
      var b = document.createElement("button");
      b.type = "button";
      b.setAttribute("role", "radio");
      b.textContent = choice[0];
      b.addEventListener("click", function () {
        roomy = choice[1];
        try { localStorage.setItem(key, roomy ? "comfortable" : "compact"); } catch (e) { /* this page only */ }
        show();
      });
      box.appendChild(b);
      return [b, choice[1]];
    });
    function show() {
      table.classList.toggle("table-comfortable", roomy);
      buttons.forEach(function (b) { b[0].setAttribute("aria-checked", b[1] === roomy ? "true" : "false"); });
      frame(table);
    }
    var end = bar.querySelector(".datagrid-columns");
    bar.insertBefore(box, end);
    show();
  }

  /* Move a column by dragging its title (pointer events: a mouse or a pen moves at once, a finger holds the title for
     a moment first, so that a swipe still scrolls the table). A mark shows where it goes; a click after a drag does
     not sort. */
  function drag(th, i, heads, layout) {
    var hold = null, armed = false, dragging = false, ghost = null, drop = null, x0 = 0, y0 = 0, touch = false;
    function unmark() { heads.forEach(function (h) { h.classList.remove("datagrid-drop-before", "datagrid-drop-after"); }); }
    function mark(x) {
      unmark();
      drop = null;
      var box = th.getBoundingClientRect();
      var over = closest(document.elementFromPoint(x, box.top + box.height / 2), "th");
      var at = heads.indexOf(over);
      if (at < 0 || over === th || !over.querySelector(".datagrid-col")) { return; }
      var r = over.getBoundingClientRect(), after = x > r.left + r.width / 2;
      over.classList.add(after ? "datagrid-drop-after" : "datagrid-drop-before");
      drop = { at: at, after: after };
    }
    function begin() {
      dragging = true;
      th.classList.add("datagrid-dragging");
      ghost = document.createElement("div");
      ghost.className = "datagrid-ghost";
      ghost.textContent = nameOf(th);
      document.body.appendChild(ghost);
    }
    function move(e) {
      if (!dragging) {
        var far = Math.abs(e.clientX - x0) > 8 || Math.abs(e.clientY - y0) > 8;
        if (touch && !armed) { if (far) { stop(); } return; }
        if (Math.abs(e.clientX - x0) < 6) { return; }
        begin();
      }
      ghost.style.left = (e.clientX + 12) + "px";
      ghost.style.top = (e.clientY + 12) + "px";
      mark(e.clientX);
    }
    function up() {
      var was = dragging, where = drop;
      stop();
      if (!was) { return; }
      th.datagridDragged = true;
      setTimeout(function () { th.datagridDragged = false; }, 0);
      if (where) { layout.move(i, where.at, where.after); }
    }
    function stop() {
      clearTimeout(hold);
      hold = null;
      armed = false;
      dragging = false;
      drop = null;
      if (ghost) { ghost.remove(); ghost = null; }
      th.classList.remove("datagrid-dragging");
      unmark();
      document.removeEventListener("pointermove", move);
      document.removeEventListener("pointerup", up);
      document.removeEventListener("pointercancel", stop);
    }
    th.addEventListener("pointerdown", function (e) {
      if (e.button !== 0 || closest(e.target, ".datagrid-filter, .datagrid-menu, .datagrid-resize")) { return; }
      stop();
      x0 = e.clientX; y0 = e.clientY; touch = e.pointerType === "touch";
      if (touch) { hold = setTimeout(function () { armed = true; begin(); move({ clientX: x0, clientY: y0 }); }, 400); }
      document.addEventListener("pointermove", move);
      document.addEventListener("pointerup", up);
      document.addEventListener("pointercancel", stop);
    });
    th.addEventListener("touchmove", function (e) { if (armed) { e.preventDefault(); } }, { passive: false });
    th.addEventListener("contextmenu", function (e) { if (armed || hold) { e.preventDefault(); } });
  }

  /* The columns shown, their order and the pinned ones (the kit owner, 08/10/2026: "un petit module qui permet de
     choisir et d'ordonner les champs à afficher"): [data-datagrid-columns=TABLE] opens the list of the columns that
     have a title, each with a box and two arrows; a th[data-col-off] is hidden until chosen. Dragging a title orders
     them too, with or without the button. Pinned columns (th[data-pin] in the page, or the menu of a column, 0.10.0)
     come first. A column without a title (Edit) stays last. Kept in the browser, per address and table. A head of two
     levels keeps its columns where they are (frozen). */
  function columns(table, heads, rows, after, sizes, on, frozen) {
    var none = { move: function () {}, step: function () {}, pin: function () {}, hide: function () {} };
    if (frozen) { return none; }
    var button = document.querySelector('[data-datagrid-columns="' + table.id + '"]');
    var group = table.querySelector("colgroup");
    var cols = group ? slice(group.children) : [];
    var choosable = [], fixed = [];
    heads.forEach(function (th, i) { (th.querySelector(".datagrid-col") ? choosable : fixed).push(i); });
    // without the button nothing can show a hidden column again: th[data-col-off] stays shown
    var defaults = { order: choosable.slice(), off: button ? choosable.filter(function (i) { return heads[i].hasAttribute("data-col-off"); }) : [],
                     pin: choosable.filter(function (i) { return heads[i].hasAttribute("data-pin"); }) };
    var key = "grid-columns:" + location.pathname + ":" + table.id, layout = defaults;
    try {
      var saved = JSON.parse(localStorage.getItem(key) || "null");
      if (saved && saved.order && saved.order.length === choosable.length &&
          choosable.every(function (i) { return saved.order.indexOf(i) >= 0; })) {
        layout = { order: saved.order.slice(), off: button && saved.off ? saved.off.slice() : [],
                   pin: on.pin && saved.pin ? saved.pin.filter(function (i) { return choosable.indexOf(i) >= 0; }) : defaults.pin.slice() };
      }
    } catch (e) { /* no storage: the columns of the page */ }
    function lay() {
      var ordered = layout.order.filter(function (i) { return layout.pin.indexOf(i) >= 0; })
        .concat(layout.order.filter(function (i) { return layout.pin.indexOf(i) < 0; }));
      var seen = ordered.filter(function (i) { return layout.off.indexOf(i) < 0; }).concat(fixed);
      var hidden = ordered.filter(function (i) { return layout.off.indexOf(i) >= 0; });
      choosable.forEach(function (i) { if (layout.pin.indexOf(i) >= 0) { heads[i].setAttribute("data-pin", ""); } else { heads[i].removeAttribute("data-pin"); } });
      function place(cells) {  // the cells move only when the order of the columns changes (0.18.1)
        var list = [];
        seen.forEach(function (i) { if (cells[i]) { cells[i].hidden = false; list.push(cells[i]); } });
        hidden.forEach(function (i) { if (cells[i]) { cells[i].hidden = true; list.push(cells[i]); } });
        if (list.length && inPlace(list[0].parentNode, list)) { return; }
        list.forEach(function (c) { c.parentNode.appendChild(c); });
      }
      place(heads);
      rows.forEach(function (r) { if (r.parentNode.tagName !== "TFOOT" || r.gridCells.length === heads.length) { place(r.gridCells); } });  // a total over several columns stays
      if (group) {
        cols.forEach(function (c) { c.remove(); });
        var width = 0;
        seen.forEach(function (i) {
          if (!cols[i]) { return; }
          group.appendChild(cols[i]);
          var w = parseFloat(getComputedStyle(cols[i]).width);
          width += isNaN(w) || w < 40 ? 200 : w;
        });
        var same = layout.off.length === defaults.off.length && layout.off.every(function (i) { return defaults.off.indexOf(i) >= 0; });
        table.style.minWidth = same ? "" : width + "px";  // other columns shown: the table scrolls in its card
      }
      try { localStorage.setItem(key, JSON.stringify(layout)); } catch (e) { /* this page only */ }
      after();
    }
    function move(i, target, behind) {
      if (i === target || layout.order.indexOf(i) < 0) { return; }
      var order = layout.order.filter(function (x) { return x !== i; });
      var at = order.indexOf(target);
      if (at < 0) { return; }
      order.splice(behind ? at + 1 : at, 0, i);
      layout = { order: order, off: layout.off.slice(), pin: layout.pin.slice() };
      lay();
    }
    function step(i, by) {  // the keyboard: next to the column shown before or after it
      var seen = layout.order.filter(function (x) { return layout.off.indexOf(x) < 0; });
      var at = seen.indexOf(i), to = at + by;
      if (at < 0 || to < 0 || to >= seen.length) { return; }
      move(i, seen[to], by > 0);
    }
    function pin(i, yes) {
      if (choosable.indexOf(i) < 0) { return; }
      var kept = layout.pin.filter(function (x) { return x !== i; });
      layout = { order: layout.order.slice(), off: layout.off.slice(), pin: yes ? kept.concat([i]) : kept };
      lay();
    }
    function hide(i) {
      if (choosable.indexOf(i) < 0 || layout.off.indexOf(i) >= 0) { return; }
      layout = { order: layout.order.slice(), off: layout.off.concat([i]), pin: layout.pin.slice() };
      lay();
    }
    function panel() {
      var chooser = document.createElement("div");
      chooser.className = "datagrid-menu datagrid-chooser";
      chooser.setAttribute("role", "dialog");
      chooser.setAttribute("aria-label", "Columns shown");
      chooser.addEventListener("click", function (e) { e.stopPropagation(); });
      function draw() {
        chooser.innerHTML = "";
        layout.order.forEach(function (i, at) {
          var line = document.createElement("div");
          line.className = "datagrid-chooser-line";
          var label = document.createElement("label"), input = document.createElement("input");
          input.type = "checkbox";
          input.checked = layout.off.indexOf(i) < 0;
          input.addEventListener("change", function () {
            layout = { order: layout.order.slice(), off: input.checked ? layout.off.filter(function (x) { return x !== i; }) : layout.off.concat([i]), pin: layout.pin.slice() };
            lay();
          });
          label.appendChild(input);
          label.appendChild(document.createTextNode(" " + nameOf(heads[i])));
          line.appendChild(label);
          [["Up", -1, "\u2191"], ["Down", 1, "\u2193"]].forEach(function (shift) {
            var b = document.createElement("button");
            b.type = "button";
            b.className = "btn btn-secondary btn-sm datagrid-chooser-move";
            b.textContent = shift[2];
            b.setAttribute("aria-label", shift[0] + " " + nameOf(heads[i]));
            var to = at + shift[1];
            b.disabled = to < 0 || to >= layout.order.length;
            b.addEventListener("click", function () {
              var order = layout.order.slice();
              order.splice(at, 1);
              order.splice(to, 0, i);
              layout = { order: order, off: layout.off.slice(), pin: layout.pin.slice() };
              lay(); draw();
            });
            line.appendChild(b);
          });
          chooser.appendChild(line);
        });
        var reset = document.createElement("button");
        reset.type = "button";
        reset.className = "btn btn-secondary datagrid-chooser-reset";
        reset.textContent = "Back to the default columns";
        reset.addEventListener("click", function () { layout = defaults; sizes.resetAll(); lay(); draw(); });
        chooser.appendChild(reset);
      }
      draw();
      return chooser;
    }
    if (button) {
      button.addEventListener("click", function (e) {
        e.stopPropagation();
        var open = button.parentNode.querySelector(".datagrid-chooser");
        if (open) { open.remove(); return; }
        closePanel(false);
        button.parentNode.appendChild(panel());
      });
      document.addEventListener("click", function (e) {
        var open = button.parentNode.querySelector(".datagrid-chooser");
        if (open && !open.contains(e.target) && e.target !== button) { open.remove(); }
      });
      document.addEventListener("keydown", function (e) {
        if (e.key === "Escape") { var open = button.parentNode.querySelector(".datagrid-chooser"); if (open) { open.remove(); } }
      });
    }
    lay();
    return { move: move, step: step, pin: pin, hide: hide };
  }

  function start() {
    openOnLoad();
    each(document.querySelectorAll("table[data-datagrid]"), grid);
    // a table.datagrid that is not a grid (lines built by the application, HC Monitoring): pinned columns and heads
    // of two levels only
    each(document.querySelectorAll("table.datagrid:not([data-datagrid])"), function (table) { framed.push(table); frame(table); });
    if (document.fonts && document.fonts.ready) { document.fonts.ready.then(reframe); }
  }
  if (document.readyState === "loading") { document.addEventListener("DOMContentLoaded", start); } else { start(); }
}());

/* The screen at work (0.17.0, 19/11/2026; Bruno: "un loader, un spinner, qui montre que c'est en train de réfléchir",
   and every button disabled "pour éviter qu'on clique et qu'on relance, sans faire exprès, une autre action"). A form
   sent, a link followed in this tab or an htmx request (after a moment: a quick fragment does not cover the page) opens
   dialog.busy as a modal window: above the other windows, everything else inert at once. Its veil and wheel show after
   a moment (components.css). The page that answers replaces this one; a page given back by the browser (back button),
   the end of an htmx request or bnpUi.idle() puts the screen back. A download never leaves the page: its link or form
   carries data-no-busy (a[download] is left out by itself). */
(function () {
  "use strict";
  var box = null, locked = [], htmxTimer = null;
  var SAY_SEND = "Working, please wait...", SAY_OPEN = "Loading, please wait...";
  function closest(el, selector) { return el && el.closest ? el.closest(selector) : null; }
  function dialog() {
    if (box) { return box; }
    box = document.createElement("dialog");
    box.className = "busy";
    box.setAttribute("aria-live", "assertive");
    box.innerHTML = '<span class="busy-spinner" aria-hidden="true"></span><p class="busy-text" data-busy-text></p>';
    box.addEventListener("cancel", function (event) { event.preventDefault(); });  // Escape does not close it
    return box;
  }
  function lock() {
    Array.prototype.forEach.call(document.querySelectorAll("button, input[type=submit], input[type=button], input[type=reset], a.btn"), function (el) {
      if (box && box.contains(el)) { return; }
      if (el.tagName === "A") {
        if (el.getAttribute("aria-disabled") === "true") { return; }
        el.setAttribute("aria-disabled", "true"); el.classList.add("disabled");
      } else {
        if (el.disabled) { return; }
        el.disabled = true;
      }
      locked.push(el);
    });
  }
  function unlock() {
    locked.forEach(function (el) {
      if (el.tagName === "A") { el.removeAttribute("aria-disabled"); el.classList.remove("disabled"); } else { el.disabled = false; }
    });
    locked = [];
  }
  function busy(text) {
    var d = dialog();
    d.querySelector("[data-busy-text]").textContent = text || SAY_SEND;
    if (!d.parentNode) { document.body.appendChild(d); }
    document.documentElement.setAttribute("data-busy", "");
    document.body.setAttribute("aria-busy", "true");
    if (!d.open) { try { d.showModal(); } catch (e) { d.setAttribute("open", ""); } }
    // after the event: the button that sent the form still goes with it
    window.setTimeout(function () { if (document.documentElement.hasAttribute("data-busy")) { lock(); } }, 0);
  }
  function idle() {
    if (htmxTimer) { window.clearTimeout(htmxTimer); htmxTimer = null; }
    document.documentElement.removeAttribute("data-busy");
    if (document.body) { document.body.removeAttribute("aria-busy"); }
    if (box && box.open) { box.close(); }
    unlock();
  }
  function say(el, fallback) {
    var from = closest(el, "[data-busy]");
    return (from && from.getAttribute("data-busy")) || fallback;
  }
  function elsewhere(target) { return target && target !== "_self" && target !== "_top" && target !== "_parent"; }

  // On the window, after the listeners of the page: a confirmation (data-confirm) or a check of the page that stops
  // the form has already said so (defaultPrevented).
  window.addEventListener("submit", function (event) {
    var form = event.target, sender = event.submitter;
    if (event.defaultPrevented || !form || form.tagName !== "FORM") { return; }
    var method = ((sender && sender.getAttribute("formmethod")) || form.getAttribute("method") || "").toLowerCase();
    var target = (sender && sender.getAttribute("formtarget")) || form.getAttribute("target");
    if (method === "dialog" || elsewhere(target) || closest(form, "[data-no-busy]") || (sender && sender.hasAttribute("data-no-busy"))) { return; }
    if (form.hasAttribute("hx-post") || form.hasAttribute("hx-get") || form.hasAttribute("hx-put") || form.hasAttribute("hx-delete")) { return; }
    busy(say(sender || form, form.hasAttribute("data-autosubmit") ? SAY_OPEN : SAY_SEND));
  });
  window.addEventListener("click", function (event) {
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) { return; }
    var link = closest(event.target, "a[href]");
    if (!link || link.hasAttribute("download") || elsewhere(link.getAttribute("target")) || closest(link, "[data-no-busy]")) { return; }
    if (link.getAttribute("aria-disabled") === "true" || link.hasAttribute("hx-get") || link.hasAttribute("hx-post")) { return; }
    var url;
    try { url = new URL(link.href, window.location.href); } catch (e) { return; }
    if (url.protocol !== "http:" && url.protocol !== "https:") { return; }  // mailto:, javascript:
    if (url.origin === window.location.origin && url.pathname === window.location.pathname && url.search === window.location.search && url.hash) { return; }
    busy(say(link, SAY_OPEN));
  });
  // a page given back by the browser (back button) comes as it was left: at work
  window.addEventListener("pageshow", function (event) { if (event.persisted) { idle(); } });
  document.addEventListener("htmx:beforeRequest", function (event) {
    var source = event.target;
    if (closest(source, "[data-no-busy]")) { return; }
    if (htmxTimer) { window.clearTimeout(htmxTimer); }
    htmxTimer = window.setTimeout(function () { htmxTimer = null; busy(say(source, SAY_OPEN)); }, 400);
  });
  document.addEventListener("htmx:afterRequest", idle);

  window.bnpUi = window.bnpUi || {};
  window.bnpUi.busy = busy;
  window.bnpUi.idle = idle;
}());

/* A box that scrolls is reached by the keyboard (0.18.0, axe-core scrollable-region-focusable on Purchase Order and
   Snow Certif): main.page, and a .table-scroll, that scroll while nothing inside them takes the focus get tabindex=0,
   so that the arrows scroll them; a .table-scroll is also named after the title of its card. Asked again after htmx. */
(function () {
  "use strict";
  var FOCUSABLE = "a[href], button:not([disabled]), input:not([type=hidden]):not([disabled]), select, textarea, summary, [tabindex]";
  function scrolls(el) { return el.scrollHeight > el.clientHeight + 1 || el.scrollWidth > el.clientWidth + 1; }
  function reach(root) {
    var boxes = (root || document).querySelectorAll("main.page, .table-scroll");
    for (var i = 0; i < boxes.length; i++) {
      var box = boxes[i];
      if (box.hasAttribute("tabindex") || !scrolls(box) || box.querySelector(FOCUSABLE)) { continue; }
      box.setAttribute("tabindex", "0");
      if (box.classList.contains("table-scroll") && !box.hasAttribute("aria-label") && !box.hasAttribute("aria-labelledby")) {
        var card = box.closest(".card, .table-card");
        var title = card && card.querySelector(".card-title, .table-bar-title, h2, h3");
        box.setAttribute("role", "region");
        box.setAttribute("aria-label", title ? title.textContent.trim() : "Table");
      }
    }
  }
  function start() { reach(document); }
  if (document.readyState === "loading") { document.addEventListener("DOMContentLoaded", start); } else { start(); }
  window.addEventListener("load", start);
  document.addEventListener("htmx:afterSettle", function () { reach(document); });
}());

/* The survey of the month of IA Project Hub (0.22.0): a page that names <meta name="bnp-ui-survey" content="<address>">
   asks it, at most once a day, whether the survey is open for the person signed in ({"open": true,
   "questions": [{"key", "label"}], "stars", "word_max"}, bnp_shared.survey); if so a window offers it: each question in
   stars, a word if one likes. "Answer later": offered
   again the next day; closed (its button, Escape, the veil): not again this month; the hub keeps that choice, for every application. Never in a frame nor over another
   window; an address that does not answer shows nothing. The answer goes back to the same address, with the header
   bnp_shared.survey asks for. Only the day of the last offer is kept in the browser. */
(function () {
  "use strict";
  var KEY = "bnp-ui-survey", WORDS = {
    en: {title: "Your feedback of the month", later: "Answer later", more: "Anything to add? (optional)", max: " characters at most. Read by the IA Factory team, with your name.",
      send: "Send", thanks: "Thank you, your feedback is saved.", close: "Close", failed: "The survey did not answer. Try again later.", star: " star", stars: " stars"},
    fr: {title: "Votre avis du mois", later: "Répondre plus tard", more: "Quelque chose à ajouter ? (facultatif)", max: " caractères au plus. Lu par l'équipe IA Factory, avec votre nom.",
      send: "Envoyer", thanks: "Merci, votre avis est enregistré.", close: "Fermer", failed: "Le sondage ne répond pas. Réessayez plus tard.", star: " étoile", stars: " étoiles"}
  };
  function el(tag, name, text) {
    var found = document.createElement(tag);
    if (name) { found.className = name; }
    if (text) { found.textContent = text; }
    return found;
  }
  function star() {
    var NS = "http://www.w3.org/2000/svg", svg = document.createElementNS(NS, "svg"), path = document.createElementNS(NS, "path");
    svg.setAttribute("viewBox", "0 0 24 24"); svg.setAttribute("width", "28"); svg.setAttribute("height", "28"); svg.setAttribute("aria-hidden", "true");
    path.setAttribute("d", "M12 2.6l2.9 5.9 6.5.9-4.7 4.6 1.1 6.5-5.8-3.1-5.8 3.1 1.1-6.5L2.6 9.4l6.5-.9z");
    svg.appendChild(path);
    return svg;
  }
  function question(asked, count, words) {
    var set = el("fieldset", "stars"), row = el("div", "stars-row");
    set.appendChild(el("legend", "", asked.label));
    for (var n = 1; n <= count; n += 1) {
      var label = el("label", "star"), input = el("input", "sr-only"), said = n + (n === 1 ? words.star : words.stars);
      input.type = "radio"; input.name = asked.key; input.value = String(n); input.required = true;
      label.title = said;
      label.appendChild(input); label.appendChild(star()); label.appendChild(el("span", "sr-only", said));
      row.appendChild(label);
    }
    set.appendChild(row);
    return set;
  }
  function offer(address, survey) {
    var words = WORDS[/^fr/i.test(document.documentElement.lang || "") ? "fr" : "en"];
    var dialog = el("dialog", "modal"), head = el("div", "drawer-head"), title = el("h2", "", words.title);
    var shutter = el("button", "btn btn-ghost", words.close), later = el("button", "btn btn-ghost", words.later), choice = "closed", form = el("form", "drawer-body stack-form");
    var field = el("label", "field"), text = el("textarea", "input"), error = el("p", "field-error");
    var actions = el("div", "form-actions"), send = el("button", "btn", words.send);
    dialog.id = "kit-survey"; title.id = "kit-survey-title"; dialog.setAttribute("aria-labelledby", title.id);
    shutter.type = "button"; later.type = "button"; form.setAttribute("data-no-busy", ""); error.setAttribute("role", "alert"); error.hidden = true;
    text.name = "word"; text.rows = 3; text.maxLength = survey.word_max;
    head.appendChild(title); head.appendChild(shutter);
    Array.prototype.forEach.call(survey.questions, function (asked) { form.appendChild(question(asked, survey.stars, words)); });
    field.appendChild(el("span", "", words.more)); field.appendChild(text); field.appendChild(el("span", "field-help", survey.word_max + words.max));
    actions.appendChild(later); actions.appendChild(send);
    [field, error, actions].forEach(function (part) { form.appendChild(part); });
    dialog.appendChild(head); dialog.appendChild(form);
    function gone() { if (dialog.open) { dialog.close(); } else if (dialog.parentNode) { dialog.parentNode.removeChild(dialog); } }
    function tell(said) {  // what was chosen instead of an answer; a hub that is away: the page asks again the next day
      return window.fetch(address, {method: "POST", credentials: "same-origin", cache: "no-store", keepalive: true,
        headers: {"Content-Type": "application/json", "X-Requested-With": "bnp-ui"}, body: JSON.stringify(said)});
    }
    shutter.addEventListener("click", gone);
    later.addEventListener("click", function () { choice = "later"; gone(); });
    dialog.addEventListener("close", function () {
      if (dialog.hasAttribute("data-reopen")) { return; }
      if (choice) { tell({choice: choice}).catch(function () { /* away */ }); choice = ""; }
      gone();
    });
    form.addEventListener("submit", function (event) {
      event.preventDefault();
      event.stopPropagation();
      var given = {};
      Array.prototype.forEach.call(form.querySelectorAll("input:checked"), function (input) { given[input.name] = input.value; });
      send.disabled = true; error.hidden = true;
      tell({stars: given, word: text.value}).then(function (response) {
        return response.json().then(function (said) { if (!response.ok) { throw new Error(said.detail || words.failed); } });
      }).then(function () {
        choice = "";
        var done = el("div", "drawer-body"), close = el("div", "form-actions"), button = el("button", "btn", words.close), thanks = el("p", "", words.thanks);
        thanks.setAttribute("role", "status"); button.type = "button"; button.addEventListener("click", gone);
        close.appendChild(button); done.appendChild(thanks); done.appendChild(close);
        dialog.removeChild(form); head.removeChild(shutter); dialog.appendChild(done); button.focus();
      }).catch(function (why) {
        send.disabled = false;
        error.textContent = why instanceof SyntaxError || why instanceof TypeError ? words.failed : why.message;
        error.hidden = false;
      });
    });
    document.body.appendChild(dialog);
    dialog.showModal();
  }
  function start() {
    var meta = document.querySelector('meta[name="bnp-ui-survey"]'), last = "", day = new Date().toDateString();
    if (!meta || !meta.content || !window.fetch || window.top !== window || typeof HTMLDialogElement === "undefined") { return; }
    try { last = window.localStorage.getItem(KEY) || ""; } catch (e) { return; }  // nothing kept: it would open on every page
    if (last === day) { return; }
    window.fetch(meta.content, {credentials: "same-origin", cache: "no-store", headers: {Accept: "application/json"}}).then(function (response) {
      return response.ok ? response.json() : null;
    }).then(function (survey) {
      if (!survey || document.querySelector("dialog[open]")) { return; }
      try { window.localStorage.setItem(KEY, day); } catch (e) { return; }
      if (survey.open && survey.questions && survey.questions.length) { offer(meta.content, survey); }
    }).catch(function () { /* away: asked again on the next page */ });
  }
  if (document.readyState === "loading") { document.addEventListener("DOMContentLoaded", start); } else { start(); }
}());

/* What IA Project Hub brings to every screen (0.23.0, bnp_shared.hub): a page that names
   <meta name="bnp-ui-hub" content="<address>"> asks that address of its own application, at most every five minutes per
   tab and per person, what the hub has for the person signed in; nothing asked, nothing shown otherwise.
     help          "Need help?" at the bottom of the page and in the account menu: report a problem or ask the PO. Sent with
                   the words: the application, the screen (its address without ?, its entry of the menu), the version, the
                   time, the person, all said in the window. Never a picture nor anything else of the screen.
     news          after an update, three lines in a window, once per person and per version (the hub keeps it)
     preferences   the theme (and the language) chosen once: a choice made here goes to the hub, one made elsewhere comes
     avatar        a head (an SVG, shown as an image, so nothing in it ever runs) in the badge of the account, in the place of
                   the initials, which a screen reader still says (also kit.avatar, for a page that has its head at once)
   "preview" on one of them: a tech admin tries it before its day, the window says so. The hub alone decides. */
(function () {
  "use strict";
  var KEY = "bnp-ui-hub", PENDING = "bnp-ui-theme-pending", SHOWN = "bnp-ui-hub-news", EVERY = 5 * 60 * 1000, address = "", found = {}, WORDS = {
    en: {help: "Need help?", problem: "Report a problem", question: "Ask the product owner", word: "Your message", send: "Send", close: "Close",
      sent: "Sent with your message: ", screen: "screen", version: "version", rest: "the time and your name. Nothing else of the screen.",
      thanks: "Thank you, your message has been sent.", failed: "The hub did not answer. Try again later.", news: "What is new",
      more: "See everything", done: "Got it", others: " more"},
    fr: {help: "Besoin d'aide ?", problem: "Signaler un problème", question: "Poser une question au PO", word: "Votre message", send: "Envoyer", close: "Fermer",
      sent: "Partent avec votre message : ", screen: "écran", version: "version", rest: "l'heure et votre nom. Rien d'autre de l'écran.",
      thanks: "Merci, votre message est parti.", failed: "Le hub ne répond pas. Réessayez plus tard.", news: "Les nouveautés",
      more: "Tout voir", done: "Compris", others: " de plus"}
  };
  function el(tag, name, text) {
    var made = document.createElement(tag);
    if (name) { made.className = name; }
    if (text) { made.textContent = text; }
    return made;
  }
  function keep(store, key, value) { try { window[store].setItem(key, value); } catch (e) { /* not kept: asked again */ } }
  function kept(store, key) { try { return window[store].getItem(key) || ""; } catch (e) { return ""; } }
  function language() {
    var chosen = found.preferences && found.preferences.language;
    return (chosen || document.documentElement.lang || "").slice(0, 2).toLowerCase() === "fr" ? "fr" : "en";
  }
  function button(name, text, click) {
    var made = el("button", name, text);
    made.type = "button";
    if (click) { made.addEventListener("click", click); }
    return made;
  }
  function send(what) {
    return window.fetch(address, {method: "POST", credentials: "same-origin", cache: "no-store", keepalive: true,
      headers: {"Content-Type": "application/json", "X-Requested-With": "bnp-ui"}, body: JSON.stringify(what)
    }).then(function (response) {
      return response.json().then(function (said) { if (!response.ok) { throw new Error(said.detail || ""); } });
    });
  }
  function dialog(id, title, words, preview) {
    var made = el("dialog", "modal"), head = el("div", "drawer-head"), name = el("h2", "", title), body = el("div", "drawer-body");
    made.id = id; made.lang = language(); name.id = id + "-title"; made.setAttribute("aria-labelledby", name.id);
    function gone() { if (made.open) { made.close(); } if (made.parentNode) { made.parentNode.removeChild(made); } }
    head.appendChild(name); head.appendChild(button("btn btn-ghost", words.close, gone));
    made.appendChild(head); made.appendChild(body);
    if (preview) { body.appendChild(el("p", "alert alert-info", preview[language()])); }
    made.addEventListener("close", gone);
    document.body.appendChild(made);
    return {box: made, body: body, gone: gone};
  }

  function screenOf() {
    var active = document.querySelector(".appbar-nav .appbar-menu a.active, .appbar-nav [aria-current='page'], .appbar-nav a.active");
    return {name: active ? active.textContent.trim().slice(0, 120) : "", path: window.location.pathname.slice(0, 300)};
  }
  function askHelp() {
    var words = WORDS[language()], here = screenOf(), app = document.querySelector(".appbar-name");
    var made = dialog("kit-help", words.help, words, found.help.preview), form = el("form", "stack-form"), kinds = el("fieldset", "help-kinds");
    var field = el("label", "field"), text = el("textarea", "input"), error = el("p", "field-error"), actions = el("div", "form-actions");
    kinds.appendChild(el("legend", "sr-only", words.help));
    ["problem", "question"].forEach(function (kind, n) {
      var label = el("label", ""), input = el("input", "");
      input.type = "radio"; input.name = "kind"; input.value = kind; input.checked = n === 0;
      label.appendChild(input); label.appendChild(document.createTextNode(words[kind])); kinds.appendChild(label);
    });
    text.name = "word"; text.rows = 4; text.required = true; text.maxLength = found.help.word_max || 1000;
    field.appendChild(el("span", "", words.word)); field.appendChild(text);
    field.appendChild(el("span", "field-help", words.sent + [app ? app.textContent.trim() : "", words.screen + " " + (here.name ? here.name + " (" + here.path + ")" : here.path),
      found.version ? words.version + " " + found.version : "", words.rest].filter(Boolean).join(", ")));
    error.setAttribute("role", "alert"); error.hidden = true; form.setAttribute("data-no-busy", "");
    actions.appendChild(el("button", "btn", words.send));
    [kinds, field, error, actions].forEach(function (part) { form.appendChild(part); });
    made.body.appendChild(form);
    form.addEventListener("submit", function (event) {
      event.preventDefault();
      event.stopPropagation();
      actions.firstChild.disabled = true; error.hidden = true;
      send({action: "help", kind: form.querySelector("input:checked").value, word: text.value, screen: here.name, path: here.path}).then(function () {
        var thanks = el("p", "", words.thanks), close = button("btn", words.close, made.gone);
        thanks.setAttribute("role", "status");
        made.body.textContent = ""; made.body.appendChild(thanks);
        close.autofocus = true; made.body.appendChild(el("div", "form-actions")).appendChild(close); close.focus();
      }).catch(function (why) {
        actions.firstChild.disabled = false;
        error.textContent = why instanceof SyntaxError || why instanceof TypeError || !why.message ? words.failed : why.message;
        error.hidden = false;
      });
    });
    made.box.showModal();
    text.focus();
  }
  function placeHelp() {
    Array.prototype.forEach.call(document.querySelectorAll("[data-kit-help]"), function (old) { old.parentNode.removeChild(old); });
    if (!found.help) { return; }
    Array.prototype.forEach.call(document.querySelectorAll(".foot-actions, .user-menu-links"), function (place, n) {
      var made = button(place.classList.contains("foot-actions") ? "foot-link" : "menu-item", WORDS[language()].help, askHelp);
      made.lang = language(); made.setAttribute("data-kit-help", ""); place.insertBefore(made, place.firstChild);
    });
  }

  function showNews() {
    var news = found.news, words = WORDS[language()];
    if (!news || !news.lines || !news.lines.length || kept("sessionStorage", SHOWN) === news.version || document.querySelector("dialog[open]")) { return; }
    var made = dialog("kit-news", words.news + " - " + words.version + " " + news.version, words, news.preview), list = el("ul", "news-lines"), actions = el("div", "form-actions");
    news.lines.slice(0, 3).forEach(function (line) { list.appendChild(el("li", "", line[language()])); });
    made.body.appendChild(list);
    if (news.more) { made.body.appendChild(el("p", "muted", "+ " + news.more + words.others)); }
    if (/^https?:\/\//.test(news.url || "")) {
      var link = el("a", "btn btn-secondary", words.more);
      link.href = news.url; link.target = "_blank"; link.rel = "noopener"; actions.appendChild(link);
    }
    actions.appendChild(button("btn", words.done, made.gone)); made.body.appendChild(actions);
    keep("sessionStorage", SHOWN, news.version);
    made.box.showModal();
    actions.lastChild.focus();
    send({action: "news-seen", version: news.version}).catch(function () { /* offered again in another tab */ });
  }

  function sendTheme(theme) {
    send({action: "preferences", theme: theme}).then(function () {
      if (kept("localStorage", PENDING) === theme) { try { window.localStorage.removeItem(PENDING); } catch (e) { /* sent again */ } }
    }).catch(function () { /* the hub is away: sent on a next page */ });
  }
  function placePreferences() {
    var asked = found.preferences, waiting = kept("localStorage", PENDING);
    if (!asked) { return; }
    if (waiting) { sendTheme(waiting); return; }  // chosen here, not told yet: it wins over what the hub remembers
    if (asked.theme && window.bnpUi.showTheme) { window.bnpUi.showTheme(asked.theme); }
  }
  document.addEventListener("bnp-ui:theme", function (event) {
    if (!found.preferences) { return; }
    found.preferences.theme = event.detail;
    remember();
    keep("localStorage", PENDING, event.detail);
    sendTheme(event.detail);
  });

  function placeHead() {
    if (typeof found.avatar !== "string" || found.avatar.indexOf("<svg") !== 0) { return; }
    Array.prototype.forEach.call(document.querySelectorAll(".appbar-user .avatar"), function (badge) {
      if (badge.querySelector(".avatar-head")) { return; }
      var initials = "";
      Array.prototype.slice.call(badge.childNodes).forEach(function (node) {
        if (node.nodeType === 3) { initials += node.nodeValue; badge.removeChild(node); }
      });
      var head = el("img", "avatar-head");
      head.alt = ""; head.src = "data:image/svg+xml," + encodeURIComponent(found.avatar);
      badge.insertBefore(el("span", "sr-only", initials.trim()), badge.firstChild);
      badge.insertBefore(head, badge.firstChild);
      badge.classList.add("avatar-drawn");
    });
  }

  function person() {
    var account = document.querySelector(".user-menu > summary");
    return address + " " + (account ? account.getAttribute("aria-label") || "" : "");
  }
  function remember(at) {
    var before = {};
    try { before = JSON.parse(kept("sessionStorage", KEY) || "{}"); } catch (e) { before = {}; }
    keep("sessionStorage", KEY, JSON.stringify({who: person(), at: at || before.at || 0, found: found}));
  }
  function draw() { placePreferences(); placeHelp(); placeHead(); showNews(); }
  function start() {
    var meta = document.querySelector('meta[name="bnp-ui-hub"]'), before = {};
    if (!meta || !meta.content || !window.fetch || window.top !== window || typeof HTMLDialogElement === "undefined") { return; }
    address = meta.content;
    try { before = JSON.parse(kept("sessionStorage", KEY) || "{}"); } catch (e) { before = {}; }
    if (before.who === person() && before.found && Date.now() - before.at < EVERY && !meta.hasAttribute("data-fresh")) { found = before.found; draw(); return; }
    window.fetch(address, {credentials: "same-origin", cache: "no-store", headers: {Accept: "application/json"}}).then(function (response) {
      return response.ok ? response.json() : null;
    }).then(function (answer) {
      if (!answer || typeof answer !== "object") { return; }
      found = answer;
      remember(Date.now());
      draw();
    }).catch(function () { /* away: asked again on the next page */ });
  }
  if (document.readyState === "loading") { document.addEventListener("DOMContentLoaded", start); } else { start(); }
}());

/* Snow on demand (0.19.0, 04/12/2026, door 4 of the advent calendar of the IA Factory): the word "neige" or "snow",
   typed anywhere but in a field one writes in (text input, textarea, select, contenteditable) and without Ctrl, Alt or Cmd, lets snow fall
   for ten seconds over the page, then it stops by itself; typed again, the ten seconds start over. From 4 to 24
   December only (the day of the computer); the rest of the year the word does nothing, unless the tab is armed to try
   it: ?neige=1 on a page lets it fall at once and arms the tab (sessionStorage "bnp-ui-neige", gone with the tab), and
   <html data-neige-apercu>, set by the application for its tech admin, arms the page. A canvas above the
   page (pointer-events none, aria-hidden), removed at the end; since 0.21.0 in the top layer (popover), so above an open
   window (dialog) and a full screen too, and a checkbox, a radio or a button left with the focus does not stop the word. The flakes read --snow-flake and --snow-edge. Nothing
   moves with prefers-reduced-motion. No sound, no request, nothing kept but the armed tab. bnpUi.snow() lets it fall
   from a script, on the same days. */
(function () {
  "use strict";
  var WORDS = ["neige", "snow"], SECONDS = 10, FADE = 1.5, ARMED = "bnp-ui-neige";
  var NOT_TYPED = /^(checkbox|radio|button|submit|reset|image|range|color|file)$/;
  var asked = false, typed = "", typedAt = 0, canvas = null, until = 0, flakes = [], frame = 0, last = "", day = new Date().toDateString();

  function open(date) { return date.getMonth() === 11 && date.getDate() >= 4 && date.getDate() <= 24; }
  function armed() {
    if (asked || document.documentElement.hasAttribute("data-neige-apercu")) { return true; }
    try { return window.sessionStorage.getItem(ARMED) === "1"; } catch (e) { return false; }
  }
  function still() { return !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches); }
  function inField(el) {
    for (; el && el.nodeType === 1; el = el.parentNode) {
      var tag = el.tagName;
      if (tag === "INPUT" && NOT_TYPED.test(el.type)) { continue; }
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || el.isContentEditable) { return true; }
    }
    return false;
  }
  function token(name) { return window.getComputedStyle(document.documentElement).getPropertyValue(name).trim(); }
  function flake(width, height, anywhere) {
    var r = 2 + Math.random() * 4;
    return {x: Math.random() * width, y: anywhere ? Math.random() * height : -r * 2 - Math.random() * 40, r: r,
      fall: 30 + r * 18 + Math.random() * 25, sway: 10 + Math.random() * 25, phase: Math.random() * 6.3, speed: .6 + Math.random()};
  }
  function size() {
    var ratio = window.devicePixelRatio || 1;
    canvas.width = Math.round(window.innerWidth * ratio);
    canvas.height = Math.round(window.innerHeight * ratio);
    canvas.getContext("2d").setTransform(ratio, 0, 0, ratio, 0, 0);
  }
  function raise() {  // above the windows and the full screen opened since
    if (typeof canvas.showPopover !== "function") { return; }  // an older browser: above the page only
    try {
      if (canvas.matches(":popover-open")) { canvas.hidePopover(); }
      canvas.showPopover();
    } catch (e) { /* above the page only */ }
  }
  function stop() {
    window.cancelAnimationFrame(frame);
    document.removeEventListener("fullscreenchange", raise);
    window.removeEventListener("resize", size);
    if (canvas && canvas.parentNode) { canvas.parentNode.removeChild(canvas); }
    canvas = null; flakes = []; frame = 0;
  }
  function draw(now) {
    if (!canvas) { return; }
    var width = window.innerWidth, height = window.innerHeight, left = (until - now) / 1000;
    if (left <= 0) { stop(); return; }
    var step = Math.min((now - last) / 1000, .05), ctx = canvas.getContext("2d");
    last = now;
    var wanted = Math.round(width * height / 9000);
    while (left > FADE && flakes.length < wanted) { flakes.push(flake(width, height, false)); }
    ctx.clearRect(0, 0, width, height);
    ctx.globalAlpha = Math.min(1, left / FADE);
    ctx.fillStyle = token("--snow-flake");
    ctx.strokeStyle = token("--snow-edge");
    ctx.lineWidth = 1;
    for (var i = flakes.length - 1; i >= 0; i--) {
      var f = flakes[i];
      f.y += f.fall * step;
      f.phase += f.speed * step;
      if (f.y - f.r > height) { flakes.splice(i, 1); continue; }
      ctx.beginPath();
      ctx.arc(f.x + Math.sin(f.phase) * f.sway, f.y, f.r, 0, 6.2832);
      ctx.fill();
      ctx.stroke();
    }
    frame = window.requestAnimationFrame(draw);
  }
  function snow() {
    if (!(open(new Date()) || armed()) || still() || !document.body) { return; }
    until = window.performance.now() + SECONDS * 1000;
    if (canvas) { raise(); return; }
    canvas = document.createElement("canvas");
    canvas.className = "snow-on-demand";
    canvas.setAttribute("aria-hidden", "true");
    canvas.setAttribute("popover", "manual");
    canvas.style.cssText = "display:block;position:fixed;inset:0;width:100%;height:100%;max-width:none;max-height:none;margin:0;padding:0;"
      + "border:0;background:none;overflow:hidden;pointer-events:none;z-index:2147483000";
    document.body.appendChild(canvas);
    raise();
    document.addEventListener("fullscreenchange", raise);
    size();
    window.addEventListener("resize", size);
    for (var i = Math.round(window.innerWidth * window.innerHeight / 18000); i > 0; i--) {
      flakes.push(flake(window.innerWidth, window.innerHeight, true));
    }
    last = window.performance.now();
    frame = window.requestAnimationFrame(draw);
  }
  document.addEventListener("keydown", function (event) {
    if (event.ctrlKey || event.metaKey || event.altKey || event.isComposing || inField(event.target)) { return; }
    var key = event.key || "";
    if (key.length !== 1) { return; }
    var now = Date.now();
    if (now - typedAt > 1500) { typed = ""; }
    typedAt = now;
    typed = (typed + key.toLowerCase()).slice(-8);
    for (var i = 0; i < WORDS.length; i++) {
      if (typed.slice(-WORDS[i].length) === WORDS[i]) { typed = ""; snow(); return; }
    }
  });
  if (/[?&]neige=1(?:&|#|$)/.test(window.location.search)) {  // try it before the day: at once, and armed for the tab
    asked = true;
    try { window.sessionStorage.setItem(ARMED, "1"); } catch (e) { /* a private window: this page only */ }
    if (document.readyState === "loading") { document.addEventListener("DOMContentLoaded", snow); } else { snow(); }
  }
  window.bnpUi = window.bnpUi || {};
  window.bnpUi.snow = snow;
}());

/* Writing to the team from a Mac (0.20.0, the kit owner, 30/11/2026: on the Mac of the bank a mailto link opens Mail,
   not Outlook, and the default application cannot be changed there). On a Mac, a click on a mailto link opens a window
   of the kit instead, "Please write to <address>" with a Copy button; elsewhere the link opens the mail as before.
   Ctrl, Cmd or Shift + click: the browser does as usual. In French when <html lang="fr">. */
(function () {
  "use strict";
  var MAC = /Mac/i.test((navigator.userAgentData && navigator.userAgentData.platform) || navigator.platform || navigator.userAgent);
  var WORDS = {
    fr: { title: "Contacter l'équipe", text: "Merci d'écrire à", copy: "Copier", copied: "Copié", close: "Fermer" },
    en: { title: "Contact the team", text: "Please write to", copy: "Copy", copied: "Copied", close: "Close" }
  };
  var mailBox = null;
  function box() {
    if (mailBox) { return mailBox; }
    mailBox = document.createElement("dialog");
    mailBox.className = "modal";
    mailBox.id = "kit-mail";
    mailBox.setAttribute("aria-labelledby", "kit-mail-title");
    mailBox.innerHTML = '<div class="drawer-head"><h2 id="kit-mail-title"></h2>' +
      '<button type="button" class="btn btn-ghost" data-dialog-close data-kit-mail-close></button></div>' +
      '<div class="drawer-body stack-form"><p data-kit-mail-text></p>' +
      '<input class="input" type="text" readonly spellcheck="false" aria-labelledby="kit-mail-title" data-kit-mail-address>' +
      '<div class="form-actions"><button type="button" class="btn" data-kit-mail-copy></button></div></div>';
    document.body.appendChild(mailBox);
    mailBox.querySelector("[data-kit-mail-copy]").addEventListener("click", function () {
      var button = this, field = mailBox.querySelector("[data-kit-mail-address]");
      function done() {
        var before = button.textContent;
        button.textContent = button.getAttribute("data-copied") || before;
        setTimeout(function () { button.textContent = before; }, 2000);
      }
      function byHand() {  // the clipboard of the browser exists in HTTPS only: the text selected, then copy
        field.focus();
        field.select();
        try { if (document.execCommand("copy")) { done(); } } catch (e) { /* the text stays selected: Cmd+C */ }
      }
      if (navigator.clipboard && window.isSecureContext) { navigator.clipboard.writeText(field.value).then(done, byHand); } else { byHand(); }
    });
    return mailBox;
  }
  document.addEventListener("click", function (event) {
    var link = event.target && event.target.closest ? event.target.closest("a[href^='mailto:']") : null;
    if (!MAC || !link || event.ctrlKey || event.metaKey || event.shiftKey || typeof HTMLDialogElement === "undefined") { return; }
    event.preventDefault();
    var words = WORDS[/^fr/i.test(document.documentElement.lang || "") ? "fr" : "en"];
    var address = decodeURIComponent(link.getAttribute("href").slice(7).split("?")[0]);
    var dialog = box(), copy = dialog.querySelector("[data-kit-mail-copy]");
    dialog.querySelector("#kit-mail-title").textContent = words.title;
    dialog.querySelector("[data-kit-mail-close]").textContent = words.close;
    dialog.querySelector("[data-kit-mail-text]").textContent = words.text + " " + address;
    dialog.querySelector("[data-kit-mail-address]").value = address;
    copy.textContent = words.copy;
    copy.setAttribute("data-copied", words.copied);
    var menu = link.closest("details[open]");
    if (menu) { menu.open = false; }
    if (!dialog.open) { dialog.showModal(); }
  });
}());
