"""Fuel prices at the pump on the Inflación page: the Comisión Nacional de Energía's monthly prices by region
(chilelatido.cne, data/cne/fuel_prices.csv), nominal pesos per liter. The chart shows the Región Metropolitana, where
about four in ten Chileans live, and a table ranks the regions for gasoline 93 in the latest month."""

from __future__ import annotations

import pandas as pd

from chilelatido.cne import ORDER
from chilelatido.site.charts import chart, level_change, year_change
from chilelatido.site.data import Data
from chilelatido.site.fmt import F, last
from chilelatido.site.home import Panel

FUELS = [  # key, Spanish, English
    ("gasoline_93", "Bencina de 93", "Gasoline 93"),
    ("diesel", "Diésel", "Diesel"),
    ("kerosene", "Parafina (kerosene)", "Kerosene"),
]
REGION_NAMES = {"rm": "Metropolitana", "r15": "Arica y Parinacota", "r01": "Tarapacá", "r02": "Antofagasta",
                "r03": "Atacama", "r04": "Coquimbo", "r05": "Valparaíso", "r06": "O'Higgins", "r07": "Maule",
                "r16": "Ñuble", "r08": "Biobío", "r09": "La Araucanía", "r14": "Los Ríos", "r10": "Los Lagos",
                "r11": "Aysén", "r12": "Magallanes"}
SINCE_SYSTEM = "2013-01-01"  # the CNE's own price information system (SERNAC's survey before)


def fuel_table(d: Data) -> pd.DataFrame | None:
    path = d.root.parent / "cne" / "fuel_prices.csv"
    if not path.exists():
        return None
    table = pd.read_csv(path, parse_dates=["month"])
    return table if not table.empty else None


def region_prices(table: pd.DataFrame, fuel: str) -> pd.DataFrame:
    """Prices by month (rows) and region code (columns) for one fuel."""
    part = table[table["fuel"] == fuel].set_index("month").drop(columns="fuel").sort_index()
    part.index = pd.DatetimeIndex(part.index)
    return part[[c for c in ORDER if c in part.columns]]


def fuel_section(d: Data, f: F):
    """Combustibles: gasoline 93, diesel and kerosene in the Región Metropolitana (level and 12-month change), and
    gasoline 93 by region in the latest month."""
    from chilelatido.site.sections import Section, bar_table

    t = f.t
    table = fuel_table(d)
    if table is None:
        return None
    rm = {key: region_prices(table, key)["rm"].dropna() for key, _, _ in FUELS if key in set(table["fuel"])}
    if "gasoline_93" not in rm or "diesel" not in rm or len(rm["gasoline_93"]) < 13:
        return None
    gas, diesel = rm["gasoline_93"], rm["diesel"]
    when = gas.index[-1]
    gas_yoy, diesel_yoy = year_change(gas, "MONTHLY"), year_change(diesel, "MONTHLY")

    def price(v: float) -> str:  # "$1.497" in Spanish, "1,497 pesos" in English (where $ reads as dollars)
        return t("$" + f.num(v, 0), f.num(v, 0) + " pesos")

    def change(series: pd.Series) -> str:
        return f.pct(float(series[when]), signed=True) if when in series.index else ""

    reading = t(
        f"En {f.period(when, 'MONTHLY')}, un litro de bencina de 93 octanos costaba en promedio {price(gas[when])} en las "
        f"estaciones de la Región Metropolitana ({change(gas_yoy)} en 12 meses). El diésel, {price(diesel[when])} "
        f"({change(diesel_yoy)}).",
        f"In {f.period(when, 'MONTHLY')}, a liter of 93-octane gasoline cost {price(gas[when])} on average at the stations of "
        f"the Región Metropolitana ({change(gas_yoy)} over 12 months). Diesel, {price(diesel[when])} ({change(diesel_yoy)}).")
    regions = region_prices(table, "gasoline_93")
    latest = regions.loc[when].dropna() if when in regions.index else pd.Series(dtype=float)
    if len(latest) >= 10:
        low, high = latest.idxmin(), latest.idxmax()
        reading += t(f" Entre regiones, la bencina de 93 iba de {price(latest[low])} en {REGION_NAMES[low]} a "
                     f"{price(latest[high])} en {REGION_NAMES[high]}.",
                     f" Across regions, gasoline 93 ranged from {price(latest[low])} in {REGION_NAMES[low]} to "
                     f"{price(latest[high])} in {REGION_NAMES[high]}.")
    names = [(key, t(es, en)) for key, es, en in FUELS if key in rm]
    level = chart(f, "chart-fuel-level", t("Precio en las estaciones de la Región Metropolitana, $ por litro",
                                           "Price at the pump in the Región Metropolitana, pesos per liter"),
                  [(name, rm[key], i + 1) for i, (key, name) in enumerate(names)],
                  since="2019-01-01", start=SINCE_SYSTEM, unit="", decimals=0)
    changes = chart(f, "chart-fuel", t("Precio en las estaciones de la Región Metropolitana, variación en 12 meses, %",
                                       "Price at the pump in the Región Metropolitana, 12-month change, %"),
                    [(name, year_change(rm[key], "MONTHLY"), i + 1) for i, (key, name) in enumerate(names)],
                    since="2019-01-01", start=SINCE_SYSTEM, signed=True, refs=[{"name": "", "value": 0}])
    year_ago = regions.loc[when - pd.DateOffset(years=1)] if when - pd.DateOffset(years=1) in regions.index else None
    items = []
    for code in regions.columns:
        value = float(latest[code]) if code in latest.index else float("nan")
        before = float(year_ago[code]) if year_ago is not None and pd.notna(year_ago.get(code)) else float("nan")
        moved = f.pct((value / before - 1) * 100, signed=True) if pd.notna(before) and pd.notna(value) else ""
        items.append((REGION_NAMES[code], value, moved, code == "rm"))
    bars = bar_table(f, t(f"Bencina de 93 por región, {f.period(when, 'MONTHLY')}, $ por litro",
                          f"Gasoline 93 by region, {f.period(when, 'MONTHLY')}, pesos per liter"),
                     items, signed=False, fmt=lambda v: f.num(v, 0),
                     head=[t("Región", "Region"), t("Precio", "Price"), t("12 meses", "12 months")],
                     note=t("Promedio de las estaciones de cada región, medido en la capital regional.",
                            "Average of each region's stations, measured in the regional capital."))
    return Section("combustibles", t("Combustibles", "Fuel"), t(
        "Lo que cuesta un litro de bencina, diésel y parafina en las estaciones, según la Comisión Nacional de Energía. "
        "La energía es una de las partes más volátiles del IPC.",
        "What a liter of gasoline, diesel and kerosene costs at the pump, according to the Comisión Nacional de Energía. "
        "Energy is one of the most volatile parts of the CPI."), [Panel(
        t("Precios en las estaciones", "Prices at the pump"), reading, [level_change(f, level, changes)],
        t("Comisión Nacional de Energía, precios observados a público: promedio de las estaciones de cada región en un día "
          "de cada mes (desde 2013, del sistema de información de precios de la CNE, y antes de la encuesta del SERNAC). "
          "Pesos nominales con impuestos. El sitio deja fuera los saltos aislados de una región que se alejan más de 30% "
          "de las demás y de sus propios meses vecinos.",
          "Comisión Nacional de Energía, prices observed at the pump: the average of each region's stations on one day of "
          "each month (since 2013 from the CNE's price information system, and before from SERNAC's survey). Nominal pesos "
          "including taxes. The site leaves out isolated jumps in one region that stand more than 30% away from the "
          "others and from its own neighboring months."),
    )], bars=[bars])
