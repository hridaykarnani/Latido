"""Composite activity and inflation indicators, after Econvitals' (econvitals.org/methods): each series is read as a
robust z-score against its own history since 2013 (its median, and 1.4826 times its median absolute deviation, which
is the standard deviation for normal data but ignores outliers such as 2020), capped at ±4, and the scores are
averaged by theme. Zero is a typical month since 2013; one is a month as far above typical as a one-standard-deviation
month would be.

A month's composite needs at least MIN_SHARE of its series to have their own reading for that month; a series that is
released later than the others carries its latest reading forward for up to CARRY months. A series that almost never
moves cannot be scored (the EEE's 23-month expectation sits at 3% nearly every month, so its median absolute deviation
is zero); the inflation side uses the 2-year inflation compensation from swaps for the longer view instead.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import pandas as pd

from chilelatido.site.data import Data

BASE_START = pd.Timestamp("2013-01-01")  # the history each series is scored against (or since it starts)
CAP = 4.0
SCALE = 1.4826  # times the median absolute deviation: the standard deviation of normal data
MIN_SHARE = 0.6
CARRY = 2


def monthly(s: pd.Series | None) -> pd.Series | None:
    """A series by month (month-start dates), keeping each month's last value."""
    if s is None:
        return None
    s = s.dropna().sort_index()
    if s.empty:
        return None
    s = s.copy()
    s.index = s.index.to_period("M").to_timestamp()
    return s[~s.index.duplicated(keep="last")]


def yoy(s: pd.Series | None) -> pd.Series | None:
    """12-month percent change, matching each month with the same month a year earlier."""
    m = monthly(s)
    if m is None:
        return None
    before = m.shift(12, freq="MS").reindex(m.index)
    return ((m / before - 1) * 100).dropna()


def change12(s: pd.Series | None) -> pd.Series | None:
    """Change over 12 months, in the series' own units (percentage points for a rate)."""
    m = monthly(s)
    if m is None:
        return None
    return (m - m.shift(12, freq="MS").reindex(m.index)).dropna()


def ann3(s: pd.Series | None) -> pd.Series | None:
    """The last three months against the three before, annualized, % (for seasonally adjusted series)."""
    m = monthly(s)
    if m is None:
        return None
    three = m.rolling(3, min_periods=3).mean()
    before = three.shift(3, freq="MS").reindex(three.index)
    return (((three / before) ** 4 - 1) * 100).dropna()


def sum3_yoy(s: pd.Series | None) -> pd.Series | None:
    """The last three months' sum against the same three months a year earlier, %."""
    m = monthly(s)
    if m is None:
        return None
    m = m.asfreq("MS")
    three = m.rolling(3, min_periods=3).sum()
    return ((three / three.shift(12) - 1) * 100).dropna()


def level(s: pd.Series | None) -> pd.Series | None:
    return monthly(s)


def month_mean(s: pd.Series | None) -> pd.Series | None:
    """A daily series' average for each month."""
    if s is None or s.dropna().empty:
        return None
    s = s.dropna().sort_index()
    return s.groupby(s.index.to_period("M").to_timestamp()).mean()


def _core_pace(d: Data) -> pd.Series | None:
    from chilelatido.seasonal import adjust, annualized

    return monthly(annualized(adjust(d("cpi_core_sv"))))


def _breakeven(d: Data) -> pd.Series | None:
    from chilelatido.site.home import breakeven_2y

    return month_mean(breakeven_2y(d))


def mean_of(*series: pd.Series | None) -> pd.Series | None:
    present = [monthly(s) for s in series if s is not None]
    if not present or any(p is None for p in present):
        return None
    return pd.concat(present, axis=1).dropna().mean(axis=1)


@dataclass(frozen=True)
class Component:
    key: str  # an id for tables, tests and the replication folder
    es: str
    en: str
    unit: str  # how the reading is shown: "%", "pp" or "" (an index level)
    sign: int  # +1 when a higher reading means stronger activity or more inflation pressure
    build: Callable[[Data], pd.Series | None]
    es_in: str = ""  # the name inside a sentence
    en_in: str = ""


