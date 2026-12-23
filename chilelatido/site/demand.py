"""Domestic demand and its components on the Actividad page: the Banco Central's quarterly national accounts by
expenditure, seasonally adjusted chained volumes (2018 reference), in the spirit of Econvitals' final sales to
private domestic purchasers."""

from __future__ import annotations

import pandas as pd

from chilelatido import metrics
from chilelatido.site.charts import chart
from chilelatido.site.data import Data
from chilelatido.site.fmt import F
from chilelatido.site.home import Panel
from chilelatido.site.sections import Grid, Section

SUB = "\u2003"  # an em space indents a component under its total (HTML keeps it)

DEMAND = [  # seasonally adjusted key, original-series key, Spanish, English, depth
    ("demand_domestic_sa", "demand_domestic", "Demanda interna", "Domestic demand", 0),
    ("consumption_private_sa", "consumption_private", "Consumo privado", "Private consumption", 1),
    ("consumption_durables_sa", "consumption_durables", "Bienes durables", "Durable goods", 2),
    ("consumption_nondurables_sa", "consumption_nondurables", "Bienes no durables", "Non-durable goods", 2),
    ("consumption_services_sa", "consumption_services", "Servicios", "Services", 2),
    ("consumption_government_sa", "consumption_government", "Consumo de gobierno", "Government consumption", 1),
    ("investment_sa", "investment", "Inversión (formación bruta de capital fijo)", "Investment (gross fixed capital formation)", 1),
    ("investment_construction_sa", "investment_construction", "Construcción y otras obras", "Construction and other works", 2),
    ("investment_machinery_sa", "investment_machinery", "Maquinaria y equipo", "Machinery and equipment", 2),
    ("exports_gs_sa", "exports_gs", "Exportaciones de bienes y servicios", "Exports of goods and services", 0),
    ("imports_gs_sa", "imports_gs", "Importaciones de bienes y servicios", "Imports of goods and services", 0),
    ("gdp_sa", "gdp_q", "PIB", "GDP", 0),
]


def quarterly_annualized(s: pd.Series | None) -> pd.Series:
    """The quarterly change of a seasonally adjusted volume, annualized, %."""
    if s is None or len(s) < 2:
        return pd.Series(dtype=float)
    return metrics.annualized(s.sort_index(), 1, "QUARTERLY")


def year_change(s: pd.Series | None) -> pd.Series:
    """The change of an original (unadjusted) quarterly volume against the same quarter a year earlier, %, as the
    Banco Central reports it."""
    if s is None or len(s) < 5:
        return pd.Series(dtype=float)
    return metrics.pct_change(s.sort_index(), 4)


GDP_PARTS = [  # key (or "net_exports"), slot, Spanish, English, Spanish in a sentence, English in a sentence
    ("gdp_contrib_households", 1, "Consumo de hogares", "Household consumption",
     "el consumo de los hogares", "household consumption"),
    ("gdp_contrib_investment", 2, "Inversión", "Investment", "la inversión", "investment"),
    ("gdp_contrib_inventories", 3, "Existencias", "Inventories", "la variación de existencias", "the change in inventories"),
    ("net_exports", 4, "Exportaciones netas", "Net exports", "las exportaciones netas", "net exports"),
    ("gdp_contrib_government", 0, "Consumo de gobierno", "Government consumption",
     "el consumo de gobierno", "government consumption"),
]


def gdp_contributions(d: Data) -> pd.DataFrame | None:
    """The Banco Central's contributions to GDP's change against the same quarter a year earlier, in percentage points
    (original series, 2018 reference, since 2014), one column per part of GDP_PARTS plus "total" (GDP's change).

    The Banco Central publishes the imports' contribution with the sign of their growth; GDP subtracts imports, so net
    exports are the exports' contribution minus the imports'. The parts add up to the total."""
    keys = ["gdp_contrib_households", "gdp_contrib_government", "gdp_contrib_investment", "gdp_contrib_inventories",
            "gdp_contrib_exports", "gdp_contrib_imports", "gdp_contrib_total"]
    series = {key: d(key) for key in keys}
    if any(s is None or s.dropna().empty for s in series.values()):
        return None
    frame = pd.DataFrame(series).dropna()
    if frame.empty:
        return None
    out = pd.DataFrame({key: frame[key] for key, *_ in GDP_PARTS if key != "net_exports"})
    out["net_exports"] = frame["gdp_contrib_exports"] - frame["gdp_contrib_imports"]
    out["total"] = frame["gdp_contrib_total"]
    return out[[key for key, *_ in GDP_PARTS] + ["total"]]


