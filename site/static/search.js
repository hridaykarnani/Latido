/* Latido search: finds an indicator anywhere on the site by name, in either language, ignoring case and accents,
   with a few synonyms (desempleo finds desocupación, dólar finds tipo de cambio), and goes to the chart, panel, table
   or tile that shows it. The index is the JSON in #search-index (chilelatido/site/search.py); names are inserted with
   textContent only. Press "/" to search from anywhere. */
(function () {
  "use strict";
  var data = document.getElementById("search-index");
  var boxes = document.querySelectorAll(".site-search");
  if (!data || !boxes.length) return;
  var items;
  try { items = JSON.parse(data.textContent); } catch (err) { return; }

  function fold(s) {
    return String(s || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  }
  function words(s) { return fold(s).split(/[^a-z0-9]+/).filter(Boolean); }

  // Other words for the same thing, both ways where it helps. Keys and values are folded.
  var SYN = {
    desempleo: ["desocupacion", "desocupados", "unemployment"], paro: ["desocupacion"],
    unemployment: ["desocupacion", "desempleo"], cesantia: ["seguro de cesantia", "solicitudes"],
    inflacion: ["ipc", "precios", "inflation"], inflation: ["ipc", "inflacion", "cpi"], cpi: ["ipc"], ipc: ["cpi"],
    precios: ["ipc", "prices"], prices: ["precios", "ipc"],
    pib: ["gdp", "producto"], gdp: ["pib"], crecimiento: ["pib", "imacec", "growth"], growth: ["pib", "crecimiento"],
    actividad: ["imacec", "pib"], dolar: ["usd", "tipo de cambio", "dollar", "peso"], dollar: ["dolar", "usd"],
    peso: ["dolar", "tipo de cambio"], cambio: ["tipo de cambio", "dolar"],
    tasa: ["tpm", "tasas", "rate"], tasas: ["tpm", "tasa", "rates"], interes: ["tpm", "tasa", "tasas"],
    rate: ["tasa", "tpm"], rates: ["tasas", "tpm"], tpm: ["politica monetaria", "tasa de politica"],
    sueldos: ["remuneraciones", "salarios"], salarios: ["remuneraciones", "wages"], wages: ["remuneraciones", "salarios"],
    empleo: ["ocupacion", "ocupados", "jobs"], trabajo: ["empleo", "ocupacion", "laboral"], jobs: ["empleo", "ocupados"],
    bolsa: ["ipsa", "acciones"], acciones: ["ipsa"], stocks: ["ipsa"],
    cobre: ["copper"], copper: ["cobre"], litio: ["lithium"], lithium: ["litio"], petroleo: ["wti", "oil"], oil: ["wti"],
    vivienda: ["casas", "housing", "viviendas"], casas: ["vivienda"], housing: ["vivienda"], hogares: ["households"],
    exportaciones: ["exports"], importaciones: ["imports"], comercio: ["trade", "exportaciones"],
    deuda: ["debt"], prestamos: ["colocaciones", "credito"], credito: ["colocaciones", "credit"], loans: ["colocaciones"],
    productividad: ["productivity"], confianza: ["imce", "ipec", "confidence"], expectativas: ["eee", "eof", "esperada"],
    fiscal: ["gobierno central", "deuda bruta"], impuestos: ["tributarios"], taxes: ["tributarios"],
    informalidad: ["informal"], migrantes: ["migracion"], construccion: ["imacon", "permisos", "construction"],
    cds: ["embig", "riesgo soberano", "sovereign"], embi: ["embig"], spread: ["embig", "spread"],
    riesgo: ["riesgo soberano", "embig"], soberano: ["embig", "soberanos"], sovereign: ["embig"],
    fci: ["condiciones financieras", "financial conditions"], icf: ["condiciones financieras"],
    condiciones: ["condiciones financieras"], conditions: ["financial conditions"],
    taylor: ["reglas de politica", "policy rules"], regla: ["reglas de politica"], neutral: ["tpm neutral", "reglas de politica"],
    sorpresa: ["sorpresas"], surprise: ["surprises"], shock: ["sorpresas", "surprises"],
    reajuste: ["reajustar por ipc"], reajustar: ["reajustar por ipc"], arriendo: ["reajustar por ipc"],
    calculadora: ["calculadora de ipc"], calculator: ["calculator"], rent: ["update for inflation"],
    simulador: ["simulador de deuda"], simulator: ["debt simulator"], ancla: ["simulador de deuda", "ancla"],
    region: ["regiones", "por region"], regional: ["regiones", "por region"], regions: ["by region"],
    santiago: ["metropolitana"]
  };
  var KIND_ORDER = "cprsgt";
  var KIND_BONUS = { p: 3, c: 2.5, t: 2.5, s: 2, r: 1.5, g: 1 };

  var index = items.map(function (it) {
    return {
      it: it,
      es: words(it[3]), en: words(it[4]), where: words(it[5] + " " + it[6]),
      extra: words((it[7] || "") + " " + (it[8] || "")),
      fullEs: fold(it[3] + " " + (it[7] || "")), fullEn: fold(it[4] + " " + (it[8] || ""))
    };
  });

  // How well one query word matches a list of words: 3 exact, 2 start of a word, 1 inside a word (4+ letters).
  function matchWord(q, list) {
    var best = 0;
    for (var i = 0; i < list.length && best < 3; i++) {
      var w = list[i];
      if (w === q) best = 3;
      else if (w.indexOf(q) === 0) best = Math.max(best, 2);
      else if (q.length >= 4 && w.indexOf(q) > 0) best = Math.max(best, 1);
    }
    return best;
  }
  function scoreEntry(e, query, lang) {
    var own = lang === "en" ? e.en : e.es, other = lang === "en" ? e.es : e.en;
    var total = 0;
    for (var i = 0; i < query.length; i++) {
      var q = query[i], best = 0;
      var options = [q].concat(SYN[q] || []);
      for (var j = 0; j < options.length; j++) {
        var o = options[j], weight = j === 0 ? 1 : 0.95, s = 0;
        if (o.indexOf(" ") >= 0) {
          if (e.fullEs.indexOf(o) >= 0 || e.fullEn.indexOf(o) >= 0) s = 6;
        } else {
          s = Math.max(matchWord(o, own) * 3, matchWord(o, other) * 2, matchWord(o, e.extra) * 1.2,
                       matchWord(o, e.where) * 0.8);
        }
        best = Math.max(best, s * weight);
      }
      if (best === 0) return 0; // every word has to match somewhere
      total += best;
    }
    var title = lang === "en" ? e.it[4] : e.it[3];
    // The front page repeats charts and rows that the section pages show in full: prefer the section page's.
    var repeat = e.it[1] === "" && "cpr".indexOf(e.it[0]) >= 0 ? 1.5 : 0;
    return total + (KIND_BONUS[e.it[0]] || 0) - repeat - Math.min(title.length, 120) / 60;
  }
  function search(text, lang) {
    var query = words(text);
    if (!query.length) return [];
    var hits = [];
    for (var i = 0; i < index.length; i++) {
      var s = scoreEntry(index[i], query, lang);
      if (s > 0) hits.push({ e: index[i], s: s });
    }
    hits.sort(function (a, b) { return b.s - a.s; });
    // One result per place: a panel and its only chart, or a row repeated in two tables, show once.
    var seen = {}, out = [];
    for (var k = 0; k < hits.length && out.length < 8; k++) {
      var it = hits[k].e.it, title = lang === "en" ? it[4] : it[3];
      // A table row that appears on two pages is one result (the better-placed one comes first).
      var key = it[0] === "r" ? "r|" + title : it[1] + "|" + it[2] + "|" + title;
      if (seen[key]) continue;
      seen[key] = true;
      out.push(it);
    }
    return out;
  }

  function anchor(it, lang) {
    if (!it[2]) return "";
    if (it[0] === "c") return "#" + lang + "-" + it[2];
    return "#" + (lang === "en" ? "en-" : "") + it[2];
  }
  function link(it, lang, box) {
    var root = box.getAttribute("data-root") || "", dirIndex = box.getAttribute("data-dir-index") || "";
    var path = root + (it[1] ? it[1] + "/" : "");
    if (dirIndex) path += dirIndex;
    else if (!path) path = "./";
    return path + (lang === "en" ? "?lang=en" : "") + anchor(it, lang);
  }

  function setup(box) {
    var lang = box.getAttribute("data-lang") === "en" ? "en" : "es";
    var input = box.querySelector(".search-input");
    var list = box.querySelector(".search-results");
    var status = box.querySelector("[role=status]");
    var toggle = box.querySelector(".search-toggle");
    var kinds = (box.getAttribute("data-kinds") || "").split("|");
    box.hidden = false;

    function close() {
      list.hidden = true;
      list.textContent = "";
      input.setAttribute("aria-expanded", "false");
    }
    function closeAll() {
      close();
      box.classList.remove("open");
      toggle.setAttribute("aria-expanded", "false");
    }
    function render() {
      var results = search(input.value, lang);
      list.textContent = "";
      if (!words(input.value).length) { close(); status.textContent = ""; return; }
      if (!results.length) {
        var none = document.createElement("li");
        none.className = "sr-none";
        none.textContent = box.getAttribute("data-none") || "";
        list.appendChild(none);
      }
      results.forEach(function (it) {
        var li = document.createElement("li");
        var a = document.createElement("a");
        a.href = link(it, lang, box);
        var title = document.createElement("span");
        title.className = "sr-title";
        title.textContent = lang === "en" ? it[4] : it[3];
        var where = document.createElement("span");
        where.className = "sr-where";
        var kind = kinds[KIND_ORDER.indexOf(it[0])] || "";
        var place = lang === "en" ? it[6] : it[5];
        // The kind of result, then where it sits ("Gráfico   Mercados › Peso y cobre"), set apart by space, not a symbol.
        var kindLabel = document.createElement("span");
        kindLabel.className = "sr-kind";
        kindLabel.textContent = kind;
        where.appendChild(kindLabel);
        if (place) where.appendChild(document.createTextNode(place));
        a.appendChild(title);
        a.appendChild(where);
        a.addEventListener("click", function () { closeAll(); });
        li.appendChild(a);
        list.appendChild(li);
      });
      list.hidden = false;
      input.setAttribute("aria-expanded", "true");
      status.textContent = (box.getAttribute("data-found") || "{n}").replace("{n}", String(results.length));
    }
    function links() { return list.querySelectorAll("a"); }
    input.addEventListener("input", render);
    input.addEventListener("focus", function () { if (input.value) render(); });
    input.addEventListener("keydown", function (ev) {
      var all = links();
      if (ev.key === "ArrowDown" && all.length) { all[0].focus(); ev.preventDefault(); }
      else if (ev.key === "Enter" && all.length) { ev.preventDefault(); all[0].click(); }
      else if (ev.key === "Escape") { input.value = ""; closeAll(); input.blur(); }
    });
    list.addEventListener("keydown", function (ev) {
      var all = Array.prototype.slice.call(links());
      var i = all.indexOf(document.activeElement);
      if (ev.key === "ArrowDown") { if (i < all.length - 1) all[i + 1].focus(); ev.preventDefault(); }
      else if (ev.key === "ArrowUp") { if (i > 0) all[i - 1].focus(); else input.focus(); ev.preventDefault(); }
      else if (ev.key === "Escape") { input.focus(); close(); }
    });
    toggle.addEventListener("click", function () {
      var open = !box.classList.contains("open");
      box.classList.toggle("open", open);
      toggle.setAttribute("aria-expanded", open ? "true" : "false");
      if (open) input.focus(); else close();
    });
    document.addEventListener("click", function (ev) { if (!box.contains(ev.target)) closeAll(); });
    box.openSearch = function () {
      if (getComputedStyle(toggle).display !== "none") {
        box.classList.add("open");
        toggle.setAttribute("aria-expanded", "true");
      }
      input.focus();
      input.select();
    };
  }
  for (var b = 0; b < boxes.length; b++) setup(boxes[b]);

  // "/" opens the search of the language shown, unless the reader is typing somewhere.
  document.addEventListener("keydown", function (ev) {
    if (ev.key !== "/" || ev.ctrlKey || ev.metaKey || ev.altKey) return;
    var t = ev.target;
    if (t && (t.isContentEditable || /^(input|textarea|select)$/i.test(t.tagName))) return;
    var box = document.querySelector(".lang-version:not([hidden]) .site-search");
    if (box && box.openSearch) { ev.preventDefault(); box.openSearch(); }
  });
})();
