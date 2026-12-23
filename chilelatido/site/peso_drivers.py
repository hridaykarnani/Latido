"""Internacional, Monedas: what moved the peso. A house measure after the Banco Central's own reading of the peso:
weekly changes in the peso's value in dollars are regressed on the Federal Reserve's broad dollar index and the price
of copper over the three years before each date, and the change over the last 52 weeks is split into each factor's
part and the rest.

- Dates: the Banco Central dates the dólar observado and copper by the business day after the market's (the observed
  dollar is the average of the previous day's trades), so both move back one business day, to the market's day, which
  is how the Fed dates its index.
- Weeks: points seven days apart ending on the last day the three series share, each the last value on or before
  that day (and no older than a week).
- Model: least squares with a constant on the last 156 weekly changes (three years), y = 100 Δln(dollars per peso),
  x = 100 Δln(broad dollar index) and 100 Δln(copper price).
- Parts: each factor's coefficient times its summed change over the last 52 weeks. The rest (the constant and the
  residuals) is "other factors". Parts are log points, rescaled so that they add up to the peso's percentage change.
- The rate gap (Chile's two-year swap rate minus the two-year Treasury yield) was tested and left out: week by week
  its estimated effect is unstable and mostly of the unexpected sign, since rates move with the peso rather than
  ahead of it. It stays in the rest.

measures/peso_attribution rebuilds the latest split independently.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from pandas.tseries.offsets import BDay

from chilelatido.site.charts import chart
from chilelatido.site.data import Data
from chilelatido.site.fmt import F, _ok
from chilelatido.site.home import Panel

WINDOW = 156  # weekly changes behind each estimate: three years
SPAN = 52  # weeks split into parts
STALE_DAYS = 7  # a weekly point takes no value older than this
FACTORS = ("dollar", "copper")


@dataclass
class Split:
    """The change in the peso's value in dollars over SPAN weeks to ``end``, in %, and its parts in points."""

    start: pd.Timestamp
    end: pd.Timestamp
    total: float
    parts: dict  # factor or "other" -> percentage points, adding up to total
    betas: dict  # factor -> coefficient
    r2: float
    moves: dict  # factor -> its own change over the span, %
    history: pd.DataFrame = field(default_factory=pd.DataFrame)  # dollar, copper, other, total by end date


def market_day(s: pd.Series) -> pd.Series:
    """A Banco Central daily series moved from the day it applies to the market's day (one business day earlier)."""
    s = s.copy()
    s.index = pd.DatetimeIndex(s.index) - BDay(1)
    return s


