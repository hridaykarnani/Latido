"""Apparent labor productivity (GDP per hour worked and per person employed), from the Banco Central's quarterly GDP and
INE's ENE hours table (data/ine/ene_hours.csv), and employment by sector, from INE's employed persons by sector in the
BDE (chilelatido.site.sector_spread).

Hours: INE's people who reported hours times their average effective weekly hours, absent workers
included, for the moving quarter that is a calendar quarter (ending in March, June, September or
December). Both series are unadjusted, so every change is against the same quarter a year earlier.
"""

from __future__ import annotations

import pandas as pd

from chilelatido.site.charts import chart, level_change
from chilelatido.site.data import Data
from chilelatido.site.fmt import F, _ok
from chilelatido.site.home import Panel
from chilelatido.site.sections import Section, bar_table


def quarterly_labor(d: Data) -> pd.DataFrame | None:
    """Employed (thousands) and weekly hours worked (thousands of hours) by calendar quarter, dated by its first month."""
    hours = d.ene("hours")
    if hours is None:
        return None
    q = hours[hours.index.month.isin([3, 6, 9, 12])].copy()
    q.index = q.index - pd.DateOffset(months=2)
    return pd.DataFrame({"employed": q["employed"], "hours": q["employed_reporting_hours"] * q["hours_effective"]}).dropna()


def productivity(d: Data) -> pd.DataFrame | None:
    """GDP per weekly hour worked and per person employed, with their 12-month changes in percent."""
    gdp, labor = d("gdp_q"), quarterly_labor(d)
    if gdp is None or labor is None:
        return None
    frame = pd.concat([gdp.rename("gdp"), labor], axis=1, join="inner", sort=True).dropna()
    if len(frame) < 9:
        return None
    frame["per_hour"] = frame["gdp"] / frame["hours"]
    frame["per_worker"] = frame["gdp"] / frame["employed"]
    for column in ("gdp", "hours", "employed", "per_hour", "per_worker"):
        frame[f"{column}_yoy"] = (frame[column] / frame[column].shift(4) - 1) * 100
    return frame


def index_2019(s: pd.Series) -> pd.Series:
    base = s[s.index.year == 2019]
    return s / base.mean() * 100 if len(base) == 4 else s / s.iloc[0] * 100


def productivity_section(d: Data, f: F) -> Section | None:
    t = f.t
    frame = productivity(d)
    if frame is None or frame["per_hour_yoy"].dropna().empty:
        return None
    when = frame.index[-1]
    row = frame.iloc[-1]
    quarter = f.period(when, "QUARTERLY")
    reading = t(
        f"En el {quarter}, el PIB por hora trabajada varió {f.pct(row['per_hour_yoy'], 1, signed=True)} respecto del mismo "
        f"trimestre de un año antes: el PIB varió {f.pct(row['gdp_yoy'], 1, signed=True)} y las horas trabajadas "
        f"{f.pct(row['hours_yoy'], 1, signed=True)}. Por persona ocupada, la variación fue {f.pct(row['per_worker_yoy'], 1, signed=True)}.",
        f"In {quarter}, GDP per hour worked changed {f.pct(row['per_hour_yoy'], 1, signed=True)} from the same quarter a year "
        f"earlier: GDP changed {f.pct(row['gdp_yoy'], 1, signed=True)} and hours worked {f.pct(row['hours_yoy'], 1, signed=True)}. "
        f"Per person employed, the change was {f.pct(row['per_worker_yoy'], 1, signed=True)}.")
    four = frame[["per_hour", "per_worker"]].rolling(4, min_periods=4).mean().dropna()
    return Section("productividad", t("Productividad", "Productivity"), t(
        "Cuánto se produce por hora trabajada y por persona ocupada.", "How much is produced per hour worked and per person employed."), [Panel(
        t("PIB por hora trabajada", "GDP per hour worked"),
        reading,
        # Levels as four-quarter averages; changes against the same quarter a year earlier, the whole history (since 2011).
        [level_change(
            f,
            chart(f, "chart-productivity", t("Promedio de cuatro trimestres, índice 2019 = 100", "Four-quarter average, index 2019 = 100"),
                  [(t("Por hora trabajada", "Per hour worked"), index_2019(four["per_hour"]), 1),
                   (t("Por persona ocupada", "Per person employed"), index_2019(four["per_worker"]), 2)],
                  since="2010-01-01", xfmt="quarter", frequency="QUARTERLY", unit="", decimals=1, rows=12,
                  refs=[{"name": "2019", "value": 100}]),
            chart(f, "chart-productivity-yoy", t("Variación frente al mismo trimestre del año anterior, %",
                                                 "Change from the same quarter a year earlier, %"),
                  [(t("Por hora trabajada", "Per hour worked"), frame["per_hour_yoy"], 1),
                   (t("Por persona ocupada", "Per person employed"), frame["per_worker_yoy"], 2)],
                  since="2010-01-01", xfmt="quarter", frequency="QUARTERLY", rows=12, signed=True))],
        t("Productividad aparente del trabajo: el PIB trimestral a precios encadenados del Banco Central dividido por las horas "
          "efectivas trabajadas a la semana según la ENE del INE (ocupados que declararon horas por su promedio de horas "
          "efectivas, incluidos los ausentes) o por los ocupados, en el trimestre calendario. Sin ajustar por composición ni "
          "por estacionalidad: el salto de 2020 se debe en buena parte a la composición, porque los empleos que se perdieron "
          "en la pandemia eran en promedio de menor productividad. Cálculo de Latido.",
          "Apparent labor productivity: the Banco Central's quarterly GDP at chained prices divided by the effective weekly "
          "hours worked in INE's ENE (people who reported hours times their average effective hours, absent workers "
          "included) or by the number employed, in the calendar quarter. Not adjusted for composition or seasonality: the "
          "2020 jump is largely composition, because the jobs lost in the pandemic were on average less productive. "
          "Latido's calculation."),
    )])


