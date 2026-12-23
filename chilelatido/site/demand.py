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

DEMAND = [  # registry key, Spanish, English, depth
    ("demand_domestic_sa", "Demanda interna", "Domestic demand", 0),
    ("consumption_private_sa", "Consumo privado", "Private consumption", 1),
    ("consumption_durables_sa", "Bienes durables", "Durable goods", 2),
    ("consumption_nondurables_sa", "Bienes no durables", "Non-durable goods", 2),
    ("consumption_services_sa", "Servicios", "Services", 2),
    ("consumption_government_sa", "Consumo de gobierno", "Government consumption", 1),
    ("investment_sa", "Inversión (formación bruta de capital fijo)", "Investment (gross fixed capital formation)", 1),
    ("investment_construction_sa", "Construcción y otras obras", "Construction and other works", 2),
    ("investment_machinery_sa", "Maquinaria y equipo", "Machinery and equipment", 2),
    ("exports_gs_sa", "Exportaciones de bienes y servicios", "Exports of goods and services", 0),
    ("imports_gs_sa", "Importaciones de bienes y servicios", "Imports of goods and services", 0),
    ("gdp_sa", "PIB", "GDP", 0),
]


def changes(s: pd.Series | None) -> tuple[pd.Series, pd.Series]:
    """(quarterly change annualized, change against four quarters earlier), in percent, for a seasonally adjusted
    quarterly volume."""
    if s is None or len(s) < 5:
        empty = pd.Series(dtype=float)
        return empty, empty
    s = s.sort_index()
    return metrics.annualized(s, 1, "QUARTERLY"), metrics.pct_change(s, 4)


def demand_section(d: Data, f: F) -> Section | None:
    t = f.t
    demand, gdp = d("demand_domestic_sa"), d("gdp_sa")
    if demand is None or gdp is None or len(demand) < 5:
        return None
    when = demand.index[-1]
    quarter = f.period(when, "QUARTERLY")
    rows = []
    values = {}
    for key, es, en, depth in DEMAND:
        quarterly, yearly = changes(d(key))
        q = float(quarterly.get(when, float("nan")))
        y = float(yearly.get(when, float("nan")))
        values[key] = (q, y)
        rows.append([SUB * depth + t(es, en), f.pct(q, 1, True), f.pct(y, 1, True)])
    dd_q, dd_y = values["demand_domestic_sa"]
    gdp_q, _ = values["gdp_sa"]
    c_q, _ = values["consumption_private_sa"]
    i_q, _ = values["investment_sa"]
    reading = t(
        f"En el {quarter}, la demanda interna desestacionalizada varió {f.pct(dd_q, 1, True)} a tasa anualizada "
        f"({f.pct(dd_y, 1, True)} frente a un año antes), y el PIB {f.pct(gdp_q, 1, True)}. El consumo privado varió "
        f"{f.pct(c_q, 1, True)} y la inversión {f.pct(i_q, 1, True)}.",
        f"In {quarter}, seasonally adjusted domestic demand changed {f.pct(dd_q, 1, True)} at an annualized rate "
        f"({f.pct(dd_y, 1, True)} against a year earlier), and GDP {f.pct(gdp_q, 1, True)}. Private consumption changed "
        f"{f.pct(c_q, 1, True)} and investment {f.pct(i_q, 1, True)}.")
    lines = []
    for i, key in enumerate(["gdp_sa", "demand_domestic_sa", "consumption_private_sa", "investment_sa"]):
        _, yearly = changes(d(key))
        if not yearly.dropna().empty:
            name = next(t(es, en) for k, es, en, _ in DEMAND if k == key)
            lines.append((name.split(" (")[0], yearly.dropna(), i + 1))
    grid = Grid(t(f"Componentes del gasto, {quarter}, %", f"Expenditure components, {quarter}, %"),
                [t("Componente", "Component"), t("Trimestre anualizado", "Quarter annualized"),
                 t("Frente a un año antes", "Against a year earlier")], rows,
                t("Volúmenes encadenados desestacionalizados del Banco Central (referencia 2018). La demanda interna incluye "
                  "la variación de existencias, que no se muestra aparte.",
                  "The Banco Central's seasonally adjusted chained volumes (2018 reference). Domestic demand includes the "
                  "change in inventories, not shown separately."))
    return Section("demanda", t("Demanda", "Demand"), t(
        "Quién gasta: hogares, gobierno, inversión y el resto del mundo, según las cuentas nacionales.",
        "Who spends: households, government, investment and the rest of the world, according to the national accounts."),
        [Panel(
            t("Demanda interna", "Domestic demand"), reading,
            [chart(f, "chart-demand", t("Variación frente al mismo trimestre del año anterior, desestacionalizado, %",
                                        "Change against the same quarter a year earlier, seasonally adjusted, %"),
                   lines, since="2019-01-01", xfmt="quarter", frequency="QUARTERLY", rows=12,
                   fmt=lambda x: f.pct(x, 1, True), refs=[{"name": "", "value": 0}])],
            t("La demanda interna suma el consumo de hogares y gobierno, la inversión y la variación de existencias; el PIB "
              "le agrega las exportaciones y le resta las importaciones.",
              "Domestic demand adds household and government consumption, investment and the change in inventories; GDP "
              "adds exports and subtracts imports."),
        )], grids=[grid])

