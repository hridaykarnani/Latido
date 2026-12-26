"""Panels for the house trackers (chilelatido.site.trackers) on the Actividad and Empleo pages."""

from __future__ import annotations

import pandas as pd

from chilelatido.site.charts import chart, level_change, year_change
from chilelatido.site.data import Data
from chilelatido.site.fmt import F, _ok, last
from chilelatido.site.home import Panel
from chilelatido.site.sections import Section, bar_table
from chilelatido.site.trackers import (CONTRIBUTIONS, beveridge, gdp_tracker, imacec_contributions,
                                       job_ads_per_unemployed)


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
                      note=t("Contribuciones publicadas por el Banco Central. Suman la variación en 12 meses del Imacec.",
                             "Contributions published by the Banco Central. They add up to the IMACEC's 12-month change."))
    history = imacec_stack(d, f)
    return Section("sectores", t("Por sector", "By sector"), t(
        "Qué actividades empujan y cuáles frenan el Imacec.", "Which activities push the IMACEC up and which hold it back."), [Panel(
        t("Aportes al crecimiento", "Contributions to growth"),
        t(f"El Imacec varió {f.pct(total, 1, signed=True)} en 12 meses en {month}: {' y '.join(parts_es)}.",
          f"The IMACEC changed {f.pct(total, 1, signed=True)} over 12 months in {month}: {' and '.join(parts_en)}."),
        [chart(f, "chart-imacec-sectors", t("Variación del Imacec en 12 meses y aporte de cada sector, puntos porcentuales",
                                            "IMACEC's 12-month change and each sector's contribution, percentage points"),
               history, since="2023-01-01", start="2014-01-01", unit=" pp", decimals=1, signed=True,
               fmt=lambda v: f.pp(v), refs=[{"name": "", "value": 0}])],
        t("Las barras apiladas suman la variación del Imacec (la línea). En gris, el resto de bienes y los impuestos "
          "sobre los productos, juntos. La tabla los muestra por separado.",
          "The stacked bars add up to the IMACEC's change (the line). In gray, other goods and taxes on products "
          "together. The table shows them separately."),
    )], bars=[table])


def imacec_stack(d: Data, f: F) -> list[tuple]:
    """The IMACEC's 12-month change as stacked sector contributions: mining, manufacturing, commerce and services in
    the four colors, other goods and taxes on products together in gray, and the change itself as the total."""
    t = f.t
    names = {key: (es, en) for key, es, en in CONTRIBUTIONS}
    colored = ["imacec_contrib_mining", "imacec_contrib_industry", "imacec_contrib_commerce", "imacec_contrib_services"]
    parts = [(t(*names[key]), d(key), slot, "stack") for slot, key in enumerate(colored, start=1)]
    rest = [d("imacec_contrib_other_goods"), d("imacec_contrib_taxes")]
    other = pd.concat(rest, axis=1).sum(axis=1, min_count=2) if all(s is not None for s in rest) else None
    parts.append((t("Resto de bienes e impuestos", "Other goods and taxes"), other, 0, "stack"))
    parts.append((t("Imacec", "IMACEC"), d("imacec_contrib_total"), 0, "total"))
    return parts


def tracker_section(d: Data, f: F) -> Section | None:
    """Seguimiento del PIB: the quarter's GDP from the IMACEC. (The next-IMACEC estimate, chilelatido.site.nowcast,
    is kept off the site until it improves: research/imacec_nowcast.)"""
    t = f.t
    gdp = gdp_tracker_panel(d, f)
    if gdp is None:
        return None
    return Section("seguimiento", t("Seguimiento del PIB", "GDP tracker"), t(
        "Qué dice el Imacec sobre el PIB del trimestre antes de que se publique.",
        "What the IMACEC says about the quarter's GDP before it comes out."), [gdp])


def gdp_tracker_panel(d: Data, f: F) -> Panel | None:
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
    note = t("Promedio trimestral del Imacec desestacionalizado del Banco Central. Los meses aún no publicados se mantienen "
             "en el último nivel conocido (un arrastre, no un pronóstico). "
             + (f"En los últimos 12 trimestres, la diferencia promedio con el PIB oficial fue de {f.num(gap, 1)} puntos "
                "anualizados." if _ok(gap) else ""),
             "Quarterly average of the Banco Central's seasonally adjusted IMACEC. Months not yet published are held at the "
             "latest level (a carry-over, not a forecast). "
             + (f"Over the last 12 quarters, the average gap with official GDP was {f.num(gap, 1)} annualized points."
                if _ok(gap) else ""))
    return Panel(
        t(f"PIB del {quarter}", f"GDP in {quarter}"), reading,
        [chart(f, "chart-gdp-tracker", t("PIB desestacionalizado, variación trimestral anualizada, %",
                                         "Seasonally adjusted GDP, quarterly change at an annual rate, %"),
               lines, since="2022-01-01", xfmt="quarter", frequency="QUARTERLY", fmt=lambda v: f.pct(v, signed=True))],
        note)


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
        t("Una medida de holgura parecida a la razón entre vacantes y desocupados: el índice de avisos laborales "
          "de internet (promedio de 3 meses) dividido por los desocupados desestacionalizados (ocupados por tasa de "
          "desocupación). Más alto, mercado laboral más estrecho.",
          "A slack measure similar to the vacancies-to-unemployed ratio: the internet job-ads index (3-month "
          "average) over the seasonally adjusted number of unemployed (employed times the unemployment rate). Higher means a "
          "tighter labor market."),
    )