def sectors_jobs_section(d: Data, f: F) -> Section | None:
    """Employment by sector in the classification of INE's employment bulletins (the place of work, BDE series since
    2013, chilelatido.site.sector_spread), the formal and informal totals from INE's informality table, and how broad
    the year's change is across sectors and how far apart they move."""
    from chilelatido.site.sector_spread import (
        NAMES,
        levels,
        sector_changes,
        spread_panel,
    )

    t = f.t
    when, sectors = sector_changes(d)
    if when is None:
        return None
    period = f.rolling_quarter(when)
    before = levels(d).loc[when - pd.DateOffset(months=12)]
    growth = sectors["change"] / before * 100
    ordered = sectors.sort_values("change")
    losers = [k for k in ordered.index[:2] if ordered.loc[k, "change"] < 0]
    gainers = [k for k in ordered.index[::-1][:2] if ordered.loc[k, "change"] > 0]

    def named(keys, lang):
        i = 0 if lang == "es" else 1
        parts = [f"{NAMES[k][i].lower()} ({f.num(sectors.loc[k, 'change'], 0, signed=True)} {t('mil', 'thousand')}, "
                 f"{f.pct(growth[k], 1, True)})" for k in keys]
        return (" y " if lang == "es" else " and ").join(parts)

    lead_es = lead_en = ""
    informality = d.ene("informality")
    year_ago = when - pd.DateOffset(months=12)
    if informality is not None and when in informality.index and year_ago in informality.index:
        from chilelatido.site.labor_panels import changed_by

        now_row, then_row = informality.loc[when], informality.loc[year_ago]
        formal = float(now_row["formal"] - then_row["formal"])
        informal = float(now_row["informal"] - then_row["informal"])
        moved_es, moved_en = changed_by(f, formal + informal)
        lead_es = (f"En {period}, el empleo {moved_es} en 12 meses (formal {f.num(formal, 0, signed=True)} mil, "
                   f"informal {f.num(informal, 0, signed=True)} mil). ")
        lead_en = (f"In {period}, employment {moved_en} over 12 months (formal {f.num(formal, 0, signed=True)} "
                   f"thousand, informal {f.num(informal, 0, signed=True)} thousand). ")
    gain_es = f"Los sectores que más sumaron fueron {named(gainers, 'es')}" if gainers else "Ningún sector sumó empleos"
    gain_en = f"The sectors that added the most were {named(gainers, 'en')}" if gainers else "No sector added jobs"
    loss_es = f". Los que más restaron, {named(losers, 'es')}." if losers else "."
    loss_en = f". Those that lost the most, {named(losers, 'en')}." if losers else "."
    items = [(t(*NAMES[k]), float(sectors.loc[k, "change"]),
              t(f"{f.num(sectors.loc[k, 'employed'], 0)} mil ocupados", f"{f.num(sectors.loc[k, 'employed'], 0)} thousand employed"),
              k in gainers or k in losers) for k in sectors.index]
    table = bar_table(f, t(f"Variación del empleo en 12 meses por sector, {period}, miles de personas",
                           f"12-month change in employment by sector, {period}, thousands of people"),
                      items, signed=True, fmt=lambda v: f.num(v, 0, signed=True),
                      head=[t("Sector", "Sector"), t("Cambio", "Change"), t("Nivel", "Level")],
                      note=t("Ocupados según la actividad económica de su lugar de trabajo, como en los boletines de empleo "
                             "del INE (ENE, trimestres móviles). Las cifras por sector tienen error muestral. En azul, los dos "
                             "que más sumaron y restaron.",
                             "Employed persons by the economic activity of their place of work, as in INE's employment "
                             "bulletins (ENE, rolling quarters). Sector figures carry sampling error. In blue, the two that "
                             "added and lost the most."))
    history = levels(d)
    lines = []
    for i, key in enumerate(["commerce", "manufacturing", "construction", "health"]):
        level = history[key]
        lines.append((t(*NAMES[key]), (level - level.shift(freq=pd.DateOffset(months=12))).reindex(level.index).dropna(),
                      i + 1))
    panels = [Panel(
        t("Empleo por sector", "Employment by sector"),
        t(lead_es + gain_es + loss_es, lead_en + gain_en + loss_en),
        [chart(f, "chart-sector-jobs", t("Variación del empleo en 12 meses, miles de personas", "12-month change in employment, thousands"),
               lines, since="2023-01-01", unit="", decimals=0, signed=True, refs=[{"name": "", "value": 0}])],
        t("Cuatro sectores grandes. La tabla tiene los veinte, sin los organismos extraterritoriales.",
          "Four large sectors. The table has all twenty, leaving out extraterritorial bodies."),
    )]
    spread = spread_panel(d, f)
    if spread is not None:
        panels.append(spread)
    return Section("sectores", t("Por sector", "By sector"), t(
        "Dónde se crean y se pierden empleos, y qué tan extendidos están los cambios.",
        "Where jobs are being created and lost, and how widespread the changes are."), panels, bars=[table])


def productivity_value(d: Data) -> dict:
    """The latest 12-month changes, for the replication check."""
    frame = productivity(d)
    if frame is None:
        return {}
    out = {}
    for column, key in (("per_hour_yoy", "productivity_hour_yoy"), ("per_worker_yoy", "productivity_worker_yoy")):
        s = frame[column].dropna()
        if len(s) and _ok(float(s.iloc[-1])):
            out[key] = (s.index[-1], float(s.iloc[-1]))
    return out