def _retail(d: Data) -> pd.Series | None:
    from chilelatido.site.home import real_retail_yoy

    return monthly(real_retail_yoy(d))


ACTIVITY = [
    Component("imacec_nonmining_yoy", "Imacec no minero, variación en 12 meses", "Non-mining IMACEC, 12-month change",
              "%", 1, lambda d: yoy(d("imacec_nonmining")),
              es_in="el Imacec no minero en 12 meses", en_in="non-mining IMACEC over 12 months"),
    Component("imacec_nonmining_3m", "Imacec no minero desestacionalizado, 3 meses anualizado",
              "Non-mining IMACEC, seasonally adjusted, 3 months annualized", "%", 1, lambda d: ann3(d("imacec_nonmining_sa")),
              es_in="el Imacec no minero de los últimos 3 meses", en_in="non-mining IMACEC over the last 3 months"),
    Component("retail_real", "Ventas minoristas reales (IVDCM), 28 días frente a un año antes",
              "Real retail sales (IVDCM), 28 days against a year earlier", "%", 1, _retail,
              es_in="las ventas minoristas reales", en_in="real retail sales"),
    Component("imce_nonmining", "Confianza empresarial sin minería (IMCE)", "Business confidence excluding mining (IMCE)",
              "", 1, lambda d: level(d("imce_nonmining")),
              es_in="la confianza empresarial", en_in="business confidence"),
    Component("ipec", "Confianza de los consumidores (IPEC)", "Consumer confidence (IPEC)", "", 1, lambda d: level(d("ipec")),
              es_in="la confianza de los consumidores", en_in="consumer confidence"),
    Component("job_ads_yoy", "Avisos laborales de internet, variación en 12 meses", "Internet job ads, 12-month change",
              "%", 1, lambda d: yoy(d("iali")),
              es_in="los avisos laborales", en_in="job ads"),
    Component("unemployment_change", "Tasa de desocupación, cambio en 12 meses", "Unemployment rate, 12-month change",
              "pp", -1, lambda d: change12(d("unemployment")),
              es_in="el cambio de la desocupación", en_in="the change in unemployment"),
    Component("employment_yoy", "Ocupados, variación en 12 meses", "Employment, 12-month change", "%", 1,
              lambda d: yoy(d("employed_sa")),
              es_in="el empleo", en_in="employment"),
    Component("power_yoy", "Generación eléctrica, variación en 12 meses", "Power generation, 12-month change", "%", 1,
              lambda d: yoy(d("power_generation")),
              es_in="la generación eléctrica", en_in="power generation"),
    Component("construction_yoy", "Actividad de la construcción (Imacon), variación en 12 meses",
              "Construction activity (IMACON), 12-month change", "%", 1, lambda d: yoy(d("imacon")),
              es_in="la construcción", en_in="construction"),
    Component("capital_imports", "Importaciones de bienes de capital, 3 meses frente a un año antes",
              "Capital goods imports, 3 months against a year earlier", "%", 1, lambda d: sum3_yoy(d("imports_capital")),
              es_in="las importaciones de bienes de capital", en_in="capital goods imports"),
]

