/* Latido charts and language. Each figure carries a JSON spec; this draws it as SVG at the
   container's width. Kinds: line, step (policy rates), bars (rounded at the data end, square at
   zero), dots (survey medians, each with its value), points (dots without value labels, for long annual
   series) and segments (swap-implied path); specs with "xy" are x-y paths
   through dated points (a Beveridge curve). One y-axis, a legend for two or
   more series, end labels, dashed reference lines, and a crosshair with a tooltip on hover and on
   keyboard focus. Names are inserted with textContent only. */
(function () {
  "use strict";
  var NS = "http://www.w3.org/2000/svg";
  var MONTHS = {
    en: ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
    es: ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sept", "oct", "nov", "dic"]
  };
  var QUARTERS_ES = ["1er", "2º", "3er", "4º"];
  var LOCALES = { en: "en-US", es: "es-CL" };
  var DAY = 86400000;
  // Event-time charts (a recession comparison): the x axis counts quarters from an event, each drawn as a date
  // EVENT_STEP after EVENT_ZERO, so the rest of the machinery (lines, crosshair, tooltip, table) works unchanged.
  var EVENT_ZERO = Date.UTC(2000, 0, 1), EVENT_STEP = 91 * 86400000;
  function eventK(t) { return Math.round((t - EVENT_ZERO) / EVENT_STEP); }
  function signedInt(k) { return k > 0 ? "+" + k : k < 0 ? "\u2212" + (-k) : "0"; }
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
    if (kind === "event") return (lang === "es" ? "Trimestre " : "Quarter ") + signedInt(eventK(t));
    var d = new Date(t);
    var month = (MONTHS[lang] || MONTHS.en)[d.getUTCMonth()];
    if (kind === "year") return String(d.getUTCFullYear());
    if (kind === "month") return month + " " + d.getUTCFullYear();
    if (kind === "quarter") {
      var q = Math.floor(d.getUTCMonth() / 3);
      return lang === "es" ? QUARTERS_ES[q] + " trim. " + d.getUTCFullYear() : "Q" + (q + 1) + " " + d.getUTCFullYear();
    }
    return lang === "es" ? d.getUTCDate() + " " + month + " " + d.getUTCFullYear()
                         : month + " " + d.getUTCDate() + ", " + d.getUTCFullYear();
  }
  // Values: the locale's separators, a true minus, and a plus on positive values where the chart asks for it.
  function fmtVal(v, y, lang, axis) {
    if (v === null || v === undefined || isNaN(v)) return "\u2013";
    var text = Math.abs(v).toLocaleString(LOCALES[lang] || "en-US",
      { minimumFractionDigits: y.decimals, maximumFractionDigits: y.decimals });
    var zero = !/[1-9]/.test(text);
    var sign = zero ? "" : v < 0 ? "\u2212" : (y.signed && !axis ? "+" : "");
    return sign + text + (y.unit || "");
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
  function niceDecimals(ticks) {
    var step = ticks.length > 1 ? Math.abs(ticks[1] - ticks[0]) : 1;
    return step >= 1 ? 0 : step >= 0.1 ? 1 : 2;
  }

  // Series data come as [date, value] pairs ("points"), or compact: "t" (the first day counted from 1970-01-01, then
  // the gaps in days) with "v", either inline or in the page's shared store (#chart-data) under the key "d". The
  // store holds each chart's numbers once for both languages.
  var STORE = null;
  function chartStore() {
    if (STORE === null) {
      var node = document.getElementById("chart-data");
      try { STORE = node ? JSON.parse(node.textContent) : {}; } catch (err) { STORE = {}; }
    }
    return STORE;
  }
  function decode(s) {
    var src = s.d ? chartStore()[s.d] : s;
    if (!src || !src.t) return [];
    var pts = [], day = 0;
    for (var i = 0; i < src.t.length; i++) {
      day += src.t[i];
      pts.push({ t: day * DAY, v: src.v[i] });
    }
    return pts;
  }
  function keyClass(s) {
    if (s.kind === "total") return "legend-key key-total";
    return "legend-key key-" + s.slot + (s.kind === "dots" || s.kind === "points" ? " dot" : s.kind === "bars" || s.kind === "stack" ? " bar" : "") +
      (s.dash ? " dash" : "");
  }
  function normalize(spec) {
    return spec.series.map(function (s) {
      var out = { name: s.name, slot: s.slot, kind: s.kind, dash: !!s.dash, pts: [] };
      if (s.kind === "segments") {
        out.pts = s.points.map(function (p) { return { t0: parse(p[0]), t1: parse(p[1]), v: p[2] }; });
      } else if (s.points) {
        out.pts = s.points.map(function (p) { return { t: parse(p[0]), v: p[1] }; });
      } else {
        out.pts = decode(s);
      }
      return out;
    }).filter(function (s) { return s.pts.length > 0; });
  }
  function extent(series) {
    var lo = Infinity, hi = -Infinity;
    series.forEach(function (s) {
      var a = s.pts[0], b = s.pts[s.pts.length - 1];
      lo = Math.min(lo, a.t0 !== undefined ? a.t0 : a.t);
      hi = Math.max(hi, b.t1 !== undefined ? b.t1 : b.t);
    });
    return [lo, hi];
  }
  // The window a chart shows: the reader's (set with the range bar), else the spec's opening view to the last date.
  function windowOf(figure, spec, full) {
    if (!spec.range && !spec.view) return null;
    var ext = extent(full), w = figure._win;
    if (!w) w = [spec.view ? parse(spec.view) : ext[0], ext[1]];
    var a = Math.max(ext[0], Math.min(w[0], ext[1])), b = Math.min(ext[1], Math.max(w[1], ext[0]));
    return b > a ? [a, b] : [ext[0], ext[1]];
  }
  // The points inside the window; a step line also starts from the level in force when the window opens.
  function clip(full, w0, w1) {
    return full.map(function (s) {
      var pts = [], before = null;
      for (var i = 0; i < s.pts.length; i++) {
        var p = s.pts[i];
        if (p.t < w0) { before = p; continue; }
        if (p.t > w1) break;
        pts.push(p);
      }
      if (s.kind === "step" && before) pts.unshift({ t: w0, v: before.v });
      return { name: s.name, slot: s.slot, kind: s.kind, dash: s.dash, pts: pts };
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

  // A bar from the zero line to its value: square at zero, rounded (up to 4px) at the data end.
  function barPath(x, w, yZero, yValue) {
    var h = Math.abs(yValue - yZero);
    var r = Math.min(4, w / 2, h);
    var x0 = x - w / 2, x1 = x + w / 2;
    if (yValue <= yZero) { // positive: rounded on top
      return "M" + x0 + "," + yZero + "V" + (yValue + r) + "Q" + x0 + "," + yValue + " " + (x0 + r) + "," + yValue +
             "H" + (x1 - r) + "Q" + x1 + "," + yValue + " " + x1 + "," + (yValue + r) + "V" + yZero + "Z";
    }
    return "M" + x0 + "," + yZero + "V" + (yValue - r) + "Q" + x0 + "," + yValue + " " + (x0 + r) + "," + yValue +
           "H" + (x1 - r) + "Q" + x1 + "," + yValue + " " + x1 + "," + (yValue - r) + "V" + yZero + "Z";
  }

  // An x-y chart (a Beveridge curve): each series is a path through dated points, in time order; x and y are both
  // values. Hover or arrow keys move through the points; the tooltip gives the date and both values.
  function drawXY(figure, spec, body, legend) {
    var lang = spec.lang || "en";
    var ax = spec.xy.x, ay = spec.xy.y;
    var series = spec.series.map(function (s) {
      return { name: s.name, slot: s.slot, bridge: !!s.bridge,
               pts: s.points.map(function (p) { return { t: parse(p[0]), x: p[1], y: p[2] }; }) };
    }).filter(function (s) { return s.pts.length > 0; });
    if (!series.length) return;
    var width = Math.max(body.clientWidth, 260);
    var height = 260, m = { top: 14, right: 24, bottom: 42, left: 46 };
    var plotW = width - m.left - m.right, plotH = height - m.top - m.bottom;
    var xs = [], ys = [];
    series.forEach(function (s) { s.pts.forEach(function (p) { xs.push(p.x); ys.push(p.y); }); });
    // A two-by-two: the axes cross at a reference point, set in the middle so all four quadrants show.
    var cross = spec.xy.cross;
    if (cross) {
      var rx = Math.max.apply(null, xs.map(function (v) { return Math.abs(v - cross.x); })) || 1;
      var ry = Math.max.apply(null, ys.map(function (v) { return Math.abs(v - cross.y); })) || 1;
      xs.push(cross.x - rx, cross.x + rx);
      ys.push(cross.y - ry, cross.y + ry);
    }
    var tx = niceTicks(Math.min.apply(null, xs), Math.max.apply(null, xs), Math.max(3, Math.floor(plotW / 80)));
    var ty = niceTicks(Math.min.apply(null, ys), Math.max.apply(null, ys), 4);
    var xa = tx[0], xb = tx[tx.length - 1], ya = ty[0], yb = ty[ty.length - 1];
    function X(v) { return m.left + (v - xa) / (xb - xa || 1) * plotW; }
    function Y(v) { return m.top + (yb - v) / (yb - ya || 1) * plotH; }
    var svg = el("svg", { viewBox: "0 0 " + width + " " + height, height: height, "aria-hidden": "true" }, body);
    var axisY = { unit: ay.unit, decimals: niceDecimals(ty) }, axisX = { unit: ax.unit, decimals: niceDecimals(tx) };
    ty.forEach(function (v) {
      el("line", { x1: m.left, x2: m.left + plotW, y1: Y(v), y2: Y(v), "class": "grid-line" }, svg);
      var label = el("text", { x: m.left - 8, y: Y(v) + 4, "text-anchor": "end" }, svg);
      label.textContent = fmtVal(v, axisY, lang, true);
    });
    tx.forEach(function (v) {
      el("line", { x1: X(v), x2: X(v), y1: m.top, y2: m.top + plotH, "class": "grid-line" }, svg);
      var label = el("text", { x: X(v), y: m.top + plotH + 16, "text-anchor": "middle" }, svg);
      label.textContent = fmtVal(v, axisX, lang, true);
    });
    el("line", { x1: m.left, x2: m.left + plotW, y1: m.top + plotH, y2: m.top + plotH, "class": "base-line" }, svg);
    var xname = el("text", { x: m.left + plotW, y: height - 4, "text-anchor": "end", "class": "axis-name" }, svg);
    xname.textContent = ax.label;
    if (cross) {
      el("line", { x1: X(cross.x), x2: X(cross.x), y1: m.top, y2: m.top + plotH, "class": "base-line" }, svg);
      el("line", { x1: m.left, x2: m.left + plotW, y1: Y(cross.y), y2: Y(cross.y), "class": "base-line" }, svg);
      // Quadrant names in the corners: top left, top right, bottom left, bottom right.
      // On a narrow chart each name takes two lines, split at its comma, so the left and right names do not meet.
      var narrow = plotW < 460;
      (cross.labels || []).forEach(function (text, i) {
        var right = i % 2 === 1, bottom = i > 1;
        var lines = narrow ? text.split(/,\s*/) : [text];
        var x = right ? m.left + plotW - 6 : m.left + 6;
        var y = bottom ? m.top + plotH - 8 - (lines.length - 1) * 13 : m.top + 12;
        var q = el("text", { x: x, y: y, "text-anchor": right ? "end" : "start", "class": "quad-label" }, svg);
        lines.forEach(function (line, j) {
          var span = el("tspan", { x: x, dy: j ? 13 : 0 }, q);
          span.textContent = line + (j < lines.length - 1 ? "," : "");
        });
      });
    }

    var all = [];
    series.forEach(function (s) {
      var d = "";
      s.pts.forEach(function (p, i) { d += (i ? "L" : "M") + X(p.x).toFixed(1) + "," + Y(p.y).toFixed(1); });
      el("path", { d: d, "class": "series-line slot-" + s.slot }, svg);
      // No mark on every month (a ring around each would cut the line); hover shows the point.
      s.pts.forEach(function (p, i) {
        if (s.bridge && i === 0) return; // the previous period's last point, counted there
        all.push({ t: p.t, x: p.x, y: p.y, slot: s.slot, name: s.name });
      });
    });
    all.sort(function (a, b) { return a.t - b.t; });
    // The first and the latest points carry their dates.
    [all[0], all[all.length - 1]].forEach(function (p, i) {
      el("circle", { cx: X(p.x), cy: Y(p.y), r: 4.5, "class": "dot-mark fill-" + p.slot }, svg);
      var right = X(p.x) > m.left + plotW * 0.75;
      var tl = el("text", { x: X(p.x) + (right ? -8 : 8), y: Y(p.y) - 8,
                            "text-anchor": right ? "end" : "start", "class": "end-label" }, svg);
      tl.textContent = fmtDate(p.t, spec.xfmt, lang);
    });

    if (series.length > 1) {
      series.forEach(function (s) {
        var item = document.createElement("span");
        item.className = "legend-item";
        var key = document.createElement("span");
        key.className = "legend-key key-" + s.slot;
        var name = document.createElement("span");
        name.textContent = s.name;
        item.appendChild(key);
        item.appendChild(name);
        legend.appendChild(item);
      });
    }

    var ring = el("circle", { r: 7, "class": "hover-ring", visibility: "hidden" }, svg);
    var hit = el("rect", { x: m.left, y: m.top, width: plotW, height: plotH, fill: "transparent" }, svg);
    var tip = document.createElement("div");
    tip.className = "tooltip";
    tip.hidden = true;
    body.appendChild(tip);
    var current = -1;
    function show(index) {
      if (index < 0 || index >= all.length) return;
      current = index;
      var p = all[index];
      ring.setAttribute("cx", X(p.x));
      ring.setAttribute("cy", Y(p.y));
      ring.setAttribute("visibility", "visible");
      tip.textContent = "";
      var head = document.createElement("div");
      head.className = "tt-date";
      head.textContent = fmtDate(p.t, spec.xfmt, lang);
      tip.appendChild(head);
      [[ay.label, p.y, ay], [ax.label, p.x, ax]].forEach(function (row) {
        var r = document.createElement("div");
        r.className = "tt-row";
        var strong = document.createElement("strong");
        strong.textContent = fmtVal(row[1], row[2], lang);
        var name = document.createElement("span");
        name.textContent = row[0];
        r.appendChild(strong);
        r.appendChild(name);
        tip.appendChild(r);
      });
      tip.hidden = false;
      var left = X(p.x) + 14, tipW = tip.offsetWidth || 180;
      if (left + tipW > width) left = Math.max(0, X(p.x) - tipW - 14);
      tip.style.left = left + "px";
      tip.style.top = m.top + "px";
    }
    function hide() { ring.setAttribute("visibility", "hidden"); tip.hidden = true; }
    hit.addEventListener("pointermove", function (ev) {
      var box = svg.getBoundingClientRect();
      var px = (ev.clientX - box.left) * (width / box.width), py = (ev.clientY - box.top) * (height / box.height);
      var best = 0, gap = Infinity;
      all.forEach(function (p, i) {
        var g = Math.pow(X(p.x) - px, 2) + Math.pow(Y(p.y) - py, 2);
        if (g < gap) { gap = g; best = i; }
      });
      show(best);
    });
    hit.addEventListener("pointerleave", hide);
    body.onfocus = function () { show(current >= 0 ? current : all.length - 1); };
    body.onblur = hide;
    body.onkeydown = function (ev) {
      var jump = ev.shiftKey ? 12 : 1;
      if (ev.key === "ArrowLeft") { show(Math.max(0, current - jump)); ev.preventDefault(); }
      else if (ev.key === "ArrowRight") { show(Math.min(all.length - 1, current + jump)); ev.preventDefault(); }
      else if (ev.key === "Escape") { hide(); }
    };
  }

  function draw(figure) {
    var body = figure.querySelector(".chart-body");
    var legend = figure.querySelector(".chart-legend");
    var spec = figure._spec || (figure._spec = JSON.parse(figure.querySelector(".chart-spec").textContent));
    if (spec.xy) {
      if (!body.clientWidth) return;
      body.textContent = "";
      legend.textContent = "";
      drawXY(figure, spec, body, legend);
      return;
    }
    if (!body.clientWidth) return; // hidden: drawn when its language is shown
    var full = figure._full || (figure._full = normalize(spec));
    var win = windowOf(figure, spec, full);
    var series = win ? clip(full, win[0], win[1]) : full;
    body.textContent = "";
    legend.textContent = "";
    if (spec.range && full.length) rangeBar(figure, spec, full, win);
    if (!series.length) return;
    var lang = spec.lang || "en";
    var y = spec.y || { unit: "", decimals: 1 };
    var refs = spec.refs || [];
    var width = Math.max(body.clientWidth, 260);
    var plotW = width - M.left - M.right, plotH = HEIGHT - M.top - M.bottom;
    var hasBars = series.some(function (s) { return s.kind === "bars" || s.kind === "stack"; });
    // Stacked bars (contributions): each period's positive parts pile up from zero and its negative parts down.
    var stacked = series.filter(function (s) { return s.kind === "stack"; });
    var stackAt = {};
    stacked.forEach(function (s) {
      s.pts.forEach(function (p) {
        if (p.v === null || isNaN(p.v)) return;
        var at = stackAt[p.t] || (stackAt[p.t] = { up: 0, down: 0 });
        if (p.v >= 0) at.up += p.v; else at.down += p.v;
      });
    });

    // Domains.
    var times = [], values = [];
    series.forEach(function (s) {
      s.pts.forEach(function (p) {
        if (s.kind === "segments") { times.push(p.t0, p.t1); } else { times.push(p.t); }
        values.push(p.v);
      });
    });
    Object.keys(stackAt).forEach(function (t) { values.push(stackAt[t].up, stackAt[t].down); });
    refs.forEach(function (r) { values.push(r.value); });
    if (hasBars) values.push(0);
    var x0 = win ? win[0] : Math.min.apply(null, times), x1 = win ? win[1] : Math.max.apply(null, times);
    var spacing = 0;
    if (hasBars) {
      var barTimes = [];
      series.forEach(function (s) {
        if (s.kind === "bars" || s.kind === "stack") s.pts.forEach(function (p) { barTimes.push(p.t); });
      });
      barTimes.sort(function (a, b) { return a - b; });
      var gaps = [];
      for (var g = 1; g < barTimes.length; g++) if (barTimes[g] > barTimes[g - 1]) gaps.push(barTimes[g] - barTimes[g - 1]);
      gaps.sort(function (a, b) { return a - b; });
      spacing = gaps.length ? gaps[Math.floor(gaps.length / 2)] : 30 * DAY;
      x0 -= spacing / 2;
      x1 += spacing / 2;
    }
    var minV = Math.min.apply(null, values), maxV = Math.max.apply(null, values);
    var ticksY = niceTicks(minV, maxV, 4);
    var y0 = ticksY[0], y1 = ticksY[ticksY.length - 1];
    // Data that barely cross zero (a small negative contribution) end the plot just past zero, not a whole gridline
    // step beyond it: a dip to −0.3 should not take a quarter of the chart down to −5.
    var stepY = ticksY.length > 1 ? ticksY[1] - ticksY[0] : 1;
    if (ticksY.length > 3 && y0 < 0 && minV > -0.25 * stepY) y0 = minV - 0.1 * stepY;
    if (ticksY.length > 3 && y1 > 0 && maxV < 0.25 * stepY) y1 = maxV + 0.1 * stepY;
    ticksY = ticksY.filter(function (v) { return v >= y0 - 1e-9 && v <= y1 + 1e-9; });
    function X(t) { return M.left + (t - x0) / (x1 - x0 || 1) * plotW; }
    function Y(v) { return M.top + (y1 - v) / (y1 - y0 || 1) * plotH; }

    var svg = el("svg", { viewBox: "0 0 " + width + " " + HEIGHT, height: HEIGHT, "aria-hidden": "true" }, body);

    // Grid and y labels.
    var axisY = { unit: y.unit, decimals: niceDecimals(ticksY) };
    ticksY.forEach(function (v) {
      el("line", { x1: M.left, x2: M.left + plotW, y1: Y(v), y2: Y(v), "class": v === 0 ? "base-line" : "grid-line" }, svg);
      var label = el("text", { x: M.left - 8, y: Y(v) + 4, "text-anchor": "end" }, svg);
      label.textContent = fmtVal(v, axisY, lang, true).replace(/\s+pp$/, "");
    });
    if (y0 > 0 || y1 < 0) {
      el("line", { x1: M.left, x2: M.left + plotW, y1: M.top + plotH, y2: M.top + plotH, "class": "base-line" }, svg);
    }

    // Labels on the x-axis: years, or months when the window is short (as after zooming in with the range bar).
    var maxLabels = Math.max(2, Math.floor(plotW / 56));
    function tick(t, text) {
      el("line", { x1: X(t), x2: X(t), y1: M.top + plotH, y2: M.top + plotH + 4, "class": "base-line" }, svg);
      var xl = el("text", { x: X(t), y: HEIGHT - 6, "text-anchor": "middle" }, svg);
      xl.textContent = text;
    }
    var months = (x1 - x0) / (30.44 * DAY);
    if (spec.xfmt === "event") {
      // Quarters from the event: every one, two or four, always through zero, and the axis named at the right.
      var k0 = Math.ceil(eventK(x0) - 1e-9), k1 = Math.floor(eventK(x1) + 1e-9);
      var everyK = [1, 2, 4, 8].filter(function (n) { return (k1 - k0) / n <= maxLabels; })[0] || 8;
      for (var k = k0; k <= k1; k++) if (k % everyK === 0) tick(EVENT_ZERO + k * EVENT_STEP, signedInt(k));
      el("line", { x1: X(EVENT_ZERO), x2: X(EVENT_ZERO), y1: M.top, y2: M.top + plotH, "class": "ref-line" }, svg);
      if (spec.xname) {
        var xn = el("text", { x: M.left + 6, y: M.top + 12, "text-anchor": "start", "class": "axis-name" }, svg);
        xn.textContent = spec.xname;
      }
    } else if (months <= 30 && !hasBars) {
      var stepM = [1, 2, 3, 6, 12].filter(function (m) { return months / m <= maxLabels; })[0] || 12;
      var d0 = new Date(x0);
      for (var mi = d0.getUTCFullYear() * 12 + d0.getUTCMonth() + 1; ; mi++) {
        var tm = Date.UTC(Math.floor(mi / 12), mi % 12, 1);
        if (tm > x1) break;
        if ((mi % 12) % stepM) continue;
        var names = MONTHS[lang] || MONTHS.en;
        tick(tm, mi % 12 === 0 ? String(Math.floor(mi / 12)) : names[mi % 12]);
      }
    } else {
      var firstYear = new Date(x0).getUTCFullYear(), lastYear = new Date(x1).getUTCFullYear();
      var span = lastYear - firstYear + 1;
      var every = Math.max(1, Math.ceil(span / maxLabels));
      for (var yr = firstYear; yr <= lastYear; yr++) {
        var t = Date.UTC(yr, 0, 1);
        if (t < x0 || (yr - firstYear) % every) continue;
        tick(t, String(yr));
      }
    }

    // Reference lines: under the data, named with their number (the names are drawn after the series, so the
    // data never covers them). Over a stack, a named line (a target) goes on top of the bars, which would hide it.
    function refLine(r) {
      el("line", { x1: M.left, x2: M.left + plotW, y1: Y(r.value), y2: Y(r.value), "class": "ref-line" }, svg);
    }
    refs.forEach(function (r) { if (!(stacked.length && r.name)) refLine(r); });

    // Series: stacks and bars first, so lines sit on top of them.
    var ends = [];
    if (stacked.length) {
      var sw = Math.max(1.5, Math.min(28, spacing / (x1 - x0) * plotW * 0.7));
      var bases = {};
      stacked.forEach(function (s) {
        s.pts.forEach(function (p) {
          if (p.v === null || isNaN(p.v) || p.v === 0) return;
          var b = bases[p.t] || (bases[p.t] = { up: 0, down: 0 });
          var from = p.v > 0 ? b.up : b.down, to = from + p.v;
          if (p.v > 0) b.up = to; else b.down = to;
          var top = Math.min(Y(from), Y(to)), h = Math.abs(Y(from) - Y(to));
          // A surface-colored outline separates the parts, unless the bars are too thin to keep any fill.
          el("rect", { x: X(p.t) - sw / 2, y: top, width: sw, height: Math.max(h, 0.5),
                       "class": (sw >= 5 ? "stack-mark " : "") + "fill-" + s.slot }, svg);
        });
      });
      refs.forEach(function (r) { if (r.name) refLine(r); });
    }
    var dotLabels = [];  // value labels under (or over) survey dots, kept apart
    var ordered = series.filter(function (s) { return s.kind === "bars"; })
      .concat(series.filter(function (s) { return s.kind !== "bars" && s.kind !== "stack"; }));
    ordered.forEach(function (s) {
      var d = "";
      if (s.kind === "bars") {
        var w = Math.max(1.5, Math.min(28, spacing / (x1 - x0) * plotW * 0.7));
        s.pts.forEach(function (p) {
          if (p.v === null || isNaN(p.v)) return;
          el("path", { d: barPath(X(p.t), w, Y(0), Y(p.v)), "class": "bar-mark fill-" + s.slot }, svg);
        });
        var lastBar = s.pts[s.pts.length - 1];
        ends.push({ x: X(lastBar.t) + w / 2, y: Y(lastBar.v), v: lastBar.v, slot: s.slot, force: true, bar: true });
        return;
      }
      if (s.kind === "line" || s.kind === "total") {
        // Monthly or slower series break where an observation is missing (a gap of more than 1.5 times the usual
        // spacing), so a line never bridges data that are not there. Daily and weekly series break at gaps of more than
        // 45 days (a bond that did not trade for a year, say), and bridge shorter ones (holidays, thin trading).
        var steps = [];
        for (var k = 1; k < s.pts.length; k++) steps.push(s.pts[k].t - s.pts[k - 1].t);
        steps.sort(function (a, b) { return a - b; });
        var usual = steps.length ? steps[Math.floor(steps.length / 2)] : 0;
        var breakAfter = usual >= 25 * DAY ? 1.5 * usual : 45 * DAY;
        var trace = function (pts) {
          var path = "";
          pts.forEach(function (p, i) {
            var jump = i > 0 && p.t - pts[i - 1].t > breakAfter;
            path += (i && !jump ? "L" : "M") + X(p.t).toFixed(1) + "," + Y(p.v).toFixed(1);
            // A point cut off on both sides would draw nothing: mark it with a small dot.
            var next = pts[i + 1];
            var alone = (i === 0 || jump) && (!next || next.t - p.t > breakAfter);
            if (alone && pts.length > 1) el("circle", { cx: X(p.t), cy: Y(p.v), r: 2.5, "class": "dot-mark fill-" + s.slot }, svg);
          });
          return path;
        };
        // Projections (the IMF's, say) are dashed from spec.dashFrom on, joined to the last observed point.
        var dashT = spec.dashFrom && s.kind === "line" ? parse(spec.dashFrom) : null;
        var observed = dashT ? s.pts.filter(function (p) { return p.t < dashT; }) : s.pts;
        var projected = dashT ? s.pts.filter(function (p) { return p.t >= dashT; }) : [];
        if (projected.length && observed.length) projected.unshift(observed[observed.length - 1]);
        d = observed.length > 1 ? trace(observed) : "";
        if (projected.length > 1) el("path", { d: trace(projected), "class": "series-line dashed slot-" + s.slot }, svg);
      } else if (s.kind === "step") {
        s.pts.forEach(function (p, i) {
          d += i ? "H" + X(p.t).toFixed(1) + "V" + Y(p.v).toFixed(1) : "M" + X(p.t).toFixed(1) + "," + Y(p.v).toFixed(1);
        });
      } else if (s.kind === "segments") {
        s.pts.forEach(function (p, i) {
          d += (i ? "V" : "M" + X(p.t0).toFixed(1) + ",") + Y(p.v).toFixed(1) + "H" + X(p.t1).toFixed(1);
        });
      }
      if (d) el("path", { d: d, "class": s.kind === "total" ? "series-line total-line" : "series-line slot-" + s.slot + (s.dash ? " dashed" : "") }, svg);
      if (s.kind === "total") {
        // The total of a stack: a dark line with a dot on each period while they are few enough to see.
        if (s.pts.length <= 60) s.pts.forEach(function (p) { el("circle", { cx: X(p.t), cy: Y(p.v), r: 2.6, "class": "total-dot" }, svg); });
        var lastT = s.pts[s.pts.length - 1];
        ends.push({ x: X(lastT.t) + (spacing ? Math.min(14, spacing / (x1 - x0) * plotW * 0.35) : 0), y: Y(lastT.v), v: lastT.v,
                    slot: 0, force: true, bar: true, total: true });
        return;
      }
      if (s.kind === "dots" || s.kind === "points") {
        s.pts.forEach(function (p) {
          el("circle", { cx: X(p.t), cy: Y(p.v), r: 4.5, "class": "dot-mark fill-" + s.slot }, svg);
          if (s.kind === "points") return;  // points carry no value labels: the tooltip and the table have them
          // Each value goes under its dot, or over it when another dot's label is already there; with no room, the
          // value is left to the tooltip and the table.
          var x = X(p.t), spots = [Y(p.v) + 18, Y(p.v) - 10];
          for (var k = 0; k < spots.length; k++) {
            var free = dotLabels.every(function (b) { return Math.abs(b.x - x) > 34 || Math.abs(b.y - spots[k]) > 13; });
            if (free) {
              dotLabels.push({ x: x, y: spots[k] });
              var dl = el("text", { x: x, y: spots[k], "text-anchor": "middle", "class": "end-label" }, svg);
              dl.textContent = fmtVal(p.v, y, lang);
              break;
            }
          }
        });
      } else {
        var lastPt = s.pts[s.pts.length - 1];
        var lx = s.kind === "segments" ? X(lastPt.t1) : X(lastPt.t);
        // In a recession comparison the current episode ends mid-chart: its latest value is labeled all the same.
        ends.push({ x: lx, y: Y(lastPt.v), v: lastPt.v, slot: s.slot, force: spec.xfmt === "event" && s.slot === 1 });
      }
    });

    refs.forEach(function (r) {
      if (!r.name) return;  // an unnamed line (such as zero) needs no label: the axis gives its value
      var rl = el("text", { x: M.left + 6, y: Y(r.value) - 6, "class": "ref-label" }, svg);
      // A line can carry its own label, when the chart's unit does not fit it (a 3% target on a chart in points).
      rl.textContent = r.label || (r.name + " " + fmtVal(r.value, { unit: y.unit, decimals: r.value % 1 ? 1 : 0 }, lang, true));
    });

    // End labels: the latest value, skipped when it would collide with a higher-priority one.
    ends.sort(function (a, b) { return a.slot - b.slot; });
    var placed = [];
    ends.forEach(function (e) {
      if (!e.force && e.x < M.left + plotW - 2) return; // ends before the right edge: the tooltip carries it
      for (var i = 0; i < placed.length; i++) if (Math.abs(placed[i] - e.y) < 13) return;
      placed.push(e.y);
      if (!e.bar) el("circle", { cx: e.x, cy: e.y, r: 4, "class": "dot-mark fill-" + e.slot }, svg);
      var tl = el("text", { x: e.x + (e.bar ? 4 : 8), y: e.y + 4, "class": "end-label" + (e.total ? " total-label" : "") }, svg);
      tl.textContent = fmtVal(e.v, y, lang);
    });

    // Legend for two or more series: the colored key carries identity, never the text.
    if (full.length > 1) {
      full.forEach(function (s) {
        var item = document.createElement("span");
        item.className = "legend-item";
        var key = document.createElement("span");
        key.className = keyClass(s);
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
    var tol = spec.xfmt === "month" ? 20 * DAY : spec.xfmt === "quarter" || spec.xfmt === "event" ? 40 * DAY : spec.xfmt === "year" ? 200 * DAY : 45 * DAY;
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
      head.textContent = fmtDate(t, spec.xfmt, lang) +
        (spec.dashFrom && spec.projected && t >= Date.parse(spec.dashFrom) ? " (" + spec.projected + ")" : "");
      tip.appendChild(head);
      var rows = 0;
      // A stack's total comes first in the tooltip, then its parts.
      series.filter(function (s) { return s.kind === "total"; })
        .concat(series.filter(function (s) { return s.kind !== "total"; })).forEach(function (s) {
        var v = valueAt(s, t, tol);
        if (v === null) return;
        var row = document.createElement("div");
        row.className = "tt-row";
        var key = document.createElement("span");
        key.className = keyClass(s);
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

  // The range bar under a chart, as on FRED: the whole history in miniature with the window shown, handles to move
  // either end, the window itself to drag, a click outside it to move it there, and buttons for the last 1, 5 or 10
  // years or all of it. The chart, its y-axis included, follows the window; the handles work with the arrow keys
  // (a month, or a quarter on quarterly charts), Page Up and Page Down (a year), Home and End.
  var RANGE_TEXT = {
    es: { presets: [["1A", 1], ["5A", 5], ["10A", 10], ["Todo", 0]], start: "Inicio del período", end: "Fin del período",
          group: "Período del gráfico" },
    en: { presets: [["1Y", 1], ["5Y", 5], ["10Y", 10], ["Max", 0]], start: "Start of the period", end: "End of the period",
          group: "Chart period" }
  };
  var RANGE_H = 34, PAD = 7, YEAR = 365.25 * DAY;
  function yearsBefore(t, n) {  // the same calendar day n years earlier
    var d = new Date(t);
    return Date.UTC(d.getUTCFullYear() - n, d.getUTCMonth(), d.getUTCDate());
  }
  var pending = [];
  function redrawSoon(figure) {
    if (pending.indexOf(figure) < 0) pending.push(figure);
    if (pending.length > 1) return;
    (window.requestAnimationFrame || function (f) { return setTimeout(f, 16); })(function () {
      var list = pending;
      pending = [];
      list.forEach(function (fig) { try { draw(fig); } catch (err) { /* the table stays */ } });
    });
  }
  function svgEl(tag, attrs, parent) { return el(tag, attrs, parent); }
  var RANGE_YEARS = { es: [["10A", 10], ["20A", 20], ["Todo", 0]], en: [["10Y", 10], ["20Y", 20], ["Max", 0]] };
  function rangeBar(figure, spec, full, win) {
    var lang = spec.lang || "en", text = RANGE_TEXT[lang] || RANGE_TEXT.en;
    // Annual data: one or five years would show a handful of points, so the presets are decades.
    if (spec.xfmt === "year") text = { presets: RANGE_YEARS[lang] || RANGE_YEARS.en, start: text.start, end: text.end, group: text.group };
    var ext = extent(full), lo = ext[0], hi = ext[1];
    var bar = figure._range;
    if (!bar) {
      bar = document.createElement("div");
      bar.className = "range";
      bar.setAttribute("role", "group");
      bar.setAttribute("aria-label", text.group);
      var top = document.createElement("div");
      top.className = "range-top";
      var presets = document.createElement("div");
      presets.className = "range-presets";
      text.presets.forEach(function (pr) {
        if (pr[1] && (hi - lo) < pr[1] * YEAR * 1.05) return; // not that much history: the button would mean "all"
        var b = document.createElement("button");
        b.type = "button";
        b.textContent = pr[0];
        b.setAttribute("data-years", String(pr[1]));
        b.setAttribute("aria-pressed", "false");
        presets.appendChild(b);
      });
      var label = document.createElement("span");
      label.className = "range-label";
      top.appendChild(presets);
      top.appendChild(label);
      bar.appendChild(top);
      var svg = svgEl("svg", { "class": "range-track", height: RANGE_H, "aria-hidden": "false" }, bar);
      bar._bg = svgEl("rect", { "class": "range-bg", x: 0, y: 0, height: RANGE_H, rx: 4 }, svg);
      bar._lines = svgEl("g", {}, svg);
      bar._maskL = svgEl("rect", { "class": "range-mask", y: 0, height: RANGE_H }, svg);
      bar._maskR = svgEl("rect", { "class": "range-mask", y: 0, height: RANGE_H }, svg);
      bar._window = svgEl("rect", { "class": "range-window", y: 0.5, height: RANGE_H - 1, rx: 3 }, svg);
      bar._h = [0, 1].map(function (i) {
        var h = svgEl("rect", { "class": "range-handle", y: 7, width: 9, height: RANGE_H - 14, rx: 3, tabindex: 0,
                                role: "slider", "aria-label": i ? text.end : text.start }, svg);
        h.addEventListener("keydown", function (ev) { keyMove(i, ev); });
        return h;
      });
      bar._svg = svg;
      bar._label = label;
      bar._presets = presets;
      figure._range = bar;
      var body = figure.querySelector(".chart-body");
      body.parentNode.insertBefore(bar, body.nextSibling);

      var setWin = function (w) {
        figure._win = w;
        redrawSoon(figure);
        linkedFigures(figure).forEach(function (other) { other._win = w.slice(); redrawSoon(other); });
      };
      presets.addEventListener("click", function (ev) {
        var b = ev.target.closest("button[data-years]");
        if (!b) return;
        var years = +b.getAttribute("data-years");
        setWin(years ? [Math.max(bar._lo, yearsBefore(bar._hi, years)), bar._hi] : [bar._lo, bar._hi]);
      });
      var tAt = function (clientX) {
        var box = svg.getBoundingClientRect();
        var x = (clientX - box.left) * (bar._W / (box.width || bar._W));
        return bar._lo + (x - PAD) / Math.max(1, bar._W - 2 * PAD) * (bar._hi - bar._lo);
      };
      var drag = null;
      svg.addEventListener("pointerdown", function (ev) {
        var w = bar._win, t = tAt(ev.clientX), px = bar._X(t), a = bar._X(w[0]), b = bar._X(w[1]);
        var mode = Math.abs(px - a) <= 12 && px <= b ? "start" : Math.abs(px - b) <= 12 ? "end" : px > a && px < b ? "pan" : "jump";
        if (mode === "jump") {
          var len = w[1] - w[0], s0 = Math.min(Math.max(t - len / 2, bar._lo), bar._hi - len);
          w = [s0, s0 + len];
          setWin(w);
          mode = "pan";
        }
        drag = { mode: mode, t: t, w: w.slice() };
        try { svg.setPointerCapture(ev.pointerId); } catch (err) { /* older browsers */ }
        ev.preventDefault();
      });
      svg.addEventListener("pointermove", function (ev) {
        if (!drag) return;
        var d = tAt(ev.clientX) - drag.t, a = drag.w[0], b = drag.w[1], min = bar._min;
        if (drag.mode === "start") a = Math.min(Math.max(drag.w[0] + d, bar._lo), b - min);
        else if (drag.mode === "end") b = Math.max(Math.min(drag.w[1] + d, bar._hi), a + min);
        else { var len = b - a; a = Math.min(Math.max(drag.w[0] + d, bar._lo), bar._hi - len); b = a + len; }
        setWin([a, b]);
      });
      var stop = function () { drag = null; };
      svg.addEventListener("pointerup", stop);
      svg.addEventListener("pointercancel", stop);
      var keyMove = function (i, ev) {
        var w = bar._win.slice(), step = bar._step, delta = 0;
        if (ev.key === "ArrowLeft" || ev.key === "ArrowDown") delta = -step;
        else if (ev.key === "ArrowRight" || ev.key === "ArrowUp") delta = step;
        else if (ev.key === "PageDown") delta = -YEAR;
        else if (ev.key === "PageUp") delta = YEAR;
        else if (ev.key === "Home") delta = (i ? w[0] + bar._min : bar._lo) - w[i];
        else if (ev.key === "End") delta = (i ? bar._hi : w[1] - bar._min) - w[i];
        else return;
        ev.preventDefault();
        if (i === 0) w[0] = Math.min(Math.max(w[0] + delta, bar._lo), w[1] - bar._min);
        else w[1] = Math.max(Math.min(w[1] + delta, bar._hi), w[0] + bar._min);
        setWin(w);
      };
    }
    layoutRange(figure, bar, spec, full, win || [lo, hi], lo, hi);
  }
  function layoutRange(figure, bar, spec, full, win, lo, hi) {
    var lang = spec.lang || "en";
    var W = Math.max(bar.clientWidth, 200);
    var X = function (t) { return PAD + (t - lo) / ((hi - lo) || 1) * (W - 2 * PAD); };
    bar._lo = lo; bar._hi = hi; bar._W = W; bar._X = X; bar._win = win;
    bar._step = spec.xfmt === "quarter" ? 91 * DAY : 31 * DAY;
    bar._min = Math.min(hi - lo, spec.xfmt === "quarter" ? 2 * YEAR : spec.xfmt === "day" ? 90 * DAY : YEAR);
    bar._svg.setAttribute("viewBox", "0 0 " + W + " " + RANGE_H);
    bar._svg.setAttribute("width", W);
    bar._bg.setAttribute("width", W);
    // The miniature: every series, faint, on one scale; redrawn only when the width changes.
    if (bar._drawnW !== W) {
      bar._drawnW = W;
      bar._lines.textContent = "";
      // A stack of contributions is summed up by its total alone.
      var mini = full.some(function (s) { return s.kind === "total"; })
        ? full.filter(function (s) { return s.kind === "total"; }) : full;
      var lowV = Infinity, highV = -Infinity;
      mini.forEach(function (s) { s.pts.forEach(function (p) { if (p.v < lowV) lowV = p.v; if (p.v > highV) highV = p.v; }); });
      var Yr = function (v) { return 4 + (highV - v) / ((highV - lowV) || 1) * (RANGE_H - 8); };
      mini.forEach(function (s) {
        var d = "", px = -1;
        s.pts.forEach(function (p, i) {
          var x = X(p.t !== undefined ? p.t : p.t0);
          if (i && Math.abs(x - px) < 0.6 && i < s.pts.length - 1) return; // one point per pixel is enough
          px = x;
          d += (d ? "L" : "M") + x.toFixed(1) + "," + Yr(p.v).toFixed(1);
        });
        if (d) svgEl("path", { d: d, "class": s.kind === "total" ? "range-line range-ink" : "range-line slot-" + s.slot }, bar._lines);
      });
    }
    var a = X(win[0]), b = X(win[1]);
    bar._maskL.setAttribute("x", PAD); bar._maskL.setAttribute("width", Math.max(0, a - PAD));
    bar._maskR.setAttribute("x", b); bar._maskR.setAttribute("width", Math.max(0, W - PAD - b));
    bar._window.setAttribute("x", a); bar._window.setAttribute("width", Math.max(1, b - a));
    var unit = spec.xfmt === "quarter" || spec.xfmt === "year" ? spec.xfmt : "month";
    [win[0], win[1]].forEach(function (t, i) {
      var h = bar._h[i];
      h.setAttribute("x", (i ? b : a) - 4.5);
      h.setAttribute("aria-valuemin", Math.round(lo / DAY));
      h.setAttribute("aria-valuemax", Math.round(hi / DAY));
      h.setAttribute("aria-valuenow", Math.round(t / DAY));
      h.setAttribute("aria-valuetext", fmtDate(t, unit, lang));
    });
    bar._label.textContent = fmtDate(win[0], unit, lang) + " \u2013 " + fmtDate(win[1], unit, lang);
    var buttons = bar._presets.querySelectorAll("button");
    for (var i = 0; i < buttons.length; i++) {
      var years = +buttons[i].getAttribute("data-years");
      var target = years ? Math.max(lo, yearsBefore(hi, years)) : lo;
      var on = Math.abs(win[1] - hi) < 3 * DAY && Math.abs(win[0] - target) < 20 * DAY;
      buttons[i].setAttribute("aria-pressed", on ? "true" : "false");
    }
  }

  function showCurrentNavSoon() { setTimeout(function () { if (typeof showCurrentNav === "function") showCurrentNav(); }, 0); }

  function drawAll() {
    var figures = document.querySelectorAll(".lang-version:not([hidden]) figure.chart");
    for (var i = 0; i < figures.length; i++) {
      try { draw(figures[i]); } catch (err) { /* leave the data table as the fallback */ }
    }
  }

  // Language: Spanish by default; ?lang=en (or the older #en) in the address, or the reader's last choice.
  // Links in the English version carry ?lang=en, so the choice follows the reader from page to page.
  var KEY = "chilelatido-lang";
  function current() { return document.documentElement.lang === "en" ? "en" : "es"; }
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
    if (remember) showCurrentNavSoon();
    if (remember) {
      try { localStorage.setItem(KEY, code); } catch (err) { /* storage may be off */ }
      try {
        var hash = location.hash === "#en" || location.hash === "#es" ? "" : swapAnchor(location.hash, code);
        history.replaceState(null, "", location.pathname + (code === "en" ? "?lang=en" : "") + hash);
      } catch (err) { /* ignore */ }
    }
    drawAll();
  }
  // In-page ids are plain in Spanish and start with "en-" in English. Charts' ids carry their language either way
  // ("es-chart-x", "en-chart-x"), so a link to a chart opens it in whichever language the reader sees.
  function swapAnchor(hash, code) {
    if (!hash || hash.length < 2) return "";
    var id = decodeURIComponent(hash.slice(1));
    var chart = /^(es|en)-(chart-.+)$/.exec(id);
    if (chart) return "#" + code + "-" + chart[2];
    id = id.replace(/^en-/, "");
    return "#" + (code === "en" ? "en-" + id : id);
  }
  function initialLang() {
    var match = /[?&]lang=(en|es)\b/.exec(location.search);
    if (match) return match[1];
    var hash = (location.hash || "").replace("#", "");
    if (hash === "en" || hash === "es") return hash;
    try { var saved = localStorage.getItem(KEY); if (saved === "en" || saved === "es") return saved; } catch (err) { /* ignore */ }
    return "es";
  }
  var toggles = document.querySelectorAll(".lang-toggle");
  for (var b = 0; b < toggles.length; b++) {
    toggles[b].hidden = false;
    toggles[b].addEventListener("click", function () {
      setLang(this.getAttribute("data-lang") || (current() === "es" ? "en" : "es"), true);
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
    if (typeof markNavOverflow === "function") markNavOverflow();
    clearTimeout(timer);
    timer = setTimeout(drawAll, 120);
  }
  // Calendar: show only the releases that update numbers on this site, or all of them.
  var filters = document.querySelectorAll(".cal-filter");
  for (var c = 0; c < filters.length; c++) {
    filters[c].hidden = false;
    filters[c].addEventListener("click", function () {
      var version = this.closest(".lang-version");
      var on = this.getAttribute("aria-pressed") !== "true";
      this.setAttribute("aria-pressed", on ? "true" : "false");
      this.textContent = this.getAttribute(on ? "data-on" : "data-off");
      if (version) version.classList.toggle("site-only", on);
    });
  }

  // Levels and changes: a switch holds one figure per view and buttons that show one of them. Both language versions of
  // a chart follow the reader's choice, and a figure is drawn when it is shown (a hidden one has no width).
  // A view can hold more than one figure (small multiples on the same dates): each figure names its view in data-view.
  function viewOf(fig, k) {
    var v = fig.getAttribute("data-view");
    return v === null ? k : +v;
  }
  function showView(key, index) {
    var groups = document.querySelectorAll('.chart-switch[data-key="' + key + '"]');
    for (var g = 0; g < groups.length; g++) {
      var figs = groups[g].querySelectorAll("figure.chart");
      var buttons = groups[g].querySelectorAll(".view-buttons button");
      if (index < 0 || index >= (buttons.length || figs.length)) continue;
      // The view shown next keeps the period the reader chose on the other one.
      var win = null;
      for (var k = 0; k < figs.length; k++) if (!figs[k].hidden && figs[k]._win && viewOf(figs[k], k) !== index) win = figs[k]._win;
      var shown = [];
      for (var i = 0; i < figs.length; i++) {
        var on = viewOf(figs[i], i) === index;
        figs[i].hidden = !on;
        if (on) { if (win) figs[i]._win = win.slice(); shown.push(figs[i]); }
      }
      for (var j = 0; j < buttons.length; j++) buttons[j].setAttribute("aria-pressed", j === index ? "true" : "false");
      shown.forEach(function (fig) { try { draw(fig); } catch (err) { /* the data table stays as the fallback */ } });
    }
  }
  // The other figures shown with this one in a view of small multiples: they move their period with it.
  function linkedFigures(figure) {
    var group = figure.closest ? figure.closest(".chart-switch") : null, view = figure.getAttribute("data-view");
    if (!group || view === null) return [];
    return Array.prototype.filter.call(group.querySelectorAll('figure.chart[data-view="' + view + '"]'),
                                       function (f) { return f !== figure; });
  }
  var switches = document.querySelectorAll(".chart-switch");
  for (var w = 0; w < switches.length; w++) {
    var bar = switches[w].querySelector(".view-buttons");
    if (!bar) continue;
    bar.hidden = false;
    bar.addEventListener("click", function (ev) {
      var button = ev.target.closest("button[data-view]");
      if (!button) return;
      showView(this.parentNode.getAttribute("data-key"), +button.getAttribute("data-view"));
    });
  }
  // A link to a chart in a view that is not shown (from the search box, say) shows that view first.
  function reveal(id) {
    var target = id ? document.getElementById(id) : null;
    if (!target) return null;
    var figure = target.closest("figure.chart");
    var group = figure ? figure.closest(".chart-switch") : null;
    if (group && figure.hidden) {
      var figs = group.querySelectorAll("figure.chart");
      for (var i = 0; i < figs.length; i++) if (figs[i] === figure) showView(group.getAttribute("data-key"), viewOf(figure, i));
    }
    return target;
  }
  function goToHash() {
    var hash = swapAnchor(location.hash, current());
    var target = hash ? reveal(hash.slice(1)) : null;
    if (target && target.offsetParent !== null) target.scrollIntoView();
  }
  window.addEventListener("hashchange", function () {
    var hash = (location.hash || "").replace("#", "");
    if (hash !== "en" && hash !== "es") goToHash();
  });

  // Pickers (Internacional, Comparar países, and the regions on Actividad and Empleo): chips name what the charts of
  // a switch draw, each with a remove button, and a list adds another, up to four. Each chart's spec carries all of
  // them in "pool". The chosen ones become its series, each keeping its color (slot) while it stays chosen, so a change
  // never repaints the others, and a new one takes the color that was freed. A chart's "fixed" series (a gray
  // reference such as the national figure) stay drawn, under the chosen ones. Both language versions share the
  // choice, which this browser remembers for every page with a picker of the same key. The data table and the CSV
  // link follow it.
  var PICKS = {};
  function pickerState(box) {
    var key = box.getAttribute("data-key"), target = box.getAttribute("data-target");
    if (PICKS[key]) {
      if (PICKS[key].targets.indexOf(target) < 0) PICKS[key].targets.push(target);
      return PICKS[key];
    }
    var max = +box.getAttribute("data-max") || 4, valid = {}, picks = [];
    var options = box.querySelectorAll("select.picker-add option");
    for (var i = 0; i < options.length; i++) if (options[i].value) valid[options[i].value] = true;
    try {
      var saved = JSON.parse(window.localStorage.getItem("latido-picks-" + key) || "null");
      if (Object.prototype.toString.call(saved) === "[object Array]") {
        var codes = {}, slots = {};
        saved.forEach(function (p) {
          if (!p || typeof p[0] !== "string" || !valid[p[0]] || codes[p[0]]) return;
          var slot = +p[1];
          if (!(slot >= 1 && slot <= max) || slots[slot]) return;
          codes[p[0]] = slots[slot] = true;
          picks.push([p[0], slot]);
        });
      }
    } catch (err) { picks = []; }
    if (!picks.length) {
      picks = (box.getAttribute("data-default") || "").split(",").filter(function (c) { return valid[c]; })
        .slice(0, max).map(function (c, n) { return [c, n + 1]; });
    }
    PICKS[key] = { key: key, max: max, picks: picks.slice(0, max), targets: [target] };
    return PICKS[key];
  }
  function freeSlot(state) {
    var used = {};
    state.picks.forEach(function (p) { used[p[1]] = true; });
    for (var n = 1; n <= state.max; n++) if (!used[n]) return n;
    return 0;
  }
  function bySlot(state) {
    return state.picks.slice().sort(function (a, b) { return a[1] - b[1]; });
  }
  function valueOn(pts, t) {
    for (var i = 0; i < pts.length; i++) if (pts[i].t === t) return pts[i].v;
    return null;
  }
  function fillTable(figure, spec) {
    var table = figure.querySelector(".chart-table table");
    if (!table) return;
    var lang = spec.lang || "en", y = spec.y || { unit: "", decimals: 1 }, series = normalize(spec);
    var projected = spec.dashFrom ? Date.parse(spec.dashFrom) : Infinity;
    var seen = {};
    series.forEach(function (s) { s.pts.forEach(function (p) { seen[p.t] = true; }); });
    var times = Object.keys(seen).map(Number).sort(function (a, b) { return b - a; }).slice(0, 14);
    var head = table.querySelector("thead tr"), body = table.querySelector("tbody");
    head.textContent = "";
    body.textContent = "";
    var cell = function (tag, text, parent, cls) {
      var c = document.createElement(tag);
      c.textContent = text;
      if (tag === "th") c.setAttribute("scope", parent === head ? "col" : "row");
      if (cls) c.className = cls;
      parent.appendChild(c);
    };
    cell("th", lang === "es" ? "Período" : "Period", head);
    series.forEach(function (s) { cell("th", s.name, head); });
    times.forEach(function (t) {
      var tr = document.createElement("tr");
      cell("th", fmtDate(t, spec.xfmt, lang) + (t >= projected && spec.projected ? " (" + spec.projected + ")" : ""), tr);
      series.forEach(function (s) { cell("td", fmtVal(valueOn(s.pts, t), y, lang), tr, "num"); });
      body.appendChild(tr);
    });
  }
  function fillCsv(figure, spec) {
    var link = figure.querySelector(".chart-download a");
    if (!link || !window.Blob || !window.URL) return;
    var lang = spec.lang || "en", series = normalize(spec), seen = {};
    series.forEach(function (s) { s.pts.forEach(function (p) { seen[p.t] = true; }); });
    var quote = function (x) { return /[",]/.test(x) ? '"' + x.replace(/"/g, '""') + '"' : x; };
    var lines = [[lang === "es" ? "fecha" : "date"].concat(series.map(function (s) { return quote(s.name); })).join(",")];
    Object.keys(seen).map(Number).sort(function (a, b) { return a - b; }).forEach(function (t) {
      lines.push([new Date(t).toISOString().slice(0, 10)].concat(series.map(function (s) {
        var v = valueOn(s.pts, t);
        return v === null || v === undefined ? "" : String(v);
      })).join(","));
    });
    if (link._blob) URL.revokeObjectURL(link._blob);
    link._blob = URL.createObjectURL(new Blob([lines.join("\n") + "\n"], { type: "text/csv" }));
    link.href = link._blob;
    var body = figure.querySelector(".chart-body");
    link.setAttribute("download", (body ? body.id : "datos") + ".csv");
  }
  function renderPicker(box, state) {
    var list = box.querySelector(".picks"), select = box.querySelector("select.picker-add");
    if (!list || !select) return;
    var options = select.querySelectorAll("option"), names = {}, chosen = {};
    for (var i = 0; i < options.length; i++) if (options[i].value) names[options[i].value] = options[i].textContent;
    list.textContent = "";
    bySlot(state).forEach(function (p) {
      chosen[p[0]] = true;
      var name = names[p[0]] || p[0];
      var li = document.createElement("li");
      li.className = "pick";
      li.setAttribute("data-code", p[0]);
      li.setAttribute("data-slot", String(p[1]));
      var swatch = document.createElement("span");
      swatch.className = "pick-swatch";
      swatch.setAttribute("aria-hidden", "true");
      var label = document.createElement("span");
      label.className = "pick-name";
      label.textContent = name;
      var remove = document.createElement("button");
      remove.type = "button";
      remove.className = "pick-remove";
      remove.setAttribute("aria-label", (box.getAttribute("data-remove") || "") + " " + name);
      remove.textContent = "\u00d7";
      remove.disabled = state.picks.length <= 1;  // at least one economy stays on the chart
      li.appendChild(swatch);
      li.appendChild(label);
      li.appendChild(remove);
      list.appendChild(li);
    });
    for (var j = 0; j < options.length; j++) if (options[j].value) options[j].disabled = !!chosen[options[j].value];
    var full = state.picks.length >= state.max;
    select.disabled = full;
    select.value = "";
    if (options.length && !options[0].value) {
      options[0].textContent = box.getAttribute(full ? "data-full" : "data-add") || options[0].textContent;
    }
    box.hidden = false;
  }
  function applyPicks(state) {
    var boxes = document.querySelectorAll('.picker[data-key="' + state.key + '"]');
    for (var b = 0; b < boxes.length; b++) renderPicker(boxes[b], state);
    var figures = [], ordered = bySlot(state);
    state.targets.forEach(function (target) {
      var found = document.querySelectorAll('.chart-switch[data-key="' + target + '"] figure.chart');
      for (var f = 0; f < found.length; f++) figures.push(found[f]);
    });
    for (var g = 0; g < figures.length; g++) {
      var figure = figures[g];
      var spec = figure._spec || (figure._spec = JSON.parse(figure.querySelector(".chart-spec").textContent));
      var byCode = {};
      (spec.pool || []).forEach(function (p) { byCode[p.code] = p; });
      spec.series = (spec.fixed || []).concat(ordered.filter(function (p) { return byCode[p[0]]; })
        .map(function (p) { return { name: byCode[p[0]].name, slot: p[1], kind: "line", d: byCode[p[0]].d }; }));
      figure._full = null;
      try { fillTable(figure, spec); fillCsv(figure, spec); } catch (err) { /* the table keeps its last content */ }
      var chartBody = figure.querySelector(".chart-body");
      if (chartBody && chartBody.clientWidth) { try { draw(figure); } catch (err) { /* the table stays */ } }
    }
    try { window.localStorage.setItem("latido-picks-" + state.key, JSON.stringify(state.picks)); } catch (err) { /* private mode */ }
  }
  var pickerBoxes = document.querySelectorAll(".picker");
  for (var pk = 0; pk < pickerBoxes.length; pk++) {
    (function (box) {
      var state = pickerState(box);
      box.addEventListener("change", function (ev) {
        var select = ev.target;
        if (!select || !select.classList || !select.classList.contains("picker-add") || !select.value) return;
        var code = select.value, known = state.picks.some(function (p) { return p[0] === code; });
        if (!known && state.picks.length < state.max) state.picks.push([code, freeSlot(state)]);
        applyPicks(state);
        select.focus();
      });
      box.addEventListener("click", function (ev) {
        var button = ev.target && ev.target.closest ? ev.target.closest(".pick-remove") : null;
        if (!button || button.disabled) return;
        var item = button.closest(".pick"), code = item ? item.getAttribute("data-code") : null;
        if (!code || state.picks.length <= 1) return;
        state.picks = state.picks.filter(function (p) { return p[0] !== code; });
        applyPicks(state);
        var select = box.querySelector("select.picker-add");
        if (select) select.focus();  // the button is gone: keep the keyboard in the picker
      });
    })(pickerBoxes[pk]);
  }
  Object.keys(PICKS).forEach(function (k) { applyPicks(PICKS[k]); });

  // On narrow screens the menu scrolls sideways: bring the current page's item into view.
  // The menu scrolls sideways only when its items do not fit: mark it then, so it fades at the right edge as a hint.
  function markNavOverflow() {
    var navs = document.querySelectorAll(".site-nav");
    for (var i = 0; i < navs.length; i++) {
      var list = navs[i].querySelector("ul"), items = list ? list.querySelectorAll("li") : [];
      if (!items.length || !list.clientWidth) continue;
      var end = items[items.length - 1].getBoundingClientRect().right - list.getBoundingClientRect().left + list.scrollLeft;
      navs[i].classList.toggle("scrolls", end > list.clientWidth + 1);
    }
  }
  function showCurrentNav() {
    markNavOverflow();
    var links = document.querySelectorAll(".lang-version:not([hidden]) .site-nav a[aria-current]");
    for (var i = 0; i < links.length; i++) {
      var list = links[i].closest("ul");
      if (!list) continue;
      // The item's position inside the scrolling list, whatever element it is measured from.
      var left = links[i].getBoundingClientRect().left - list.getBoundingClientRect().left + list.scrollLeft;
      var right = left + links[i].offsetWidth;
      if (left < list.scrollLeft || right > list.scrollLeft + list.clientWidth - 24) list.scrollLeft = Math.max(0, left - 4);
    }
  }
  var start = initialLang();
  setLang(start, false);
  showCurrentNav();
  // The web font changes the items' widths when it arrives: place the current item again then.
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(showCurrentNav);
  if (location.hash && location.hash !== "#en" && location.hash !== "#es") goToHash();
  lastWidth = document.documentElement.clientWidth;
  window.addEventListener("resize", onResize);
  // A page opened in a hidden tab has no width yet: draw when it is shown.
  document.addEventListener("visibilitychange", function () { if (!document.hidden) drawAll(); });

  // For the tools (site/static/tools.js): a figure's spec, and drawing it again with new series, its table and CSV
  // following. A figure in the hidden language keeps the new series and is drawn when its language is shown.
  window.LatidoCharts = {
    spec: function (figure) {
      return figure._spec || (figure._spec = JSON.parse(figure.querySelector(".chart-spec").textContent));
    },
    update: function (figure, spec) {
      figure._spec = spec;
      figure._full = null;
      try { fillTable(figure, spec); fillCsv(figure, spec); } catch (err) { /* the table keeps its last content */ }
      var body = figure.querySelector(".chart-body");
      if (body && body.clientWidth) { try { draw(figure); } catch (err) { /* the table stays */ } }
    }
  };
})();

// Acerca de: the suggestions form brings readers back with ?enviado=1. Show the thank-you note in the version on screen.
(function () {
  if (!/[?&]enviado=1(&|$)/.test(location.search)) return;
  setTimeout(function () {
    document.querySelectorAll('.form-thanks').forEach(function (el) { el.hidden = false; });
    var shown = document.querySelector('.lang-version:not([hidden]) .form-thanks');
    if (shown) shown.scrollIntoView({ block: 'center' });
  }, 0);
})();

// Chart tools: download a chart as a PNG, copy it as an image, or copy a link to it. The image is
// built from the chart on screen (the view and period the reader chose): the panel's title, the chart's caption and
// legend, the chart, and the site's name and address, in the page's colors and the site's typeface.
(function () {
  var NS = "http://www.w3.org/2000/svg";
  var PROPS = ["fill", "fill-opacity", "stroke", "stroke-width", "stroke-opacity", "stroke-dasharray", "stroke-linecap",
               "stroke-linejoin", "paint-order", "opacity", "font-size", "font-weight", "font-family", "font-stretch",
               "font-variant-numeric", "letter-spacing", "text-anchor", "dominant-baseline", "visibility", "display"];
  var SCALE = 2;
  var fontData = null;

  function fontFace() {
    // The site's font, embedded in the image (an SVG drawn as an image cannot reach the page's fonts).
    if (fontData) return fontData;
    var link = document.querySelector('link[rel="preload"][as="font"]');
    if (!link || !window.fetch || !window.FileReader) return (fontData = Promise.resolve(""));
    fontData = fetch(link.href).then(function (r) { return r.ok ? r.blob() : null; }).then(function (blob) {
      if (!blob) return "";
      return new Promise(function (resolve) {
        var reader = new FileReader();
        reader.onload = function () {
          resolve('@font-face { font-family: "Archivo"; font-weight: 100 900; font-stretch: 62% 125%; src: url(' +
                  reader.result + ') format("woff2"); }');
        };
        reader.onerror = function () { resolve(""); };
        reader.readAsDataURL(blob);
      });
    }).catch(function () { return ""; });
    return fontData;
  }

  function inline(src, dst) {
    var cs = getComputedStyle(src), style = [];
    for (var i = 0; i < PROPS.length; i++) {
      var v = cs.getPropertyValue(PROPS[i]);
      if (v) style.push(PROPS[i] + ":" + v);
    }
    dst.setAttribute("style", style.join(";"));
    dst.removeAttribute("class");
    for (var k = 0; k < src.children.length && k < dst.children.length; k++) inline(src.children[k], dst.children[k]);
  }

  function esc(text) {
    return String(text).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  function wrap(ctx, text, width) {
    var words = String(text).split(/\s+/), lines = [], line = "";
    for (var i = 0; i < words.length; i++) {
      var next = line ? line + " " + words[i] : words[i];
      if (line && ctx.measureText(next).width > width) { lines.push(line); line = words[i]; } else line = next;
    }
    if (line) lines.push(line);
    return lines;
  }

  function panelTitle(figure) {
    var card = figure.closest(".q-card");
    var h = card ? card.querySelector(".q-text h3, :scope > h3, :scope > h2") : null;
    if (!h) {
      var section = figure.closest("section");
      h = section ? section.querySelector("h2") : null;
    }
    return h ? h.textContent.trim() : "";
  }

  function figureImage(figure, address) {
    var body = figure.querySelector(".chart-body");
    var svg = body ? body.querySelector("svg") : null;
    if (!svg) return null;
    var cs = getComputedStyle(figure);
    var paper = cs.getPropertyValue("--paper").trim() || "#ffffff";
    var ink = cs.getPropertyValue("--ink").trim() || "#182033";
    var slate = cs.getPropertyValue("--slate").trim() || "#586377";
    var family = '"Archivo", "Helvetica Neue", Arial, sans-serif';
    var vb = svg.viewBox && svg.viewBox.baseVal ? svg.viewBox.baseVal : null;
    var w = vb && vb.width ? vb.width : svg.getBoundingClientRect().width;
    var h = vb && vb.height ? vb.height : svg.getBoundingClientRect().height;
    var pad = 24, width = Math.round(w + 2 * pad);
    var measure = document.createElement("canvas").getContext("2d");
    var parts = [], y = pad;
    var title = panelTitle(figure), caption = (figure.querySelector("figcaption") || {}).textContent || "";
    measure.font = "650 19px " + family;
    wrap(measure, title, w).forEach(function (line) {
      y += 21;
      parts.push('<text x="' + pad + '" y="' + y + '" fill="' + ink + '" font-size="19" font-weight="650">' + esc(line) + "</text>");
    });
    if (title) y += 6;
    measure.font = "500 14px " + family;
    wrap(measure, caption.trim(), w).forEach(function (line) {
      y += 18;
      parts.push('<text x="' + pad + '" y="' + y + '" fill="' + ink + '" font-size="14" font-weight="500">' + esc(line) + "</text>");
    });
    // The legend: each key as the page draws it (a short line, a square or a dot) in its computed color.
    var items = figure.querySelectorAll(".chart-legend .legend-item");
    if (items.length) {
      y += 10;
      measure.font = "400 13px " + family;
      var x = pad, rowY = y + 12;
      for (var i = 0; i < items.length; i++) {
        var key = items[i].querySelector(".legend-key"), name = items[i].textContent.trim();
        var kcs = key ? getComputedStyle(key) : null;
        var dot = key && key.classList.contains("dot"), bar = key && key.classList.contains("bar");
        var color = kcs ? (dot || bar ? kcs.backgroundColor : kcs.borderTopColor) : ink;
        var size = (dot ? 8 : bar ? 10 : 16) + 6 + measure.measureText(name).width;
        if (x > pad && x + size > pad + w) { x = pad; rowY += 18; }
        if (dot) parts.push('<circle cx="' + (x + 4) + '" cy="' + (rowY - 4) + '" r="4" fill="' + color + '"/>');
        else if (bar) parts.push('<rect x="' + x + '" y="' + (rowY - 9) + '" width="10" height="10" rx="1" fill="' + color + '"/>');
        else parts.push('<line x1="' + x + '" x2="' + (x + 16) + '" y1="' + (rowY - 4) + '" y2="' + (rowY - 4) +
                        '" stroke="' + color + '" stroke-width="2.5" stroke-linecap="round"/>');
        var tx = x + (dot ? 8 : bar ? 10 : 16) + 6;
        parts.push('<text x="' + tx + '" y="' + rowY + '" fill="' + slate + '" font-size="13">' + esc(name) + "</text>");
        x += size + 16;
      }
      y = rowY + 2;
    }
    y += 8;
    var copy = svg.cloneNode(true);
    inline(svg, copy);
    copy.setAttribute("x", pad);
    copy.setAttribute("y", y);
    copy.setAttribute("width", w);
    copy.setAttribute("height", h);
    copy.removeAttribute("aria-hidden");
    var chart = new XMLSerializer().serializeToString(copy);
    y += h + 22;
    var site = document.documentElement.lang === "en" ? "Latido: Economic Indicators for Chile"
                                                       : "Latido: Indicadores Económicos de Chile";
    var where = address || (location.host + location.pathname);
    parts.push('<line x1="' + pad + '" x2="' + (pad + w) + '" y1="' + (y - 14) + '" y2="' + (y - 14) + '" stroke="' +
               (cs.getPropertyValue("--rule").trim() || "#d8dde6") + '" stroke-width="1"/>');
    parts.push('<text x="' + pad + '" y="' + y + '" fill="' + ink + '" font-size="12.5" font-weight="650">' + esc(site) + "</text>");
    parts.push('<text x="' + (pad + w) + '" y="' + y + '" fill="' + slate + '" font-size="12.5" text-anchor="end">' + esc(where) + "</text>");
    var height = Math.round(y + pad - 6);
    return { width: width, height: height, body: '<rect width="100%" height="100%" fill="' + paper + '"/>' +
             parts.join("") + chart, family: family };
  }

  function png(figure, address) {
    var image = figureImage(figure, address);
    if (!image) return Promise.reject(new Error("no chart"));
    return fontFace().then(function (face) {
      var svgText = '<svg xmlns="' + NS + '" width="' + image.width + '" height="' + image.height + '" viewBox="0 0 ' +
        image.width + " " + image.height + '"><style>' + face + " text { font-family: " + image.family +
        "; font-variant-numeric: tabular-nums; }</style>" + image.body + "</svg>";
      return new Promise(function (resolve, reject) {
        var img = new Image();
        img.onload = function () {
          setTimeout(function () { // let the embedded font settle before drawing
            var canvas = document.createElement("canvas");
            canvas.width = image.width * SCALE;
            canvas.height = image.height * SCALE;
            var ctx = canvas.getContext("2d");
            ctx.scale(SCALE, SCALE);
            ctx.drawImage(img, 0, 0, image.width, image.height);
            canvas.toBlob(function (blob) { if (blob) resolve(blob); else reject(new Error("png")); }, "image/png");
          }, 60);
        };
        img.onerror = function () { reject(new Error("svg")); };
        img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svgText);
      });
    });
  }

  function chartName(figure) {
    var body = figure.querySelector(".chart-body");
    return "latido-" + (body ? body.id.replace(/^(es|en)-/, "") : "grafico") + ".png";
  }

  function say(tools, key) {
    var status = tools.querySelector(".tool-status");
    if (!status) return;
    status.textContent = tools.getAttribute("data-" + key) || "";
    clearTimeout(status._t);
    status._t = setTimeout(function () { status.textContent = ""; }, 3000);
  }

  function copyText(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) return navigator.clipboard.writeText(text);
    return new Promise(function (resolve, reject) {
      var area = document.createElement("textarea");
      area.value = text;
      area.setAttribute("readonly", "");
      area.style.position = "fixed";
      area.style.opacity = "0";
      document.body.appendChild(area);
      area.select();
      var ok = false;
      try { ok = document.execCommand("copy"); } catch (err) { ok = false; }
      area.remove();
      if (ok) resolve(); else reject(new Error("copy"));
    });
  }

  function linkTo(figure) {
    var body = figure.querySelector(".chart-body");
    var lang = document.documentElement.lang === "en" ? "en" : "es";
    return location.origin + location.pathname + (lang === "en" ? "?lang=en" : "") + "#" + (body ? body.id : "");
  }

  function act(button) {
    var tools = button.closest(".chart-tools"), figure = button.closest("figure.chart");
    if (!tools || !figure) return;
    var tool = button.getAttribute("data-tool");
    if (tool === "link") {
      copyText(linkTo(figure)).then(function () { say(tools, "linked"); }, function () { say(tools, "failed"); });
    } else if (tool === "png") {
      png(figure).then(function (blob) {
        var a = document.createElement("a");
        a.href = URL.createObjectURL(blob);
        a.download = chartName(figure);
        document.body.appendChild(a);
        a.click();
        setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 1500);
      }, function () { say(tools, "failed"); });
    } else if (tool === "copy") {
      if (!navigator.clipboard || !navigator.clipboard.write || !window.ClipboardItem) { say(tools, "nocopy"); return; }
      // The item is made at once, inside the click, with the image still to come (Safari asks for that).
      var item;
      try { item = new ClipboardItem({ "image/png": png(figure) }); } catch (err) { say(tools, "nocopy"); return; }
      navigator.clipboard.write([item]).then(function () { say(tools, "copied"); }, function () { say(tools, "nocopy"); });
    }
  }

  // For the emails (chilelatido/mail/images.py): the chart with this id as the PNG the download button makes, as a
  // data URL, with the published page's address in its footer.
  window.latidoChartImage = function (id, address) {
    var body = document.getElementById(id);
    var figure = body ? body.closest("figure.chart") : null;
    if (!figure) return Promise.reject(new Error("no chart " + id));
    return png(figure, address).then(function (blob) {
      return new Promise(function (resolve, reject) {
        var reader = new FileReader();
        reader.onload = function () { resolve(reader.result); };
        reader.onerror = function () { reject(new Error("read")); };
        reader.readAsDataURL(blob);
      });
    });
  };

  var all = document.querySelectorAll(".chart-tools");
  for (var i = 0; i < all.length; i++) all[i].hidden = false;
  document.addEventListener("click", function (ev) {
    var button = ev.target.closest ? ev.target.closest(".chart-tools button[data-tool]") : null;
    if (button) act(button);
  });
})();
