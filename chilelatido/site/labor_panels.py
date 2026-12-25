"""Sections from INE's ENE tables on the Empleo page: broad underutilization (SU1 to SU4) and informality.

Both tables are unadjusted moving quarters dated by their last month (data/ine/ene_*.csv, written by
scripts/pull_ine_ene.py), so every change here is against the same quarter a year earlier.
"""

from __future__ import annotations

import pandas as pd

from chilelatido.ene_flows import MIN_MATCHED, usable_pairs, with_adjusted
from chilelatido.site.charts import chart, level_change, year_change
from chilelatido.site.data import Data
from chilelatido.site.fmt import DASH, F, _ok
from chilelatido.site.home import Panel, Row
from chilelatido.site.sections import Section

UNDERUTILIZATION_LINES = [
    ("unemployment_rate", "Desocupación", "Unemployment"),
    ("su2", "SU2: más tiempo parcial involuntario", "SU2: plus involuntary part-time"),
    ("su3", "SU3: más fuerza de trabajo potencial", "SU3: plus potential labor force"),
    ("su4", "SU4: subutilización total", "SU4: total underutilization"),
]


def year_ago(frame: pd.DataFrame, column: str, when) -> float:
    return float(frame[column].get(when - pd.DateOffset(months=12), float("nan")))


def latest_quarter(frame: pd.DataFrame | None, column: str):
    """(month, row) of the last quarter with a value in ``column`` and one a year earlier, or (None, None)."""
    if frame is None or column not in frame:
        return None, None
    rows = frame[frame[column].notna()]
    if len(rows) < 13:
        return None, None
    return rows.index[-1], rows.iloc[-1]


def thousands(f: F, value: float) -> str:
    """'+85 mil' / '+85 thousand'."""
    return f"{f.num(value, 0, signed=True)} {f.t('mil', 'thousand')}"


def people(f: F, value: float, noun_es: str, noun_en: str) -> tuple[str, str]:
    """A level in thousands of people as words: ('1,04 millones de personas desocupadas', '1.04 million unemployed')
    or ('682 mil personas ...', '682 thousand ...')."""
    if not _ok(value):
        return DASH, DASH
    if value >= 1000:
        return f"{f.num(value / 1000, 2)} millones de {noun_es}", f"{f.num(value / 1000, 2)} million {noun_en}"
    return f"{f.num(value, 0)} mil {noun_es}", f"{f.num(value, 0)} thousand {noun_en}"


def changed_by(f: F, value: float) -> tuple[str, str]:
    """('aumentó en 85 mil personas', 'rose by 85 thousand') or the fall or no change."""
    if not _ok(value):
        return DASH, DASH
    size = f.num(abs(value), 0)
    if size.strip("0.,") == "":
        return "no cambió", "was unchanged"
    if value > 0:
        return f"aumentó en {size} mil personas", f"rose by {size} thousand"
    return f"disminuyó en {size} mil personas", f"fell by {size} thousand"


def underutilization_section(d: Data, f: F) -> Section | None:
    t = f.t
    table = d.ene("underutilization")
    when, row = latest_quarter(table, "su4")
    if when is None:
        return None
    rq = f.rolling_quarter(when)
    u_change = row["unemployment_rate"] - year_ago(table, "unemployment_rate", when)
    su4_change = row["su4"] - year_ago(table, "su4", when)
    rates = Panel(
        t("Desocupación y subutilización", "Unemployment and underutilization"),
        t(f"En {rq}, la tasa de desocupación fue {f.pct(row['unemployment_rate'])} ({f.pp(u_change)} en un año). Si se suma "
          f"a quienes trabajan a tiempo parcial y quieren más horas, la tasa llega a {f.pct(row['su2'])} (SU2). Si se suma la "
          f"fuerza de trabajo potencial, personas que quieren trabajar pero no buscaron empleo o no podían empezar, llega a "
          f"{f.pct(row['su3'])} (SU3). Con ambas, la subutilización total fue {f.pct(row['su4'])} (SU4), {f.pp(su4_change)} "
          f"en un año.",
          f"In {rq}, the unemployment rate was {f.pct(row['unemployment_rate'])} ({f.pp(u_change)} over the year). Adding "
          f"people who work part-time and want more hours, the rate reaches {f.pct(row['su2'])} (SU2). Adding the potential "
          f"labor force, people who want work but did not search or could not start, it reaches {f.pct(row['su3'])} (SU3). "
          f"With both, total underutilization was {f.pct(row['su4'])} (SU4), {f.pp(su4_change)} over the year."),
        [chart(f, "chart-underutilization", t("% de la fuerza de trabajo (SU3 y SU4: de la fuerza de trabajo ampliada), sin desestacionalizar",
                                              "% of the labor force (SU3 and SU4: of the extended labor force), unadjusted"),
               [(t(es, en), table[key], i + 1) for i, (key, es, en) in enumerate(UNDERUTILIZATION_LINES)], since="2018-01-01")],
        t("Indicadores complementarios del INE (resolución de la OIT de 2013). Todos suman a los iniciadores disponibles, que "
          "empezarán a trabajar pronto. SU2 agrega a los ocupados a tiempo parcial involuntario. SU3, a la fuerza de trabajo "
          "potencial y se mide sobre la fuerza de trabajo ampliada (fuerza de trabajo, iniciadores y fuerza potencial). SU4 "
          "agrega a ambos grupos. Compárense trimestres iguales de años distintos.",
          "INE's complementary indicators (the ILO's 2013 resolution). All of them add available starters, who will start a job "
          "soon. SU2 adds involuntary part-time workers. SU3 adds the potential labor force and is measured over the extended "
          "labor force (labor force, starters and potential labor force). SU4 adds both groups. Compare the same quarters of "
          "different years."),
    )
    groups = [("unemployed", "Desocupados", "Unemployed"),
              ("involuntary_part_time", "Tiempo parcial involuntario", "Involuntary part-time"),
              ("potential_labor_force", "Fuerza de trabajo potencial", "Potential labor force")]
    moves = {key: row[key] - year_ago(table, key, when) for key, _, _ in groups}
    es_moves = ", ".join(f"{es.lower()} {thousands(f, moves[key])}" for key, es, _ in groups)
    en_moves = ", ".join(f"{en.lower()} {thousands(f, moves[key])}" for key, _, en in groups)
    u_es, u_en = people(f, row["unemployed"], "personas desocupadas", "unemployed")
    p_es, p_en = people(f, row["involuntary_part_time"], "personas ocupadas a tiempo parcial que querían trabajar más horas",
                        "part-time workers who wanted more hours")
    f_es, f_en = people(f, row["potential_labor_force"], "personas en la fuerza de trabajo potencial", "in the potential labor force")
    count = Panel(
        t("Cuántas personas", "How many people"),
        t(f"En {rq} había {u_es}, {p_es} y {f_es}. En un año: {es_moves}.",
          f"In {rq} there were {u_en}, {p_en} and {f_en}. Over the year: {en_moves}."),
        [chart(f, "chart-underutilization-people", t("Miles de personas, sin desestacionalizar", "Thousands of people, unadjusted"),
               [(t(es, en), table[key], i + 1) for i, (key, es, en) in enumerate(groups)], since="2018-01-01", unit="",
               decimals=0)],
        t("Encuesta Nacional de Empleo del INE, cuadro de indicadores complementarios.",
          "INE's National Employment Survey, table of complementary indicators."),
    )
    panels = [rates, count]
    hours = hours_panel(d, f)
    if hours is not None:
        panels.append(hours)
    return Section("subutilizacion", t("Subutilización", "Underutilization"), t(
        "La tasa de desocupación deja fuera a quienes trabajan menos horas de las que quieren y a quienes dejaron de buscar.",
        "The unemployment rate leaves out people who work fewer hours than they want and people who stopped looking."),
        panels)


