/* What ITO Production Service Management alone does in the page, on the model of GovCo. The windows, the confirmations, the file button, the
   bar of filters and the data grid are the kit UI's (theme.js); the pages work without either.

   The file is a list of features, each declared by ito_production_service_management.feature(name, function) and run once the page is
   read, in its own try/catch: one that breaks is written in the console under its name, the others run, and the page
   is shown whatever happens (quiet.js hid it until then). The shared helpers come first. */

window.ito_production_service_management = (function () {
  "use strict";
  var features = [];
  var resizers = [], resizing = false;

  /* Every function given here runs on the next frame after a resize, all of them at once: no reading of the page
     between two writes (the text boxes, the boards and the presentation each measured and wrote on their own). */
  function onResize(fn) { resizers.push(fn); }
  window.addEventListener("resize", function () {
    if (resizing) { return; }
    resizing = true;
    window.requestAnimationFrame(function () {
      resizing = false;
      resizers.forEach(function (fn) { try { fn(); } catch (e) { console.error("ito_production_service_management resize", e); } });
    });
  });

  /* A window (dialog) filled with a fragment of the server, then opened. An answer that is not the fragment (the
     sign-in expired, a refusal, a failure) is said in the window rather than swallowed or turned into a reload. */
  function fill(win, url) {
    return fetch(url, { credentials: "same-origin", headers: { "HX-Request": "true" } })
      .then(function (answer) {
        var kind = answer.headers.get("content-type") || "";
        if (!answer.ok || kind.indexOf("text/html") !== 0) { throw new Error(String(answer.status)); }
        return answer.text();
      })
      .then(function (html) { win.innerHTML = html; return true; }, function (error) {
        if (error && error.name === "AbortError") { return false; }
        var why = error && error.message === "401" ? "Your sign-in has expired" : "This window could not be opened (" +
          (error && error.message ? error.message : "error") + ")";
        win.innerHTML = '<div class="drawer-head"><h2>Not available</h2>' +
          '<button type="button" class="btn btn-ghost" data-dialog-close>Close</button></div>' +
          '<div class="drawer-body"><div class="alert alert-danger">' + why + ": reload the page and try again.</div></div>";
        return false;
      })
      .then(function (shown) {
        if (!win.open) { win.showModal(); }
        return shown;
      });
  }

  function feature(name, fn) { features.push({ name: name, run: fn }); }

  /* Everything, once the page is read, after the kit's own start (theme.js registers it first); then the page is
     shown (quiet.js), three seconds at the latest whatever one feature did. */
  function run() {
    try {
      features.forEach(function (one) {
        try { one.run(); } catch (e) { console.error("ito_production_service_management " + one.name, e); }
      });
    } finally {
      window.requestAnimationFrame(function () { document.documentElement.classList.remove("psm-quiet"); });
    }
  }
  if (document.readyState === "loading") { document.addEventListener("DOMContentLoaded", run); } else { window.setTimeout(run, 0); }

  return { feature: feature, onResize: onResize, fill: fill };
})();

/* Text boxes grow with what they hold: a comment is never hidden behind a scroll bar (25/09/2026). */
ito_production_service_management.feature("textareas", function () {
  function fit(t) { t.style.overflow = "hidden"; t.style.height = "auto"; t.style.height = (t.scrollHeight + 2) + "px"; }
  function fitAll(scope) {
    Array.prototype.forEach.call((scope || document).querySelectorAll("textarea"), function (t) { if (t.offsetParent) { fit(t); } });
  }
  document.addEventListener("input", function (e) { if (e.target.tagName === "TEXTAREA") { fit(e.target); } });
  // a text box inside a closed <details> is measured when it opens; only the ones in that <details>
  document.addEventListener("toggle", function (e) {
    if (e.target.tagName === "DETAILS" && e.target.open && e.target.querySelector("textarea")) { fitAll(e.target); }
  }, true);
  ito_production_service_management.onResize(function () { fitAll(); });
  fitAll();
});