def beveridge_panel(d: Data, f: F) -> Panel | None:
    """The Beveridge curve: job ads per person in the labor force against the unemployment rate, month by month."""
    from chilelatido.site.charts import xy_chart

    t = f.t
    curve = beveridge(d)
    if curve is None or len(curve) < 36:
        return None
    when = curve.index[-1]
    u, v = curve["unemployment"].iloc[-1], curve["ads"].iloc[-1]
    ago = curve.loc[: when - pd.DateOffset(years=1)]
    u0, v0 = (ago["unemployment"].iloc[-1], ago["ads"].iloc[-1]) if len(ago) else (float("nan"), float("nan"))
    u2019 = curve.loc[curve.index.year == 2019, "unemployment"].mean()
    month = f.period(when, "MONTHLY")
    first_year = curve.index[0].year
    periods = [(t(f"{first_year}–2019", f"{first_year}–2019"), curve.index[0], "2019-12-31", 1),
               (t("2020–2021", "2020–2021"), "2020-01-01", "2021-12-31", 2),
               (t("Desde 2022", "Since 2022"), "2022-01-01", None, 3)]
    return Panel(
        t("La curva de Beveridge", "The Beveridge curve"),
        t(f"En {month}, la tasa de desocupación era {f.pct(u, 1)} y los avisos laborales por persona en la fuerza de trabajo "
          f"estaban en {f.num(v, 0)} (2019 = 100). Un año antes eran {f.pct(u0, 1)} y {f.num(v0, 0)}. En 2019, con avisos en "
          f"100, la desocupación promedió {f.pct(u2019, 1)}.",
          f"In {month}, the unemployment rate was {f.pct(u, 1)} and job ads per person in the labor force stood at "
          f"{f.num(v, 0)} (2019 = 100). A year earlier they were {f.pct(u0, 1)} and {f.num(v0, 0)}. In 2019, with ads at 100, "
          f"unemployment averaged {f.pct(u2019, 1)}."),
        [xy_chart(f, "chart-beveridge", t("Avisos laborales por persona en la fuerza de trabajo (2019 = 100) frente a la tasa "
                                          "de desocupación", "Job ads per person in the labor force (2019 = 100) against the "
                                          "unemployment rate"),
                  curve["unemployment"], curve["ads"], periods,
                  x_label=t("Tasa de desocupación", "Unemployment rate"),
                  y_label=t("Avisos por persona en la fuerza de trabajo", "Job ads per person in the labor force"))],
        t("Cada punto es un mes: la tasa de desocupación desestacionalizada del INE (eje horizontal) y el índice de avisos "
          "laborales de internet del Banco Central (promedio de 3 meses) por persona en la fuerza de trabajo (eje vertical). "
          "Moverse hacia abajo y a la derecha es un mercado laboral más holgado. Un desplazamiento de la curva sugiere "
          "cambios en cómo se encuentran empresas y trabajadores.",
          "Each point is a month: INE's seasonally adjusted unemployment rate (horizontal axis) and the Banco Central's "
          "internet job-ads index (3-month average) per person in the labor force (vertical axis). Moving down and to the "
          "right is a looser labor market. A shift of the whole curve suggests changes in how firms and workers find each "
          "other."),
    )


REGION_KEYS = [  # registry key, name (north to south)
    ("unemp_r15", "Arica y Parinacota"), ("unemp_r01", "Tarapacá"), ("unemp_r02", "Antofagasta"), ("unemp_r03", "Atacama"),
    ("unemp_r04", "Coquimbo"), ("unemp_r05", "Valparaíso"), ("unemp_r13", "Metropolitana"), ("unemp_r06", "O'Higgins"),
    ("unemp_r07", "Maule"), ("unemp_r16", "Ñuble"), ("unemp_r08", "Biobío"), ("unemp_r09", "La Araucanía"),
    ("unemp_r14", "Los Ríos"), ("unemp_r10", "Los Lagos"), ("unemp_r11", "Aysén"), ("unemp_r12", "Magallanes"),
]


def region_name(code: str, lang: str = "es") -> str:
    """A region's name in a sentence: the Metropolitan Region in full, the others by name."""
    from chilelatido.site.regions import NAMES

    if code == "13":
        return "la Región Metropolitana" if lang == "es" else "the Metropolitan Region"
    return NAMES[code]


def regional_employment(d: Data) -> tuple[pd.Timestamp | None, dict[str, tuple[float, float]]]:
    """(latest moving quarter, {region code: (employed persons' change against a year earlier, %, thousands employed)})
    from INE's ENE by region, unadjusted moving quarters, or (None, {})."""
    from chilelatido.site.regions import REGIONS

    series = {code: d(f"employed_r{code}") for code, _ in REGIONS}
    present = {code: s.dropna().sort_index() for code, s in series.items() if s is not None and len(s.dropna()) > 13}
    if len(present) < 12:
        return None, {}
    when = max(s.index[-1] for s in present.values())
    rows = {}
    for code, s in present.items():
        before = s.get(when - pd.DateOffset(months=12))
        if when in s.index and before is not None and before > 0:
            rows[code] = (float(s[when] / before * 100 - 100), float(s[when]))
    return when, rows


def informality_rates(d: Data) -> tuple[pd.Series | None, dict[str, pd.Series]]:
    """(national informal employment rate, {region code: its rate}) from INE's ENE tables, moving quarters."""
    from chilelatido.ine import ENE_REGION_SHEETS
    from chilelatido.site.regions import REGIONS

    national = d.ene("informality")
    national = national["informality_rate"].dropna() if national is not None and "informality_rate" in national else None
    frame = d.ene("informality_regions")
    regions = {}
    if frame is not None:
        for (code, _), sheet in zip(REGIONS, ENE_REGION_SHEETS):
            rate = frame.loc[frame["region"] == sheet, "informality_rate"].dropna()
            if not rate.empty:
                regions[code] = rate.sort_index()
    return national, regions