INFLATION = [
    Component("cpi_yoy", "IPC, variación en 12 meses (INE)", "CPI, 12-month change (INE)", "%", 1,
              lambda d: level(d("cpi_yoy")),
              es_in="el IPC", en_in="the CPI"),
    Component("core_sv_yoy", "IPC sin volátiles, variación en 12 meses", "CPI excluding volatile items, 12-month change",
              "%", 1, lambda d: level(d("cpi_core_sv_yoy")),
              es_in="el IPC sin volátiles", en_in="the CPI excluding volatile items"),
    Component("core_pace_3m", "IPC sin volátiles desestacionalizado, 3 meses anualizado",
              "CPI excluding volatile items, seasonally adjusted, 3 months annualized", "%", 1, _core_pace,
              es_in="el ritmo de 3 meses del IPC sin volátiles", en_in="core inflation's 3-month pace"),
    Component("services_sv_yoy", "Servicios sin volátiles, variación en 12 meses",
              "Services excluding volatile items, 12-month change", "%", 1, lambda d: level(d("cpi_services_sv_yoy")),
              es_in="los servicios sin volátiles", en_in="services excluding volatile items"),
    Component("goods_sv_yoy", "Bienes sin volátiles, variación en 12 meses", "Goods excluding volatile items, 12-month change",
              "%", 1, lambda d: level(d("cpi_goods_sv_yoy")),
              es_in="los bienes sin volátiles", en_in="goods excluding volatile items"),
    Component("expected_11m", "Inflación esperada a 11 meses (EEE)", "Expected inflation 11 months ahead (EEE)", "%", 1,
              lambda d: level(d("eee_infl_11m")),
              es_in="la inflación que esperan los economistas (EEE)", en_in="economists' expected inflation (EEE)"),
    Component("breakeven_2y", "Compensación inflacionaria a 2 años (swaps), promedio del mes",
              "2-year inflation compensation (swaps), monthly average", "%", 1, _breakeven,
              es_in="la compensación inflacionaria a 2 años", en_in="2-year inflation compensation"),
    Component("firms_expected", "Inflación que esperan las empresas en 12 meses (IMCE)",
              "Inflation firms expect over 12 months (IMCE)", "%", 1,
              lambda d: mean_of(d("imce_infl_commerce"), d("imce_infl_industry")),
              es_in="la inflación que esperan las empresas", en_in="the inflation firms expect"),
    Component("wages_yoy", "Remuneraciones nominales (IR), variación en 12 meses", "Nominal wages (IR), 12-month change",
              "%", 1, lambda d: yoy(d("wages_ir")),
              es_in="los salarios", en_in="wages"),
]

THEMES = {"activity": ACTIVITY, "inflation": INFLATION}


COUNTS = {5: ("cinco", "five"), 6: ("seis", "six"), 7: ("siete", "seven"), 8: ("ocho", "eight"), 9: ("nueve", "nine"),
          10: ("diez", "ten"), 11: ("once", "eleven"), 12: ("doce", "twelve")}


def count_words(f, n: int) -> str:
    """A small count in words in the page's language ("once", "eleven"), digits beyond the table."""
    es, en = COUNTS.get(n, (str(n), str(n)))
    return f.t(es, en)


def equation(f, signed: bool = False) -> str:
    """The standardization as a short equation, on one line (non-breaking spaces): z = (x − mediana) / (1,4826 × DAM),
    with the sign s in front for Métodos."""
    scale = f.num(SCALE, 4)
    lead = "s × " if signed else ""
    text = f.t(f"z = {lead}(x − mediana) / ({scale} × DAM)", f"z = {lead}(x − median) / ({scale} × MAD)")
    return text.replace(" ", "\u00a0")


def robust_z(s: pd.Series, sign: int = 1) -> tuple[pd.Series, float, float]:
    """(scores, median, scale): each reading against the series' history since BASE_START (or since it starts)."""
    base = s[s.index >= BASE_START]
    if len(base) < 24:
        base = s
    median = float(base.median())
    scale = SCALE * float((base - median).abs().median())
    if not scale > 0:
        return pd.Series(dtype=float), median, scale
    return (sign * (s - median) / scale).clip(-CAP, CAP), median, scale


@dataclass
class Composite:
    index: pd.Series  # the composite by month
    scores: pd.DataFrame  # each series' score by month (latest reading carried up to CARRY months)
    readings: dict[str, pd.Series]  # each series' readings by month
    stats: dict[str, tuple[float, float]]  # each series' (median, scale)
    components: list[Component]


def composite(d: Data, theme: str) -> Composite | None:
    components = THEMES[theme]
    readings, scores, stats = {}, {}, {}
    for c in components:
        s = c.build(d)
        if s is None or len(s.dropna()) < 24:
            continue
        s = s.dropna()
        z, median, scale = robust_z(s, c.sign)
        if z.empty:
            continue
        readings[c.key], scores[c.key], stats[c.key] = s, z, (median, scale)
    if len(scores) < MIN_SHARE * len(components):
        return None
    own = pd.DataFrame(scores).sort_index()
    months = pd.date_range(own.index.min(), own.index.max(), freq="MS")
    own = own.reindex(months)
    carried = own.ffill(limit=CARRY)
    enough = own.notna().sum(axis=1) >= MIN_SHARE * len(components)
    if not enough.any():
        return None
    last = enough[enough].index.max()
    index = carried.mean(axis=1).where(carried.notna().sum(axis=1) >= MIN_SHARE * len(components))
    index = index[(index.index <= last) & (index.index >= BASE_START)].dropna()
    return Composite(index, carried.loc[:last], readings, stats, [c for c in components if c.key in scores])


