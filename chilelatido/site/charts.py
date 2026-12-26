"""Chart specs for site/static/charts.js, their data tables, and tile sparklines."""

from __future__ import annotations

import json
from dataclasses import dataclass, field

import pandas as pd
from markupsafe import Markup

from chilelatido.site.fmt import DASH, F


def sparkline(series: pd.Series | None, points: int = 24) -> Markup:
    """A static trend line for a stat tile: history in the de-emphasis ink, last point accented."""
    if series is None:
        return Markup("")
    values = series.dropna().tail(points)
    if len(values) < 2:
        return Markup("")
    w, h, pad = 120.0, 32.0, 4.0
    lo, hi = float(values.min()), float(values.max())
    span = hi - lo or 1.0
    xs = [pad + i * (w - 2 * pad) / (len(values) - 1) for i in range(len(values))]
    ys = [h - pad - (v - lo) / span * (h - 2 * pad) for v in values]
    path = " ".join(f"{'M' if i == 0 else 'L'}{x:.1f},{y:.1f}" for i, (x, y) in enumerate(zip(xs, ys)))
    return Markup(
        f'<svg class="spark" viewBox="0 0 {w:.0f} {h:.0f}" aria-hidden="true" focusable="false">'
        f'<path d="{path}" class="spark-line"/>'
        f'<circle cx="{xs[-1]:.1f}" cy="{ys[-1]:.1f}" r="3" class="spark-dot"/></svg>'
    )


def points(series: pd.Series | None, since: str) -> list[list]:
    if series is None:
        return []
    s = series.dropna()
    s = s[s.index >= pd.Timestamp(since)]
    return [[t.strftime("%Y-%m-%d"), round(float(v), 4)] for t, v in s.items()]


def steps(series: pd.Series | None, since: str) -> list[list]:
    """A step series reduced to its change points, plus the first and last days."""
    if series is None:
        return []
    s = series.dropna()
    s = s[s.index >= pd.Timestamp(since)]
    if s.empty:
        return []
    keep = s[(s.diff().fillna(1) != 0)]
    keep = pd.concat([keep, s.iloc[[-1]]])
    keep = keep[~keep.index.duplicated()]
    return [[t.strftime("%Y-%m-%d"), round(float(v), 4)] for t, v in keep.items()]


@dataclass
class Chart:
    id: str
    title: str
    spec: dict
    table_head: list[str]
    table_rows: list[list[str]]
    csv: str = ""  # the plotted data for download ("" when there is none or it may not be published)
    page_spec: dict | None = None  # the spec as rendered, its data moved to the page's shared store (pages.py)
    is_switch = False  # a class attribute, not a field: templates tell a Chart from a Switch with it

    @property
    def spec_json(self) -> Markup:
        return safe_json(self.page_spec if self.page_spec is not None else self.spec)


def safe_json(value) -> Markup:
    """JSON that is safe inside <script type="application/json">: the characters that could close it are escaped."""
    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)  # NaN would break JSON.parse
    return Markup(text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))


EPOCH = pd.Timestamp("1970-01-01")


def compact(value: float) -> float | int:
    """Six significant digits: enough for any label or tooltip, and short in the page."""
    out = float(f"{float(value):.6g}")
    return int(out) if out.is_integer() and abs(out) < 1e15 else out


def encode(s: pd.Series) -> dict:
    """A series as {"t": [first day, then gaps in days], "v": [values]}, days counted from 1970-01-01: about a
    third of the size of [date, value] pairs. charts.js decodes it."""
    s = s.replace([float("inf"), float("-inf")], float("nan")).dropna()  # JSON has no infinity: JSON.parse would fail
    if s.empty:
        return {"t": [], "v": []}
    days = ((pd.DatetimeIndex(s.index).normalize() - EPOCH).days).to_numpy()
    gaps = [int(days[0])] + [int(d) for d in (days[1:] - days[:-1])]
    return {"t": gaps, "v": [compact(v) for v in s.to_numpy()]}


def thin_daily(s: pd.Series, keep_from: pd.Timestamp) -> pd.Series:
    """Daily observations from ``keep_from`` on; before it, monthly averages dated on the 15th. A long history stays
    light in the page, and at that span one point a month is all the chart can show anyway."""
    s = s.dropna()
    old, recent = s[s.index < keep_from], s[s.index >= keep_from]
    if old.empty:
        return recent
    monthly = old.groupby(old.index.to_period("M")).mean()
    monthly.index = monthly.index.to_timestamp() + pd.Timedelta(days=14)
    return pd.concat([monthly, recent])