def hours_panel(d: Data, f: F) -> Panel | None:
    """Average weekly hours worked (INE's ENE hours table)."""
    t = f.t
    table = d.ene("hours")
    when, row = latest_quarter(table, "hours_effective")
    if when is None:
        return None
    rq = f.rolling_quarter(when)
    change = row["hours_effective"] - year_ago(table, "hours_effective", when)
    moved = f.num(change, 1, signed=True)
    return Panel(
        t("Horas trabajadas", "Hours worked"),
        t(f"En {rq}, las personas ocupadas trabajaron en promedio {f.num(row['hours_effective'])} horas efectivas a la semana, "
          f"contando a quienes estuvieron ausentes ({moved} horas en un año). Sus horas habituales eran {f.num(row['hours_usual'])}.",
          f"In {rq}, employed people worked an average of {f.num(row['hours_effective'])} effective hours a week, counting those "
          f"who were absent ({moved} hours over the year). Their usual hours were {f.num(row['hours_usual'])}."),
        [chart(f, "chart-hours", t("Horas a la semana, promedio de los ocupados", "Hours a week, average of the employed"),
               [(t("Efectivas, con ausentes", "Effective, absent included"), table["hours_effective"], 1),
                (t("Efectivas, sin ausentes", "Effective, absent excluded"), table["hours_effective_present"], 2),
                (t("Habituales", "Usual"), table["hours_usual"], 3)], since="2018-01-01", unit="", decimals=1)],
        t("ENE del INE, cuadro de horas trabajadas. Las horas efectivas son las de la semana de referencia. Las habituales, "
          "las de una semana normal. Desde 2024 la jornada legal baja por etapas de 45 a 40 horas (Ley 21.561).",
          "INE's ENE, hours-worked table. Effective hours are those of the reference week. Usual hours, those of a normal "
          "week. Since 2024 the legal work week has been falling in steps from 45 to 40 hours (Law 21,561)."),
    )


def informality_section(d: Data, f: F) -> Section | None:
    t = f.t
    table = d.ene("informality")
    when, row = latest_quarter(table, "informality_rate")
    if when is None:
        return None
    rq = f.rolling_quarter(when)
    change = row["informality_rate"] - year_ago(table, "informality_rate", when)
    formal_es, formal_en = changed_by(f, row["formal"] - year_ago(table, "formal", when))
    informal_es, informal_en = changed_by(f, row["informal"] - year_ago(table, "informal", when))
    yearly = {key: table[key] - table[key].shift(freq=pd.DateOffset(months=12)) for key in ("formal", "informal")}
    rates = Panel(
        t("Tasa de ocupación informal", "Informal employment rate"),
        t(f"En {rq}, {f.pct(row['informality_rate'])} de las personas ocupadas tenía un empleo informal ({f.pp(change)} en un "
          f"año): {f.pct(row['informality_rate_women'])} de las mujeres y {f.pct(row['informality_rate_men'])} de los hombres. "
          f"En 12 meses, el empleo formal {formal_es} y el informal {informal_es}.",
          f"In {rq}, {f.pct(row['informality_rate'])} of employed people had an informal job ({f.pp(change)} over the year): "
          f"{f.pct(row['informality_rate_women'])} of women and {f.pct(row['informality_rate_men'])} of men. Over 12 months, "
          f"formal employment {formal_en} and informal employment {informal_en}."),
        [chart(f, "chart-informality", t("% de los ocupados, sin desestacionalizar", "% of the employed, unadjusted"),
               [(t("Total", "Total"), table["informality_rate"], 1), (t("Mujeres", "Women"), table["informality_rate_women"], 2),
                (t("Hombres", "Men"), table["informality_rate_men"], 3)], since="2018-01-01"),
         chart(f, "chart-informality-change", t("Ocupados, variación en 12 meses, miles de personas",
                                                "Employed, 12-month change, thousands of people"),
               [(t("Formales", "Formal"), yearly["formal"], 1), (t("Informales", "Informal"), yearly["informal"], 2)],
               since="2023-01-01", unit="", decimals=0, signed=True)],
        t("Según el INE, tiene un empleo informal quien trabaja como asalariado o en servicio doméstico sin cotizaciones de salud "
          "y pensión por ese empleo, quien trabaja por cuenta propia o es empleador en un negocio del sector informal (sin "
          "registro en el SII) y todo familiar no remunerado. Serie desde julio–septiembre de 2017. Compárense trimestres "
          "iguales de años distintos.",
          "INE counts as informal anyone who works as an employee or in domestic service without health and pension "
          "contributions from that job, anyone self-employed or an employer in a business of the informal sector (not "
          "registered with the tax service, SII) and every unpaid family worker. Series from July–September 2017. Compare the "
          "same quarters of different years."),
    )
    return Section("informalidad", t("Informalidad", "Informality"), t(
        "Cuántos empleos no tienen protección social ni registro.", "How many jobs have no social protection or registration."),
        [rates])


