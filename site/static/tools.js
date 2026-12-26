/* Latido calculators (chilelatido.site.tools): reajuste por IPC, UF y UTM. The page carries the numbers once in
   #tool-data and each language version's words in its .tool element (data-text). The arithmetic and the wording mirror
   tools.py, which writes the result for the default inputs into the page, and tests/test_tools.py runs this file with
   node to check that both give the same text. Halves round up (Math.round), on both sides. */
(function () {
  "use strict";
  var MINUS = "\u2212";
  var DAY = 86400000;

  function roundHalfUp(x, d) {
    var s = Math.pow(10, d), r = Math.floor(Math.abs(x) * s + 0.5) / s;
    return x < 0 ? -r : r;
  }
  // 1234567.891 -> "1.234.567,89" (es) or "1,234,567.89" (en), a minus sign for negatives, none for zero.
  function num(x, d, lang) {
    var r = roundHalfUp(x, d);
    var parts = Math.abs(r).toFixed(d).split(".");
    var out = parts[0].replace(/\B(?=(\d{3})+(?!\d))/g, lang === "es" ? "." : ",") +
      (parts.length > 1 ? (lang === "es" ? "," : ".") + parts[1] : "");
    if (/^[0.,]+$/.test(out)) return out;
    return (r < 0 ? MINUS : "") + out;
  }
  function money(x, d, lang) { return "$" + num(x, d, lang); }
  function decimals(x) { return Math.abs(x - Math.round(x)) < 1e-9 ? 0 : 2; }
  // An amount of UF or UTM: whole, or with up to two decimals and no trailing zeros ("2,5").
  function units(x, lang) {
    var d = decimals(x), s = num(x, d, lang);
    return d ? s.replace(/0+$/, "").replace(/[.,]$/, "") : s;
  }

  // What the reader typed: "100.000", "100.000,50", "10,5", "$ 1.000.000" in Spanish, "100,000.50" or "10.5" in English.
  // Anything else gives null.
  // The language's decimal mark makes the other one group thousands. With only the grouping mark, groups of three
  // digits are thousands ("100.000") and anything else is a decimal ("10.5").
  function parseAmount(text, lang) {
    var s = String(text === undefined || text === null ? "" : text).replace(/[\s\u00a0$]/g, "").replace(/(UF|UTM)$/i, "");
    if (!s) return null;
    var dec = lang === "es" ? "," : ".", grp = lang === "es" ? "." : ",";
    if (s.indexOf(dec) >= 0) {
      s = s.split(grp).join("");
      if (s.indexOf(dec) !== s.lastIndexOf(dec)) return null;
      s = s.replace(dec, ".");
    } else if (s.indexOf(grp) >= 0) {
      var thousands = grp === "." ? /^\d{1,3}(\.\d{3})+$/ : /^\d{1,3}(,\d{3})+$/;
      if (thousands.test(s)) s = s.split(grp).join("");
      else if (s.indexOf(grp) === s.lastIndexOf(grp)) s = s.replace(grp, ".");
      else return null;
    }
    if (!/^\d+(\.\d+)?$/.test(s)) return null;
    return parseFloat(s);
  }

  function monthIndex(series, year, month) {
    var p = series.start.split("-"), i = (year - +p[0]) * 12 + (month - +p[1]);
    return i >= 0 && i < series.v.length ? i : null;
  }
  function monthValue(series, year, month) {
    var i = monthIndex(series, year, month);
    return i === null ? null : series.v[i];
  }
  // The CPI's change from an earlier month to a later one, %: INE's published figure over one month or 12 months,
  // else the ratio of the indices, rounded to one decimal.
  function cpiChange(cpi, early, late) {
    var i = monthIndex(cpi, early[0], early[1]), j = monthIndex(cpi, late[0], late[1]);
    if (i === null || j === null) return null;
    var official = j - i === 1 ? cpi.m : j - i === 12 ? cpi.y : null;
    if (official && official[j] !== null && official[j] !== undefined) return roundHalfUp(official[j], 1);
    return roundHalfUp((cpi.v[j] / cpi.v[i] - 1) * 100, 1);
  }
  function ufCents(data) {
    if (!data.uf._cents) {
      var out = [], sum = 0;
      for (var i = 0; i < data.uf.c.length; i++) { sum += data.uf.c[i]; out.push(sum); }
      data.uf._cents = out;
    }
    return data.uf._cents;
  }
  function ufIndex(data, iso) {
    var t = Date.parse(iso), t0 = Date.parse(data.uf.start);
    if (isNaN(t) || !/^\d{4}-\d{2}-\d{2}$/.test(iso)) return null;
    return Math.round((t - t0) / DAY);
  }
  function ufOn(data, iso) {
    var i = ufIndex(data, iso), cents = ufCents(data);
    return i !== null && i >= 0 && i < cents.length ? cents[i] / 100 : null;
  }
  function isoDay(t) { return new Date(t).toISOString().slice(0, 10); }

  function monthText(text, year, month) {
    var name = text.months[month - 1];
    return text.lang === "es" ? name + " de " + year : name + " " + year;
  }
  function dayText(text, iso) {
    var p = iso.split("-"), name = text.months[+p[1] - 1];
    return text.lang === "es" ? (+p[2]) + " de " + name + " de " + p[0] : name + " " + (+p[2]) + ", " + p[0];
  }
  // A template's {names} filled in: a list of parts, the one named `strong` marked for bold.
  function fill(template, values, strong) {
    var parts = [], re = /\{(\w+)\}/g, last = 0, m;
    while ((m = re.exec(template))) {
      if (m.index > last) parts.push({ text: template.slice(last, m.index) });
      var value = values[m[1]] === undefined ? m[0] : String(values[m[1]]);
      parts.push({ text: value, strong: m[1] === strong });
      last = re.lastIndex;
    }
    if (last < template.length) parts.push({ text: template.slice(last) });
    return parts;
  }
  function plain(text) { return [{ text: text }]; }

  // The result of a calculator for its inputs: { result: parts, detail: parts }.
  function compute(kind, data, text, inputs) {
    var lang = text.lang, amount = parseAmount(inputs.amount, lang);
    if (!(amount > 0)) return { result: plain(text.amount_error), detail: [] };
    if (kind === "cpi") {
      var a = [inputs.fromYear, inputs.fromMonth], b = [inputs.toYear, inputs.toMonth];
      var ia = monthValue(data.cpi, a[0], a[1]), ib = monthValue(data.cpi, b[0], b[1]);
      if (ia === null || ib === null) return { result: fill(text.range, { first: text.first, last: text.last }), detail: [] };
      if (a[0] === b[0] && a[1] === b[1]) return { result: plain(text.same), detail: [] };
      var forward = a[0] * 12 + a[1] < b[0] * 12 + b[1];
      var early = forward ? a : b, late = forward ? b : a;
      var change = cpiChange(data.cpi, early, late);
      var factor = 1 + change / 100;
      var result = forward ? amount * factor : amount / factor;
      var values = { amount: money(amount, decimals(amount), lang), from: monthText(text, a[0], a[1]),
        result: money(result, 0, lang), to: monthText(text, b[0], b[1]) };
      var word = change > 0 ? "up" : change < 0 ? "down" : "flat";
      return { result: fill(text.result, values, "result"),
        detail: fill(text[word], { earlier: monthText(text, early[0], early[1]), later: monthText(text, late[0], late[1]),
          change: num(Math.abs(change), 1, lang) + "%" }) };
    }
    var unitValue, when;
    if (kind === "uf") {
      if (!inputs.day || ufIndex(data, inputs.day) === null) return { result: plain(text.bad_day), detail: [] };
      unitValue = ufOn(data, inputs.day);
      when = dayText(text, inputs.day);
    } else {
      unitValue = monthValue(data.utm, inputs.whenYear, inputs.whenMonth);
      when = unitValue === null ? "" : monthText(text, inputs.whenYear, inputs.whenMonth);
    }
    if (unitValue === null) return { result: fill(text.range, { first: text.first, last: text.last }), detail: [] };
    var slot = kind === "uf" ? "day" : "when", vals = {};
    vals[slot] = when;
    var template;
    if (inputs.direction === "unit") {
      vals.amount = money(amount, decimals(amount), lang);
      vals.result = num(amount / unitValue, 2, lang);
      template = text.result_unit;
    } else {
      vals.amount = units(amount, lang);
      vals.result = money(amount * unitValue, 0, lang);
      template = amount === 1 ? text.result_pesos_one : text.result_pesos;
    }
    return { result: fill(template, vals, "result"),
      detail: fill(text.value, { value: money(unitValue, kind === "uf" ? 2 : 0, lang) }) };
  }

  var api = { roundHalfUp: roundHalfUp, num: num, money: money, units: units, parseAmount: parseAmount, monthValue: monthValue,
    cpiChange: cpiChange,
    ufOn: ufOn, compute: compute, fill: fill };
  if (typeof module === "object" && module.exports) module.exports = api;
  if (typeof document === "undefined") return;

  // ---------------------------------------------------------------- the page
  var node = document.getElementById("tool-data");
  if (!node) return;
  var store;
  try { store = JSON.parse(node.textContent); } catch (err) { return; }

  function santiagoToday() {
    try {
      return new Intl.DateTimeFormat("en-CA", { timeZone: "America/Santiago", year: "numeric", month: "2-digit",
        day: "2-digit" }).format(new Date());
    } catch (err) { return isoDay(Date.now()); }
  }
  function render(box, parts) {
    box.textContent = "";
    parts.forEach(function (p) {
      if (p.strong) { var b = document.createElement("strong"); b.textContent = p.text; box.appendChild(b); }
      else box.appendChild(document.createTextNode(p.text));
    });
  }
  function field(form, name) { return form.elements[name]; }
  function inputsOf(kind, form) {
    var get = function (name) { var el = field(form, name); return el ? el.value : ""; };
    var out = { amount: get("amount") };
    if (kind === "cpi") {
      out.fromYear = +get("from-year"); out.fromMonth = +get("from-month");
      out.toYear = +get("to-year"); out.toMonth = +get("to-month");
    } else {
      out.direction = get("direction");
      if (kind === "uf") out.day = get("day");
      else { out.whenYear = +get("when-year"); out.whenMonth = +get("when-month"); }
    }
    return out;
  }
  // Today's UF and this month's UTM when the page was built on an earlier day, unless the reader already chose.
  function freshDefaults(kind, form, data) {
    var today = santiagoToday();
    if (kind === "uf") {
      var day = field(form, "day");
      if (day && today >= day.min && today <= day.max) day.value = today;
    } else if (kind === "utm") {
      var y = +today.slice(0, 4), m = +today.slice(5, 7);
      if (monthValue(data.utm, y, m) !== null) {
        var ys = field(form, "when-year"), ms = field(form, "when-month");
        if (ys && ms && ys.querySelector('option[value="' + y + '"]')) { ys.value = String(y); ms.value = String(m); }
      }
    }
  }
  var tools = document.querySelectorAll(".tool[data-tool]");
  for (var i = 0; i < tools.length; i++) {
    (function (box) {
      var kind = box.getAttribute("data-tool"), data = store[box.getAttribute("data-key")];
      var form = box.querySelector("form.tool-form"), out = box.querySelector(".tool-result"),
        detail = box.querySelector(".tool-detail");
      var text;
      try { text = JSON.parse(box.getAttribute("data-text")); } catch (err) { return; }
      if (!data || !form || !out || !text) return;
      var update = function () {
        var r;
        try { r = compute(kind, data, text, inputsOf(kind, form)); } catch (err) { return; }
        render(out, r.result);
        render(detail, r.detail);
        detail.hidden = !r.detail.length;
      };
      freshDefaults(kind, form, data);
      form.addEventListener("input", update);
      form.addEventListener("change", update);
      form.addEventListener("submit", function (ev) { ev.preventDefault(); update(); });
      form.hidden = false;
      update();
    })(tools[i]);
  }
})();
