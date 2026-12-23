"""Panels for the house trackers (chilelatido.site.trackers) on the Actividad and Empleo pages."""

from __future__ import annotations

import pandas as pd

from chilelatido.site.charts import chart
from chilelatido.site.data import Data
from chilelatido.site.fmt import F, _ok, last
from chilelatido.site.home import Panel
from chilelatido.site.sections import Section, bar_table
from chilelatido.site.trackers import CONTRIBUTIONS, gdp_tracker, imacec_contributions, job_ads_per_unemployed


def sectors_section(d: Data, f: F) -> Section | None:
    t = f.t
    when, rows, total = imacec_contributions(d)
    if when is None:
        return None
    month = f.period(when, "MONTHLY")
    ordered = sorted(rows, key=lambda r: r[3])
    drag = [r for r in ordered if r[3] < 0]
    lift = [r for r in reversed(ordered) if r[3] > 0]
    parts_es, parts_en = [], []
    if lift:
        parts_es.append(f"lo que más aportó fue {lift[0][1].lower()} ({f.pp(lift[0][3])})")
        parts_en.append(f"{lift[0][2].lower()} added the most ({f.pp(lift[0][3])})")
    if drag:
        parts_es.append(f"lo que más restó, {drag[0][1].lower()} ({f.pp(drag[0][3])})")
        parts_en.append(f"{drag[0][2].lower()} took away the most ({f.pp(drag[0][3])})")
    table = bar_table(f, t(f"Aporte al crecimiento en 12 meses, {month}, puntos porcentuales",
                           f"Contribution to 12-month growth, {month}, percentage points"),
                      [(t(es, en), value, month, False) for _, es, en, value in rows],
                      fmt=lambda v: f.pp(v), head=[t("Sector", "Sector"), t("Aporte", "Contribution"), t("Mes", "Month")],
                      note=t("Contribuciones publicadas por el Banco Central; suman la variación en 12 meses del Imacec.",
                             "Contributions published by the Banco Central; they add up to the IMACEC's 12-month change."))
    history = [(t(es, en), d(key), i + 1) for i, (key, es, en) in enumerate(CONTRIBUTIONS[:4])]
    return Section("sectores", t("Por sector", "By sector"), t(
        "Qué actividades empujan y cuáles frenan el Imacec.", "Which activities push the IMACEC up and which hold it back."), [Panel(
        t("Aportes al crecimiento", "Contributions to growth"),
        t(f"El Imacec varió {f.pct(total, 1, signed=True)} en 12 meses en {month}: {'; '.join(parts_es)}.",
          f"The IMACEC changed {f.pct(total, 1, signed=True)} over 12 months in {month}: {'; '.join(parts_en)}."),
        [chart(f, "chart-imacec-sectors", t("Aporte al crecimiento en 12 meses, puntos porcentuales",
                                            "Contribution to 12-month growth, percentage points"),
               history, since="2023-01-01", fmt=lambda v: f.pp(v))],
        t("El gráfico muestra cuatro de los seis componentes; la tabla, todos.",
          "The chart shows four of the six components; the table, all of them."),
    )], bars=[table])