def informality_row(d: Data, f: F) -> Row | None:
    t = f.t
    table = d.ene("informality")
    when, row = latest_quarter(table, "informality_rate")
    if when is None:
        return None
    change = row["informality_rate"] - year_ago(table, "informality_rate", when)
    return Row(t("Tasa de ocupación informal", "Informal employment rate"), f.pct(row["informality_rate"]), f.rolling_quarter(when),
               f"{f.pp(change)} {t('en un año', 'in a year')}", t("INE, ocupados informales sobre el total", "INE, informal over all employed"),
               d.released(f, "unemployment_nsa", when))


def underutilization_row(d: Data, f: F) -> Row | None:
    t = f.t
    table = d.ene("underutilization")
    when, row = latest_quarter(table, "su4")
    if when is None:
        return None
    change = row["su4"] - year_ago(table, "su4", when)
    return Row(t("Subutilización total (SU4)", "Total underutilization (SU4)"), f.pct(row["su4"]), f.rolling_quarter(when),
               f"{f.pp(change)} {t('en un año', 'in a year')}",
               t("INE. Suma tiempo parcial involuntario y fuerza potencial", "INE. Adds involuntary part-time and potential labor force"),
               d.released(f, "unemployment_nsa", when))


def age_adjusted_rates(d: Data) -> pd.DataFrame | None:
    """Participation and employment rates, actual and with 2019's age structure (data/ine/ene_ages.csv)."""
    from chilelatido.ine import age_adjusted

    table = d.ene("ages")
    if table is None:
        return None
    try:
        return age_adjusted(table.reset_index())
    except (KeyError, ValueError):
        return None


def age_adjusted_panel(d: Data, f: F) -> Panel | None:
    t = f.t
    rates = age_adjusted_rates(d)
    if rates is None or len(rates) < 13:
        return None
    when = rates.index[-1]
    row = rates.iloc[-1]
    rq = f.rolling_quarter(when)
    gap = row["participation_adjusted"] - row["participation"]
    return Panel(
        t("Participación ajustada por edad", "Age-adjusted participation"),
        t(f"En {rq}, la tasa de participación fue {f.pct(row['participation'])}. Con la estructura de edades de 2019 habría sido "
          f"{f.pct(row['participation_adjusted'])}: el cambio en la composición por edad desde entonces le "
          f"{'resta' if gap >= 0 else 'suma'} {f.num(abs(gap), 1)} puntos. La tasa de ocupación ajustada por edad fue "
          f"{f.pct(row['employment_adjusted'])}, frente al {f.pct(row['employment'])} observado.",
          f"In {rq}, the participation rate was {f.pct(row['participation'])}. With 2019's age structure it would have been "
          f"{f.pct(row['participation_adjusted'])}: the change in the age mix since then {'takes' if gap >= 0 else 'adds'} "
          f"{f.num(abs(gap), 1)} points {'off' if gap >= 0 else 'to'} it. The age-adjusted employment rate was "
          f"{f.pct(row['employment_adjusted'])}, against the {f.pct(row['employment'])} observed."),
        [chart(f, "chart-age-adjusted", t("% de la población de 15 años y más, sin desestacionalizar",
                                          "% of the population aged 15 and over, unadjusted"),
               [(t("Participación observada", "Participation, actual"), rates["participation"], 1),
                (t("Con las edades de 2019", "With 2019's ages"), rates["participation_adjusted"], 2)],
               since="2022-01-01")],
        t("Cálculo de Latido con el cuadro por tramo etario de la ENE del INE (15–24, 25–34, 35–44, 45–54, 55–64 y 65 "
          "años y más): la tasa de cada tramo, ponderada por su peso promedio en la población de 15 años y más en 2019. Las "
          "personas de 65 años y más participan mucho menos que las de 25 a 54, y su peso en la población crece.",
          "Latido's calculation from the age-group table of INE's ENE (15–24, 25–34, 35–44, 45–54, 55–64 and 65 and "
          "over): each group's rate, weighted by its average share of the population aged 15 and over in 2019. People aged "
          "65 and over participate far less than those aged 25 to 54, and their share of the population is growing."),
    )


SAHM_THRESHOLD = 0.5  # percentage points, from Claudia Sahm's rule for the United States


def rise_from_low(rate: pd.Series | None) -> pd.Series:
    """The unemployment rate minus its lowest value in the previous 12 months, in points.

    The ENE's rates are moving quarters, already three-month averages, so the published seasonally adjusted
    rate is used as it is (the Sahm rule averages three monthly rates first)."""
    if rate is None or len(rate) < 13:
        return pd.Series(dtype=float)
    rate = rate.sort_index().asfreq("MS")
    return (rate - rate.rolling(12, min_periods=12).min().shift(1)).dropna()


