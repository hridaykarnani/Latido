"""Actividad, Frente a la tendencia: how far each series is from the path it was on before October 2019.

For each series a straight line is fitted through its logarithm over the five years to the end point, September 2019
for monthly series and the third quarter of 2019 for quarterly ones, the last before the social unrest that began on
October 18, 2019, and the pandemic after it. The line is carried forward to today, and the gap is
100 x (actual / trend - 1), in percent. Time is measured in years (year + (month - 1) / 12), so the slope is the trend's
growth per year. A price level above its trend is a cumulative gap, not an inflation rate.

Quarterly national accounts are the Banco Central's seasonally adjusted series. Series that are not seasonally
adjusted are smoothed first: real national income and GDP per hour worked as sums or averages of four quarters, real
wages as the 12-month average of INE's wage index over the CPI.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from chilelatido.site.charts import Switch, chart
from chilelatido.site.data import Data
from chilelatido.site.fmt import F
from chilelatido.site.home import Panel
from chilelatido.site.sections import Section, bar_table

END = {"MONTHLY": pd.Timestamp("2019-09-01"), "QUARTERLY": pd.Timestamp("2019-07-01")}
YEARS = 5  # the fitting window, in years, ending at END


@dataclass
class Gap:
    key: str
    es: str
    en: str
    frequency: str
    actual: pd.Series
    trend: pd.Series
    growth: float  # the trend's growth per year, %
    when: pd.Timestamp
    gap: float  # %, at ``when``


def years(index: pd.DatetimeIndex) -> np.ndarray:
    return np.asarray(index.year + (index.month - 1) / 12, dtype=float)


def fit(series: pd.Series, frequency: str) -> tuple[pd.Series, float] | None:
    """The fitted log-linear trend from the window's start to the series' last date, and its growth per year (%)."""
    s = series.dropna().sort_index()
    end = END[frequency]
    start = end - pd.DateOffset(years=YEARS) + (pd.DateOffset(months=1) if frequency == "MONTHLY" else pd.DateOffset(months=3))
    window = s[(s.index >= start) & (s.index <= end)]
    need = YEARS * (12 if frequency == "MONTHLY" else 4)
    if len(window) < need or (s <= 0).any():
        return None
    slope, intercept = np.polyfit(years(window.index), np.log(window.to_numpy(float)), 1)
    after = s[s.index >= start]
    trend = pd.Series(np.exp(intercept + slope * years(after.index)), index=after.index)
    return trend, (np.exp(slope) - 1) * 100


def four_quarters(s: pd.Series | None, how: str = "sum") -> pd.Series | None:
    if s is None or len(s.dropna()) < 8:
        return None
    s = s.dropna().sort_index().asfreq("QS")
    return (s.rolling(4).sum() if how == "sum" else s.rolling(4).mean()).dropna()


def real_wage_index(d: Data) -> pd.Series | None:
    """INE's wage index over the CPI, as a 12-month moving average (both are unadjusted)."""
    wages, cpi = d("wages_ir"), d("cpi_index")
    if wages is None or cpi is None:
        return None
    both = pd.concat([wages, cpi], axis=1, join="inner", sort=True).dropna()
    return (both.iloc[:, 0] / both.iloc[:, 1] * 100).rolling(12).mean().dropna()


def per_hour(d: Data) -> pd.Series | None:
    from chilelatido.site.productivity import productivity

    frame = productivity(d)
    return four_quarters(frame["per_hour"], "mean") if frame is not None else None


# Series, in the order shown: (key, Spanish, English, frequency, how to read it). Non-mining activity first (rule 6).
SERIES = [
    ("gdp_nonmining_sa", "PIB no minero", "Non-mining GDP", "QUARTERLY"),
    ("gdp_sa", "PIB", "GDP", "QUARTERLY"),
    ("consumption_private_sa", "Consumo privado", "Private consumption", "QUARTERLY"),
    ("investment_sa", "Inversión", "Investment", "QUARTERLY"),
    ("exports_gs_sa", "Exportaciones", "Exports", "QUARTERLY"),
    ("national_income", "Ingreso nacional disponible", "National disposable income", "QUARTERLY"),
    ("per_hour", "PIB por hora trabajada", "GDP per hour worked", "QUARTERLY"),
    ("employed_sa", "Ocupados", "Employed", "MONTHLY"),
    ("real_wages", "Remuneraciones reales", "Real wages", "MONTHLY"),
    ("cpi_index", "Nivel de precios (IPC)", "Price level (CPI)", "MONTHLY"),
]


def source(d: Data, key: str) -> pd.Series | None:
    if key == "national_income":
        return four_quarters(d("gndi_real"))
    if key == "per_hour":
        return per_hour(d)
    if key == "real_wages":
        return real_wage_index(d)
    return d(key)


def gaps(d: Data) -> list[Gap]:
    out = []
    for key, es, en, frequency in SERIES:
        s = source(d, key)
        if s is None:
            continue
        fitted = fit(s, frequency)
        if fitted is None:
            continue
        trend, growth = fitted
        actual = s.dropna().sort_index()
        when = actual.index[-1]
        gap = (float(actual.iloc[-1]) / float(trend.loc[when]) - 1) * 100
        out.append(Gap(key, es, en, frequency, actual, trend, growth, when, gap))
    return out


def span_label(f: F, frequency: str) -> str:
    end = END[frequency]
    return f.t(f"tendencia {end.year - YEARS}–{end.year}", f"{end.year - YEARS}–{end.year} trend")


