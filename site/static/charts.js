/* ChileLatido charts and language. Each figure carries a JSON spec; this draws it as SVG at the
   container's width. Kinds: line, step (policy rates), bars (rounded at the data end, square at
   zero), dots (survey medians) and segments (swap-implied path); specs with "xy" are x-y paths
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
    var spec = JSON.parse(figure.querySelector(".chart-spec").textContent);
    if (spec.xy) {
      if (!body.clientWidth) return;
      body.textContent = "";
      legend.textContent = "";
      drawXY(figure, spec, body, legend);
      return;
    }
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
    var hasBars = series.some(function (s) { return s.kind === "bars"; });

    // Domains.
    var times = [], values = [];
    series.forEach(function (s) {
      s.pts.forEach(function (p) {
        if (s.kind === "segments") { times.push(p.t0, p.t1); } else { times.push(p.t); }
        values.push(p.v);
      });
    });
    refs.forEach(function (r) { values.push(r.value); });
    if (hasBars) values.push(0);
    var x0 = Math.min.apply(null, times), x1 = Math.max.apply(null, times);
    var spacing = 0;
    if (hasBars) {
      var barTimes = [];
      series.forEach(function (s) { if (s.kind === "bars") s.pts.forEach(function (p) { barTimes.push(p.t); }); });
      barTimes.sort(function (a, b) { return a - b; });
      var gaps = [];
      for (var g = 1; g < barTimes.length; g++) if (barTimes[g] > barTimes[g - 1]) gaps.push(barTimes[g] - barTimes[g - 1]);
      gaps.sort(function (a, b) { return a - b; });
      spacing = gaps.length ? gaps[Math.floor(gaps.length / 2)] : 30 * DAY;
      x0 -= spacing / 2;
      x1 += spacing / 2;
    }
    var ticksY = niceTicks(Math.min.apply(null, values), Math.max.apply(null, values), 4);
    var y0 = ticksY[0], y1 = ticksY[ticksY.length - 1];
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

    // Reference lines: under the data, named with their number (the names are drawn after the series, so the
    // data never covers them).
    refs.forEach(function (r) {
      el("line", { x1: M.left, x2: M.left + plotW, y1: Y(r.value), y2: Y(r.value), "class": "ref-line" }, svg);
    });

    // Series: bars first, so lines sit on top of them.
    var ends = [];
    var ordered = series.filter(function (s) { return s.kind === "bars"; })
      .concat(series.filter(function (s) { return s.kind !== "bars"; }));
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
      if (s.kind === "line") {
        // Monthly or slower series break where an observation is missing (a gap of more than 1.5 times the usual
        // spacing), so a line never bridges data that are not there. Daily and weekly series are left whole.
        var steps = [];
        for (var k = 1; k < s.pts.length; k++) steps.push(s.pts[k].t - s.pts[k - 1].t);
        steps.sort(function (a, b) { return a - b; });
        var usual = steps.length ? steps[Math.floor(steps.length / 2)] : 0;
        var breakAfter = usual >= 25 * DAY ? 1.5 * usual : Infinity;
        s.pts.forEach(function (p, i) {
          var jump = i > 0 && p.t - s.pts[i - 1].t > breakAfter;
          d += (i && !jump ? "L" : "M") + X(p.t).toFixed(1) + "," + Y(p.v).toFixed(1);
          // A point cut off on both sides would draw nothing: mark it with a small dot.
          var next = s.pts[i + 1];
          var alone = (i === 0 || jump) && (!next || next.t - p.t > breakAfter);
          if (alone && s.pts.length > 1) el("circle", { cx: X(p.t), cy: Y(p.v), r: 2.5, "class": "dot-mark fill-" + s.slot }, svg);
        });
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

    refs.forEach(function (r) {
      if (!r.name) return;  // an unnamed line (such as zero) needs no label: the axis gives its value
      var rl = el("text", { x: M.left + 6, y: Y(r.value) - 6, "class": "ref-label" }, svg);
      rl.textContent = r.name + " " + fmtVal(r.value, { unit: y.unit, decimals: r.value % 1 ? 1 : 0 }, lang, true);
    });

    // End labels: the latest value, skipped when it would collide with a higher-priority one.
    ends.sort(function (a, b) { return a.slot - b.slot; });
    var placed = [];
    ends.forEach(function (e) {
      if (!e.force && e.x < M.left + plotW - 2) return; // ends before the right edge: the tooltip carries it
      for (var i = 0; i < placed.length; i++) if (Math.abs(placed[i] - e.y) < 13) return;
      placed.push(e.y);
      if (!e.bar) el("circle", { cx: e.x, cy: e.y, r: 4, "class": "dot-mark fill-" + e.slot }, svg);
      var tl = el("text", { x: e.x + (e.bar ? 4 : 8), y: e.y + 4, "class": "end-label" }, svg);
      tl.textContent = fmtVal(e.v, y, lang);
    });

    // Legend for two or more series: the colored key carries identity, never the text.
    if (series.length > 1) {
      series.forEach(function (s) {
        var item = document.createElement("span");
        item.className = "legend-item";
        var key = document.createElement("span");
        key.className = "legend-key key-" + s.slot + (s.kind === "dots" ? " dot" : s.kind === "bars" ? " bar" : "");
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
    var tol = spec.xfmt === "month" ? 20 * DAY : spec.xfmt === "quarter" ? 50 * DAY : 45 * DAY;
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
        key.className = "legend-key key-" + s.slot + (s.kind === "dots" ? " dot" : s.kind === "bars" ? " bar" : "");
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
  // In-page ids are plain in Spanish and start with "en-" in English.
  function swapAnchor(hash, code) {
    if (!hash || hash.length < 2) return "";
    var id = decodeURIComponent(hash.slice(1)).replace(/^en-/, "");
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
  function showView(key, index) {
    var groups = document.querySelectorAll('.chart-switch[data-key="' + key + '"]');
    for (var g = 0; g < groups.length; g++) {
      var figs = groups[g].querySelectorAll("figure.chart");
      var buttons = groups[g].querySelectorAll(".view-buttons button");
      if (index < 0 || index >= figs.length) continue;
      for (var i = 0; i < figs.length; i++) figs[i].hidden = i !== index;
      for (var j = 0; j < buttons.length; j++) buttons[j].setAttribute("aria-pressed", j === index ? "true" : "false");
      try { draw(figs[index]); } catch (err) { /* the data table stays as the fallback */ }
    }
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
      for (var i = 0; i < figs.length; i++) if (figs[i] === figure) showView(group.getAttribute("data-key"), i);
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

  // On narrow screens the menu scrolls sideways: bring the current page's item into view.
  function showCurrentNav() {
    var links = document.querySelectorAll(".lang-version:not([hidden]) .site-nav a[aria-current]");
    for (var i = 0; i < links.length; i++) {
      var list = links[i].closest("ul");
      if (list && links[i].offsetLeft + links[i].offsetWidth > list.clientWidth - 24) {
        list.scrollLeft = links[i].offsetLeft - 12;
      }
    }
  }
  var start = initialLang();
  setLang(start, false);
  showCurrentNav();
  if (location.hash && location.hash !== "#en" && location.hash !== "#es") goToHash();
  lastWidth = document.documentElement.clientWidth;
  window.addEventListener("resize", onResize);
  // A page opened in a hidden tab has no width yet: draw when it is shown.
  document.addEventListener("visibilitychange", function () { if (!document.hidden) drawAll(); });
})();
