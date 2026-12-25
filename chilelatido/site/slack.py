"""Empleo, Holgura: four labor market gauges on one axis, each measured from its level before October 2019.

Each gauge is expressed as the number of standard deviations it sits from its average of the twelve months to
September 2019, the last before the social unrest of October 2019 and the pandemic. The standard deviation is that of its
monthly values since 2010 (2017 for job ads, which start then) leaving out March 2020 to December 2021: job ads have
only 31 months before October 2019, too few for a standard deviation of their own, so every gauge uses the same longer
span. Signs are set so that positive always means a tighter market, less slack:

- the employment rate of people aged 25 to 54 (INE's age-group table, employed over population, seasonally adjusted
  here by the house STL);
- the unemployment rate (INE's seasonally adjusted series), sign flipped;
- the broadest underutilization rate, SU4 (INE's complementary indicators, seasonally adjusted here), sign flipped;
- job ads per unemployed person (chilelatido.site.trackers.job_ads_per_unemployed).

The rule follows Econvitals' labor-market tightness chart, which uses February 2020 for the United States.
"""

from __future__ import annotations

import pandas as pd

from chilelatido.site.charts import chart
from chilelatido.site.data import Data
from chilelatido.site.fmt import F, _ok
from chilelatido.site.home import Panel
from chilelatido.site.sections import Section

BASE_END = pd.Timestamp("2019-09-01")  # the base is the average of the twelve months to here
SD_START = pd.Timestamp("2010-01-01")
PANDEMIC = (pd.Timestamp("2020-03-01"), pd.Timestamp("2021-12-01"))  # left out of the standard deviation
PRIME = ["25-34", "35-44", "45-54"]

GAUGES = [  # key, slot, Spanish, English, sign (+1: higher is tighter)
    ("prime_employment", 1, "Tasa de ocupación de 25 a 54 años", "Employment rate, ages 25 to 54", 1),
    ("unemployment", 2, "Tasa de desocupación (invertida)", "Unemployment rate (flipped)", -1),
    ("su4", 3, "Subutilización SU4 (invertida)", "Underutilization SU4 (flipped)", -1),
    ("ads", 4, "Avisos laborales por desocupado", "Job ads per unemployed person", 1),
]
IN_A_SENTENCE = {
    "prime_employment": ("la tasa de ocupación de 25 a 54 años", "the employment rate of 25 to 54 year olds"),
    "unemployment": ("la tasa de desocupación", "the unemployment rate"),
    "su4": ("la subutilización SU4", "SU4 underutilization"),
    "ads": ("los avisos laborales por desocupado", "job ads per unemployed person"),
}


def prime_employment_rate(d: Data) -> pd.Series | None:
    from chilelatido.seasonal import adjust_rate

    table = d.ene("ages")
    if table is None:
        return None
    frame = table.reset_index()
    frame = frame[frame["age"].isin(PRIME)]
    sums = frame.groupby("month")[["employed", "population"]].sum()
    if sums.empty:
        return None
    sums.index = pd.to_datetime(sums.index)
    return adjust_rate((sums["employed"] / sums["population"] * 100).sort_index())


def su4_rate(d: Data) -> pd.Series | None:
    from chilelatido.seasonal import adjust_rate

    table = d.ene("underutilization")
    if table is None or "su4" not in table:
        return None
    s = table["su4"].copy()
    s.index = pd.to_datetime(s.index)
    return adjust_rate(s.sort_index())


def raw_gauges(d: Data) -> dict[str, pd.Series | None]:
    from chilelatido.site.trackers import job_ads_per_unemployed

    return {"prime_employment": prime_employment_rate(d), "unemployment": d("unemployment"), "su4": su4_rate(d),
            "ads": job_ads_per_unemployed(d)}


def standardize(s: pd.Series | None, sign: int) -> pd.Series | None:
    if s is None or s.dropna().empty:
        return None
    s = s.dropna().sort_index()
    base = s[(s.index > BASE_END - pd.DateOffset(months=12)) & (s.index <= BASE_END)]
    history = s[(s.index >= SD_START) & ~((s.index >= PANDEMIC[0]) & (s.index <= PANDEMIC[1]))]
    if len(base) < 12 or len(history) < 24:
        return None
    sd = float(history.std())
    if not sd > 0:
        return None
    return sign * (s - float(base.mean())) / sd