def gdp_contributions_panel(d: Data, f: F) -> Panel | None:
    t = f.t
    parts = gdp_contributions(d)
    if parts is None:
        return None
    when = parts.index[-1]
    quarter = f.period(when, "QUARTERLY")
    now = parts.loc[when]
    named = [(now[key], es_in, en_in) for key, _, _, _, es_in, en_in in GDP_PARTS]
    up = max(named, key=lambda r: r[0])
    down = min(named, key=lambda r: r[0])
    bits_es, bits_en = [], []
    if up[0] > 0:
        bits_es.append(f"lo que más aportó fue {up[1]} ({f.pp(up[0])})")
        bits_en.append(f"{up[2]} added the most ({f.pp(up[0])})")
    if down[0] < 0:
        bits_es.append(f"lo que más restó, {down[1]} ({f.pp(down[0])})")
        bits_en.append(f"{down[2]} took away the most ({f.pp(down[0])})")
    reading = t(
        f"El PIB varió {f.pct(now['total'], 1, True)} en el {quarter} frente al mismo trimestre de un año antes"
        + (": " + " y ".join(bits_es) if bits_es else "") + ".",
        f"GDP changed {f.pct(now['total'], 1, True)} in {quarter} against the same quarter a year earlier"
        + (": " + " and ".join(bits_en) if bits_en else "") + ".")
    lines = [(t(es, en), parts[key], slot, "stack") for key, slot, es, en, _, _ in GDP_PARTS]
    lines.append((t("PIB", "GDP"), parts["total"], 0, "total"))
    return Panel(
        t("Aportes al crecimiento del PIB", "Contributions to GDP growth"), reading,
        [chart(f, "chart-gdp-contributions", t("Variación del PIB frente a un año antes y aporte de cada componente del "
                                               "gasto, puntos porcentuales",
                                               "GDP's change against a year earlier and each expenditure component's "
                                               "contribution, percentage points"),
               lines, since="2022-01-01", start="2014-01-01", unit=" pp", decimals=1, signed=True, xfmt="quarter",
               frequency="QUARTERLY", rows=12, fmt=lambda v: f.pp(v), refs=[{"name": "", "value": 0}])],
        t("Contribuciones publicadas por el Banco Central (series originales, referencia 2018, desde 2014). Las barras "
          "apiladas suman la variación del PIB (la línea). Exportaciones netas: el aporte de las exportaciones menos el de "
          "las importaciones, que el Banco Central publica con el signo de su crecimiento.",
          "Contributions published by the Banco Central (original series, 2018 reference, since 2014). The stacked bars "
          "add up to GDP's change (the line). Net exports: the exports' contribution minus the imports', which the "
          "Banco Central publishes with the sign of their growth."),
    )