@dataclass
class Switch:
    """One chart in two views, levels and 12-month changes, with buttons above it to pick one. Each view is a whole Chart
    with its own data table and CSV, so the table always matches the picture. The first view is shown by default.

    Which charts get one (the criterion, also on the Métodos page): charts of a quantity whose growth rate is a reading
    in its own right (output volumes, trade values and volumes, prices of goods and assets, counts of people or homes).
    Not charts of rates, shares, ratios or balances, indices that mean something only as a level (confidence around
    50, stress, uncertainty), series that change sign, or charts whose panel already shows the change."""

    views: list[Chart]  # always in the same order: levels, then changes
    labels: list[str]
    default: int = 0  # the view shown first
    # The button each chart belongs to, when a view shows more than one chart (small multiples of measures in
    # different units, stacked on the same dates). None: one chart per button.
    groups: list[int] | None = None
    is_switch = True

    @property
    def view_groups(self) -> list[int]:
        return list(self.groups) if self.groups is not None else list(range(len(self.views)))

    @property
    def view_labels(self) -> list[str]:
        """Each chart's button label (the search box names the view a chart is in)."""
        return [self.labels[g] for g in self.view_groups]

    @property
    def shown(self) -> Chart:
        return self.views[self.view_groups.index(self.default)]

    @property
    def id(self) -> str:
        return self.shown.id

    @property
    def title(self) -> str:
        return self.shown.title

    @property
    def key(self) -> str:
        """The levels view's id without its language prefix: both language versions share it."""
        return self.views[0].id.split("-", 1)[1]


@dataclass
class Picker:
    """The series a switch's charts draw, chosen by the reader: the chosen ones as chips that can be removed and a
    list to add another, up to ``max`` (the macro "picker", driven by site/static/charts.js). Each chart of the switch
    carries every choice in its spec's "pool" (``pick``) and draws the chosen ones in the series colors, each keeping
    its color while it stays chosen. A chart can also carry a reference it always draws, in gray (a line of kind
    "reference": the national figure, say). The choice is kept in the browser under the picker's key, shared by both
    language versions and by every page with a picker of the same key. Without scripts the charts show the default
    choice, named in their legends."""

    key: str
    legend: str
    hint: str
    add: str  # the list's first line, "Agregar una economía"
    full: str  # the same line when the picker is full
    remove: str  # the start of each chip's remove button label, "Quitar" + the choice's name
    groups: list[tuple[str, list[tuple[str, str]]]]  # (group name, [(code, name)])
    chosen: list[tuple[str, str, int]]  # (code, name, color slot) drawn by default
    target: str  # the data-key of the charts' switch
    max: int = 4  # the palette's four series colors
    is_picker = True
    is_switch = False
    id: str = ""
    title: str = ""
    labels: list = field(default_factory=list)

    @property
    def default(self) -> str:
        return ",".join(code for code, _, _ in self.chosen)

    @property
    def chosen_codes(self) -> set[str]:
        return {code for code, _, _ in self.chosen}


def pick(c: "Chart", key: str, pool: dict[str, tuple[str, pd.Series]]) -> "Chart":
    """Give a chart every choice of picker ``key``: ``pool`` maps each code to (name, series). The series the chart
    drew with a reference kind stay drawn whatever the reader picks ("fixed")."""
    c.spec["pool"] = [{"code": code, "name": name, **encode(s.dropna())} for code, (name, s) in pool.items()
                      if s is not None and not s.dropna().empty]
    c.spec["picker"] = key
    fixed = [dict(item) for item in c.spec.get("series", []) if item.get("ref")]
    if fixed:
        c.spec["fixed"] = fixed
    return c


def year_change(s: pd.Series | None, frequency: str) -> pd.Series | None:
    """Percent change from a year earlier, matched by date rather than by position: the same month or quarter, or for
    daily and weekly series the last observation on or before the same day a year earlier (at most a week before).
    A missing observation gives no change rather than a change over the wrong span."""
    if s is None:
        return None
    s = s.dropna().sort_index()
    s = s[~s.index.duplicated(keep="last")]
    if s.empty:
        return None
    target = s.index - pd.DateOffset(years=1)
    if frequency in ("MONTHLY", "QUARTERLY", "ANNUAL"):
        earlier = s.reindex(target)
    else:
        earlier = s.reindex(target, method="ffill", tolerance=pd.Timedelta(days=7))
    out = pd.Series((s.to_numpy() / earlier.to_numpy() - 1.0) * 100.0, index=s.index)
    return out.replace([float("inf"), float("-inf")], float("nan")).dropna()


