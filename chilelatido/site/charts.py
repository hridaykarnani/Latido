"""Chart specs for site/static/charts.js, their data tables, and tile sparklines."""

from __future__ import annotations

import json
from dataclasses import dataclass

import pandas as pd
from markupsafe import Markup

from chilelatido.site.fmt import F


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
    is_switch = False  # a class attribute, not a field: templates tell a Chart from a Switch with it

    @property
    def spec_json(self) -> Markup:
        # Safe inside <script type="application/json">: escape the characters that could close it.
        text = json.dumps(self.spec, ensure_ascii=False, separators=(",", ":"))
        return Markup(text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))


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
    is_switch = True

    @property
    def shown(self) -> Chart:
        return self.views[self.default]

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


def chart(
    f: F,
    cid: str,
    title: str,
    lines: list[tuple],
    *,
    since: str,
    unit: str = "%",
    decimals: int = 1,
    xfmt: str = "month",
    refs: list[dict] | None = None,
    rows: int = 24,
    frequency: str = "MONTHLY",
    fmt=None,
    signed: bool = False,
    download: bool = True,
) -> Chart:
    """A chart from (name, series, slot[, kind]) tuples; kind is line (default), step, bars or dots.

    ``unit`` follows each value ("%", " pp" or nothing); ``signed`` puts a plus on positive values in the
    tooltip and labels (never on the axis). ``download`` offers the plotted data as a CSV file; turn it off for
    data that may be shown but not redistributed (licensed market data).
    """
    series_spec, frames = [], {}
    for item in lines:
        name, data, slot = item[:3]
        if slot not in SLOTS:  # site/static/style.css colors four series; a fifth line would be drawn invisible
            raise ValueError(f"{cid}: color slot {slot} for {name!r}; the palette has slots {SLOTS}")
        kind = item[3] if len(item) > 3 else "line"
        pts = steps(data, since) if kind == "step" else points(data, since)
        series_spec.append({"name": name, "slot": slot, "kind": kind, "points": pts})
        frames[name] = data[data.index >= pd.Timestamp(since)] if data is not None else None
    y = {"unit": unit, "decimals": decimals}
    if signed:
        y["signed"] = True
    parts = {"y": y, "xfmt": xfmt, "series": series_spec}
    if refs:
        parts["refs"] = refs
    fmt = fmt or ((lambda v: f.pct(v, decimals, signed)) if unit == "%" else (lambda v: f.num(v, decimals, signed)))
    head, body = table(f, frames, frequency, rows, fmt)
    return Chart(f"{f.lang.code}-{cid}", title, spec(f, **parts), head, body, csv_text(f, frames) if download else "")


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
            raise ValueError(f"{cid}: color slot {slot} for {name!r}; the palette has slots {SLOTS}")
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