def weekly_points(d: Data) -> pd.DataFrame | None:
    """The peso (dollars per peso), the broad dollar index and copper, every seven days back from the last day all
    three have, each the last value on or before the day."""
    peso, copper, dollar = d("usd_observed"), d("copper_lme"), d.fred("dtwexbgs")
    if peso is None or copper is None or dollar is None:
        return None
    series = {"peso": 1 / market_day(peso.dropna()), "dollar": dollar.dropna(), "copper": market_day(copper.dropna())}
    series = {k: s[s > 0].sort_index() for k, s in series.items()}
    if any(s.empty for s in series.values()):
        return None
    first = max(s.index[0] for s in series.values())
    last = min(s.index[-1] for s in series.values())
    if last - first < pd.Timedelta(weeks=WINDOW + 2):
        return None
    anchors = pd.DatetimeIndex(sorted(last - pd.Timedelta(weeks=k) for k in range(int((last - first).days // 7) + 1)))
    columns = {}
    for key, s in series.items():
        positions = s.index.searchsorted(anchors, side="right") - 1
        values = np.where(positions >= 0, s.to_numpy()[np.clip(positions, 0, None)], np.nan)
        dates = np.where(positions >= 0, s.index.to_numpy()[np.clip(positions, 0, None)], np.datetime64("NaT", "ns"))
        stale = (anchors.to_numpy() - dates) > np.timedelta64(STALE_DAYS, "D")
        columns[key] = pd.Series(np.where(stale, np.nan, values), index=anchors)
    return pd.DataFrame(columns).dropna()


def weekly_changes(points: pd.DataFrame) -> pd.DataFrame:
    """100 times the log change of each column between consecutive points seven days apart."""
    logs = np.log(points) * 100
    changes = logs.diff()
    gaps = points.index.to_series().diff()
    return changes[gaps == pd.Timedelta(weeks=1)].dropna()


def fit(window: pd.DataFrame) -> tuple[np.ndarray, float]:
    """Least squares of the peso's change on a constant and the factors: (coefficients, R²)."""
    a = np.column_stack([np.ones(len(window)), window[list(FACTORS)].to_numpy()])
    y = window["peso"].to_numpy()
    b, *_ = np.linalg.lstsq(a, y, rcond=None)
    resid = y - a @ b
    total = ((y - y.mean()) ** 2).sum()
    return b, (1 - (resid ** 2).sum() / total) if total > 0 else float("nan")


def split_at(changes: pd.DataFrame, i: int) -> tuple[dict, dict, float, float]:
    """The split of the SPAN changes ending at row ``i``, with coefficients from the WINDOW changes ending there:
    (parts in rescaled points, coefficients, R², total in %)."""
    b, r2 = fit(changes.iloc[i - WINDOW + 1: i + 1])
    span = changes.iloc[i - SPAN + 1: i + 1]
    log_total = float(span["peso"].sum())
    parts = {k: float(b[n + 1] * span[k].sum()) for n, k in enumerate(FACTORS)}
    parts["other"] = log_total - sum(parts.values())
    total = (np.exp(log_total / 100) - 1) * 100
    scale = total / log_total if abs(log_total) > 1e-9 else 1.0
    return {k: v * scale for k, v in parts.items()}, {k: float(b[n + 1]) for n, k in enumerate(FACTORS)}, r2, total


def peso_split(d: Data) -> Split | None:
    points = weekly_points(d)
    if points is None:
        return None
    changes = weekly_changes(points)
    if len(changes) < WINDOW:
        return None
    rows = {}
    for i in range(WINDOW - 1, len(changes)):
        parts, _, _, total = split_at(changes, i)
        rows[changes.index[i]] = {**parts, "total": total}
    history = pd.DataFrame.from_dict(rows, orient="index").sort_index()
    i = len(changes) - 1
    parts, betas, r2, total = split_at(changes, i)
    span = changes.iloc[i - SPAN + 1: i + 1]
    moves = {k: float((np.exp(span[k].sum() / 100) - 1) * 100) for k in FACTORS}
    start = changes.index[i] - pd.Timedelta(weeks=SPAN)
    return Split(start, changes.index[i], total, parts, betas, r2, moves, history)


def peso_measures(d: Data) -> dict:
    """The latest split, for the replication check (measures/peso_attribution)."""
    s = peso_split(d)
    if s is None:
        return {}
    day = s.end.strftime("%Y-%m-%d")
    out = {"peso_52w_change": s.total, "peso_part_dollar": s.parts["dollar"], "peso_part_copper": s.parts["copper"],
           "peso_part_other": s.parts["other"], "peso_beta_dollar": s.betas["dollar"],
           "peso_beta_copper": s.betas["copper"]}
    return {k: {"date": day, "value": float(v)} for k, v in out.items()}


def peso_panel(d: Data, f: F) -> Panel | None:
    t = f.t
    s = peso_split(d)
    if s is None or not all(_ok(v) for v in (s.total, *s.parts.values())):
        return None
    end = f.day(s.end.date())

    def points(v):
        return f.num(abs(v), 1)

    gained = s.total >= 0
    dollar, copper, other = s.parts["dollar"], s.parts["copper"], s.parts["other"]
    reading = t(
        f"En las 52 semanas al {end}, el peso {'ganó' if gained else 'perdió'} {f.pct(abs(s.total), 1)} frente al dólar. "
        f"Según la estimación del sitio, el dólar en el mundo ({f.pct(s.moves['dollar'], 1, signed=True)} en el índice "
        f"amplio de la Reserva Federal) le {'sumó' if dollar >= 0 else 'restó'} {points(dollar)} puntos y el cobre "
        f"({f.pct(s.moves['copper'], 1, signed=True)}) le {'sumó' if copper >= 0 else 'restó'} {points(copper)}. Los "
        f"demás factores, que el modelo no separa, {'sumaron' if other >= 0 else 'restaron'} {points(other)} puntos.",
        f"In the 52 weeks to {end}, the peso {'gained' if gained else 'lost'} {f.pct(abs(s.total), 1)} against the "
        f"dollar. By the site's estimate, the dollar's moves worldwide ({f.pct(s.moves['dollar'], 1, signed=True)} in "
        f"the Federal Reserve's broad index) {'added' if dollar >= 0 else 'subtracted'} {points(dollar)} points and "
        f"copper ({f.pct(s.moves['copper'], 1, signed=True)}) {'added' if copper >= 0 else 'subtracted'} "
        f"{points(copper)}. Other factors, which the model does not separate, {'added' if other >= 0 else 'subtracted'} "
        f"{points(other)} points.")
    # One bar a month: the split of the 52 weeks to the month's last weekly point.
    monthly = s.history.groupby(s.history.index.to_period("M")).tail(1)
    lines = [(t("Dólar en el mundo", "Global dollar"), monthly["dollar"], 1, "stack"),
             (t("Cobre", "Copper"), monthly["copper"], 2, "stack"),
             (t("Otros factores", "Other factors"), monthly["other"], 0, "stack"),
             (t("Peso frente al dólar", "Peso against the dollar"), monthly["total"], 0, "total")]
    return Panel(
        t("Qué movió el peso", "What moved the peso"), reading,
        [chart(f, "chart-peso-drivers", t("Variación del peso en dólares en 52 semanas y sus partes, %",
                                          "Change in the peso's value in dollars over 52 weeks and its parts, %"),
               lines, since=f"{s.end.year - 3}-01-01", start="2010-01-01", xfmt="day", frequency="MONTHLY",
               refs=[{"name": "", "value": 0}], signed=True, rows=13)],
        t("Estimación del sitio: las variaciones semanales del valor del peso en dólares (dólar observado) se explican "
          "con las del índice amplio del dólar de la Reserva Federal y del precio del cobre, en los tres años previos a "
          "cada fecha. Cada barra reparte la variación de las 52 semanas previas. Los demás factores incluyen todo lo "
          "que el modelo no separa, como las tasas de interés, la actividad y el riesgo local. Ver Métodos.",
          "The site's estimate: weekly changes in the peso's value in dollars (the observed rate) are explained by "
          "those of the Federal Reserve's broad dollar index and the copper price over the three years before each "
          "date. Each bar splits the change over the previous 52 weeks. Other factors include all the model does not "
          "separate, such as interest rates, activity and domestic risk. See Methods."))
