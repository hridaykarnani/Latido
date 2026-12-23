/* ChileLatido charts. Each figure carries a JSON spec; this draws it as SVG at the
   container's width. Kinds: line, step (policy rate), dots (survey medians) and segments
   (swap-implied path). One y-axis, a legend for two or more series, end labels, dashed
   reference lines, and a crosshair with a tooltip on hover and on keyboard focus.
   Names are inserted with textContent only. */
(function () {
  "use strict";
  var NS = "http://www.w3.org/2000/svg";
  var MONTHS = {
    en: ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
    es: ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sept", "oct", "nov", "dic"]
  };
  var LOCALES = { en: "en-US", es: "es-CL" };
  var DAY = 86400000;
  var HEIGHT = 220;
  var M = { top: 14, right: 70, bottom: 24, left: 46 };

  function parse(d) {
    var p = d.split("-");
    return Date.UTC(+p[0], +p[1] - 1, +p[2]);
  }
  function el(tag, attrs, parent) {
    var node = document.createElementNS(NS, tag);
    for (var k in attrs) node.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(node);
    return node;
  }
  function fmtDate(t, kind, lang) {
    var d = new Date(t);
    var month = (MONTHS[lang] || MONTHS.en)[d.getUTCMonth()];
    if (kind === "month") return month + " " + d.getUTCFullYear();
    return lang === "es" ? d.getUTCDate() + " " + month + " " + d.getUTCFullYear()
                         : month + " " + d.getUTCDate() + ", " + d.getUTCFullYear();
  }
  function fmtVal(v, y, lang) {
    if (v === null || v === undefined || isNaN(v)) return "\u2013";
    var text = Math.abs(v).toLocaleString(LOCALES[lang] || "en-US",
      { minimumFractionDigits: y.decimals, maximumFractionDigits: y.decimals });
    var zero = !/[1-9]/.test(text);
    return (v < 0 && !zero ? "\u2212" : "") + text + (y.unit || "");
  }
  function niceTicks(lo, hi, count) {
    var span = hi - lo;
    if (!(span > 0)) { span = Math.abs(hi) || 1; lo -= span / 2; hi += span / 2; span = hi - lo; }
    var step = Math.pow(10, Math.floor(Math.log10(span / count)));
    var err = span / count / step;
    if (err >= 7.5) step *= 10; else if (err >= 3.5) step *= 5; else if (err >= 1.5) step *= 2;
    var ticks = [];
    for (var v = Math.floor(lo / step) * step; v <= Math.ceil(hi / step) * step + step / 2; v += step) {
      ticks.push(Math.round(v / step) * step);
    }
    return ticks;
  }

  function normalize(spec) {
    return spec.series.map(function (s) {
      var out = { name: s.name, slot: s.slot, kind: s.kind, pts: [] };
      if (s.kind === "segments") {
        out.pts = s.points.map(function (p) { return { t0: parse(p[0]), t1: parse(p[1]), v: p[2] }; });
      } else {
        out.pts = s.points.map(function (p) { return { t: parse(p[0]), v: p[1] }; });
      }
      return out;
    }).filter(function (s) { return s.pts.length > 0; });
  }

  function valueAt(s, t, tol) {
    var i;
    if (s.kind === "segments") {
      for (i = 0; i < s.pts.length; i++) if (t >= s.pts[i].t0 && t <= s.pts[i].t1) return s.pts[i].v;
      return null;
    }
    if (s.kind === "step") {
      if (t < s.pts[0].t || t > s.pts[s.pts.length - 1].t + 3 * DAY) return null;
      var v = null;
      for (i = 0; i < s.pts.length && s.pts[i].t <= t; i++) v = s.pts[i].v;
      return v;
    }
    var best = null, gap = Infinity;
    for (i = 0; i < s.pts.length; i++) {
      var g = Math.abs(s.pts[i].t - t);
      if (g < gap) { gap = g; best = s.pts[i].v; }
    }
    return gap <= tol ? best : null;
  }

  function draw(figure) {
    var body = figure.querySelector(".chart-body");
    var legend = figure.querySelector(".chart-legend");
    var spec = JSON.parse(figure.querySelector(".chart-spec").textContent);
    var series = normalize(spec);
    if (!body.clientWidth) return; // hidden: drawn when its language is shown
    body.textContent = "";
    legend.textContent = "";
    if (!series.length) return;
    var lang = spec.lang || "en";
    var y = spec.y || { unit: "", decimals: 1 };
    var refs = spec.refs || [];
    var width = Math.max(body.clientWidth, 260);
    var plotW = width - M.left - M.right, plotH = HEIGHT - M.top - M.bottom;

    // Domains.
    var times = [], values = [];
    series.forEach(function (s) {
      s.pts.forEach(function (p) {
        if (s.kind === "segments") { times.push(p.t0, p.t1); } else { times.push(p.t); }
        values.push(p.v);
      });
    });
    refs.forEach(function (r) { values.push(r.value); });
    var x0 = Math.min.apply(null, times), x1 = Math.max.apply(null, times);
    var ticksY = niceTicks(Math.min.apply(null, values), Math.max.apply(null, values), 4);
    var y0 = ticksY[0], y1 = ticksY[ticksY.length - 1];
    function X(t) { return M.left + (t - x0) / (x1 - x0 || 1) * plotW; }
    function Y(v) { return M.top + (y1 - v) / (y1 - y0 || 1) * plotH; }

    var svg = el("svg", { viewBox: "0 0 " + width + " " + HEIGHT, height: HEIGHT, "aria-hidden": "true" }, body);

    // Grid and y labels.
    ticksY.forEach(function (v) {
      el("line", { x1: M.left, x2: M.left + plotW, y1: Y(v), y2: Y(v), "class": v === 0 ? "base-line" : "grid-line" }, svg);
      var label = el("text", { x: M.left - 8, y: Y(v) + 4, "text-anchor": "end" }, svg);
      label.textContent = fmtVal(v, { unit: y.unit, decimals: niceDecimals(ticksY) }, lang);
    });
    if (y0 > 0 || y1 < 0) {
      el("line", { x1: M.left, x2: M.left + plotW, y1: M.top + plotH, y2: M.top + plotH, "class": "base-line" }, svg);
    }

    // Year labels on the x-axis.
    var firstYear = new Date(x0).getUTCFullYear(), lastYear = new Date(x1).getUTCFullYear();
    var span = lastYear - firstYear + 1, maxLabels = Math.max(2, Math.floor(plotW / 56));
    var every = Math.max(1, Math.ceil(span / maxLabels));
    for (var yr = firstYear; yr <= lastYear; yr++) {
      var t = Date.UTC(yr, 0, 1);
      if (t < x0 || (yr - firstYear) % every) continue;
      el("line", { x1: X(t), x2: X(t), y1: M.top + plotH, y2: M.top + plotH + 4, "class": "base-line" }, svg);
      var xl = el("text", { x: X(t), y: HEIGHT - 6, "text-anchor": "middle" }, svg);
      xl.textContent = String(yr);
    }

    // Reference lines: under the data, named with their number.
    refs.forEach(function (r) {
      el("line", { x1: M.left, x2: M.left + plotW, y1: Y(r.value), y2: Y(r.value), "class": "ref-line" }, svg);
      var rl = el("text", { x: M.left + 6, y: Y(r.value) - 6, "class": "ref-label" }, svg);
      rl.textContent = r.name + " " + fmtVal(r.value, { unit: y.unit, decimals: r.value % 1 ? 1 : 0 }, lang);
    });

    // Series.
    var ends = [];
    series.forEach(function (s) {
      var d = "";
      if (s.kind === "line") {
        s.pts.forEach(function (p, i) { d += (i ? "L" : "M") + X(p.t).toFixed(1) + "," + Y(p.v).toFixed(1); });
      } else if (s.kind === "step") {
        s.pts.forEach(function (p, i) {
          d += i ? "H" + X(p.t).toFixed(1) + "V" + Y(p.v).toFixed(1) : "M" + X(p.t).toFixed(1) + "," + Y(p.v).toFixed(1);
        });
      } else if (s.kind === "segments") {
        s.pts.forEach(function (p, i) {
          d += (i ? "V" : "M" + X(p.t0).toFixed(1) + ",") + Y(p.v).toFixed(1) + "H" + X(p.t1).toFixed(1);
        });
      }
      if (d) el("path", { d: d, "class": "series-line slot-" + s.slot }, svg);
      if (s.kind === "dots") {
        s.pts.forEach(function (p) {
          el("circle", { cx: X(p.t), cy: Y(p.v), r: 4.5, "class": "dot-mark fill-" + s.slot }, svg);
          var dl = el("text", { x: X(p.t), y: Y(p.v) + 18, "text-anchor": "middle", "class": "end-label" }, svg);
          dl.textContent = fmtVal(p.v, y, lang);
        });
      } else {
        var lastPt = s.pts[s.pts.length - 1];
        var lx = s.kind === "segments" ? X(lastPt.t1) : X(lastPt.t);
        ends.push({ x: lx, y: Y(lastPt.v), v: lastPt.v, slot: s.slot });
      }
    });

    // End labels: the latest value, skipped when it would collide with a higher-priority one.
    ends.sort(function (a, b) { return a.slot - b.slot; });
    var placed = [];
    ends.forEach(function (e) {
      if (e.x < M.left + plotW - 2) return; // ends before the right edge: the tooltip carries it
      for (var i = 0; i < placed.length; i++) if (Math.abs(placed[i] - e.y) < 13) return;
      placed.push(e.y);
      el("circle", { cx: e.x, cy: e.y, r: 4, "class": "dot-mark fill-" + e.slot }, svg);
      var tl = el("text", { x: e.x + 8, y: e.y + 4, "class": "end-label" }, svg);
      tl.textContent = fmtVal(e.v, y, lang);
    });

    // Legend for two or more series: the colored key carries identity, never the text.
    if (series.length > 1) {
      series.forEach(function (s) {
        var item = document.createElement("span");
        item.className = "legend-item";
        var key = document.createElement("span");
        key.className = "legend-key key-" + s.slot + (s.kind === "dots" ? " dot" : "");
        var name = document.createElement("span");
        name.textContent = s.name;
        item.appendChild(key);
        item.appendChild(name);
        legend.appendChild(item);
      });
    }

    // Hover and keyboard layer.
    var stops = [];
    series.forEach(function (s) {
      s.pts.forEach(function (p) {
        if (s.kind === "segments") { stops.push(p.t0, (p.t0 + p.t1) / 2); } else { stops.push(p.t); }
      });
      if (s.kind === "step") {
        var first = new Date(s.pts[0].t);
        for (var m = new Date(Date.UTC(first.getUTCFullYear(), first.getUTCMonth() + 1, 1));
             m.getTime() <= s.pts[s.pts.length - 1].t; m.setUTCMonth(m.getUTCMonth() + 1)) {
          stops.push(m.getTime());
        }
      }
    });
    stops = stops.filter(function (v, i, a) { return a.indexOf(v) === i; }).sort(function (a, b) { return a - b; });
    var tol = spec.xfmt === "month" ? 20 * DAY : 45 * DAY;
    var cross = el("line", { y1: M.top, y2: M.top + plotH, "class": "crosshair", visibility: "hidden" }, svg);
    var hit = el("rect", { x: M.left, y: M.top, width: plotW, height: plotH, fill: "transparent" }, svg);
    var tip = document.createElement("div");
    tip.className = "tooltip";
    tip.hidden = true;
    body.appendChild(tip);
    var current = -1;

    function show(index, px) {
      if (index < 0 || index >= stops.length) return;
      current = index;
      var t = stops[index], cx = X(t);
      cross.setAttribute("x1", cx);
      cross.setAttribute("x2", cx);
      cross.setAttribute("visibility", "visible");
      tip.textContent = "";
      var head = document.createElement("div");
      head.className = "tt-date";
      head.textContent = fmtDate(t, spec.xfmt, lang);
      tip.appendChild(head);
      var rows = 0;
      series.forEach(function (s) {
        var v = valueAt(s, t, tol);
        if (v === null) return;
        var row = document.createElement("div");
        row.className = "tt-row";
        var key = document.createElement("span");
        key.className = "legend-key key-" + s.slot + (s.kind === "dots" ? " dot" : "");
        var strong = document.createElement("strong");
        strong.textContent = fmtVal(v, y, lang);
        var name = document.createElement("span");
        name.textContent = s.name;
        row.appendChild(key);
        row.appendChild(strong);
        row.appendChild(name);
        tip.appendChild(row);
        rows++;
      });
      tip.hidden = rows === 0;
      var left = (px === undefined ? cx : px) + 14;
      var tipW = tip.offsetWidth || 180;
      if (left + tipW > width) left = Math.max(0, (px === undefined ? cx : px) - tipW - 14);
      tip.style.left = left + "px";
      tip.style.top = M.top + "px";
    }
    function hide() {
      cross.setAttribute("visibility", "hidden");
      tip.hidden = true;
    }
    function nearest(t) {
      var best = 0;
      for (var i = 1; i < stops.length; i++) if (Math.abs(stops[i] - t) < Math.abs(stops[best] - t)) best = i;
      return best;
    }
    hit.addEventListener("pointermove", function (ev) {
      var box = svg.getBoundingClientRect();
      var px = (ev.clientX - box.left) * (width / box.width);
      show(nearest(x0 + (px - M.left) / plotW * (x1 - x0)), px);
    });
    hit.addEventListener("pointerleave", hide);
    body.onfocus = function () { show(current >= 0 ? current : stops.length - 1); };
    body.onblur = hide;
    body.onkeydown = function (ev) {
      var jump = ev.shiftKey ? 12 : 1;
      if (ev.key === "ArrowLeft") { show(Math.max(0, current - jump)); ev.preventDefault(); }
      else if (ev.key === "ArrowRight") { show(Math.min(stops.length - 1, current + jump)); ev.preventDefault(); }
      else if (ev.key === "Escape") { hide(); }
    };
  }

  function niceDecimals(ticks) {
    var step = ticks.length > 1 ? Math.abs(ticks[1] - ticks[0]) : 1;
    return step >= 1 ? 0 : step >= 0.1 ? 1 : 2;
  }

  function drawAll() {
    var figures = document.querySelectorAll("figure.chart");
    for (var i = 0; i < figures.length; i++) {
      try { draw(figures[i]); } catch (err) { /* leave the data table as the fallback */ }
    }
  }

  // Language: Spanish by default; #en or #es in the address, or the reader's last choice.
  var KEY = "chilelatido-lang";
  var toggle = document.getElementById("lang-toggle");
  function setLang(code, remember) {
    var versions = document.querySelectorAll(".lang-version");
    var found = false;
    for (var i = 0; i < versions.length; i++) {
      var match = versions[i].getAttribute("lang") === code;
      versions[i].hidden = !match;
      found = found || match;
    }
    if (!found) return;
    document.documentElement.lang = code;
    if (toggle) {
      toggle.textContent = toggle.getAttribute("data-label-" + code);
      toggle.setAttribute("lang", code === "es" ? "en" : "es");
    }
    if (remember) {
      try { localStorage.setItem(KEY, code); } catch (err) { /* storage may be off */ }
      try { history.replaceState(null, "", code === "en" ? "#en" : location.pathname + location.search); } catch (err) { /* ignore */ }
    }
    drawAll();
  }
  function initialLang() {
    var hash = (location.hash || "").replace("#", "");
    if (hash === "en" || hash === "es") return hash;
    try { var saved = localStorage.getItem(KEY); if (saved === "en" || saved === "es") return saved; } catch (err) { /* ignore */ }
    return "es";
  }
  if (toggle) {
    toggle.hidden = false;
    toggle.addEventListener("click", function () {
      setLang(document.documentElement.lang === "es" ? "en" : "es", true);
    });
  }
  window.addEventListener("hashchange", function () {
    var hash = (location.hash || "").replace("#", "");
    if (hash === "en" || hash === "es") setLang(hash, false);
  });

  var lastWidth = 0, timer = null;
  function onResize() {
    var w = document.documentElement.clientWidth;
    if (w === lastWidth) return;
    lastWidth = w;
    clearTimeout(timer);
    timer = setTimeout(drawAll, 120);
  }
  setLang(initialLang(), false);
  lastWidth = document.documentElement.clientWidth;
  window.addEventListener("resize", onResize);
})();