def unemployment_rise_panel(d: Data, f: F) -> Panel | None:
    t = f.t
    rate = d("unemployment")
    rise = rise_from_low(rate)
    if len(rise) < 13:
        return None
    when, value = rise.index[-1], float(rise.iloc[-1])
    rq = f.rolling_quarter(when)
    window = rate.sort_index().loc[when - pd.DateOffset(months=12):when - pd.DateOffset(months=1)]
    low_when = window.idxmin()
    higher = rise[(rise >= value) & (rise.index < when)]
    since_es = since_en = ""
    if value > 0 and not higher.empty:
        since_es = f" Es el alza más grande desde {f.rolling_quarter(higher.index[-1])}."
        since_en = f" It is the largest rise since {f.rolling_quarter(higher.index[-1])}."
    past = rise[(rise.index.year < when.year) & (rise.index.year > rise.index[0].year)]
    yearly = past.groupby(past.index.year).max()
    reached = int((yearly >= SAHM_THRESHOLD).sum())
    history_es = history_en = ""
    if len(yearly) >= 5:
        history_es = (f" En Chile, con la tasa publicada, el indicador alcanzó ese umbral en algún momento de {reached} de los "
                      f"{len(yearly)} años entre {yearly.index[0]} y {yearly.index[-1]}.")
        history_en = (f" In Chile, with the published rate, the indicator reached that threshold at some point in {reached} of "
                      f"the {len(yearly)} years from {yearly.index[0]} to {yearly.index[-1]}.")
    above = value >= SAHM_THRESHOLD
    return Panel(
        t("Alza de la desocupación desde su mínimo", "Rise in unemployment from its low"),
        t(f"La tasa de desocupación desestacionalizada de {rq} ({f.pct(float(rate[when]), 1)}) está {f.num(value, 1)} puntos "
          f"{'sobre' if value >= 0 else 'bajo'} su mínimo de los 12 meses anteriores ({f.pct(float(rate[low_when]), 1)}, "
          f"{f.rolling_quarter(low_when)}).{since_es} En Estados Unidos, la regla de Sahm asocia alzas de 0,5 puntos o más con "
          f"el comienzo de las recesiones. El indicador está {'por sobre' if above else 'por debajo de'} ese umbral.{history_es}",
          f"The seasonally adjusted unemployment rate for {rq} ({f.pct(float(rate[when]), 1)}) is {f.num(value, 1)} points "
          f"{'above' if value >= 0 else 'below'} its low of the previous 12 months ({f.pct(float(rate[low_when]), 1)}, "
          f"{f.rolling_quarter(low_when)}).{since_en} In the United States, the Sahm rule links rises of 0.5 points or more "
          f"with the start of recessions. The indicator is {'above' if above else 'below'} that threshold.{history_en}"),
        [chart(f, "chart-unemployment-rise", t("Desocupación desestacionalizada menos su mínimo de 12 meses, puntos",
                                               "Seasonally adjusted unemployment minus its 12-month low, points"),
               [(t("Alza desde el mínimo", "Rise from the low"), rise, 1)], since="2011-01-01", unit=" pp", rows=24,
               refs=[{"name": t("Umbral de Sahm", "Sahm threshold"), "value": SAHM_THRESHOLD}],
               fmt=lambda x: f.pp(x))],
        t("Cálculo de Latido con la tasa desestacionalizada del INE (trimestres móviles). La regla de Sahm promedia "
          "tres tasas mensuales. La ENE ya promedia tres meses, así que se usa la tasa publicada. El umbral se calibró con "
          "datos de Estados Unidos.",
          "Latido's calculation with INE's seasonally adjusted rate (moving quarters). The Sahm rule averages three "
          "monthly rates. The ENE already averages three months, so the published rate is used. The threshold was "
          "calibrated on US data."),
    )


CATEGORIES = [  # registry key, Spanish, English
    ("employed_wage_earners", "Asalariados", "Wage earners"),
    ("employed_own_account", "Cuenta propia", "Own-account workers"),
    ("employed_employers", "Empleadores", "Employers"),
    ("employed_domestic", "Servicio doméstico", "Domestic service"),
    ("employed_family", "Familiar no remunerado", "Unpaid family workers"),
]


def groups_section(d: Data, f: F) -> Section | None:
    """Unemployment by sex (INE's seasonally adjusted rates) and employment by occupational category (unadjusted
    levels against a year earlier)."""
    t = f.t
    panels = []
    men, women = d("unemployment_men"), d("unemployment_women")
    if men is not None and women is not None and len(men) > 12 and len(women) > 12:
        when = min(men.index[-1], women.index[-1])
        rq = f.rolling_quarter(when)
        year_before = when - pd.DateOffset(months=12)
        w_now, m_now = float(women[when]), float(men[when])
        w_then, m_then = float(women.get(year_before, float("nan"))), float(men.get(year_before, float("nan")))
        panels.append(Panel(
            t("Desocupación por sexo", "Unemployment by sex"),
            t(f"En {rq}, la tasa de desocupación desestacionalizada fue {f.pct(w_now, 1)} para las mujeres ({f.pp(w_now - w_then)} "
              f"en un año) y {f.pct(m_now, 1)} para los hombres ({f.pp(m_now - m_then)}).",
              f"In {rq}, the seasonally adjusted unemployment rate was {f.pct(w_now, 1)} for women ({f.pp(w_now - w_then)} over "
              f"the year) and {f.pct(m_now, 1)} for men ({f.pp(m_now - m_then)})."),
            [chart(f, "chart-unemployment-sex", t("Tasa de desocupación desestacionalizada, %", "Seasonally adjusted unemployment rate, %"),
                   [(t("Mujeres", "Women"), women, 2), (t("Hombres", "Men"), men, 3)], since="2018-01-01")],
            t("Encuesta Nacional de Empleo del INE, trimestres móviles desestacionalizados por el INE.",
              "INE's employment survey, moving quarters seasonally adjusted by INE."),
        ))
    levels = {key: d(key) for key, *_ in CATEGORIES}
    if all(s is not None and len(s) > 12 for s in levels.values()):
        when = min(s.index[-1] for s in levels.values())
        year_before = when - pd.DateOffset(months=12)
        changes = {key: float(s[when] - s.get(year_before, float("nan"))) for key, s in levels.items()}
        total = sum(changes.values())
        names = {key: (es, en) for key, es, en in CATEGORIES}
        wage, own = changes["employed_wage_earners"], changes["employed_own_account"]
        wage_es, wage_en = changed_by(f, wage)
        own_es, own_en = changed_by(f, own)
        total_es, total_en = changed_by(f, total)
        # Stacked: each category's 12-month change, which add up to the change in employment (the line).
        lines, change = [], {}
        for key, slot in (("employed_wage_earners", 1), ("employed_own_account", 2), ("employed_employers", 3),
                          ("employed_domestic", 4), ("employed_family", 0)):
            s = levels[key].sort_index()
            change[key] = (s - s.shift(12)).dropna()
            lines.append((t(*names[key]), change[key], slot, "stack"))
        lines.append((t("Ocupados", "Employed"), pd.concat(change, axis=1).dropna().sum(axis=1), 0, "total"))
        panels.append(Panel(
            t("Ocupados por categoría", "Employment by category"),
            t(f"En {f.rolling_quarter(when)}, frente a un año antes, el número de asalariados {wage_es} y el de trabajadores por "
              f"cuenta propia {own_es}. Sumando empleadores, servicio doméstico y familiares no remunerados, la ocupación "
              f"{total_es}.",
              f"In {f.rolling_quarter(when)}, against a year earlier, the number of wage earners {wage_en} and that of "
              f"own-account workers {own_en}. Adding employers, domestic service and unpaid family workers, employment "
              f"{total_en}."),
            [chart(f, "chart-employment-category", t("Cambio en 12 meses de los ocupados y de cada categoría, miles de personas",
                                                     "12-month change in employment and in each category, thousands of people"),
                   lines, since="2022-01-01", unit="", decimals=0, signed=True,
                   fmt=lambda x: thousands(f, x), refs=[{"name": "", "value": 0}])],
            t("Encuesta Nacional de Empleo del INE (categoría en la ocupación), trimestres móviles sin desestacionalizar. "
              "Las barras apiladas suman el cambio de los ocupados (la línea).",
              "INE's employment survey (status in employment), unadjusted moving quarters. The stacked bars add up to the "
              "change in employment (the line)."),
        ))
    ages_panel, ages_table = unemployment_by_age(d, f)
    if ages_panel is not None:
        panels.insert(1 if panels else 0, ages_panel)
    if not panels:
        return None
    return Section("grupos", t("Por sexo, edad y categoría", "By sex, age and category"), t(
        "Cómo se reparte el cambio del mercado laboral.", "How the change in the labor market is shared out."), panels,
        bars=[ages_table] if ages_table is not None else [])