def regions_section(d: Data, f: F) -> Section | None:
    """Unemployment, employment and informality by region (INE's ENE, unadjusted moving quarters): the regions the
    reader picks against the national figure, and the sixteen regions in bar tables."""
    from chilelatido.site.charts import Switch
    from chilelatido.site.regions import REGIONS, region_chart, region_picker

    t = f.t
    rates = {key: d(key) for key, _ in REGION_KEYS}
    present = {k: s for k, s in rates.items() if s is not None and len(s) > 13}
    if len(present) < 10:
        return None
    when = max(s.index[-1] for s in present.values())
    period = f.rolling_quarter(when)
    items, changes = [], {}
    for key, name in REGION_KEYS:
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
                      note=t("Encuesta Nacional de Empleo del INE, trimestres móviles sin desestacionalizar. Las cifras regionales "
                             "tienen más error muestral que la nacional. En azul, la Región Metropolitana.",
                             "INE's employment survey, unadjusted rolling quarters. Regional figures carry more sampling error "
                             "than the national one. In blue, the Metropolitan Region."))

    # Employment: the number of people employed against a year earlier.
    jobs_when, jobs = regional_employment(d)
    jobs_table, jobs_es, jobs_en = None, "", ""
    if jobs_when is not None and len(jobs) >= 12:
        jobs_period = f.rolling_quarter(jobs_when)
        jobs_items = []
        for code, name in REGIONS:
            change, level = jobs.get(code, (float("nan"), float("nan")))
            detail = t(f"{f.num(level, 0)} mil ocupados", f"{f.num(level, 0)} thousand employed") if _ok(level) else ""
            jobs_items.append((name, change, detail, code == "13"))
        jobs_table = bar_table(
            f, t(f"Ocupados por región, {jobs_period}, variación en 12 meses, %",
                 f"Employed persons by region, {jobs_period}, 12-month change, %"), jobs_items,
            head=[t("Región", "Region"), t("Variación", "Change"), t("Ocupados", "Employed")],
            note=t("Encuesta Nacional de Empleo del INE, trimestres móviles: cada uno frente al mismo de un año antes. Con "
                   "muestras más chicas, el cambio en un año de las regiones pequeñas puede deberse en parte al error "
                   "muestral. En azul, la Región Metropolitana.",
                   "INE's employment survey, moving quarters: each against the same one a year earlier. With smaller "
                   "samples, a small region's change over a year can be partly sampling error. In blue, the Metropolitan "
                   "Region."))
        grew = sum(1 for change, _ in jobs.values() if round(change, 1) > 0)
        x_es, x_en = extremes(f, {code: (v[0],) for code, v in jobs.items()}, region_name, 0)
        jobs_es = (f" Frente a un año antes, el número de ocupados creció en {grew} de las {len(jobs)} regiones: {x_es}.")
        jobs_en = (f" Against a year earlier, the number of people employed grew in {grew} of the {len(jobs)} regions: "
                   f"{x_en}.")
        employed = d("employed_nsa")
        total = float(employed.get(jobs_when, float("nan"))) if employed is not None else float("nan")
        if "13" in jobs and _ok(total) and total > 0:
            change, level = jobs["13"]
            people = abs(level - level / (1 + change / 100))
            share = f.pct(level / total * 100, 0)
            if round(change, 1) == 0:
                rm_es, rm_en = "no varió", "was unchanged"
            elif change > 0:
                rm_es = f"creció {f.pct(change, 1)} ({f.num(people, 0)} mil personas más)"
                rm_en = f"grew {f.pct(change, 1)} ({f.num(people, 0)} thousand more people)"
            else:
                rm_es = f"cayó {f.pct(-change, 1)} ({f.num(people, 0)} mil personas menos)"
                rm_en = f"fell {f.pct(-change, 1)} ({f.num(people, 0)} thousand fewer people)"
            jobs_es += f" En la Región Metropolitana, con {share} de los ocupados del país, el empleo {rm_es}."
            jobs_en += f" In the Metropolitan Region, with {share} of the country's employed, employment {rm_en}."

    informal_table, informal_text = informality_by_region(d, f)
    national_informal, informal = informality_rates(d)

    # The charts: the regions the reader picks against the national figure, in three views. They open on the last five
    # years: five unadjusted monthly lines over ten years are a tangle of seasonal swings. The range bar reaches 2010.
    gray = t("Nacional", "National")
    recent = dict(since="2022-01-01", view_years=4)
    views = [region_chart(f, d, "chart-unemployment-regions",
                          t("Tasa de desocupación, %, sin desestacionalizar", "Unemployment rate, %, unadjusted"),
                          (gray, national), {code: d(f"unemp_r{code}") for code, _ in REGIONS}, **recent)]
    labels = [t("Desocupación", "Unemployment")]
    if jobs:
        views.append(region_chart(
            f, d, "chart-employment-regions", t("Ocupados, variación en 12 meses, %", "Employed persons, 12-month change, %"),
            (gray, year_change(d("employed_nsa"), "MONTHLY")),
            {code: year_change(d(f"employed_r{code}"), "MONTHLY") for code, _ in REGIONS},
            signed=True, refs=[{"name": "", "value": 0}], **recent))
        labels.append(t("Empleo", "Employment"))
    if informal:
        views.append(region_chart(f, d, "chart-informality-regions",
                                  t("Tasa de ocupación informal, %", "Informal employment rate, %"),
                                  (gray, national_informal), informal, **recent))
        labels.append(t("Informalidad", "Informality"))
    switch = Switch(views, labels, 0)
    picker = region_picker(f, d, switch.key)
    return Section("regiones", t("Regiones", "Regions"), t(
        "La desocupación no es igual en todo el país. Elija hasta cuatro regiones para compararlas entre ellas y con el "
        "total.",
        "Unemployment is not the same across the country. Pick up to four regions to compare them with each other and "
        "with the whole."), [Panel(
        t("Desocupación, empleo e informalidad por región", "Unemployment, employment and informality by region"),
        t(f"En {period}, la desocupación fue más alta en {hi[0]} ({f.pct(hi[1])}) y más baja en {lo[0]} ({f.pct(lo[1])}), "
          f"frente a {f.pct(nat)} en el país. Subió en un año en {rising} de las {len(changes)} regiones.",
          f"In {period}, unemployment was highest in {hi[0]} ({f.pct(hi[1])}) and lowest in {lo[0]} ({f.pct(lo[1])}), against "
          f"{f.pct(nat)} nationwide. It rose over the year in {rising} of the {len(changes)} regions.")
        + t(jobs_es, jobs_en) + informal_text,
        [picker, switch],
        t("En gris, el total del país. Compárense meses iguales de años distintos: las cifras regionales no están "
          "desestacionalizadas. Las regiones elegidas valen también para los gráficos de Actividad y quedan guardadas en "
          "este navegador.",
          "In gray, the whole country. Compare the same months of different years: regional figures are not seasonally "
          "adjusted. The regions you pick also apply to the charts on Actividad and stay saved in this browser."),
    )], bars=[table] + ([jobs_table] if jobs_table is not None else [])
        + ([informal_table] if informal_table is not None else []))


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
    for code, (key, name) in zip(ENE_REGION_SHEETS, REGION_KEYS):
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


def homes_to_wages(d: Data) -> pd.Series | None:
    """The Banco Central's house price index (IPV) over INE's nominal wage index (IR, quarterly average), 2019 = 100."""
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
    return ratio / base.mean() * 100


def house_price_panel(d: Data, f: F) -> Panel | None:
    """House prices against wages: the Banco Central's house price index (IPV) over INE's nominal wage
    index (IR, quarterly average), 2019 = 100, in the spirit of Econvitals' house prices to income."""
    t = f.t
    index = homes_to_wages(d)
    if index is None:
        return None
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