def tracker_section(d: Data, f: F) -> Section | None:
    t = f.t
    track = gdp_tracker(d)
    if track is None:
        return None
    q0, months = track["quarter"], track["months"]
    quarter = f.period(q0, "QUARTERLY")
    last_month = f.period(track["last_month"], "MONTHLY")
    official = track.get("official")
    lines = []
    if official is not None:
        lines.append((t("PIB oficial", "Official GDP"), official, 1, "bars"))
    imacec_q = track["imacec_qoq"]
    lines.append((t("Seguimiento con el Imacec", "IMACEC tracker"), imacec_q, 2, "dots"))
    if track.get("published"):
        reading = t(
            f"El PIB del {quarter} ya está publicado. Con el Imacec desestacionalizado, ese trimestre habría crecido "
            f"{f.pct(track['qoq_annualized'], 1, signed=True)} anualizado frente al anterior.",
            f"GDP for {quarter} is already out. On the seasonally adjusted IMACEC, that quarter grew "
            f"{f.pct(track['qoq_annualized'], 1, signed=True)} at an annual rate from the previous one.")
    else:
        held = t("suponiendo que los meses que faltan quedan en el nivel de " + last_month,
                 "holding the missing months at the " + last_month + " level")
        reading = t(
            f"Con {months} de los 3 meses del {quarter} publicados ({held}), el Imacec desestacionalizado implica un PIB que "
            f"varía {f.pct(track['qoq_annualized'], 1, signed=True)} anualizado frente al trimestre anterior y "
            f"{f.pct(track['yoy'], 1, signed=True)} en 12 meses.",
            f"With {months} of the 3 months of {quarter} out ({held}), the seasonally adjusted IMACEC implies GDP changing "
            f"{f.pct(track['qoq_annualized'], 1, signed=True)} at an annual rate from the previous quarter and "
            f"{f.pct(track['yoy'], 1, signed=True)} over 12 months.")
    gap = track.get("mean_abs_gap", float("nan"))
    note = t("Promedio trimestral del Imacec desestacionalizado del Banco Central; los meses aún no publicados se mantienen "
             "en el último nivel conocido (un arrastre, no un pronóstico). "
             + (f"En los últimos 12 trimestres, la diferencia promedio con el PIB oficial fue de {f.num(gap, 1)} puntos "
                "anualizados." if _ok(gap) else ""),
             "Quarterly average of the Banco Central's seasonally adjusted IMACEC; months not yet published are held at the "
             "latest level (a carry-over, not a forecast). "
             + (f"Over the last 12 quarters, the average gap with official GDP was {f.num(gap, 1)} annualized points."
                if _ok(gap) else ""))
    return Section("seguimiento", t("Seguimiento del PIB", "GDP tracker"), t(
        "Qué dice el Imacec sobre el PIB del trimestre antes de que se publique.",
        "What the IMACEC says about the quarter's GDP before it comes out."), [Panel(
        t(f"PIB del {quarter}", f"GDP in {quarter}"), reading,
        [chart(f, "chart-gdp-tracker", t("PIB desestacionalizado, variación trimestral anualizada, %",
                                         "Seasonally adjusted GDP, quarterly change at an annual rate, %"),
               lines, since="2022-01-01", xfmt="quarter", frequency="QUARTERLY", fmt=lambda v: f.pct(v, signed=True))],
        note)])


def tightness_panel(d: Data, f: F) -> Panel | None:
    t = f.t
    ratio = job_ads_per_unemployed(d)
    if ratio is None or ratio.empty:
        return None
    when, value = last(ratio)
    before = ratio.get(when - pd.DateOffset(months=12), float("nan"))
    return Panel(
        t("Avisos por desocupado", "Job ads per unemployed person"),
        t(f"En {f.period(when, 'MONTHLY')}, los avisos laborales por persona desocupada estaban en {f.num(value, 0)} "
          f"(2019 = 100), {'más' if value > before else 'menos'} que un año antes ({f.num(before, 0)}).",
          f"In {f.period(when, 'MONTHLY')}, job ads per unemployed person stood at {f.num(value, 0)} (2019 = 100), "
          f"{'higher' if value > before else 'lower'} than a year earlier ({f.num(before, 0)})."),
        [chart(f, "chart-tightness", t("Avisos por desocupado, índice 2019 = 100", "Job ads per unemployed person, index 2019 = 100"),
               [(t("Avisos por desocupado", "Ads per unemployed"), ratio, 1)], since="2015-01-01", unit="", decimals=0,
               refs=[{"name": "2019", "value": 100}])],
        t("Una medida de holgura como la razón entre vacantes y desocupados que sigue Econvitals: el índice de avisos laborales "
          "de internet (promedio de 3 meses) dividido por los desocupados desestacionalizados (ocupados por tasa de "
          "desocupación). Más alto, mercado laboral más estrecho.",
          "A slack measure like the vacancies-to-unemployed ratio Econvitals follows: the internet job-ads index (3-month "
          "average) over the seasonally adjusted number of unemployed (employed times the unemployment rate). Higher means a "
          "tighter labor market."),
    )