def lower_first(name: str) -> str:
    """A series name inside a sentence: lowercase first letter, unless the first word is a name or an acronym."""
    first = name.split(" ")[0].strip(",")
    if first in {"Imacec", "IMACEC", "IPC", "CPI"} or first.isupper():
        return name
    return name[0].lower() + name[1:]


def listed(name: str) -> str:
    """A series name as one item of a comma-separated list: its own comma goes into parentheses.
    "Imacec no minero, variación en 12 meses" -> "Imacec no minero (variación en 12 meses)"."""
    head, sep, tail = name.partition(", ")
    if not sep:
        return name
    if head.endswith(")"):
        return f"{head[:-1]}, {tail})"
    return f"{head} ({tail.replace(' (', ', ').replace(')', '')})"


def listing(names: list[str], conjunction: str) -> str:
    """Names joined with commas and a final conjunction ("y" or "and"), each made safe for the list by listed()."""
    items = [listed(n) for n in names]
    if len(items) < 2:
        return "".join(items)
    return ", ".join(items[:-1]) + f" {conjunction} " + items[-1]


QUADRANTS = {  # (inflation above typical, activity above typical): Spanish, English
    (True, False): ("menos actividad y más inflación que lo típico", "weaker activity and higher inflation than typical"),
    (True, True): ("más actividad y más inflación que lo típico", "stronger activity and higher inflation than typical"),
    (False, False): ("menos actividad y menos inflación que lo típico", "weaker activity and lower inflation than typical"),
    (False, True): ("más actividad y menos inflación que lo típico", "stronger activity and lower inflation than typical"),
}


def _reading_text(f, c: Component, value: float) -> str:
    if c.unit == "%":
        return f.pct(value, 1, signed=c.key not in {"cpi_yoy", "core_sv_yoy", "services_sv_yoy", "goods_sv_yoy",
                                                     "expected_11m", "breakeven_2y", "firms_expected"})
    if c.unit == "pp":
        return f.pp(value)
    return f.num(value, 1)


def components_grid(f, comp: Composite):
    """What goes into the indicator's latest month: each series' reading for that month (or the one it carries, for a
    series published later), its month and its score, so the scores average to the indicator. A reading newer than the
    indicator's month waits until the indicator gets there."""
    from chilelatido.site.sections import Grid

    t = f.t
    last = comp.index.index[-1]
    rows = []
    for c in comp.components:
        r = comp.readings[c.key]
        r = r[r.index <= last]
        if r.empty:
            continue
        z = comp.scores[c.key].get(last, float("nan"))
        rows.append([t(c.es, c.en), _reading_text(f, c, float(r.iloc[-1])), f.period(r.index[-1], "MONTHLY"),
                     f.num(float(z), 1, signed=True)])
    month = f.period(last, "MONTHLY")
    return Grid(t(f"Series del indicador en {month}", f"The indicator's series in {month}"),
                [t("Serie", "Series"), t("Dato", "Reading"), t("Período", "Period"), t("Puntaje", "Score")], rows,
                t(f"Puntaje (z): el dato menos la mediana de la serie desde 2013, dividido por {f.num(SCALE, 4)} veces su "
                  "desviación absoluta mediana, con signo para que positivo sea más actividad o más presión de precios. "
                  f"Tope de ±4. El indicador de {month} es el promedio de estos puntajes. Una serie que se publica más tarde "
                  "entra con su último dato.",
                  f"Score (z): the reading minus the series' median since 2013, divided by {f.num(SCALE, 4)} times its "
                  "median absolute deviation, signed so that positive means stronger activity or more price pressure. "
                  f"Capped at ±4. The indicator for {month} is the average of these scores. A series published later "
                  "enters with its latest reading."))