def home_sales_panel(d: Data, f: F) -> Panel | None:
    """Home sales recorded by the tax service (SII), as the Banco Central publishes them: a quarterly index whose 2008
    average is 100 (not a count of sales)."""
    t = f.t
    sales = d("home_sales")
    if sales is None or len(sales) < 9:
        return None
    average = sales.rolling(4, min_periods=4).mean().dropna()
    change = (sales / sales.shift(4) - 1) * 100
    when, value = sales.index[-1], float(sales.iloc[-1])
    c = float(change.iloc[-1])
    yearly = (float(average.iloc[-1]) / float(average.iloc[-5]) - 1) * 100 if len(average) > 4 else float("nan")
    return Panel(
        t("Compraventas de viviendas", "Home sales"),
        t(f"En el {f.period(when, 'QUARTERLY')}, el índice de compraventas de viviendas registradas por el SII fue "
          f"{f.num(value, 1)} (2008 = 100), {f.pct(c, 1, signed=True)} respecto del mismo trimestre de un año antes. En los "
          f"últimos cuatro trimestres, las compraventas variaron {f.pct(yearly, 1, signed=True)} frente a los cuatro "
          f"anteriores.",
          f"In {f.period(when, 'QUARTERLY')}, the index of home sales recorded by the tax service (SII) stood at "
          f"{f.num(value, 1)} (2008 = 100), {f.pct(c, 1, signed=True)} against the same quarter a year earlier. Over the "
          f"last four quarters, sales changed {f.pct(yearly, 1, signed=True)} from the four before."),
        [level_change(
            f,
            chart(f, "chart-home-sales", t("Índice de compraventas, promedio de cuatro trimestres (2008 = 100)",
                                           "Home sales index, four-quarter average (2008 = 100)"),
                  [(t("Compraventas de viviendas", "Home sales"), average, 1)], since="2012-01-01", xfmt="quarter",
                  frequency="QUARTERLY", unit="", decimals=1, rows=12),
            chart(f, "chart-home-sales-change", t("Compraventas, últimos cuatro trimestres frente a los cuatro anteriores, %",
                                                  "Home sales, last four quarters against the four before, %"),
                  [(t("Compraventas de viviendas", "Home sales"), year_change(average, "QUARTERLY"), 1)], since="2012-01-01",
                  xfmt="quarter", frequency="QUARTERLY", rows=12, signed=True))],
        t("Indicador de ventas efectivas de viviendas del Banco Central: compraventas de casas y departamentos, nuevos y "
          "usados, registradas por el Servicio de Impuestos Internos, como índice (promedio de 2008 = 100). Se publica con "
          "varios meses de rezago.",
          "The Banco Central's indicator of effective home sales: purchases of houses and apartments, new and used, "
          "recorded by the tax service (SII), as an index (2008 average = 100). It comes out several months after each "
          "quarter."),
    )


PERMIT_AREAS = [  # registry key, name (es, en), color slot
    ("permits_area_housing", ("Vivienda", "Housing"), 1),
    ("permits_area_industry", ("Industria, comercio y finanzas", "Industry, commerce and finance"), 2),
    ("permits_area_services", ("Servicios", "Services"), 3),
]


def twelve_month_sum(s: pd.Series | None) -> pd.Series:
    """Rolling 12-month sums of a monthly flow, only where all 12 months are present."""
    if s is None or s.empty:
        return pd.Series(dtype=float)
    s = s.sort_index().asfreq("MS")
    return s.rolling(12, min_periods=12).sum().dropna()


def year_to_date(s: pd.Series | None, when: pd.Timestamp) -> tuple[float, float] | None:
    """Sums from January to ``when``'s month this year and over the same months a year earlier (None if any is missing)."""
    if s is None:
        return None
    this = s[(s.index.year == when.year) & (s.index.month <= when.month)]
    before = s[(s.index.year == when.year - 1) & (s.index.month <= when.month)]
    if len(this) != when.month or len(before) != when.month:
        return None
    return float(this.sum()), float(before.sum())


def permits_row(d: Data, f: F):
    """The Actividad table's row: dwellings authorized in new works so far this year against the same months a year
    earlier, with INE's release date."""
    from chilelatido.site.home import Row

    raw = d("permits_dwellings")
    if raw is None or raw.empty:
        return None
    when = raw.index[-1]
    ytd = year_to_date(raw, when)
    if ytd is None:
        return None
    t = f.t
    return Row(t("Viviendas autorizadas en obras nuevas, en lo que va del año", "Dwellings authorized in new works, year to date"),
               f.pct((ytd[0] / ytd[1] - 1) * 100, signed=True), f.period(when, "MONTHLY"),
               t(f"{f.num(ytd[0] / 1000, 1)} mil, vs. los mismos meses de un año antes",
                 f"{f.num(ytd[0] / 1000, 1)} thousand, vs the same months a year earlier"),
               t("permisos de edificación, INE", "building permits, INE"), d.released(f, "permits_dwellings", when))


def permits_panel(d: Data, f: F) -> Panel | None:
    """Building permits (INE): dwellings and floor area authorized in new works, year to date and as 12-month sums."""
    t = f.t
    raw = d("permits_dwellings")
    dwellings = twelve_month_sum(raw)
    if len(dwellings) < 24:
        return None
    when, now = dwellings.index[-1], float(dwellings.iloc[-1])
    ytd = year_to_date(raw, when)
    if ytd is None:
        return None
    month = f.month_name(when)
    if when.month == 1:
        span_es, span_en = f"enero de {when.year}", f"January {when.year}"
        prev_es, prev_en = f"de enero de {when.year - 1}", f"January {when.year - 1}"
    else:
        span_es, span_en = f"enero–{month} de {when.year}", f"January–{month} {when.year}"
        prev_es, prev_en = f"del mismo período de {when.year - 1}", f"the same months of {when.year - 1}"
    change = (ytd[0] / ytd[1] - 1) * 100
    before = dwellings[(dwellings.index.month == 12) & (dwellings.index.year >= 2015) & (dwellings.index.year <= 2019)]
    avg_es = avg_en = ""
    if len(before) == 5:
        avg = float(before.mean())
        avg_es = f", frente a un promedio de {f.num(avg / 1000, 0)} mil al año entre 2015 y 2019"
        avg_en = f", against an average of {f.num(avg / 1000, 0)} thousand a year from 2015 to 2019"
    area = year_to_date(d("permits_area_total"), when)
    area_es = area_en = ""
    if area is not None:
        a_change = (area[0] / area[1] - 1) * 100
        area_es = (f" La superficie autorizada en obras nuevas (vivienda y otros destinos) sumó {f.num(area[0] / 1e6, 1)} "
                   f"millones de m², {f.pct(a_change, 1, signed=True)}.")
        area_en = (f" Floor area authorized in new works (housing and other uses) came to {f.num(area[0] / 1e6, 1)} "
                   f"million m², {f.pct(a_change, 1, signed=True)}.")
    reading_es = (f"En {span_es} se autorizaron {f.num(ytd[0] / 1000, 1)} mil viviendas en obras nuevas, "
                  f"{f.pct(change, 1, signed=True)} respecto {prev_es}. En los últimos 12 meses fueron "
                  f"{f.num(now / 1000, 1)} mil{avg_es}.{area_es}")
    reading_en = (f"In {span_en}, {f.num(ytd[0] / 1000, 1)} thousand dwellings were authorized in new works, "
                  f"{f.pct(change, 1, signed=True)} from {prev_en}. Over the last 12 months there were "
                  f"{f.num(now / 1000, 1)} thousand{avg_en}.{area_en}")
    areas = [(t(*names), twelve_month_sum(d(key)) / 1e6, slot) for key, names, slot in PERMIT_AREAS]
    areas = [a for a in areas if not a[1].empty]
    dwelling_name = t("Viviendas autorizadas", "Dwellings authorized")
    charts = [level_change(
        f,
        chart(f, "chart-permits-dwellings", t("Viviendas autorizadas en obras nuevas, suma de 12 meses (miles)",
                                              "Dwellings authorized in new works, 12-month sum (thousands)"),
              [(dwelling_name, dwellings / 1000, 1)], since="2010-01-01", unit="", decimals=1, rows=24),
        chart(f, "chart-permits-dwellings-change", t("Viviendas autorizadas, suma de 12 meses frente a la de un año antes, %",
                                                     "Dwellings authorized, 12-month sum against a year earlier, %"),
              [(dwelling_name, year_change(dwellings, "MONTHLY"), 1)], since="2010-01-01", rows=24, signed=True))]
    if areas:
        charts.append(level_change(
            f,
            chart(f, "chart-permits-area", t("Superficie autorizada en obras nuevas por destino, suma de 12 meses (millones de "
                                             "m²)", "Floor area authorized in new works by use, 12-month sum (million m²)"),
                  areas, since="2010-01-01", unit="", decimals=2, rows=24),
            chart(f, "chart-permits-area-change", t("Superficie autorizada por destino, suma de 12 meses frente a la de un año "
                                                    "antes, %", "Floor area authorized by use, 12-month sum against a year "
                                                    "earlier, %"),
                  [(name, year_change(area, "MONTHLY"), slot) for name, area, slot in areas], since="2010-01-01", rows=24,
                  signed=True)))
    return Panel(
        t("Permisos de edificación", "Building permits"),
        t(reading_es, reading_en),
        charts,
        t("Permisos de edificación que otorgan las direcciones de obras municipales, compilados por el INE: obras nuevas, "
          "sin ampliaciones (la superficie que destaca el boletín del INE las incluye), total país. Un permiso no es un "
          "inicio de obra: muchas parten meses después y algunas nunca. Sumas de 12 meses, porque las cifras mensuales son "
          "estacionales y saltan con permisos grandes.",
          "Building permits granted by the municipal works offices, compiled by INE: new works, without extensions (the "
          "floor area INE's bulletin leads with includes them), nationwide. A permit is not a construction start: many "
          "begin months later and some never do. 12-month sums, because the monthly figures are seasonal and jump with "
          "large permits."),
    )