AGE_LABELS = {"15-24": ("15 a 24 años", "15 to 24"), "25-34": ("25 a 34 años", "25 to 34"), "35-44": ("35 a 44 años", "35 to 44"),
              "45-54": ("45 a 54 años", "45 to 54"), "55-64": ("55 a 64 años", "55 to 64"), "65-Más": ("65 años y más", "65 and over")}


def age_unemployment(d: Data) -> pd.DataFrame | None:
    """Unemployment rate by age group (labor force minus employed, over the labor force), %, by month."""
    table = d.ene("ages")
    if table is None:
        return None
    frame = table.reset_index().pivot_table(index="month", columns="age", values=["labor_force", "employed"])
    rates = (frame["labor_force"] - frame["employed"]) / frame["labor_force"] * 100
    prime = [a for a in PRIME_AGES if a in rates]
    if len(prime) == len(PRIME_AGES):
        force = frame["labor_force"][prime].sum(axis=1)
        rates["25-54"] = (force - frame["employed"][prime].sum(axis=1)) / force * 100
    return rates.sort_index()


def unemployment_by_age(d: Data, f: F):
    """(panel, bar table) for unemployment by age group from the ENE's age table, or (None, None)."""
    from chilelatido.site.sections import bar_table

    t = f.t
    rates = age_unemployment(d)
    if rates is None or "15-24" not in rates or len(rates) < 13:
        return None, None
    when = rates.index[-1]
    before = when - pd.DateOffset(years=1)
    rq = f.rolling_quarter(when)
    young, young_then = float(rates.loc[when, "15-24"]), float(rates["15-24"].get(before, float("nan")))
    prime_now = float(rates.loc[when, "25-54"]) if "25-54" in rates else float("nan")
    items = []
    for age, (es, en) in AGE_LABELS.items():
        if age not in rates:
            continue
        now, then = float(rates.loc[when, age]), float(rates[age].get(before, float("nan")))
        items.append((t(es, en), now, f"{f.pp(now - then)} {t('en un año', 'in a year')}", age == "15-24"))
    table = bar_table(f, t(f"Tasa de desocupación por edad, {rq}, %", f"Unemployment rate by age, {rq}, %"), items, signed=False,
                      fmt=lambda v: f.pct(v), head=[t("Edad", "Age"), t("Tasa", "Rate"), t("Frente a un año antes", "Against a year earlier")],
                      note=t("Cuadro por tramo etario de la ENE del INE, trimestres móviles sin desestacionalizar. En azul, los jóvenes.",
                             "Age-group table of INE's ENE, unadjusted moving quarters. In blue, young people."))
    panel = Panel(
        t("Desocupación por edad", "Unemployment by age"),
        t(f"En {rq}, la tasa de desocupación de los jóvenes de 15 a 24 años fue {f.pct(young, 1)} ({f.pp(young - young_then)} "
          f"en un año), frente a {f.pct(prime_now, 1)} entre las personas de 25 a 54 años.",
          f"In {rq}, the unemployment rate of young people aged 15 to 24 was {f.pct(young, 1)} ({f.pp(young - young_then)} over "
          f"the year), against {f.pct(prime_now, 1)} among people aged 25 to 54."),
        [age_chart(f, rates, "chart-unemployment-age")],
        t("Cálculo de Latido con el cuadro por tramo etario de la ENE del INE: desocupados (fuerza de trabajo menos "
          "ocupados) sobre la fuerza de trabajo de cada tramo. Compárense trimestres iguales de años distintos.",
          "Latido's calculation from the age-group table of INE's ENE: unemployed (labor force minus employed) over each "
          "group's labor force. Compare the same quarters of different years."),
    )
    return panel, table


def age_chart(f: F, rates: pd.DataFrame, cid: str):
    """Unemployment of young people (15 to 24) and of people aged 25 to 54, unadjusted (Empleo and the front page)."""
    t = f.t
    lines = [(t("15 a 24 años", "15 to 24"), rates["15-24"], 1)]
    if "25-54" in rates:
        lines.append((t("25 a 54 años", "25 to 54"), rates["25-54"], 2))
    return chart(f, cid, t("Tasa de desocupación por edad, %, sin desestacionalizar", "Unemployment rate by age, %, unadjusted"),
                 lines, since="2018-01-01")


PRIME_AGES = ["25-34", "35-44", "45-54"]


