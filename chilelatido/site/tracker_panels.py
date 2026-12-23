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
               history, since="2023-01-01", unit=" pp", decimals=1, fmt=lambda v: f.pp(v))],
        t("El gráfico muestra cuatro de los seis componentes; la tabla, todos.",
          "The chart shows four of the six components; the table, all of them."),
    )], bars=[table] + ([informal_table] if informal_table is not None else []))


def informality_by_region(d: Data, f: F):
    """(bar table, sentence) for the informal employment rate by region, or (None, "")."""
    from chilelatido.ine import ENE_REGION_SHEETS

    t = f.t
    frame = d.ene("informality_regions")
    if frame is None:
        return None, ""
    when = frame.index.max()
    now = frame.loc[[when]].set_index("region")["informality_rate"]
    before_when = when - pd.DateOffset(months=12)
    before = frame.loc[[before_when]].set_index("region")["informality_rate"] if before_when in frame.index else pd.Series(dtype=float)
    items = []
    for code, (key, name) in zip(ENE_REGION_SHEETS, REGIONS):
        value = float(now.get(code, float("nan")))
        change = value - float(before.get(code, float("nan")))
        items.append((name, value, f"{f.pp(change)} {t('en un año', 'in a year')}", code == "RM"))
    valid = [(name, v) for name, v, *_ in items if _ok(v)]
    if len(valid) < 10:
        return None, ""
    hi, lo = max(valid, key=lambda x: x[1]), min(valid, key=lambda x: x[1])
    period = f.rolling_quarter(when)
    table = bar_table(f, t(f"Tasa de ocupación informal por región, {period}, %", f"Informal employment rate by region, {period}, %"),
                      items, signed=False, fmt=lambda v: f.pct(v),
                      head=[t("Región", "Region"), t("Tasa", "Rate"), t("Frente a un año antes", "Against a year earlier")],
                      note=t("Ocupados informales sobre el total de ocupados de cada región (ENE del INE, trimestres móviles). En azul, "
                             "la Región Metropolitana.",
                             "Informal over all employed in each region (INE's ENE, rolling quarters). In blue, the Metropolitan "
                             "Region."))
    text = t(f" La informalidad fue más alta en {hi[0]} ({f.pct(hi[1])}) y más baja en {lo[0]} ({f.pct(lo[1])}).",
             f" Informality was highest in {hi[0]} ({f.pct(hi[1])}) and lowest in {lo[0]} ({f.pct(lo[1])}).")
    return table, text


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


REGIONS = [  # registry key, name (north to south)
    ("unemp_r15", "Arica y Parinacota"), ("unemp_r01", "Tarapacá"), ("unemp_r02", "Antofagasta"), ("unemp_r03", "Atacama"),
    ("unemp_r04", "Coquimbo"), ("unemp_r05", "Valparaíso"), ("unemp_r13", "Metropolitana"), ("unemp_r06", "O'Higgins"),
    ("unemp_r07", "Maule"), ("unemp_r16", "Ñuble"), ("unemp_r08", "Biobío"), ("unemp_r09", "La Araucanía"),
    ("unemp_r14", "Los Ríos"), ("unemp_r10", "Los Lagos"), ("unemp_r11", "Aysén"), ("unemp_r12", "Magallanes"),
]


def regions_section(d: Data, f: F) -> Section | None:
    """Unemployment by region (INE's ENE, unadjusted rolling quarters)."""
    t = f.t
    rates = {key: d(key) for key, _ in REGIONS}
    present = {k: s for k, s in rates.items() if s is not None and len(s) > 13}
    if len(present) < 10:
        return None
    when = max(s.index[-1] for s in present.values())
    period = f.rolling_quarter(when)
    items, changes = [], {}
    for key, name in REGIONS:
        s = present.get(key)
        if s is None or when not in s.index:
            items.append((name, float("nan"), "", False))
            continue
        before = s.get(when - pd.DateOffset(months=12), float("nan"))
        changes[name] = s[when] - before
        items.append((name, float(s[when]), f"{f.pp(s[when] - before)} {t('en un año', 'in a year')}", key == "unemp_r13"))
    national = d("unemployment_nsa")
    nat = float(national.get(when, float("nan"))) if national is not None else float("nan")
    valid = [(name, v) for name, v, *_ in items if _ok(v)]
    hi, lo = max(valid, key=lambda x: x[1]), min(valid, key=lambda x: x[1])
    rising = sum(1 for c in changes.values() if _ok(c) and c >= 0.05)  # what shows as a rise at one decimal
    table = bar_table(f, t(f"Tasa de desocupación por región, {period}, %", f"Unemployment rate by region, {period}, %"),
                      items, signed=False, fmt=lambda v: f.pct(v),
                      head=[t("Región", "Region"), t("Tasa", "Rate"), t("Frente a un año antes", "Against a year earlier")],
                      note=t("Encuesta Nacional de Empleo del INE, trimestres móviles sin desestacionalizar; las cifras regionales "
                             "tienen más error muestral que la nacional. En azul, la Región Metropolitana.",
                             "INE's employment survey, unadjusted rolling quarters; regional figures carry more sampling error "
                             "than the national one. In blue, the Metropolitan Region."))
    lines = [(t("Nacional", "National"), national, 1)] + [
        (name, present.get(key), i + 2) for i, (key, name) in enumerate([("unemp_r13", "Metropolitana"),
                                                                         ("unemp_r05", "Valparaíso"),
                                                                         ("unemp_r08", "Biobío")]) if present.get(key) is not None]
    informal_table, informal_text = informality_by_region(d, f)
    return Section("regiones", t("Regiones", "Regions"), t(
        "La desocupación no es igual en todo el país.", "Unemployment is not the same across the country."), [Panel(
        t("Desocupación por región", "Unemployment by region"),
        t(f"En {period}, la desocupación fue más alta en {hi[0]} ({f.pct(hi[1])}) y más baja en {lo[0]} ({f.pct(lo[1])}), "
          f"frente a {f.pct(nat)} en el país. Subió en un año en {rising} de las {len(changes)} regiones.",
          f"In {period}, unemployment was highest in {hi[0]} ({f.pct(hi[1])}) and lowest in {lo[0]} ({f.pct(lo[1])}), against "
          f"{f.pct(nat)} nationwide. It rose over the year in {rising} of the {len(changes)} regions.") + informal_text,
        [chart(f, "chart-unemployment-regions", t("Tasa de desocupación, %, sin desestacionalizar", "Unemployment rate, %, unadjusted"),
               lines, since="2018-01-01")],
        t("Compárense meses iguales de años distintos: las tasas regionales no están desestacionalizadas.",
          "Compare the same months of different years: regional rates are not seasonally adjusted."),
    )], bars=[table] + ([informal_table] if informal_table is not None else []))