GDP_REGIONS = [  # Banco Central region code, name (north to south)
    ("15", "Arica y Parinacota"), ("01", "Tarapacá"), ("02", "Antofagasta"), ("03", "Atacama"), ("04", "Coquimbo"),
    ("05", "Valparaíso"), ("13", "Metropolitana"), ("06", "O'Higgins"), ("07", "Maule"), ("16", "Ñuble"),
    ("08", "Biobío"), ("09", "La Araucanía"), ("14", "Los Ríos"), ("10", "Los Lagos"), ("11", "Aysén"), ("12", "Magallanes"),
]


def four_quarter_growth(s: pd.Series | None) -> pd.Series:
    """Growth of the last four quarters against the four before, %, for an unadjusted quarterly volume."""
    if s is None or len(s) < 8:
        return pd.Series(dtype=float)
    s = s.sort_index().asfreq("QS")
    summed = s.rolling(4).sum()
    return (summed / summed.shift(4) * 100 - 100).dropna()


def regional_shares(d: Data) -> tuple[int | None, dict[str, float]]:
    """(year, {region code: % of the regions' GDP at current prices}) for the latest year all regions have."""
    nominal = {code: d(f"gdp_nom_r{code}") for code, _ in GDP_REGIONS}
    if any(s is None or s.empty for s in nominal.values()):
        return None, {}
    year = min(s.index.max() for s in nominal.values())
    values = {code: float(s[year]) for code, s in nominal.items() if year in s.index}
    total = sum(values.values())
    if len(values) < len(GDP_REGIONS) or total <= 0:
        return None, {}
    return year.year, {code: v / total * 100 for code, v in values.items()}


def regional_gdp(d: Data):
    """(latest quarter, {code: (four-quarter growth, 12-month change of the quarter)}) or (None, {})."""
    volumes = {code: d(f"gdp_r{code}") for code, _ in GDP_REGIONS}
    present = {code: s.sort_index() for code, s in volumes.items() if s is not None and len(s) >= 8}
    if len(present) < 12:
        return None, {}
    when = max(s.index[-1] for s in present.values())
    rows = {}
    for code, s in present.items():
        growth = four_quarter_growth(s)
        before = s.get(when - pd.DateOffset(months=12))
        if when in growth.index and before is not None and before > 0:
            rows[code] = (float(growth[when]), float(s[when] / before * 100 - 100))
    return when, rows


def regional_consumption(d: Data, when) -> dict[str, float]:
    """{region code: household consumption's change in quarter `when` against the same quarter a year earlier, %},
    from the Banco Central's regional consumption of households and NPISH (chained volume, unadjusted)."""
    out = {}
    for code, _ in GDP_REGIONS:
        s = d(f"cons_r{code}")
        if s is None or when not in s.index:
            continue
        before = s.get(when - pd.DateOffset(months=12))
        if before is not None and before > 0:
            out[code] = float(s[when] / before * 100 - 100)
    return out


def regional_exports(d: Data, when) -> dict[str, tuple[float, float]]:
    """{region code: (goods exports' change in quarter ``when`` against the same quarter a year earlier, %, the last
    four quarters against the four before, %)}, from the Banco Central's regional accounts (chained volume)."""
    out = {}
    for code, _ in GDP_REGIONS:
        s = d(f"exports_r{code}")
        if s is None or when not in s.index:
            continue
        before = s.get(when - pd.DateOffset(months=12))
        four = four_quarter_growth(s)
        if before is not None and before > 0:
            out[code] = (float(s[when] / before * 100 - 100), float(four.get(when, float("nan"))))
    return out


def extremes(f: F, rows: dict, name, measure: int) -> tuple[str, str]:
    """Where growth was highest and lowest, in words, from {code: (four-quarter growth, quarter's 12-month change)}:
    the two largest falls and the largest rise when some regions fell and others grew."""
    ranked = sorted(((v[measure], code) for code, v in rows.items() if _ok(v[measure])))
    (low_v, low), (high_v, high) = ranked[0], ranked[-1]
    second_v, second = ranked[1]
    p = lambda v: f.pct(v, 1, True)  # noqa: E731
    if low_v < 0 < high_v:
        if second_v < 0:
            return (f"las mayores caídas fueron las de {name(low)} ({p(low_v)}) y {name(second)} ({p(second_v)}), y el "
                    f"mayor crecimiento, el de {name(high)} ({p(high_v)})",
                    f"the largest falls were in {name(low, 'en')} ({p(low_v)}) and {name(second, 'en')} ({p(second_v)}), "
                    f"and the largest rise in {name(high, 'en')} ({p(high_v)})")
        return (f"la mayor caída fue la de {name(low)} ({p(low_v)}) y el mayor crecimiento, el de {name(high)} ({p(high_v)})",
                f"the largest fall was in {name(low, 'en')} ({p(low_v)}) and the largest rise in {name(high, 'en')} "
                f"({p(high_v)})")
    if low_v >= 0:
        return (f"todas las regiones crecieron, más {name(high)} ({p(high_v)}) y menos {name(low)} ({p(low_v)})",
                f"every region grew, {name(high, 'en')} the most ({p(high_v)}) and {name(low, 'en')} the least "
                f"({p(low_v)})")
    return (f"todas las regiones cayeron, más {name(low)} ({p(low_v)}) y menos {name(high)} ({p(high_v)})",
            f"every region fell, {name(low, 'en')} the most ({p(low_v)}) and {name(high, 'en')} the least ({p(high_v)})")