def demand_section(d: Data, f: F) -> Section | None:
    t = f.t
    demand, gdp = d("demand_domestic_sa"), d("gdp_sa")
    if demand is None or gdp is None or len(demand) < 5:
        return None
    when = demand.index[-1]
    quarter = f.period(when, "QUARTERLY")
    rows = []
    values = {}
    for key, original, es, en, depth in DEMAND:
        q = float(quarterly_annualized(d(key)).get(when, float("nan")))
        y = float(year_change(d(original)).get(when, float("nan")))
        values[key] = (q, y)
        rows.append([SUB * depth + t(es, en), f.pct(q, 1, True), f.pct(y, 1, True)])
    dd_q, dd_y = values["demand_domestic_sa"]
    _, gdp_y = values["gdp_sa"]
    _, c_y = values["consumption_private_sa"]
    _, i_y = values["investment_sa"]
    reading = t(
        f"En el {quarter}, la demanda interna varió {f.pct(dd_y, 1, True)} frente al mismo trimestre del año anterior y el "
        f"PIB {f.pct(gdp_y, 1, True)}. El consumo privado varió {f.pct(c_y, 1, True)} y la inversión {f.pct(i_y, 1, True)}. "
        f"Desestacionalizada, la demanda interna varió {f.pct(dd_q, 1, True)} a tasa anualizada respecto del trimestre "
        f"anterior.",
        f"In {quarter}, domestic demand changed {f.pct(dd_y, 1, True)} against the same quarter a year earlier and GDP "
        f"{f.pct(gdp_y, 1, True)}. Private consumption changed {f.pct(c_y, 1, True)} and investment {f.pct(i_y, 1, True)}. "
        f"Seasonally adjusted, domestic demand changed {f.pct(dd_q, 1, True)} at an annualized rate from the previous "
        f"quarter.")
    lines = []
    for i, key in enumerate(["gdp_q", "demand_domestic", "consumption_private", "investment"]):
        yearly = year_change(d(key)).dropna()
        if not yearly.empty:
            name = next(t(es, en) for _, k, es, en, _ in DEMAND if k == key)
            lines.append((name.split(" (")[0], yearly, i + 1))
    grid = Grid(t(f"Componentes del gasto, {quarter}, %", f"Expenditure components, {quarter}, %"),
                [t("Componente", "Component"), t("Trimestre anualizado", "Quarter annualized"),
                 t("Frente a un año antes", "Against a year earlier")], rows,
                t("Volúmenes encadenados del Banco Central (referencia 2018): el trimestre anualizado, con las series "
                  "desestacionalizadas. La comparación con un año antes, con las series originales, como las informa el Banco "
                  "Central. La demanda interna incluye la variación de existencias, que no se muestra aparte.",
                  "The Banco Central's chained volumes (2018 reference): the annualized quarter from the seasonally adjusted "
                  "series. The comparison with a year earlier from the original series, as the Banco Central reports it. "
                  "Domestic demand includes the change in inventories, not shown separately."))
    return Section("demanda", t("Demanda", "Demand"), t(
        "Quién gasta: hogares, gobierno, inversión y el resto del mundo, según las cuentas nacionales.",
        "Who spends: households, government, investment and the rest of the world, according to the national accounts."),
        [Panel(
            t("Demanda interna", "Domestic demand"), reading,
            [chart(f, "chart-demand", t("Variación frente al mismo trimestre del año anterior, %",
                                        "Change against the same quarter a year earlier, %"),
                   lines, since="2019-01-01", xfmt="quarter", frequency="QUARTERLY", rows=12,
                   fmt=lambda x: f.pct(x, 1, True), refs=[{"name": "", "value": 0}])],
            t("La demanda interna suma el consumo de hogares y gobierno, la inversión y la variación de existencias. El PIB "
              "le agrega las exportaciones y le resta las importaciones.",
              "Domestic demand adds household and government consumption, investment and the change in inventories. GDP "
              "adds exports and subtracts imports."),
        )] + [p for p in [gdp_contributions_panel(d, f)] if p is not None], grids=[grid])



def expectation_years(d: Data) -> dict[int, pd.Series]:
    """The EEE's median GDP growth expectation for each target year the registry carries (eee_gdp_<year>)."""
    out = {}
    for year in range(2020, 2036):
        s = d(f"eee_gdp_{year}")
        if s is not None and len(s):
            out[year] = s.sort_index()
    return out


def annual_growth(quarterly: pd.Series | None, year: int) -> float:
    """GDP growth in a calendar year from an unadjusted quarterly volume: the year's four quarters against the
    previous year's, %, or NaN when a quarter is missing."""
    if quarterly is None:
        return float("nan")
    q = quarterly.sort_index()
    this, before = q[q.index.year == year], q[q.index.year == year - 1]
    if len(this) != 4 or len(before) != 4:
        return float("nan")
    return float(this.sum() / before.sum() * 100 - 100)