def composite_section(d: Data, f, theme: str):
    """The composite's section on Actividad (theme activity) or Inflación (theme inflation)."""
    from chilelatido.site.charts import chart
    from chilelatido.site.home import Panel
    from chilelatido.site.sections import Section

    t = f.t
    comp = composite(d, theme)
    if comp is None:
        return None
    when = comp.index.index[-1]
    value = float(comp.index.iloc[-1])
    month = f.period(when, "MONTHLY")
    latest = {c.key: float(comp.scores[c.key].get(when, float("nan"))) for c in comp.components}
    named = sorted([(latest[c.key], c) for c in comp.components if latest[c.key] == latest[c.key]], key=lambda p: p[0])
    low, high = named[0], named[-1]
    year_ago = comp.index.get(when - pd.DateOffset(months=12), float("nan"))
    count = count_words(f, len(comp.components))
    count = count[0].upper() + count[1:]
    if theme == "activity":
        title = t("Indicador compuesto de actividad", "Composite activity indicator")
        what_es, what_en = "actividad", "activity"
        intro = t(f"{count} series de producción, ventas, empleo y confianza, leídas juntas.",
                  f"{count} series on output, sales, jobs and confidence, read together.")
    else:
        title = t("Indicador compuesto de inflación", "Composite inflation indicator")
        what_es, what_en = "inflación", "inflation"
        intro = t(f"{count} series de precios, expectativas y salarios, leídas juntas.",
                  f"{count} series on prices, expectations and wages, read together.")
    reading = t(
        f"En {month}, el indicador compuesto de {what_es} estuvo en {f.num(value, 1, signed=True)} desviaciones frente a un "
        f"mes típico desde 2013 ({f.num(year_ago, 1, signed=True)} un año antes). Puntaje más bajo: {low[1].es_in} "
        f"({f.num(low[0], 1, signed=True)}). Más alto: {high[1].es_in} ({f.num(high[0], 1, signed=True)}).",
        f"In {month}, the composite {what_en} indicator stood at {f.num(value, 1, signed=True)} deviations from a typical "
        f"month since 2013 ({f.num(year_ago, 1, signed=True)} a year earlier). Lowest score: {low[1].en_in} "
        f"({f.num(low[0], 1, signed=True)}). Highest: {high[1].en_in} ({f.num(high[0], 1, signed=True)}).")
    ident = "compuesto" if theme == "activity" else "compuesto-inflacion"
    return Section(ident, t("Indicador compuesto", "Composite indicator"), intro, [Panel(
        title, reading,
        [chart(f, f"chart-composite-{theme}", t("Desviaciones frente a un mes típico desde 2013",
                                               "Deviations from a typical month since 2013"),
               [(title, comp.index, 1)], since="2013-01-01", start="2013-01-01", unit="", decimals=1, signed=True,
               fmt=lambda v: f.num(v, 1, signed=True), refs=[{"name": "", "value": 0}])],
        t(f"Cada serie se estandariza frente a su propia historia desde 2013 (o desde que existe): {equation(f)}, donde x "
          "es el dato del mes y DAM es la desviación absoluta mediana. El indicador es el promedio de los puntajes z. Un mes "
          "necesita el 60% de las series con dato propio. Una serie que se publica más tarde repite su último dato hasta "
          "dos meses. Métodos explica el cálculo.",
          f"Each series is standardized against its own history since 2013 (or since it starts): {equation(f)}, where x "
          "is the month's reading and MAD is the median absolute deviation. The indicator is the average of the z-scores. "
          "A month needs 60% of the series with their own reading. A series published later repeats its latest reading "
          "for up to two months. Methods explains the calculation."),
    )], grids=[components_grid(f, comp)])


def extreme_since(s: pd.Series) -> tuple[str, pd.Timestamp | None] | None:
    """Whether the latest reading is the furthest from typical on its side in at least a year: ("record", None) when no
    earlier month went as far, ("since", month) for the last month that did, a year or more before, else None."""
    s = s.dropna()
    if len(s) < 13:
        return None
    value, earlier = float(s.iloc[-1]), s.iloc[:-1]
    as_far = earlier[earlier <= value] if value < 0 else earlier[earlier >= value]
    if as_far.empty:
        return ("record", None)
    when = as_far.index[-1]
    return ("since", when) if when <= s.index[-1] - pd.DateOffset(months=12) else None