def prime_age_rate(d: Data) -> pd.Series:
    """Employed over the population aged 25 to 54 (INE's ENE table by age group, unadjusted moving quarters), %."""
    table = d.ene("ages")
    if table is None:
        return pd.Series(dtype=float)
    prime = table[table["age"].isin(PRIME_AGES)]
    sums = prime.groupby(level=0)[["employed", "population"]].sum(min_count=1)
    counts = prime.groupby(level=0)["age"].nunique()
    sums = sums[counts == len(PRIME_AGES)]
    return (sums["employed"] / sums["population"] * 100).dropna()


def prime_age_panel(d: Data, f: F) -> Panel | None:
    """Econvitals' favorite labor gauge: the employment rate of people aged 25 to 54, little affected by aging or
    schooling."""
    t = f.t
    rate = prime_age_rate(d)
    if len(rate) < 25:
        return None
    when, value = rate.index[-1], float(rate.iloc[-1])
    rq = f.rolling_quarter(when)
    year_before = rate.get(when - pd.DateOffset(years=1))
    same_2019 = rate.get(pd.Timestamp(year=2019, month=when.month, day=1))
    parts_es, parts_en = [], []
    if year_before is not None:
        parts_es.append(f"{f.pp(value - year_before)} en un año")
        parts_en.append(f"{f.pp(value - year_before)} over the year")
    if same_2019 is not None:
        parts_es.append(f"{f.pp(value - same_2019)} frente al mismo trimestre de 2019")
        parts_en.append(f"{f.pp(value - same_2019)} against the same quarter of 2019")
    detail_es = f" ({', '.join(parts_es)})" if parts_es else ""
    detail_en = f" ({', '.join(parts_en)})" if parts_en else ""
    return Panel(
        t("Empleo de 25 a 54 años", "Prime-age employment"),
        t(f"En {rq}, {f.pct(value, 1)} de las personas de 25 a 54 años tenía empleo{detail_es}. A esas edades la tasa casi no "
          f"depende del envejecimiento ni de los estudios, así que refleja mejor la fortaleza del mercado laboral.",
          f"In {rq}, {f.pct(value, 1)} of people aged 25 to 54 had a job{detail_en}. At those ages the rate hardly depends on "
          f"aging or schooling, so it better reflects the strength of the labor market."),
        [chart(f, "chart-prime-age", t("Ocupados de 25 a 54 años, % de la población de esa edad, sin desestacionalizar",
                                       "Employed aged 25 to 54, % of the population of that age, unadjusted"),
               [(t("De 25 a 54 años", "Aged 25 to 54"), rate, 1)], since="2010-01-01",
               refs=[{"name": t("Promedio 2019", "2019 average"), "value": round(float(rate[rate.index.year == 2019].mean()), 1)}]
               if (rate.index.year == 2019).any() else None)],
        t("Cálculo de Latido con el cuadro por tramo etario de la ENE del INE (tramos 25–34, 35–44 y 45–54). Compárense "
          "trimestres iguales de años distintos.",
          "Latido's calculation from the age-group table of INE's ENE (groups 25–34, 35–44 and 45–54). Compare the same "
          "quarters of different years."),
    )