def growth_expectations_panel(d: Data, f: F) -> Panel | None:
    t = f.t
    years = expectation_years(d)
    if not years:
        return None
    survey = max(s.index[-1] for s in years.values())
    current = survey.year
    shown = [y for y in (current - 1, current, current + 1, current + 2) if y in years]
    latest = [(y, float(years[y][survey])) for y in shown if survey in years[y].index]
    if not latest:
        return None
    month = f.period(survey, "MONTHLY")
    parts_es = [f"{f.pct(v, 1)} para {y}" for y, v in latest]
    parts_en = [f"{f.pct(v, 1)} for {y}" for y, v in latest]

    def joined(parts: list[str], word: str) -> str:
        return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + f" {word} " + parts[-1]

    reading_es = (f"En la Encuesta de Expectativas Económicas del Banco Central de {month}, la mediana esperaba un "
                  f"crecimiento del PIB de {joined(parts_es, 'y')}.")
    reading_en = (f"In the Banco Central's Economic Expectations Survey of {month}, the median expected GDP growth of "
                  f"{joined(parts_en, 'and')}.")
    this_year = years.get(current)
    january = pd.Timestamp(year=current, month=1, day=1)
    if this_year is not None and january in this_year.index and survey in this_year.index and survey != january:
        reading_es += f" En enero esperaba {f.pct(float(this_year[january]), 1)} para {current}."
        reading_en += f" In January it expected {f.pct(float(this_year[january]), 1)} for {current}."
    previous = years.get(current - 1)
    actual = annual_growth(d("gdp_q"), current - 1)
    if previous is not None and actual == actual:
        december = pd.Timestamp(year=current - 1, month=12, day=1)
        if december in previous.index:
            reading_es += (f" Para {current - 1}, la encuesta de diciembre esperaba {f.pct(float(previous[december]), 1)}. "
                           f"Según las cuentas nacionales, el PIB creció {f.pct(actual, 1)}.")
            reading_en += (f" For {current - 1}, the December survey expected {f.pct(float(previous[december]), 1)}. "
                           f"According to the national accounts, GDP grew {f.pct(actual, 1)}.")
    lines = [(str(y), years[y], i + 1) for i, y in enumerate(shown)]
    return Panel(
        t("Crecimiento esperado", "Expected growth"), t(reading_es, reading_en),
        [chart(f, "chart-gdp-expectations", t("Crecimiento esperado del PIB en cada año, mediana de la EEE, %",
                                              "Expected GDP growth in each year, EEE median, %"),
               lines, since=f"{current - 2}-01-01", rows=12, fmt=lambda x: f.pct(x, 1))],
        t("Cada línea es un año. El eje muestra el mes de la encuesta. La EEE consulta a académicos, consultores y "
          "ejecutivos o asesores de instituciones financieras, y se publica alrededor del día 10 de cada mes.",
          "Each line is a year. The axis shows the survey month. The EEE asks academics, consultants and executives or "
          "advisers of financial institutions, and is published around the 10th of each month."),
    )


def extra_activity_rows(d: Data, f: F) -> list:
    """Rows for the Actividad page's latest-readings table beyond the front page's: domestic demand, investment,
    households and the EEE's growth expectation, each with its release date."""
    from chilelatido.site.home import _row_growth, _row_level

    t = f.t
    rows = []
    if d("demand_domestic") is not None:
        rows.append(_row_growth(d, f, "demand_domestic", t("Demanda interna, variación en 12 meses",
                                                           "Domestic demand, 12-month change"),
                                sa_mom_key="demand_domestic_sa"))
    if d("investment") is not None:
        rows.append(_row_growth(d, f, "investment", t("Inversión (FBCF), variación en 12 meses",
                                                      "Investment (GFCF), 12-month change"), sa_mom_key="investment_sa"))
    if d("hh_debt_income") is not None:
        rows.append(_row_level(d, f, "hh_debt_income", t("Deuda de los hogares, % del ingreso disponible",
                                                         "Household debt, % of disposable income"), 1))
    if d("hh_saving_rate") is not None:
        rows.append(_row_level(d, f, "hh_saving_rate", t("Ahorro de los hogares, % del ingreso disponible",
                                                         "Household saving, % of disposable income"), 1))
    years = expectation_years(d)
    if years:
        survey = max(s.index[-1] for s in years.values())
        target = survey.year + 1
        if target in years:
            rows.append(_row_level(d, f, f"eee_gdp_{target}", t(f"Crecimiento esperado del PIB en {target} (EEE, mediana)",
                                                                  f"Expected GDP growth in {target} (EEE, median)"),
                                   1, change="points", note=t("encuesta del Banco Central", "Banco Central survey")))
    return rows


def expectations_sentence(d: Data, f: F) -> str:
    """' La Encuesta de Expectativas Económicas (dic 2026) espera ... para 2027, tras ... en 2026.' or ''."""
    years = expectation_years(d)
    if not years:
        return ""
    survey = max(s.index[-1] for s in years.values())
    current, following = survey.year, survey.year + 1
    if following not in years or survey not in years[following].index:
        return ""
    nxt = float(years[following][survey])
    this = float(years[current][survey]) if current in years and survey in years[current].index else float("nan")
    month = f.period(survey, "MONTHLY")
    after_es = f", tras {f.pct(this, 1)} en {current}" if this == this else ""
    after_en = f", after {f.pct(this, 1)} in {current}" if this == this else ""
    return f.t(f" Los economistas de la encuesta del Banco Central ({month}) esperan que el PIB crezca {f.pct(nxt, 1)} en "
               f"{following}{after_es}.",
               f" Economists in the Banco Central's survey ({month}) expect GDP to grow {f.pct(nxt, 1)} in {following}"
               f"{after_en}.")
