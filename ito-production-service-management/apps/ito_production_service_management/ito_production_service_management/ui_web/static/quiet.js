/* Every page comes whole, not in pieces (as in GovCo, where a page flickered with overlapping text): before the kit has
   arranged it (the entries of the menu that go into More, the columns hidden by default), nothing is drawn, and the
   browser keeps the page before on the screen. app.js shows it once that is done; three seconds at most, whatever
   happens. Loaded in the head, before the page is read; without scripts, the page is drawn as it comes.

   The wheel (05/11/2026, drawn by app.css, only after a moment, so that a quick page shows none): from the moment a page
   is left, over the page before, until the next one is read. A link that downloads a file leaves no page: no wheel. */
(function () {
  "use strict";
  var root = document.documentElement;
  var FILE = /\.xlsx$|\/download\/|\/export$/;
  var noPage = false, giveUp = 0;

  function wheel(on) {
    root.classList.toggle("psm-loading", on);
    if (on) { root.setAttribute("aria-busy", "true"); } else { root.removeAttribute("aria-busy"); }
    clearTimeout(giveUp);
    if (on) { giveUp = setTimeout(function () { wheel(false); }, 60000); }  // the person stopped the browser: no event says so
  }

  root.classList.add("psm-quiet");
  setTimeout(function () { root.classList.remove("psm-quiet"); }, 3000);
  wheel(true);
  window.addEventListener("pageshow", function () { wheel(false); });  // read, or back from the cache of the browser
  document.addEventListener("click", function (event) {
    var link = event.target.closest ? event.target.closest("a[href]") : null;
    noPage = !!link && (link.hasAttribute("download") || link.target === "_blank" || !/^https?:$/.test(link.protocol) || FILE.test(link.pathname));
    if (noPage) { setTimeout(function () { noPage = false; }, 1000); }
  }, true);
  window.addEventListener("beforeunload", function () { if (!noPage) { wheel(true); } });
})();
