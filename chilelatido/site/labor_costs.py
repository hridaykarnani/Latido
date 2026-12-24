"""Empleo, Salarios: trend unit labor costs, after Econvitals' underlying unit labor costs. Wage growth (the average of
INE's wage index, IR, and labor cost index, ICL, over 12 months) less trend productivity growth: GDP per hour worked
(chilelatido.site.productivity) from 2010 to 2019, the decade before the pandemic, at an annual rate.

With a steady labor share, unit labor costs growing at 3% a year are consistent with the inflation target; the chart
marks 3% for that reading, not as a forecast."""

from __future__ import annotations

import pandas as pd

from chilelatido.site.data import Data
from chilelatido.site.fmt import F, _ok

TREND_YEARS = (2010, 2019)


def monthly_yoy(s: pd.Series | None) -> pd.Series | None:
    if s is None or s.dropna().empty:
        return None
    m = s.dropna().sort_index()
    m.index = m.index.to_period("M").to_timestamp()
    m = m[~m.index.duplicated(keep="last")]
    return ((m / m.shift(12, freq="MS").reindex(m.index) - 1) * 100).dropna()


def trend_productivity(d: Data) -> float:
    """GDP per hour worked: the annual rate of growth between its 2010 and 2019 yearly averages, %."""
    from chilelatido.site.productivity import productivity

    frame = productivity(d)
    if frame is None:
        return float("nan")
    yearly = frame["per_hour"].groupby(frame.index.year).agg(["mean", "count"])
    first, last = TREND_YEARS
    if any(y not in yearly.index or yearly.loc[y, "count"] < 4 for y in (first, last)):
        return float("nan")
    return float(((yearly.loc[last, "mean"] / yearly.loc[first, "mean"]) ** (1 / (last - first)) - 1) * 100)


def unit_labor_costs(d: Data) -> tuple[pd.DataFrame | None, float]:
    """(by month: wages = the average of the IR's and ICL's 12-month changes, ulc = wages less trend productivity;
    trend productivity growth, %)."""
    ir, icl = monthly_yoy(d("wages_ir")), monthly_yoy(d("labor_cost_icl"))
    trend = trend_productivity(d)
    if ir is None or icl is None or not _ok(trend):
        return None, trend
    wages = pd.concat([ir, icl], axis=1, sort=True).dropna().mean(axis=1)
    if wages.empty:
        return None, trend
    return pd.DataFrame({"wages": wages, "ulc": wages - trend}), trend


def ulc_panel(d: Data, f: F):
    from chilelatido.site.charts import chart
    from chilelatido.site.home import Panel

    t = f.t
    frame, trend = unit_labor_costs(d)
    if frame is None:
        return None
    when, row = frame.index[-1], frame.iloc[-1]
    month = f.period(when, "MONTHLY")
    year_ago = frame["ulc"].get(when - pd.DateOffset(months=12), float("nan"))
    reading = t(
        f"En los 12 meses a {month}, los salarios nominales subieron {f.pct(row['wages'])} (promedio del IR y el ICL). "
        f"Restando un crecimiento de la productividad de {f.pct(trend)} al año, el del PIB por hora trabajada entre 2010 y "
        f"2019, el costo laboral unitario de tendencia creció {f.pct(row['ulc'])} ({f.pct(year_ago)} un año antes).",
        f"In the 12 months to {month}, nominal wages rose {f.pct(row['wages'])} (the average of the IR and the ICL). "
        f"Less productivity growth of {f.pct(trend)} a year, that of GDP per hour worked between 2010 and 2019, trend unit "
        f"labor costs grew {f.pct(row['ulc'])} ({f.pct(year_ago)} a year earlier).")
    return Panel(
        t("Costo laboral unitario de tendencia", "Trend unit labor costs"), reading,
        [chart(f, "chart-ulc", t("Variación en 12 meses, %", "12-month change, %"),
               [(t("Costo laboral unitario de tendencia", "Trend unit labor costs"), frame["ulc"], 1),
                (t("Salarios (IR e ICL)", "Wages (IR and ICL)"), frame["wages"], 2)],
               since="2012-01-01", start="2011-01-01", refs=[{"name": t("Meta de inflación", "Inflation target"), "value": 3}])],
        t("Es el crecimiento de los salarios menos el de la productividad de tendencia. Con una participación del trabajo "
          "estable, un costo laboral unitario que crece 3% al año es coherente con la meta de inflación. La línea de 3% sirve "
          "de referencia, no de pronóstico. La productividad usa el PIB trimestral y las horas efectivas de la Encuesta "
          "Nacional de Empleo.",
          "It is wage growth less trend productivity growth. With a steady labor share, unit labor costs growing 3% a year "
          "are consistent with the inflation target. The 3% line is a reference, not a forecast. Productivity uses "
          "quarterly GDP and the employment survey's actual hours."),
    )