def regional_gdp_section(d: Data, f: F) -> Section | None:
    """GDP growth by region (the Banco Central's quarterly regional accounts, unadjusted chained volumes): the latest
    quarter against the same quarter a year earlier first, as the Banco Central reports it, then the last four quarters
    against the four before, which smooths the quarter-to-quarter swings of mining regions."""
    t = f.t
    when, rows = regional_gdp(d)
    if when is None or len(rows) < 12:
        return None
    quarter = f.period(when, "QUARTERLY")
    year, shares = regional_shares(d)
    names = dict(GDP_REGIONS)

    def name(code: str, lang: str = "es") -> str:
        if code == "13":
            return "la Región Metropolitana" if lang == "es" else "the Metropolitan Region"
        return names[code]

    consumption = regional_consumption(d, when)
    items = []
    for code, region in GDP_REGIONS:
        spent = consumption.get(code, float("nan"))
        if code not in rows:
            items.append((region, float("nan"), "", code == "13", spent))
            continue
        four, yoy = rows[code]
        share = f" ({f.pct(shares[code], 1)})" if code in shares else ""
        items.append((region, yoy, f"{f.pct(four, 1, True)}{share}", code == "13", spent))

    def moved(value: float) -> tuple[str, str]:
        if round(value, 1) == 0:
            return "no varió", "was unchanged"
        size = f.pct(abs(value), 1)
        return (f"creció {size}", f"grew {size}") if value > 0 else (f"cayó {size}", f"fell {size}")

    regionalized = d("gdp_regionalized")
    total_es = total_en = ""
    if regionalized is not None and when in regionalized.index:
        before = regionalized.get(when - pd.DateOffset(months=12))
        if before is not None and before > 0:
            es, en = moved(float(regionalized[when] / before * 100 - 100))
            total_es, total_en = f" La suma de las regiones {es}.", f" The sum of the regions {en}."
    rm_es = rm_en = ""
    if "13" in rows and _ok(rows["13"][1]):
        weight_es = f", que pesa {f.pct(shares['13'], 0)} del PIB regional," if "13" in shares else ""
        weight_en = f", {f.pct(shares['13'], 0)} of regional GDP," if "13" in shares else ""
        es, en = moved(rows["13"][1])
        rm_es, rm_en = f" La Región Metropolitana{weight_es} {es}.", f" The Metropolitan Region{weight_en} {en}."
    q_es, q_en = extremes(f, rows, name, 1)
    y_es, y_en = extremes(f, rows, name, 0)
    spent_es = spent_en = ""
    if len(consumption) >= 12:
        grew = sum(v > 0 for v in consumption.values())
        n_es, n_en = f"{grew} de las {len(consumption)}", f"{grew} of the {len(consumption)}"
        spent_es, spent_en = (f" El consumo de los hogares creció en {n_es} regiones.",
                              f" Household consumption grew in {n_en} regions.")
        falls = sorted((v[1], code) for code, v in rows.items() if _ok(v[1]) and v[1] < 0 and code in consumption)[:2]
        if len(falls) == 2:
            (_, a), (_, b) = falls
            p = lambda v: f.pct(v, 1, True)  # noqa: E731
            spent_es += (f" Donde más cayó el PIB, en {name(a)} y {name(b)}, el consumo de los hogares varió "
                         f"{p(consumption[a])} y {p(consumption[b])}, respectivamente.")
            spent_en += (f" Where GDP fell most, in {name(a, 'en')} and {name(b, 'en')}, household consumption changed "
                         f"{p(consumption[a])} and {p(consumption[b])} respectively.")
    reading = t(
        f"En el {quarter}, frente al mismo trimestre de un año antes, {q_es}." + total_es + rm_es
        + f" En los cuatro trimestres hasta el {quarter}, frente a los cuatro anteriores, {y_es}." + spent_es,
        f"In {quarter}, against the same quarter a year earlier, {q_en}." + total_en + rm_en
        + f" Over the four quarters to {quarter}, against the four before, {y_en}." + spent_en)
    head = [t("Región", "Region"), t("PIB", "GDP"), t("PIB en cuatro trimestres (peso)", "GDP over four quarters (share)")]
    share_note_es = (f" Peso: PIB a precios corrientes de {year} sobre la suma de las regiones." if year else "")
    share_note_en = (f" Share: {year} GDP at current prices over the sum of the regions." if year else "")
    title_es, title_en = (f"PIB y consumo de los hogares por región, {quarter} frente al mismo trimestre de un año antes, %",
                          f"GDP and household consumption by region, {quarter} against the same quarter a year earlier, %")
    if not consumption:
        title_es, title_en = (f"PIB por región, {quarter} frente al mismo trimestre de un año antes, %",
                              f"GDP by region, {quarter} against the same quarter a year earlier, %")
    table = bar_table(f, t(title_es, title_en), items, head=head,
                      second_head=t("Consumo de los hogares", "Household consumption") if consumption else "",
                      legend=(t("PIB", "GDP"), t("Consumo", "Consumption")) if consumption else None,
                      note=t("Banco Central de Chile, cuentas nacionales regionales trimestrales (volumen encadenado, "
                             "referencia 2018, sin desestacionalizar): el último trimestre frente al mismo de un año antes, "
                             "como lo informa el Banco Central, y el PIB de los últimos cuatro trimestres frente a los cuatro "
                             "anteriores. Consumo de los hogares: el de los hogares y las instituciones privadas sin fines de "
                             "lucro de cada región. Una parte del consumo nacional no se asigna a ninguna región."
                             f"{share_note_es} Barra: PIB, en azul la Región Metropolitana. Punto: consumo de los hogares.",
                             "Banco Central de Chile, quarterly regional accounts (chained volume, 2018 reference, "
                             "unadjusted): the latest quarter against the same one a year earlier, as the Banco Central reports "
                             "it, and GDP over the last four quarters against the four before. Household consumption: that of "
                             "households and nonprofit institutions serving them in each region. Part of national consumption "
                             f"is not assigned to any region.{share_note_en} Bar: GDP, the Metropolitan Region in blue. Dot: "
                             "household consumption."))
    # Goods exports by region (chained volume): the same quarter a year earlier, as the Banco Central reports it.
    exports = regional_exports(d, when)
    exports_table = None
    if len(exports) >= 12:
        fell = sum(1 for yoy, _ in exports.values() if round(yoy, 1) < 0)
        reading += t(f" Las exportaciones de bienes cayeron en {fell} de las {len(exports)} regiones.",
                     f" Goods exports fell in {fell} of the {len(exports)} regions.")
        # The largest exporter by volume over the last four quarters (Antofagasta, with copper).
        volumes = {code: float(d(f"exports_r{code}")[lambda x: (x.index > when - pd.DateOffset(months=12))
                                                     & (x.index <= when)].sum()) for code in exports}
        top = max(volumes, key=volumes.get)
        es, en = moved(exports[top][0])
        es = es.replace("creció", "crecieron").replace("cayó", "cayeron").replace("no varió", "no variaron")
        en = en.replace("was unchanged", "were unchanged")
        reading += t(f" En {name(top)}, la región que más exporta, {es}.",
                     f" In {name(top, 'en')}, the region that exports the most, they {en}.")
        exports_items = [(region, exports.get(code, (float("nan"), float("nan")))[0],
                          (f"{f.pct(exports[code][1], 1, True)}" if code in exports and _ok(exports[code][1]) else ""),
                          code == "13") for code, region in GDP_REGIONS]
        exports_table = bar_table(
            f, t(f"Exportaciones de bienes por región, {quarter} frente al mismo trimestre de un año antes, %",
                 f"Goods exports by region, {quarter} against the same quarter a year earlier, %"), exports_items,
            head=[t("Región", "Region"), t("Exportaciones", "Exports"), t("En cuatro trimestres", "Over four quarters")],
            note=t("Banco Central de Chile, cuentas nacionales regionales (volumen encadenado, referencia 2018, sin "
                   "desestacionalizar): el último trimestre frente al mismo de un año antes y los últimos cuatro trimestres "
                   "frente a los cuatro anteriores. Las exportaciones de cada región son los bienes producidos en ella. En "
                   "azul, la Región Metropolitana.",
                   "Banco Central de Chile, regional accounts (chained volume, 2018 reference, unadjusted): the latest "
                   "quarter against the same one a year earlier and the last four quarters against the four before. Each "
                   "region's exports are the goods produced there. In blue, the Metropolitan Region."))

    # The charts: the regions the reader picks against the sum of the regions, in gray.
    from chilelatido.site.charts import Switch
    from chilelatido.site.regions import region_chart, region_picker

    gray = t("Suma de las regiones", "Sum of the regions")
    quarterly = dict(xfmt="quarter", frequency="QUARTERLY", rows=8, fmt=lambda x: f.pct(x, 1, True), signed=True,
                     refs=[{"name": "", "value": 0}])
    # The quarter against a year earlier opens in 2022: the pandemic's swings (the Metropolitan Region's GDP fell 18.8%
    # in the second quarter of 2020 and rose 21.2% a year later) would flatten everything since. The range bar reaches
    # back to 2014.
    recent = dict(since="2022-01-01", view_years=4)
    yoy = lambda key: year_change(d(key), "QUARTERLY")  # noqa: E731
    views = [region_chart(f, d, "chart-gdp-regions", t("PIB, trimestre frente al mismo de un año antes, %",
                                                        "GDP, quarter against the same one a year earlier, %"),
                          (gray, yoy("gdp_regionalized")), {code: yoy(f"gdp_r{code}") for code, _ in GDP_REGIONS},
                          **recent, **quarterly),
             region_chart(f, d, "chart-gdp-regions-4q", t("PIB, últimos cuatro trimestres frente a los cuatro anteriores, %",
                                                           "GDP, last four quarters against the four before, %"),
                          (gray, four_quarter_growth(regionalized)),
                          {code: four_quarter_growth(d(f"gdp_r{code}")) for code, _ in GDP_REGIONS},
                          since="2015-01-01", **quarterly)]
    labels = [t("PIB", "GDP"), t("PIB en cuatro trimestres", "GDP over four quarters")]
    if consumption:
        views.append(region_chart(f, d, "chart-consumption-regions",
                                  t("Consumo de los hogares, trimestre frente al mismo de un año antes, %",
                                    "Household consumption, quarter against the same one a year earlier, %"),
                                  (gray, yoy("cons_regionalized")), {code: yoy(f"cons_r{code}") for code, _ in GDP_REGIONS},
                                  **recent, **quarterly))
        labels.append(t("Consumo", "Consumption"))
    if exports_table is not None:
        views.append(region_chart(f, d, "chart-exports-regions",
                                  t("Exportaciones de bienes, volumen, trimestre frente al mismo de un año antes, %",
                                    "Goods exports, volume, quarter against the same one a year earlier, %"),
                                  (gray, yoy("exports_regionalized")),
                                  {code: yoy(f"exports_r{code}") for code, _ in GDP_REGIONS}, **recent, **quarterly))
        labels.append(t("Exportaciones", "Exports"))
    switch = Switch(views, labels, 0)
    picker = region_picker(f, d, switch.key)
    return Section("regiones", t("Regiones", "Regions"), t(
        "El crecimiento no es igual en todo el país: el norte depende de la minería. Elija hasta cuatro regiones para "
        "compararlas entre ellas y con el total.",
        "Growth is not the same across the country: the north depends on mining. Pick up to four regions to compare them "
        "with each other and with the whole."), [Panel(
        t("PIB, consumo y exportaciones por región", "GDP, consumption and exports by region"), reading,
        [picker, switch],
        t("El Banco Central publica las cuentas regionales unos tres meses después de cada trimestre. En gris, la suma de "
          "las regiones, que excluye los impuestos sobre los productos y lo que no se asigna a una región. Los cuatro "
          "trimestres suavizan los vaivenes de la minería. Las regiones elegidas valen también para los gráficos de Empleo "
          "y quedan guardadas en este navegador.",
          "The Banco Central publishes the regional accounts about three months after each quarter. In gray, the sum of the "
          "regions, which leaves out taxes on products and what is not assigned to a region. Four quarters smooth out "
          "mining's swings. The regions you pick also apply to the charts on Empleo and stay saved in this browser."),
    )], bars=[table] + ([exports_table] if exports_table is not None else []))