def flows_section(d: Data, f: F) -> Section | None:
    """Flows between employment, unemployment and inactivity from INE's ENE microdata (data/ine/ene_flows.csv,
    written by scripts/pull_ine_ene_flows.py): the same people three months apart."""
    t = f.t
    table = d.ine("ene_flows")
    if table is None or table.empty:
        return None
    table = table.assign(month=pd.to_datetime(table["month"]), from_month=pd.to_datetime(table["from_month"])).sort_values("month")
    omitted = len(table) - len(usable_pairs(table))
    table, adjusted = with_adjusted(table)  # margin-adjusted rates when the data have them, else the raw ones
    if table.empty:
        return None
    latest = table.iloc[-1]
    q0, q1 = f.rolling_quarter(latest["from_month"]), f.rolling_quarter(latest["month"])
    # The comparison with a year earlier uses the latest pair that has one (the pairs ending in March, June,
    # September and December go back two years; the latest pair may not).
    months = set(table["month"])
    comparable = table[table["month"].map(lambda m: m - pd.DateOffset(years=1) in months)]
    before_es = before_en = ""
    if not comparable.empty:
        now = comparable.iloc[-1]
        prior = table[table["month"] == now["month"] - pd.DateOffset(years=1)].iloc[-1]
        a, b = f.rolling_quarter(now["from_month"]), f.rolling_quarter(now["month"])
        year = prior["month"].year
        before_es = (f" Del trimestre {a} al {b}, {f.pct(now['e_to_u'], 1)} de los ocupados quedó desocupado, frente a "
                     f"{f.pct(prior['e_to_u'], 1)} en el mismo período de {year}, y {f.pct(now['u_to_e'], 1)} de los "
                     f"desocupados encontró empleo, frente a {f.pct(prior['u_to_e'], 1)}.")
        before_en = (f" From {a} to {b}, {f.pct(now['e_to_u'], 1)} of the employed became unemployed, against "
                     f"{f.pct(prior['e_to_u'], 1)} in the same period of {year}, and {f.pct(now['u_to_e'], 1)} of the "
                     f"unemployed found a job, against {f.pct(prior['u_to_e'], 1)}.")
        # How unusual the job-finding rate is: the last calendar-quarter pair at least as low, if more than two years back.
        earlier = table[(table["month"] < now["month"]) & table["month"].dt.month.isin([3, 6, 9, 12])]
        lower = earlier[earlier["u_to_e"] <= now["u_to_e"]]
        if len(earlier) >= 8 and not lower.empty and lower["month"].iloc[-1] < now["month"] - pd.DateOffset(years=2):
            when = f.rolling_quarter(lower["month"].iloc[-1])
            before_es += f" Esa tasa de hallazgo de empleo es la más baja desde el trimestre {when}."
            before_en += f" That job-finding rate is the lowest since the {when} quarter."
    sex_es = sex_en = ""
    if {"u_to_e_women", "u_to_e_men"} <= set(table.columns) and latest[["u_to_e_women", "u_to_e_men"]].notna().all():
        sex_es = (f" Entre las mujeres desocupadas, {f.pct(latest['u_to_e_women'], 1)} encontró empleo. Entre los hombres, "
                  f"{f.pct(latest['u_to_e_men'], 1)}.")
        sex_en = (f" Among unemployed women, {f.pct(latest['u_to_e_women'], 1)} found a job. Among men, "
                  f"{f.pct(latest['u_to_e_men'], 1)}.")
    low, high, first_year = table["matched_share"].min(), table["matched_share"].max(), table["month"].min().year
    found_es = f"entre {f.pct(low, 0)} y {f.pct(high, 0)} en los pares desde {first_year}"
    found_en = f"between {f.pct(low, 0)} and {f.pct(high, 0)} in the pairs since {first_year}"
    if omitted:
        found_es += (f". Se omite{'n' if omitted > 1 else ''} {omitted} par{'es' if omitted > 1 else ''} en que se encontró a "
                     f"menos de {f.pct(MIN_MATCHED, 0)}")
        found_en += f". {omitted} pair{'s' if omitted > 1 else ''} with fewer than {f.pct(MIN_MATCHED, 0)} found {'are' if omitted > 1 else 'is'} left out"
    calendar = table.set_index("month")
    loss = [(t("De ocupado a desocupado", "Employed to unemployed"), calendar["e_to_u"], 1),
            (t("De ocupado a fuera de la fuerza de trabajo", "Employed to out of the labor force"), calendar["e_to_n"], 2)]
    finding = [(t("De desocupado a ocupado", "Unemployed to employed"), calendar["u_to_e"], 1),
               (t("De fuera de la fuerza de trabajo a ocupado", "Out of the labor force to employed"), calendar["n_to_e"], 2)]
    panel = Panel(
        t("Flujos del mercado laboral", "Labor market flows"),
        t(f"Entre {q0} y {q1}, {f.pct(latest['e_to_u'], 1)} de los ocupados quedó desocupado y {f.pct(latest['e_to_n'], 1)} "
          f"salió de la fuerza de trabajo, mientras {f.pct(latest['u_to_e'], 1)} de los desocupados encontró empleo."
          + sex_es + before_es,
          f"Between {q0} and {q1}, {f.pct(latest['e_to_u'], 1)} of the employed became unemployed and "
          f"{f.pct(latest['e_to_n'], 1)} left the labor force, while {f.pct(latest['u_to_e'], 1)} of the unemployed found "
          f"a job." + sex_en + before_en),
        [chart(f, "chart-flows-loss", t("Ocupados que tres meses después estaban desocupados o fuera de la fuerza de trabajo, %",
                                        "Employed who three months later were unemployed or out of the labor force, %"),
               loss, since="2019-01-01", rows=12),
         chart(f, "chart-flows-finding", t("Desocupados e inactivos que tres meses después tenían empleo, %",
                                           "Unemployed and inactive people who had a job three months later, %"),
               finding, since="2019-01-01", rows=12)]
        + ([chart(f, "chart-flows-sex", t("Desocupados que tres meses después tenían empleo, por sexo, %",
                                          "Unemployed people who had a job three months later, by sex, %"),
                  [(t("Mujeres", "Women"), calendar["u_to_e_women"].dropna(), 2),
                   (t("Hombres", "Men"), calendar["u_to_e_men"].dropna(), 3)], since="2019-01-01", rows=12)]
           if sex_es else []),
        t(f"Cálculo de Latido con las bases de datos de la ENE del INE: las mismas personas (identificador idrph) en dos "
          f"trimestres móviles separados por tres meses, ponderadas con el factor del primero. Se encontró de nuevo a "
          f"{f.pct(latest['matched_share'], 0)} de las personas de 15 años y más ({found_es}). " + (
              "Las tasas están ajustadas a los márgenes, para que reproduzcan las tasas de ocupación y de desocupación "
              "publicadas de ambos trimestres." if adjusted else
              "Las tasas no corrigen esa pérdida de muestra, así que sus cambios dicen más que sus niveles."),
          f"Latido's calculation with INE's ENE databases: the same people (identifier idrph) in two moving quarters "
          f"three months apart, weighted with the first one's factor. {f.pct(latest['matched_share'], 0)} of people aged 15 "
          f"and over were found again ({found_en}). " + (
              "The rates are margin-adjusted, so that they reproduce the published employment and unemployment rates of both "
              "quarters." if adjusted else
              "The rates are not corrected for that loss of sample, so their changes say more than their levels.")),
    )
    return Section("flujos", t("Flujos", "Flows"), t(
        "Quiénes pierden y quiénes encuentran empleo, siguiendo a las mismas personas de un trimestre a otro.",
        "Who loses and who finds a job, following the same people from one quarter to the next."), [panel])


def claims_panel(d: Data, f: F) -> Panel | None:
    """Accepted claims for unemployment-insurance benefits (Superintendencia de Pensiones), monthly: Chile's closest
    thing to initial jobless claims."""
    t = f.t
    claims = d.sp_claims()
    if claims is None or len(claims) < 27:
        return None
    claims = claims.asfreq("MS")
    when = claims.dropna().index[-1]
    value = float(claims[when])
    year_ago = claims.get(when - pd.DateOffset(years=1), float("nan"))
    change = (value / year_ago - 1) * 100 if _ok(year_ago) and year_ago else float("nan")
    three = claims.rolling(3, min_periods=3).sum()
    three_change = (three / three.shift(12) - 1) * 100
    twelve = claims.rolling(12, min_periods=12).sum()
    month = f.period(when, "MONTHLY")
    c3 = three_change.get(when, float("nan"))
    return Panel(
        t("Solicitudes del seguro de cesantía", "Unemployment-insurance claims"),
        t(f"En {month} se aceptaron {f.num(value, 0)} solicitudes de pago del seguro de cesantía, "
          f"{f.pct(change, 1, signed=True)} respecto del mismo mes de un año antes. En los últimos tres meses, la variación "
          f"fue {f.pct(c3, 1, signed=True)} frente a los mismos meses del año anterior.",
          f"In {month}, {f.num(value, 0)} claims for unemployment-insurance benefits were accepted, "
          f"{f.pct(change, 1, signed=True)} from the same month a year earlier. Over the last three months, the change was "
          f"{f.pct(c3, 1, signed=True)} against the same months a year before."),
        [level_change(
            f,
            chart(f, "chart-claims", t("Solicitudes aceptadas, suma de 12 meses, miles", "Accepted claims, 12-month sum, thousands"),
                  [(t("Solicitudes aceptadas", "Accepted claims"), twelve.dropna() / 1000, 1)], since="2015-01-01", unit="",
                  decimals=0, rows=12),
            chart(f, "chart-claims-change", t("Solicitudes aceptadas, suma de 12 meses frente a la de un año antes, %",
                                              "Accepted claims, 12-month sum against a year earlier, %"),
                  [(t("Solicitudes aceptadas", "Accepted claims"), year_change(twelve, "MONTHLY"), 1)], since="2015-01-01",
                  decimals=0, rows=12, signed=True))],
        t("Superintendencia de Pensiones: solicitudes de pago de una prestación por cesantía aceptadas en el mes, todos los "
          "tipos de contrato, con cargo a la cuenta individual o al Fondo de Cesantía Solidario. Entre septiembre de 2020 y "
          "octubre de 2021 rigieron reglas transitorias (Ley 21.263) que flexibilizaron el acceso. Es la cifra más cercana "
          "a las solicitudes iniciales de subsidio por desempleo de Estados Unidos.",
          "Superintendencia de Pensiones: claims for unemployment-insurance benefits accepted in the month, all contract "
          "types, paid from individual accounts or the Solidarity Unemployment Fund. Between September 2020 and October "
          "2021 temporary rules (Law 21,263) eased access. It is the closest Chilean figure to US initial jobless claims."),
    )