/* A window over its list in a frame (GovCo, 14/10/2026: the list behind changed as the page was loaded again):
   [data-frame-edit] loads it in dialog#frame-edit (base.html), the list behind untouched; saved, the screen is read
   again where it was. A link keeps its address for a new tab. Closed by Escape or the veil, the frame is emptied: the
   form of before does not show again at the next opening. */
ito_production_service_management.feature("frames", function () {
  var editing = document.getElementById("frame-edit");
  function blank() {
    var frame = editing && editing.querySelector("iframe");
    if (frame) { frame.src = "about:blank"; }
  }
  if (editing) { editing.addEventListener("close", blank); }
  document.addEventListener("click", function (event) {
    var button = event.target.closest("[data-frame-edit]");
    if (!button || !editing || event.ctrlKey || event.metaKey || event.shiftKey) { return; }
    event.preventDefault();
    editing.querySelector("iframe").src = button.getAttribute("data-frame-edit");
    editing.showModal();
  });
  window.addEventListener("message", function (event) {
    if (event.origin !== window.location.origin || !event.data || typeof event.data.hcmFrame === "undefined") { return; }
    if (!editing || !editing.open) { return; }
    editing.close();
    blank();
    if (event.data.changed) { window.location.reload(); }
  });
  /* Inside the frame: the window closed (Close, Escape) only puts its address back (kit), the page does not move;
     the screen around it is told, which closes the frame */
  var own = window.parent !== window && document.querySelector("dialog[data-close-url$='/embedded']");
  if (own) {
    var tell = function () { window.parent.postMessage({ hcmFrame: "closed" }, window.location.origin); };
    // the click that closes it (Close, the veil) and Escape; its "close" event is not seen inside a frame
    own.addEventListener("click", function (event) {
      if (event.target === own || event.target.closest("[data-dialog-close]")) { tell(); }
    });
    own.addEventListener("cancel", tell);
  }
  /* Inside the frame: the window is done (saved), the screen around it is told and reads itself again */
  var done = document.querySelector("[data-frame-done]");
  if (done && window.parent !== window) {
    window.parent.postMessage({ hcmFrame: "done", changed: done.hasAttribute("data-changed") }, window.location.origin);
  }
});

/* The number of lines a grid shows, beside its Clear filters (GovCo, 15/10/2026): "12 items", or "3/12 items" once
   filtered. */
ito_production_service_management.feature("grid-count", function () {
  function count(table, badge) {
    var rows = table.querySelectorAll("tbody tr[data-datagrid-row]");
    var heads = table.querySelectorAll("tbody tr.datagrid-group-row:not([hidden])");
    var shown = 0;
    if (heads.length) {
      Array.prototype.forEach.call(heads, function (head) {
        var said = head.querySelector(".datagrid-group-count");
        shown += parseInt(said ? said.textContent : "0", 10) || 0;
      });
    } else {
      Array.prototype.forEach.call(rows, function (row) { if (!row.hidden) { shown += 1; } });
    }
    var total = rows.length, unit = total === 1 ? " item" : " items";
    badge.textContent = shown === total ? total + unit : shown + "/" + total + unit;
    badge.classList.toggle("grid-count-filtered", shown !== total);
  }
  function bind(table) {
    var clear = document.querySelector('[data-datagrid-clear="' + table.id + '"]');
    var bar = clear && clear.closest(".datagrid-bar");
    if (!bar || !table.tBodies[0]) { return; }
    var badge = document.createElement("span");
    badge.className = "badge badge-neutral grid-count";
    badge.setAttribute("aria-live", "polite");
    clear.insertAdjacentElement("afterend", badge);
    var waiting = false;
    function later() {
      if (waiting) { return; }
      waiting = true;
      window.requestAnimationFrame(function () { waiting = false; count(table, badge); });
    }
    new MutationObserver(later).observe(table.tBodies[0], { childList: true, subtree: true, characterData: true,
                                                            attributes: true, attributeFilter: ["hidden"] });
    count(table, badge);
  }
  document.querySelectorAll("table[data-datagrid][id]").forEach(bind);
});