def power_construction_panel(d: Data, f: F) -> Panel | None:
    """Electric power generation (Coordinador Eléctrico Nacional) and construction activity (CChC's IMACON), monthly,
    as 12-month changes: two activity signals from outside the IMACEC."""
    t = f.t
    power, imacon = d("power_generation"), d("imacon")
    lines, parts_es, parts_en = [], [], []
    for i, (s, label_es, label_en, es, en) in enumerate((
            (power, "Generación eléctrica", "Power generation", "la generación eléctrica", "power generation"),
            (imacon, "Construcción (Imacon)", "Construction (IMACON)", "la actividad de la construcción (Imacon)",
             "construction activity (IMACON)"))):
        if s is None or len(s) < 13:
            continue
        s = s.sort_index()
        yoy = (s / s.shift(12) * 100 - 100).dropna()
        when, value = yoy.index[-1], float(yoy.iloc[-1])
        lines.append((t(label_es, label_en), yoy, i + 1))
        parts_es.append((when, es, value))
        parts_en.append((when, en, value))
    if not lines:
        return None

    def sentence(parts, lang: str) -> str:
        months = {when for when, *_ in parts}
        if len(months) == 1:
            month = f.period(parts[0][0], "MONTHLY")
            items = [f"{name} {'varió' if lang == 'es' else 'changed'} {f.pct(v, 1, True)}" if k == 0 else f"{name} {f.pct(v, 1, True)}"
                     for k, (_, name, v) in enumerate(parts)]
            joined = f" {'y' if lang == 'es' else 'and'} ".join(items)
            return (f"En {month}, {joined}, frente al mismo mes del año anterior." if lang == "es"
                    else f"In {month}, {joined}, against the same month a year earlier.")
        items = [(f"{name} varió {f.pct(v, 1, True)} en 12 meses en {f.period(w, 'MONTHLY')}" if lang == "es"
                  else f"{name} changed {f.pct(v, 1, True)} over 12 months in {f.period(w, 'MONTHLY')}") for w, name, v in parts]
        text = f" {'y' if lang == 'es' else 'and'} ".join(items)
        return text[:1].upper() + text[1:] + "."

    reading = t(sentence(parts_es, "es"), sentence(parts_en, "en"))
    return Panel(
        t("Electricidad y construcción", "Power and construction"), reading,
        [chart(f, "chart-power-construction", t("Variación en 12 meses, %", "12-month change, %"), lines,
               since="2019-01-01", fmt=lambda x: f.pct(x, 1, True), refs=[{"name": "", "value": 0}])],
        t("Generación eléctrica total del Coordinador Eléctrico Nacional e Índice mensual de actividad de la construcción "
          "(Imacon, base 2014) de la Cámara Chilena de la Construcción, ambos publicados en la BDE del Banco Central. Cada "
          "mes se compara con el mismo mes del año anterior.",
          "Total power generation from the Coordinador Eléctrico Nacional and the Cámara Chilena de la Construcción's monthly "
          "construction activity index (IMACON, 2014 base), both published in the Banco Central's BDE. Each month is "
          "compared with the same month a year earlier."),
    )