def informality_by_region(d: Data, f: F):
    """(bar table, sentence) for the informal employment rate by region, or (None, "")."""
    from chilelatido.ine import ENE_REGION_SHEETS

    t = f.t
    frame = d.ene("informality_regions")
    if frame is None:
        return None, ""
    when = frame.index.max()
    now = frame.loc[[when]].set_index("region")["informality_rate"]
    before_when = when - pd.DateOffset(months=12)
    before = frame.loc[[before_when]].set_index("region")["informality_rate"] if before_when in frame.index else pd.Series(dtype=float)
    items = []
    for code, (key, name) in zip(ENE_REGION_SHEETS, REGIONS):
        value = float(now.get(code, float("nan")))
        change = value - float(before.get(code, float("nan")))
        items.append((name, value, f"{f.pp(change)} {t('en un año', 'in a year')}", code == "RM"))
    valid = [(name, v) for name, v, *_ in items if _ok(v)]
    if len(valid) < 10:
        return None, ""
    hi, lo = max(valid, key=lambda x: x[1]), min(valid, key=lambda x: x[1])
    period = f.rolling_quarter(when)
    table = bar_table(f, t(f"Tasa de ocupación informal por región, {period}, %", f"Informal employment rate by region, {period}, %"),
                      items, signed=False, fmt=lambda v: f.pct(v),
                      head=[t("Región", "Region"), t("Tasa", "Rate"), t("Frente a un año antes", "Against a year earlier")],
                      note=t("Ocupados informales sobre el total de ocupados de cada región (ENE del INE, trimestres móviles). En azul, "
                             "la Región Metropolitana.",
                             "Informal over all employed in each region (INE's ENE, rolling quarters). In blue, the Metropolitan "
                             "Region."))
    text = t(f" La informalidad fue más alta en {hi[0]} ({f.pct(hi[1])}) y más baja en {lo[0]} ({f.pct(lo[1])}).",
             f" Informality was highest in {hi[0]} ({f.pct(hi[1])}) and lowest in {lo[0]} ({f.pct(lo[1])}).")
    return table, text


def house_price_panel(d: Data, f: F) -> Panel | None:
    """House prices against wages: the Banco Central's house price index (IPV) over INE's nominal wage
    index (IR, quarterly average), 2019 = 100, in the spirit of Econvitals' house prices to income."""
    t = f.t
    ipv, wages = d("ipv"), d("wages_ir")
    if ipv is None or wages is None:
        return None
    w = wages.copy()
    w.index = w.index.to_period("Q").to_timestamp()
    w = w.groupby(level=0).mean()
    p = ipv.copy()
    p.index = p.index.to_period("Q").to_timestamp()
    ratio = (p / w).dropna()
    base = ratio[ratio.index.year == 2019]
    if ratio.empty or base.empty:
        return None
    index = ratio / base.mean() * 100
    when, value = last(index)
    return Panel(
        t("Vivienda frente a salarios", "Homes against wages"),
        t(f"En el {f.period(when, 'QUARTERLY')}, el precio de la vivienda en relación con los salarios estaba en {f.num(value, 0)} "
          f"(2019 = 100): {'más' if value > 100 else 'menos'} caro que en 2019 medido en salarios.",
          f"In {f.period(when, 'QUARTERLY')}, house prices relative to wages stood at {f.num(value, 0)} (2019 = 100): "
          f"{'more' if value > 100 else 'less'} expensive than in 2019 measured in wages."),
        [chart(f, "chart-house-wages", t("Precio de la vivienda sobre salarios, índice 2019 = 100",
                                         "House prices over wages, index 2019 = 100"),
               [(t("Vivienda / salarios", "Homes / wages"), index, 1)], since="2012-01-01", xfmt="quarter",
               frequency="QUARTERLY", unit="", decimals=0, refs=[{"name": "2019", "value": 100}])],
        t("Índice de precios de vivienda del Banco Central dividido por el índice de remuneraciones del INE (promedio del "
          "trimestre). Mide cuántos meses de salario cuesta una vivienda tipo, no el costo del crédito.",
          "The Banco Central's house price index over INE's wage index (quarterly average). It measures how many months of "
          "pay a typical home costs, not the cost of a mortgage."),
    )