/* A window filled on the click (GovCo, 15/10/2026): [data-window=id] names the <dialog>, [data-window-url] the fragment
   that fills it: a window per line would make a long grid weigh megabytes. */
ito_production_service_management.feature("windows", function () {
  document.addEventListener("click", function (event) {
    var opener = event.target.closest ? event.target.closest("[data-window][data-window-url]") : null;
    if (!opener) { return; }
    var win = document.getElementById(opener.getAttribute("data-window"));
    if (!win || typeof win.showModal !== "function") { return; }
    event.preventDefault();
    opener.setAttribute("aria-busy", "true");
    ito_production_service_management.fill(win, opener.getAttribute("data-window-url")).then(function () { opener.removeAttribute("aria-busy"); });
  });
});

/* A form sent twice by a double click on Save was saved twice (15/10/2026; with the value seen at the drawing of the
   screen, the second send was refused as "changed meanwhile"): its submit buttons are disabled once it is sent, unless
   something stopped the send (the confirmation of the kit, a field refused), and enabled again when the page comes
   back from the cache of the browser. */
ito_production_service_management.feature("submit-once", function () {
  function buttons(form) {
    return form.querySelectorAll('button:not([type]), button[type="submit"], input[type="submit"]');
  }
  document.addEventListener("submit", function (event) {
    var form = event.target;
    if (!form || form.tagName !== "FORM" || form.hasAttribute("data-submit-again")) { return; }
    setTimeout(function () {  // after the browser took the fields, the button pressed included
      if (event.defaultPrevented) { return; }
      buttons(form).forEach(function (button) { button.disabled = true; button.setAttribute("data-sent", ""); });
    }, 0);
  });
  window.addEventListener("pageshow", function () {
    document.querySelectorAll("[data-sent]").forEach(function (button) { button.disabled = false; button.removeAttribute("data-sent"); });
  });
});

/* Lot 3, Contracts and Budget (as on HC Monitoring): a level of a table in cascade (table[data-tree]) folds and
   unfolds the rows under it, by its chevron or a click on its row; what the reader folded or unfolded stays so in the
   tab, for this screen and this grouping (data-remember). Unfold all and Fold all over the grid. */
ito_production_service_management.feature("trees", function () {
  document.querySelectorAll("table[data-tree]").forEach(function (table) {
    var rows = Array.prototype.slice.call(table.querySelectorAll("tr[data-key]"));
    var byKey = {};
    rows.forEach(function (r) { byKey[r.getAttribute("data-key")] = r; });
    var toggles = Array.prototype.slice.call(table.querySelectorAll("[data-toggle]"));
    var memory = "psm-folds:" + window.location.pathname + ":" + (table.getAttribute("data-remember") || "");
    var kept = {};
    try { kept = JSON.parse(window.sessionStorage.getItem(memory) || "{}") || {}; } catch (e) { kept = {}; }
    function look(button, open) {
      button.setAttribute("aria-expanded", open ? "true" : "false");
      button.textContent = open ? "−" : "+";
      var label = button.getAttribute("aria-label") || "";
      button.setAttribute("aria-label", (open ? "Fold " : "Unfold ") + label.replace(/^(Fold|Unfold) /, ""));
    }
    function arrange() {
      // a row shows when every level above it is unfolded (the rows come after their level)
      var shows = {};
      rows.forEach(function (r) {
        var parent = r.getAttribute("data-parent"), above = parent ? byKey[parent] : null;
        var inner = above && above.querySelector("[data-toggle]");
        var visible = !above || (shows[parent] && (!inner || inner.getAttribute("aria-expanded") === "true"));
        shows[r.getAttribute("data-key")] = visible;
        if (visible) { r.removeAttribute("data-folded"); } else { r.setAttribute("data-folded", ""); }
      });
    }
    function choose(changed, open) {
      changed.forEach(function (t) { look(t, open); kept[t.getAttribute("data-toggle")] = open; });
      try { window.sessionStorage.setItem(memory, JSON.stringify(kept)); } catch (e) { /* not kept */ }
      arrange();
    }
    toggles.forEach(function (button) {
      var key = button.getAttribute("data-toggle");
      look(button, kept[key] === true);
      button.hidden = false;
      button.addEventListener("click", function () { choose([button], button.getAttribute("aria-expanded") !== "true"); });
      var row = button.closest("tr");
      row.classList.add("tree-folding");
      row.addEventListener("click", function (event) {
        if (event.target.closest("a, button, input, select, textarea, label, form")) { return; }
        if (window.getSelection && String(window.getSelection()).length) { return; }  // text being selected
        choose([button], button.getAttribute("aria-expanded") !== "true");
      });
    });
    arrange();
    document.querySelectorAll('[data-unfold-all="' + table.id + '"], [data-fold-all-of="' + table.id + '"]').forEach(function (b) {
      if (!toggles.length) { return; }
      b.hidden = false;
      b.addEventListener("click", function () { choose(toggles, b.hasAttribute("data-unfold-all")); });
    });
  });
});