INVOICE_SECTORS = [  # registry key, Spanish, English
    ("invoices_commerce", "Comercio", "Trade"),
    ("invoices_manufacturing", "Industria manufacturera", "Manufacturing"),
    ("invoices_business_services", "Servicios empresariales", "Business services"),
    ("invoices_transport", "Transporte", "Transport"),
    ("invoices_rest", "Resto de actividades", "Other activities"),
]


def invoices_panel(d: Data, f: F):
    """The Banco Central's experimental purchases and sales recorded in electronic invoices (CVAE), nominal, as
    12-month changes: the total against CPI inflation, and each activity in a bar table. Returns (panel, table)."""
    from chilelatido.site.sections import bar_table

    t = f.t
    total = d("invoices_total")
    if total is None or len(total) < 25:
        return None, None
    total = total.sort_index()
    yoy = (total / total.shift(12) * 100 - 100).dropna()
    when, value = yoy.index[-1], float(yoy.iloc[-1])
    month = f.period(when, "MONTHLY")
    cpi = d("cpi_yoy")
    lines = [(t("Compraventas (nominal)", "Purchases and sales (nominal)"), yoy, 1)]
    cpi_es = cpi_en = ""
    if cpi is not None and when in cpi.index:
        lines.append((t("Inflación (IPC)", "Inflation (CPI)"), cpi[cpi.index <= when], 2))
        cpi_es = f", con una inflación de {f.pct(float(cpi[when]), 1)} en el mismo período"
        cpi_en = f", with inflation at {f.pct(float(cpi[when]), 1)} over the same period"
    items = []
    for key, es, en in INVOICE_SECTORS:
        s = d(key)
        if s is None or len(s) < 13 or when not in s.index:
            continue
        s = s.sort_index()
        before = s.get(when - pd.DateOffset(years=1))
        change = float(s[when] / before * 100 - 100) if before else float("nan")
        share = float(s[when] / total[when] * 100)
        items.append((t(es, en), change, t(f"{f.pct(share, 0)} del total", f"{f.pct(share, 0)} of the total"), False))
    table = bar_table(f, t(f"Compraventas por actividad, {month}, variación nominal en 12 meses, %",
                           f"Purchases and sales by activity, {month}, nominal 12-month change, %"), items,
                      head=[t("Actividad", "Activity"), t("Variación", "Change"), t("Peso", "Share")],
                      note=t("Estadística experimental del Banco Central con facturas electrónicas del SII. Montos en pesos "
                             "corrientes, por actividad del vendedor.",
                             "The Banco Central's experimental statistic from the SII's electronic invoices. Amounts in current "
                             "pesos, by the seller's activity.")) if items else None
    panel = Panel(
        t("Compraventas con factura electrónica", "Purchases and sales in electronic invoices"),
        t(f"En {month}, las compraventas registradas en facturas electrónicas fueron {f.pct(abs(value), 1)} "
          f"{'mayores' if value >= 0 else 'menores'} que un año antes en pesos corrientes{cpi_es}. Incluyen ventas entre "
          f"empresas, cuyos precios suben con los del productor.",
          f"In {month}, purchases and sales recorded in electronic invoices were {f.pct(abs(value), 1)} "
          f"{'higher' if value >= 0 else 'lower'} than a year earlier in current pesos{cpi_en}. They include sales between "
          f"firms, whose prices move with producer prices."),
        [chart(f, "chart-invoices", t("Variación en 12 meses, %", "12-month change, %"), lines, since="2019-01-01",
               fmt=lambda x: f.pct(x, 1, True), refs=[{"name": "", "value": 0}])],
        t("Indicador de compraventas por actividad económica (CVAE), estadística experimental del Banco Central de Chile, "
          "publicada unas tres semanas después de cada mes: antes que el Imacec del mismo mes. Puede revisarse.",
          "Purchases and sales by economic activity (CVAE), an experimental statistic of the Banco Central de Chile, "
          "published about three weeks after each month: before that month's IMACEC. It may be revised."),
    )
    return panel, table