def level_change(f: F, level: Chart, change: Chart, *, default: str = "level") -> Switch:
    """Levels and 12-month changes of the same series; the buttons keep that order whichever view is shown first."""
    return Switch([level, change], [f.t("Nivel", "Level"), f.t("Variación en 12 meses", "12-month change")],
                  1 if default == "change" else 0)


def table(f: F, frames: dict[str, pd.Series | None], frequency: str, rows: int, fmt) -> tuple[list[str], list[list[str]]]:
    """Most recent rows first; daily series show month-end values."""
    present = {k: v for k, v in frames.items() if v is not None and not v.dropna().empty}
    head = [f.t("Período", "Period")]
    if not present:
        return head, []
    joined = pd.concat(present, axis=1, sort=True).sort_index()
    label_freq = frequency
    if frequency == "DAILY":
        joined = joined.groupby(joined.index.to_period("M")).last()
        joined.index = joined.index.to_timestamp()
        label_freq = "MONTHLY"
    joined = joined.tail(rows).iloc[::-1]
    body = [[f.period(t, label_freq), *[fmt(v) for v in row]] for t, row in zip(joined.index, joined.to_numpy())]
    return head + list(present.keys()), body


def spec(f: F, **parts) -> dict:
    return {"lang": f.lang.code, **parts}


SLOTS = (1, 2, 3, 4)  # the series colors defined in site/static/style.css


HISTORY_START = "1990-01-01"  # how far back charts carry their data (the range bar reaches it)
# Shortest default view, in years. Stacked contributions open at three: their parts get too thin to read beyond that.
MIN_VIEW_YEARS = {"line": 10, "step": 10, "bars": 5, "daily": 5, "stack": 3}
DAILY_DETAIL_YEARS = 6  # daily charts keep daily points for this many years; monthly averages before


def default_view(since: pd.Timestamp, first: pd.Timestamp, last: pd.Timestamp, kinds: set, daily: bool,
                 years: int | None = None) -> pd.Timestamp:
    """Where a chart opens: at ``since``, but never showing less than MIN_VIEW_YEARS (stacked contributions three
    years, bars and daily charts five, other monthly or quarterly charts ten), nor before the data start. ``years``
    replaces that minimum, for a chart that must open on the same window as its neighbor."""
    if years is None:
        years = (MIN_VIEW_YEARS["stack"] if "stack" in kinds else MIN_VIEW_YEARS["daily"] if daily
                 else MIN_VIEW_YEARS["bars"] if "bars" in kinds else MIN_VIEW_YEARS["line"])
    return max(first, min(since, last - pd.DateOffset(years=years)))