/* The levels the rows are grouped by: a chip dragged before or after another (or moved by Alt + arrow) reloads the
   page with the levels in their new order (?by=) */
ito_production_service_management.feature("levels", function () {
  var bar = document.querySelector("[data-levels]");
  if (!bar) { return; }
  var chips = Array.prototype.slice.call(bar.querySelectorAll("[data-level]"));
  var dragged = null;
  function names() { return chips.map(function (c) { return c.getAttribute("data-level"); }); }
  function go(order) {
    var url = new URL(window.location.href);
    url.searchParams.set("by", order.join(","));
    window.location.assign(url.toString());
  }
  function clear() { chips.forEach(function (c) { c.classList.remove("tree-dragging", "tree-drop-before", "tree-drop-after"); }); }
  chips.forEach(function (chip) {
    chip.addEventListener("dragstart", function (e) {
      dragged = chip;
      chip.classList.add("tree-dragging");
      e.dataTransfer.effectAllowed = "move";
      try { e.dataTransfer.setData("text/plain", chip.getAttribute("data-level")); } catch (x) { /* some browsers */ }
    });
    chip.addEventListener("dragend", function () { dragged = null; clear(); });
    chip.addEventListener("dragover", function (e) {
      if (!dragged || dragged === chip) { return; }
      e.preventDefault();
      var r = chip.getBoundingClientRect(), before = e.clientX < r.left + r.width / 2;
      chips.forEach(function (c) { if (c !== dragged) { c.classList.remove("tree-drop-before", "tree-drop-after"); } });
      chip.classList.add(before ? "tree-drop-before" : "tree-drop-after");
    });
    chip.addEventListener("drop", function (e) {
      e.preventDefault();
      if (!dragged || dragged === chip) { return; }
      var moved = dragged.getAttribute("data-level");
      var order = names().filter(function (d) { return d !== moved; });
      var at = order.indexOf(chip.getAttribute("data-level")) + (chip.classList.contains("tree-drop-after") ? 1 : 0);
      order.splice(at, 0, moved);
      go(order);
    });
    chip.addEventListener("keydown", function (e) {
      if (!e.altKey || (e.key !== "ArrowLeft" && e.key !== "ArrowRight")) { return; }
      var order = names(), i = order.indexOf(chip.getAttribute("data-level")), j = i + (e.key === "ArrowLeft" ? -1 : 1);
      if (j < 0 || j >= order.length) { return; }
      e.preventDefault();
      order.splice(j, 0, order.splice(i, 1)[0]);
      go(order);
    });
  });
});
