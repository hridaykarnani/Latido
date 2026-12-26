"""Empleo, Por sector: employment by sector in the classification of INE's employment bulletins, how broad the year's
change is across sectors, and how far apart the sectors move.

The data are INE's employed persons by economic activity of the place of work (the ENE, moving quarters, published in
the BDE since March 2013, F049.OCU.PMT.INE4.*, registry keys ``employed_sector_<key>``): the twenty sections of the
classification, leaving out extraterritorial bodies (about three thousand people). Their 12-month changes are the ones
INE's bulletin reports (August–October 2026: transport +8.3%, education +5.3%, construction +4.3%, information and
communications −18.9%, other services −11.5%, manufacturing −4.7%). INE's informality table classifies people by the
firm that pays them instead, which moves outsourced workers (in mining, say) to administrative services.

Each moving quarter against the same one a year earlier, with g_i a sector's growth, w_i its share of employment a
year earlier and g = sum_i w_i g_i total growth (exactly, with these weights):

- breadth: sum_i w_i [g_i > 0], the share of employment in sectors whose employment grew, and the number of such
  sectors (the US Bureau of Labor Statistics' diffusion indices count industries in the same way);
- dispersion, after Lilien (1982): sqrt(sum_i w_i (g_i - g)^2), how far the sectors' growth spreads around the total.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from chilelatido.ine import SECTORS
from chilelatido.site.charts import Switch, chart
from chilelatido.site.data import Data
from chilelatido.site.fmt import F, _ok
from chilelatido.site.home import Panel

KEYS = [key for _, key, _, _ in SECTORS if key not in ("extraterritorial", "unknown", "total")]  # the twenty sectors
NAMES = {key: (es, en) for _, key, es, en in SECTORS}
BASE = ("2014-03-01", "2019-12-01")  # the years before the pandemic with a 12-month change: the reference average


def levels(d: Data) -> pd.DataFrame | None:
    """Employed persons by sector (thousands), months with all twenty sectors, or None."""
    series = {key: d(f"employed_sector_{key}") for key in KEYS}
    if any(s is None or s.dropna().empty for s in series.values()):
        return None
    frame = pd.concat(series, axis=1).sort_index().dropna()
    return frame if len(frame) > 12 else None


def spread(d: Data) -> pd.DataFrame | None:
    """By month: total growth (%), breadth (% of employment in sectors that grew), sectors that grew (count), sectors
    (count) and dispersion (percentage points), each moving quarter against the same one a year earlier."""
    now = levels(d)
    if now is None:
        return None
    before = now.reindex(now.index - pd.DateOffset(months=12)).set_axis(now.index)
    complete = before.notna().all(axis=1)
    now, before = now[complete], before[complete]
    if now.empty:
        return None
    growth = (now / before - 1) * 100
    weights = before.div(before.sum(axis=1), axis=0)
    total = (now.sum(axis=1) / before.sum(axis=1) - 1) * 100
    return pd.DataFrame({
        "total": total,
        "breadth": (weights * (growth > 0)).sum(axis=1) * 100,
        "grew": (growth > 0).sum(axis=1).astype(int),
        "sectors": growth.notna().sum(axis=1).astype(int),
        "dispersion": np.sqrt((weights * growth.sub(total, axis=0) ** 2).sum(axis=1)),
    })


def base_average(s: pd.Series) -> float:
    window = s[(s.index >= BASE[0]) & (s.index <= BASE[1])]
    return float(window.mean()) if len(window) else float("nan")


def sector_changes(d: Data) -> tuple[pd.Timestamp | None, pd.DataFrame | None]:
    """(latest moving quarter, frame by sector: employed now and change over 12 months, thousands), or (None, None)."""
    now = levels(d)
    if now is None:
        return None, None
    when = now.index[-1]
    before = when - pd.DateOffset(months=12)
    if before not in now.index:
        return None, None
    return when, pd.DataFrame({"employed": now.loc[when], "change": now.loc[when] - now.loc[before]})


def spread_panel(d: Data, f: F) -> Panel | None:
    t = f.t
    frame = spread(d)
    if frame is None or len(frame) < 24:
        return None
    when, last = frame.index[-1], frame.iloc[-1]
    period = f.rolling_quarter(when)
    breadth_base, dispersion_base = base_average(frame["breadth"]), base_average(frame["dispersion"])
    years = f"{BASE[0][:4]}–{BASE[1][:4]}"
    grew, count = int(last["grew"]), int(last["sectors"])
    reading_es = (f"En {period}, frente a un año antes, el empleo creció en {grew} de los {count} sectores, que pesan "
                  f"{f.pct(last['breadth'], 0)} del empleo.")
    reading_en = (f"In {period}, against a year earlier, employment grew in {grew} of the {count} sectors, which make up "
                  f"{f.pct(last['breadth'], 0)} of employment.")
    recent = float(frame["breadth"].tail(3).mean())
    if _ok(breadth_base):
        reading_es += (f" En los últimos tres meses esa proporción promedió {f.pct(recent, 0)}, frente a "
                       f"{f.pct(breadth_base, 0)} entre {BASE[0][:4]} y {BASE[1][:4]}.")
        reading_en += (f" Over the last three months that share averaged {f.pct(recent, 0)}, against "
                       f"{f.pct(breadth_base, 0)} from {BASE[0][:4]} to {BASE[1][:4]}.")
    if _ok(dispersion_base):
        d_now, d_base = round(float(last["dispersion"]), 1), round(dispersion_base, 1)
        if d_now == d_base:
            how_es, how_en = "igual a su promedio", "the same as its average"
        elif d_now > d_base:
            how_es, how_en = "más que su promedio", "more than its average"
        else:
            how_es, how_en = "menos que su promedio", "less than its average"
        reading_es += (f" La dispersión del crecimiento entre sectores fue de {f.num(d_now, 1)} puntos, {how_es} de "
                       f"{years} ({f.num(d_base, 1)}).")
        reading_en += (f" The dispersion of growth across sectors was {f.num(d_now, 1)} points, {how_en} for {years} "
                       f"({f.num(d_base, 1)}).")
    # The chart averages three moving quarters in a row: a large sector whose employment hovers near last year's (commerce,
    # a fifth of the total) moves the monthly share by twenty points as it crosses zero.
    share = frame["grew"] / frame["sectors"] * 100
    breadth = chart(f, "chart-sector-breadth", t("Amplitud: sectores donde el empleo creció en 12 meses, %, promedio de "
                                                   "tres meses",
                                                   "Breadth: sectors where employment grew over 12 months, %, three-month "
                                                   "average"),
                    [(t("Peso en el empleo de los sectores que crecieron", "Share of employment in sectors that grew"),
                      frame["breadth"].rolling(3).mean().dropna(), 1),
                     (t("Sectores que crecieron, % de los veinte", "Sectors that grew, % of the twenty"),
                      share.rolling(3).mean().dropna(), 2)],
                    since="2014-01-01", decimals=0, refs=[{"name": "", "value": 50}])
    spread_chart = chart(f, "chart-sector-dispersion", t("Dispersión del crecimiento del empleo entre sectores, puntos",
                                                          "Dispersion of employment growth across sectors, points"),
                         [(t("Dispersión", "Dispersion"), frame["dispersion"], 1)],
                         since="2014-01-01", unit="", decimals=1,
                         refs=[{"name": t(f"Promedio {years}", f"{years} average"), "value": round(dispersion_base, 2)}]
                         if _ok(dispersion_base) else None)
    return Panel(
        t("Amplitud y dispersión", "Breadth and dispersion"),
        t(reading_es, reading_en),
        [Switch([breadth, spread_chart], [t("Amplitud", "Breadth"), t("Dispersión", "Dispersion")], 0)],
        t("Veinte sectores de la ENE del INE, trimestres móviles, cada uno frente al mismo de un año antes. Amplitud: el "
          "peso en el empleo de un año antes de los sectores que crecieron, y cuántos crecieron, en promedio de tres "
          "meses en el gráfico. Dispersión (Lilien, "
          "1982): la desviación estándar del crecimiento de los sectores en torno al del total, ponderada por su peso. "
          "Una amplitud baja con una dispersión normal es una caída extendida. Una dispersión alta, cambios que se "
          "concentran en algunos sectores.",
          "Twenty sectors of INE's ENE, moving quarters, each against the same one a year earlier. Breadth: the share of "
          "last year's employment in sectors that grew, and how many grew, as three-month averages in the chart. "
          "Dispersion (Lilien, 1982): the standard "
          "deviation of the sectors' growth around the total's, weighted by their shares. Low breadth with normal "
          "dispersion is a broad fall. High dispersion, changes concentrated in some sectors."),
    )


def spread_measures(d: Data) -> dict:
    """The latest breadth and dispersion, for the replication check (measures/employment_dispersion)."""
    frame = spread(d)
    if frame is None or frame.empty:
        return {}
    when = frame.index[-1].strftime("%Y-%m-%d")
    out = {f"sector_{column}": {"date": when, "value": float(frame[column].iloc[-1])}
           for column in ("total", "breadth", "grew", "dispersion")}
    out["sector_breadth_3m"] = {"date": when, "value": float(frame["breadth"].tail(3).mean())}
    return out