def trend_section(d: Data, f: F) -> Section | None:
    t = f.t
    found = gaps(d)
    if len(found) < 3:
        return None
    by = {g.key: g for g in found}

    def where(g: Gap, own: bool = False) -> tuple[str, str]:
        size = f.pct(abs(g.gap))
        side_es, side_en = ("bajo", "below") if g.gap < 0 else ("sobre", "above")
        return (f"{size} {side_es} {'su tendencia' if own else 'la tendencia'}",
                f"{size} {side_en} {'its trend' if own else 'the trend'}")

    reading = ""
    nm, total = by.get("gdp_nonmining_sa"), by.get("gdp_sa")
    first, last_year = END["QUARTERLY"].year - YEARS, END["QUARTERLY"].year
    if nm is not None:
        es, en = where(nm)
        reading = t(f"En el {f.period(nm.when, 'QUARTERLY')}, el PIB no minero estaba {es} que traía entre {first} y "
                    f"{last_year}, cuando crecía {f.pct(nm.growth)} al año",
                    f"In {f.period(nm.when, 'QUARTERLY')}, non-mining GDP was {en} it was on between {first} and "
                    f"{last_year}, when it grew {f.pct(nm.growth)} a year")
        if total is not None:
            side_es, side_en = ("bajo", "below") if total.gap < 0 else ("sobre", "above")
            reading += t(f", y el PIB total {f.pct(abs(total.gap))} {side_es} la suya.",
                         f", and total GDP {f.pct(abs(total.gap))} {side_en} its own.")
        else:
            reading += "."
    named = [(key, es_name, en_name) for key, es_name, en_name in
             (("employed_sa", "los ocupados", "employment"), ("real_wages", "las remuneraciones reales", "real wages"),
              ("national_income", "el ingreso nacional disponible", "national disposable income")) if key in by]
    if named:
        bits_es, bits_en = [], []
        for i, (key, es_name, en_name) in enumerate(named):
            g = by[key]
            side_es, side_en = ("bajo", "below") if g.gap < 0 else ("sobre", "above")
            tail_es = " su tendencia" if i == 0 else ""
            bits_es.append(f"{es_name} {'estaban ' if i == 0 else ''}{f.pct(abs(g.gap))} {side_es}{tail_es}")
            bits_en.append(f"{en_name} {'was ' if i == 0 else ''}{f.pct(abs(g.gap))} {side_en}{' its trend' if i == 0 else ''}")
        join_es = ", ".join(bits_es[:-1]) + " y " + bits_es[-1] if len(bits_es) > 1 else bits_es[0]
        join_en = ", ".join(bits_en[:-1]) + " and " + bits_en[-1] if len(bits_en) > 1 else bits_en[0]
        reading += t(" " + join_es[0].upper() + join_es[1:] + ".", " " + join_en[0].upper() + join_en[1:] + ".")
    if "cpi_index" in by:
        g = by["cpi_index"]
        es, en = where(g, own=True)
        reading += t(f" El nivel de precios estaba {es}, que subía {f.pct(g.growth)} al año.",
                     f" The price level was {en}, which rose {f.pct(g.growth)} a year.")
    views, labels = [], []
    for g in found:
        end = END[g.frequency]
        base = float(g.trend.loc[end]) if end in g.trend.index else float(g.trend.iloc[0])
        when_base = f.period(end, g.frequency)
        views.append(chart(f, f"chart-trend-{g.key.replace('_', '-')}",
                           t(f"{g.es}: observado y {span_label(f, g.frequency)} extendida, {when_base} = 100",
                             f"{g.en}: actual and the {span_label(f, g.frequency)} carried forward, {when_base} = 100"),
                           [(t("Observado", "Actual"), g.actual / base * 100, 1),
                            (t("Tendencia", "Trend"), g.trend / base * 100, 2, "dashed")],
                           since="2012-01-01", unit="", decimals=1,
                           xfmt="quarter" if g.frequency == "QUARTERLY" else "month", frequency=g.frequency))
        labels.append(t(g.es, g.en))
    table = bar_table(
        f, t("Distancia a la tendencia previa a octubre de 2019, %", "Gap to the trend before October 2019, %"),
        [(t(g.es, g.en), g.gap, f.period(g.when, g.frequency), g.key in ("gdp_nonmining_sa", "gdp_sa")) for g in found],
        fmt=lambda v: f.pct(v, signed=True), head=[t("Serie", "Series"), t("Distancia", "Gap"), t("Último dato", "Latest")],
        note=t("En azul, la actividad. Precios: brecha acumulada del nivel, no una tasa de inflación.",
               "In blue, activity. Prices: a cumulative gap in the level, not an inflation rate."))
    return Section("tendencia", t("Frente a la tendencia", "Against the trend"), t(
        "Cuánto se alejó cada serie del camino que traía en los cinco años previos a octubre de 2019.",
        "How far each series has moved from the path it was on in the five years before October 2019."), [Panel(
        t("Distancia a la tendencia", "Gap to the trend"), reading,
        [Switch(views, labels, 0)],
        t("Para cada serie se ajusta una recta al logaritmo en los cinco años hasta septiembre de 2019 (series mensuales) "
          "o el tercer trimestre de 2019 (trimestrales), antes del estallido social y de la pandemia, y se prolonga hasta "
          "hoy. La distancia es 100 × (observado / tendencia − 1). Cuentas nacionales desestacionalizadas del Banco "
          "Central. El ingreso nacional y el PIB por hora, en sumas o promedios de cuatro trimestres. Las remuneraciones "
          "reales, promedio de 12 meses del índice del INE sobre el IPC.",
          "For each series a straight line is fitted to the logarithm over the five years to September 2019 (monthly "
          "series) or the third quarter of 2019 (quarterly), before the social unrest and the pandemic, and carried "
          "forward to today. The gap is 100 × (actual / trend − 1). Seasonally adjusted national accounts from the Banco "
          "Central. National income and GDP per hour as sums or averages of four quarters. Real wages: the 12-month "
          "average of INE's index over the CPI."),
    )], bars=[table])