def chart(
    f: F,
    cid: str,
    title: str,
    lines: list[tuple],
    *,
    since: str,
    start: str | None = None,
    unit: str = "%",
    decimals: int = 1,
    xfmt: str = "month",
    refs: list[dict] | None = None,
    rows: int = 24,
    frequency: str = "MONTHLY",
    fmt=None,
    signed: bool = False,
    download: bool = True,
    view_years: int | None = None,
) -> Chart:
    """A chart from (name, series, slot[, kind]) tuples; kind is line (default), dashed (a dotted line, for a trend),
    step, bars, dots (each with its value as a label), points (dots without labels), stack and total:
    stacked bars of contributions (slot 0 is a neutral "other" part) with their total as a dark line, or reference:
    a gray line in slot 0 that a picker's choices are compared with (the national figure among regions).

    The data reach back to ``start`` (HISTORY_START by default, or ``since`` if that is earlier), and the chart opens
    at ``since`` or earlier (``default_view``); a range bar under it moves the window, as FRED's does. Charts with
    dots (survey medians) keep only the data from ``since`` and get no range bar. Daily lines keep daily points for
    the last DAILY_DETAIL_YEARS years and monthly averages before.

    ``unit`` follows each value ("%", " pp" or nothing); ``signed`` puts a plus on positive values in the
    tooltip and labels (never on the axis). ``download`` offers the plotted data as a CSV file; turn it off for
    data that may be shown but not redistributed (licensed market data). ``view_years`` sets the shortest window the
    chart opens on, in place of MIN_VIEW_YEARS.
    """
    kinds = {item[3] if len(item) > 3 else "line" for item in lines}
    fixed = bool(kinds & {"dots", "points", "segments"})  # a policy path, survey dots or yearly points: the window is the point
    first_date = pd.Timestamp(since) if fixed else min(pd.Timestamp(since), pd.Timestamp(start or HISTORY_START))
    present = [item[1].dropna() for item in lines if item[1] is not None and not item[1].dropna().empty]
    last = max((s.index.max() for s in present), default=pd.Timestamp(since))
    daily = frequency == "DAILY" or xfmt == "day"
    series_spec, frames = [], {}
    for item in lines:
        name, data, slot = item[:3]
        kind = item[3] if len(item) > 3 else "line"
        # site/static/style.css colors four series; a fifth would be drawn invisible. Slot 0 is the neutral "other"
        # part of a stack or a gray reference line, and a stack's total is drawn in ink, whatever its slot.
        if kind == "reference" and slot != 0:
            raise ValueError(f"{cid}: the reference {name!r} goes in slot 0, gray")
        if kind != "total" and slot not in SLOTS and not (kind in ("stack", "reference") and slot == 0):
            raise ValueError(f"{cid}: color slot {slot} for {name!r}. The palette has slots {SLOTS}")
        window = data[data.index >= first_date].dropna() if data is not None and len(data) else None
        frames[name] = window
        if window is None or window.empty:
            series_spec.append({"name": name, "slot": slot, "kind": kind, "t": [], "v": []})
            continue
        if kind == "step":
            shown = pd.Series({pd.Timestamp(d): v for d, v in steps(window, first_date.strftime("%Y-%m-%d"))})
        elif daily and kind in ("line", "dashed"):
            shown = thin_daily(window, last - pd.DateOffset(years=DAILY_DETAIL_YEARS))
        else:
            shown = window
        if kind == "dashed":  # a line drawn dotted, as a trend carried forward
            series_spec.append({"name": name, "slot": slot, "kind": "line", "dash": True, **encode(shown)})
        elif kind == "reference":  # a gray line, drawn first so the chosen series stay on top
            series_spec.append({"name": name, "slot": 0, "kind": "line", "ref": True, **encode(shown)})
        else:
            series_spec.append({"name": name, "slot": slot, "kind": kind, **encode(shown)})
    y = {"unit": unit, "decimals": decimals}
    if signed:
        y["signed"] = True
    parts = {"y": y, "xfmt": xfmt, "series": series_spec}
    data_first = min((w.index.min() for w in frames.values() if w is not None and not w.empty), default=None)
    if data_first is not None and not fixed:
        view = default_view(pd.Timestamp(since), data_first, last, kinds, daily, view_years)
        parts["view"] = view.strftime("%Y-%m-%d")
        # A range bar when there is more history than the opening view shows, or at least three years of it.
        parts["range"] = bool(data_first < view or last - data_first >= pd.Timedelta(days=3 * 365))
    if refs:
        parts["refs"] = refs
    fmt = fmt or ((lambda v: f.pct(v, decimals, signed)) if unit == "%" else (lambda v: f.num(v, decimals, signed)))
    head, body = table(f, frames, frequency, rows, fmt)
    return Chart(f"{f.lang.code}-{cid}", title, spec(f, **parts), head, body, csv_text(f, frames) if download else "")


EVENT_ZERO = pd.Timestamp("2000-01-01")  # charts.js draws quarter k from an event at EVENT_ZERO + k * EVENT_STEP
EVENT_STEP = pd.Timedelta(days=91)


def event_chart(
    f: F,
    cid: str,
    title: str,
    paths: list[tuple],
    *,
    xname: str,
    unit: str = "",
    decimals: int = 1,
    signed: bool = False,
    refs: list[dict] | None = None,
    fmt=None,
) -> Chart:
    """Paths against quarters from an event (a recession comparison): ``paths`` are (name, series, slot) tuples, each
    series indexed by the quarter k (0 at the event). charts.js labels the axis with k and names it ``xname``. The data
    table and CSV list every quarter with each path's value."""
    series_spec, frames = [], {}
    for name, data, slot in paths:
        if slot not in SLOTS:
            raise ValueError(f"{cid}: color slot {slot} for {name!r}. The palette has slots {SLOTS}")
        data = data.dropna() if data is not None else pd.Series(dtype=float)
        points = [[(EVENT_ZERO + int(k) * EVENT_STEP).strftime("%Y-%m-%d"), round(float(v), 4)] for k, v in data.items()]
        series_spec.append({"name": name, "slot": slot, "kind": "line", "points": points})
        frames[name] = data
    y = {"unit": unit, "decimals": decimals}
    if signed:
        y["signed"] = True
    parts = {"y": y, "xfmt": "event", "xname": xname, "series": series_spec}
    if refs:
        parts["refs"] = refs
    fmt = fmt or ((lambda v: f.pct(v, decimals, signed)) if unit == "%" else (lambda v: f.num(v, decimals, signed)))
    ks = sorted({int(k) for s in frames.values() for k in s.index}, reverse=True)
    word = f.t("Trimestre", "Quarter")
    head = [f.t("Trimestres desde el máximo", "Quarters from the peak"), *frames]
    body = [[f"{word} {f.num(k, 0, k != 0)}", *[fmt(frames[n].get(k)) if n in frames and k in frames[n].index else DASH
                                                 for n in frames]] for k in ks]
    lines = [",".join(["k", *[f'"{n}"' for n in frames]])]
    for k in sorted(ks):
        lines.append(",".join([str(k), *["" if k not in s.index else f"{float(s[k]):.4f}" for s in frames.values()]]))
    return Chart(f"{f.lang.code}-{cid}", title, spec(f, **parts), head, body, "\n".join(lines) + "\n")