def compass_panel(d: Data, f):
    """The home page's summary of the cycle: the activity and inflation indicators month by month since 2013, each in
    deviations from a typical month (zero), with where they stand now against each other."""
    from chilelatido.site.charts import chart
    from chilelatido.site.home import Panel

    t = f.t
    act, infl = composite(d, "activity"), composite(d, "inflation")
    if act is None or infl is None:
        return None
    a, i = act.index.dropna(), infl.index.dropna()
    if len(a) < 13 or len(i) < 13:
        return None
    a_when, a_val = a.index[-1], float(a.iloc[-1])
    i_when, i_val = i.index[-1], float(i.iloc[-1])
    es, en = QUADRANTS[(i_val > 0, a_val > 0)]

    def extreme(series, value):
        found = extreme_since(series)
        if found is None:
            return "", ""
        side_es, side_en = ("bajo", "lowest") if value < 0 else ("alto", "highest")
        if found[0] == "record":
            return (f", el más {side_es} desde que empieza la serie, en 2013",
                    f", its {side_en} since the series starts, in 2013")
        when = f.period(found[1], "MONTHLY")
        return f", el más {side_es} desde {when}", f", its {side_en} since {when}"

    a_es, a_en = extreme(a, a_val)
    i_es, i_en = extreme(i, i_val)
    n_act, n_infl = count_words(f, len(act.components)), count_words(f, len(infl.components))
    lines = [(t("Actividad", "Activity"), a, 1), (t("Inflación", "Inflation"), i, 2)]
    return Panel(
        t("Dónde está la economía", "Where the economy stands"),
        t(f"En {f.period(a_when, 'MONTHLY')}, el indicador compuesto de actividad estaba en {f.num(a_val, 1, signed=True)} "
          f"desviaciones frente a un mes típico desde 2013{a_es}. El de inflación estaba en {f.num(i_val, 1, signed=True)} "
          f"en {f.period(i_when, 'MONTHLY')}{i_es}. En suma, {es}.",
          f"In {f.period(a_when, 'MONTHLY')}, the composite activity indicator stood at {f.num(a_val, 1, signed=True)} "
          f"deviations from a typical month since 2013{a_en}. The inflation one stood at {f.num(i_val, 1, signed=True)} in "
          f"{f.period(i_when, 'MONTHLY')}{i_en}. In short, {en}."),
        [chart(f, "chart-compass", t("Indicadores compuestos, desviaciones frente a un mes típico desde 2013",
                                     "Composite indicators, deviations from a typical month since 2013"),
               lines, since="2013-01-01", start="2013-01-01", unit="", decimals=1, signed=True,
               fmt=lambda v: f.num(v, 1, signed=True), refs=[{"name": "", "value": 0}])],
        t(f"Cada serie se estandariza frente a su propia historia desde 2013: {equation(f)}, donde x es el dato del mes y "
          "DAM es la desviación absoluta mediana. El denominador es una desviación estándar robusta: con datos normales es "
          "igual a la habitual, pero no la agrandan meses extremos como los de 2020. Cada indicador promedia los puntajes z "
          f"de sus series, {n_act} de actividad y {n_infl} de inflación. Cero es un mes típico. Arriba de cero, más "
          "actividad o más presión de precios que lo habitual. El detalle está en Actividad e Inflación.",
          f"Each series is standardized against its own history since 2013: {equation(f)}, where x is the month's reading "
          "and MAD is the median absolute deviation. The denominator is a robust standard deviation: for normal data it "
          "equals the usual one, but extreme months such as 2020's do not inflate it. Each indicator averages the z-scores "
          f"of its series, {n_act} for activity and {n_infl} for inflation. Zero is a typical month. Above zero, more "
          "activity or more price pressure than usual. The details are on Activity and Inflation."),
        link=("actividad", "compuesto", t("Indicador compuesto de actividad", "Composite activity indicator")),
    )