def extra_payments_panel(d: Data, f: F) -> Panel | None:
    """Chile's statutory unemployment trigger (art. 25, Ley 19.728): when INE's unemployment rate exceeds its average
    of the previous four years by a point, people paid from the Fondo de Cesantía Solidario get two extra payments.
    The Superintendencia de Pensiones publishes the calculation."""
    t = f.t
    table = d.sp_trigger()
    if table is None or len(table) < 2:
        return None
    latest = table.iloc[-1]
    quarter = f.rolling_quarter(table.index[-1])
    gap = latest["rate"] - latest["threshold"]
    streak = 0
    for active in reversed(table["activated"].astype(bool).tolist()):
        if active != bool(latest["activated"]):
            break
        streak += 1
    since = f.rolling_quarter(table.index[-streak])
    # The previous spell with the payments on, if any, for context.
    flags = table["activated"].astype(bool)
    earlier = flags.iloc[: len(flags) - streak] if latest["activated"] else flags
    before_es = before_en = ""
    if earlier.any():
        end = earlier[earlier].index[-1]
        start = end
        for month in reversed(earlier.loc[:end].index):
            if not earlier[month]:
                break
            start = month
        before_es = (f" La vez anterior estuvieron activados del trimestre {f.rolling_quarter(start)} al "
                     f"{f.rolling_quarter(end)}.")
        before_en = (f" They were last on from the {f.rolling_quarter(start)} quarter to the {f.rolling_quarter(end)} "
                     f"quarter.")
    if latest["activated"]:
        lead_es = (f"En {quarter}, la tasa de desocupación ({f.pct(latest['rate'], 2)}) superó en {f.num(gap, 2)} puntos la "
                   f"tasa que activa los giros adicionales del seguro de cesantía ({f.pct(latest['threshold'], 2)}: el "
                   f"promedio de los cuatro años anteriores, {f.pct(latest['average_4y'], 2)}, más un punto), así que quienes "
                   f"cobran del Fondo de Cesantía Solidario reciben dos pagos adicionales. Están activados desde el "
                   f"trimestre {since}.")
        lead_en = (f"In {quarter}, the unemployment rate ({f.pct(latest['rate'], 2)}) was {f.num(gap, 2)} points above the "
                   f"rate that triggers the unemployment insurance's extra payments ({f.pct(latest['threshold'], 2)}: the "
                   f"average of the previous four years, {f.pct(latest['average_4y'], 2)}, plus one point), so people paid "
                   f"from the Fondo de Cesantía Solidario get two extra payments. They have been on since the {since} "
                   f"quarter.")
    else:
        lead_es = (f"En {quarter}, la tasa de desocupación ({f.pct(latest['rate'], 2)}) estaba {f.num(-gap, 2)} puntos bajo "
                   f"la tasa que activa los giros adicionales del seguro de cesantía ({f.pct(latest['threshold'], 2)}: el "
                   f"promedio de los cuatro años anteriores, {f.pct(latest['average_4y'], 2)}, más un punto), así que no "
                   f"rigen pagos adicionales.")
        lead_en = (f"In {quarter}, the unemployment rate ({f.pct(latest['rate'], 2)}) was {f.num(-gap, 2)} points below the "
                   f"rate that triggers the unemployment insurance's extra payments ({f.pct(latest['threshold'], 2)}: the "
                   f"average of the previous four years, {f.pct(latest['average_4y'], 2)}, plus one point), so no extra "
                   f"payments apply.")
    return Panel(
        t("El gatillo de los giros adicionales", "The extra-payments trigger"),
        t(lead_es + before_es, lead_en + before_en),
        [chart(f, "chart-extra-payments", t("Tasa de desocupación y tasa de activación, %", "Unemployment rate and trigger rate, %"),
               [(t("Tasa de desocupación (INE)", "Unemployment rate (INE)"), table["rate"], 1),
                (t("Tasa de activación (promedio de 4 años + 1 punto)", "Trigger rate (4-year average + 1 point)"),
                 table["threshold"], 2)], since="2020-01-01", decimals=2, rows=12)],
        t("Superintendencia de Pensiones, cálculo del artículo 25 de la Ley 19.728: cuando la tasa de desocupación "
          "nacional del INE supera en un punto su promedio de los cuatro años anteriores, quienes reciben pagos del Fondo "
          "de Cesantía Solidario tienen dos giros adicionales. Trimestres móviles sin desestacionalizar, fechados por su "
          "último mes.",
          "Superintendencia de Pensiones, the calculation in article 25 of Law 19,728: when INE's national unemployment "
          "rate exceeds its average of the previous four years by one point, people paid from the Fondo de Cesantía "
          "Solidario get two extra payments. Unadjusted moving quarters, dated by their last month."),
    )