def csv_text(f: F, frames: dict[str, pd.Series | None]) -> str:
    """The plotted window of every series, one column each, dates in ISO format (a dot for decimals)."""
    present = {k: v for k, v in frames.items() if v is not None and not v.dropna().empty}
    if not present:
        return ""
    joined = pd.concat(present, axis=1, sort=True).sort_index()
    joined.index = pd.DatetimeIndex(joined.index).strftime("%Y-%m-%d")
    joined.index.name = f.t("fecha", "date")
    return joined.round(6).to_csv(lineterminator="\n")


def xy_chart(
    f: F,
    cid: str,
    title: str,
    x: pd.Series,
    y: pd.Series,
    periods: list[tuple],
    *,
    x_label: str,
    y_label: str,
    x_unit: str = "%",
    y_unit: str = "",
    x_decimals: int = 1,
    y_decimals: int = 0,
    xfmt: str = "month",
    rows: int = 24,
) -> Chart:
    """A path through dated (x, y) points, as in a Beveridge curve: both series on the same dates. ``periods`` are
    (name, start, end, slot) tuples; each draws its points from start to end (inclusive) and starts from the previous
    period's last point, so the path stays continuous. The data table and CSV list the dates with both values."""
    both = pd.concat([x.rename("x"), y.rename("y")], axis=1, sort=True).dropna()
    series_spec, previous, shown = [], None, []
    for name, start, end, slot in periods:
        if slot not in SLOTS:
            raise ValueError(f"{cid}: color slot {slot} for {name!r}. The palette has slots {SLOTS}")
        part = both.loc[pd.Timestamp(start):pd.Timestamp(end)] if end else both.loc[pd.Timestamp(start):]
        if part.empty:
            continue
        pts = [[t.strftime("%Y-%m-%d"), round(float(r["x"]), 4), round(float(r["y"]), 4)] for t, r in part.iterrows()]
        item = {"name": name, "slot": slot, "points": ([previous] if previous else []) + pts}
        if previous:
            item["bridge"] = True
        series_spec.append(item)
        previous = pts[-1]
        shown.append(part)
    data = pd.concat(shown) if shown else both.iloc[0:0]
    parts = {"xy": {"x": {"unit": x_unit, "decimals": x_decimals, "label": x_label},
                    "y": {"unit": y_unit, "decimals": y_decimals, "label": y_label}},
             "xfmt": xfmt, "series": series_spec}
    fx = (lambda v: f.pct(v, x_decimals)) if x_unit == "%" else (lambda v: f.num(v, x_decimals))
    fy = (lambda v: f.pct(v, y_decimals)) if y_unit == "%" else (lambda v: f.num(v, y_decimals))
    recent = data.tail(rows).iloc[::-1]
    head = [f.t("Período", "Period"), y_label, x_label]
    body = [[f.period(t, "MONTHLY" if xfmt == "month" else "QUARTERLY"), fy(r["y"]), fx(r["x"])]
            for t, r in recent.iterrows()]
    csv = ""
    if not data.empty:
        frame = data.rename(columns={"x": x_label, "y": y_label})[[y_label, x_label]]
        frame.index = pd.DatetimeIndex(frame.index).strftime("%Y-%m-%d")
        frame.index.name = f.t("fecha", "date")
        csv = frame.round(6).to_csv(lineterminator="\n")
    return Chart(f"{f.lang.code}-{cid}", title, spec(f, **parts), head, body, csv)