def gauges(d: Data) -> dict[str, pd.Series]:
    raw = raw_gauges(d)
    out = {}
    for key, _, _, _, sign in GAUGES:
        z = standardize(raw.get(key), sign)
        if z is not None:
            out[key] = z
    return out


def slack_section(d: Data, f: F) -> Section | None:
    t = f.t
    found = gauges(d)
    if len(found) < 3:
        return None
    when = min(s.index[-1] for s in found.values())
    now = {k: float(s[s.index <= when].iloc[-1]) for k, s in found.items()}
    average = sum(now.values()) / len(now)
    below = [k for k, v in now.items() if v < 0]
    month = f.period(when, "MONTHLY")
    lowest = min(now, key=now.get)
    share_es = ("los cuatro indicadores estaban" if len(below) == len(now) == 4 else
                f"{len(below)} de los {len(now)} indicadores estaban")
    share_en = ("all four gauges were" if len(below) == len(now) == 4 else f"{len(below)} of the {len(now)} gauges were")
    reading = t(
        f"En {month}, {share_es} por debajo de su nivel previo a octubre de 2019, es decir, el mercado laboral tenía más "
        f"holgura. En promedio estaban a {f.num(abs(average), 1)} desviaciones estándar de ese nivel. El más alejado era "
        f"{IN_A_SENTENCE[lowest][0]}, con {f.num(now[lowest], 1, signed=True)}.",
        f"In {month}, {share_en} below their level before October 2019, meaning the labor market had more slack. On "
        f"average they stood {f.num(abs(average), 1)} standard deviations from that level. The furthest was "
        f"{IN_A_SENTENCE[lowest][1]}, at {f.num(now[lowest], 1, signed=True)}.")
    if not below:
        reading = t(
            f"En {month}, los indicadores estaban en o sobre su nivel previo a octubre de 2019. En promedio, "
            f"{f.num(average, 1, signed=True)} desviaciones estándar.",
            f"In {month}, the gauges stood at or above their level before October 2019. On average, "
            f"{f.num(average, 1, signed=True)} standard deviations.")
    lines = [(t(es, en), found[key], slot) for key, slot, es, en, _ in GAUGES if key in found]
    return Section("holgura", t("Holgura", "Slack"), t(
        "Cuatro indicadores del mercado laboral en una misma escala.", "Four labor market gauges on one scale."), [Panel(
        t("Cuatro indicadores frente a 2019", "Four gauges against 2019"), reading,
        [chart(f, "chart-labor-slack",
               t("Indicadores del mercado laboral, desviaciones estándar desde su promedio de oct 2018 a sep 2019 "
                 "(positivo: menos holgura)",
                 "Labor market gauges, standard deviations from their Oct 2018 to Sep 2019 average (positive: less slack)"),
               lines, since="2022-01-01", start="2010-01-01", view_years=4, unit="", decimals=1, signed=True,
               refs=[{"name": "", "value": 0}])],
        t("Cada indicador se mide como el número de desviaciones estándar que lo separan de su promedio de los doce meses "
          "a septiembre de 2019, antes del estallido social y la pandemia. La desviación estándar es la de sus valores "
          "mensuales desde 2010 (desde 2017 para los avisos, que parten ese año), sin marzo de 2020 a diciembre de 2021. La "
          "desocupación y la "
          "subutilización van invertidas, para que positivo signifique siempre un mercado más estrecho. Tasa de ocupación "
          "de 25 a 54 años y SU4: cuadros de la ENE del INE, desestacionalizados por Latido. Desocupación: serie "
          "desestacionalizada del INE. Avisos por desocupado: índice de avisos laborales de internet sobre los "
          "desocupados.",
          "Each gauge is measured as the number of standard deviations from its average of the twelve months to "
          "September 2019, before the social unrest and the pandemic. The standard deviation is that of its monthly "
          "values since 2010 (since 2017 for job ads, which start that year), leaving out March 2020 to December 2021. "
          "Unemployment and "
          "underutilization are flipped, so positive always means a tighter market. Employment rate of 25 to 54 year olds "
          "and SU4: INE's ENE tables, seasonally adjusted by Latido. Unemployment: INE's seasonally adjusted series. Job "
          "ads per unemployed: the internet job-ads index over the unemployed."),
    )])


def slack_values(d: Data) -> dict[str, tuple[pd.Timestamp, float]]:
    """Each gauge's latest standardized value (for the replication check)."""
    return {k: (s.index[-1], float(s.iloc[-1])) for k, s in gauges(d).items() if _ok(float(s.iloc[-1]))}
