"""Sticky and flexible prices on the Inflación page, in the spirit of the Atlanta Fed's sticky-price CPI.

Each CPI product is classified by how often its price changes in INE's microdata (data/ine/cpi_product_frequency.csv,
written by scripts/pull_ine_cpi.py): a product whose price lasts longer than 4.3 months on average is sticky, the rest
flexible. Each group's index is the basket-weighted average of its products' indices (INE's CPI table by product,
data/ine/cpi_products.csv), so the two together reproduce the covered part of the headline. Products INE withholds from
the microdata (rent, utilities, education and a few others) are left out and the page says how much of the basket that is.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from chilelatido.ine import STICKY_MONTHS
from chilelatido.site.charts import chart
from chilelatido.site.data import Data
from chilelatido.site.fmt import F
from chilelatido.site.home import Panel


def classify(products: pd.DataFrame, frequency: pd.DataFrame) -> pd.DataFrame:
    """One row per product of the CPI table with its duration (months) and group: sticky, flexible or uncovered.
    Products are matched by code, else by name."""
    table = products.drop_duplicates("code")[["code", "name", "weight"]].copy()
    freq = frequency.copy()
    freq["code"] = freq["code"].fillna("").astype(str)
    freq["name"] = freq["name"].fillna("").astype(str).str.strip().str.upper()
    # A product with no price change at all has an infinite duration: sticky.
    freq["duration"] = np.where(freq["frequency"] <= 0, np.inf, freq["duration_months"])
    by_code = freq[freq["code"] != ""].drop_duplicates("code").set_index("code")["duration"]
    by_name = freq[freq["name"] != ""].drop_duplicates("name").set_index("name")["duration"]
    duration = table["code"].astype(str).map(by_code)
    missing = duration.isna()
    duration[missing] = table.loc[missing, "name"].astype(str).str.strip().str.upper().map(by_name)
    table["duration"] = duration
    table["group"] = np.where(table["duration"].isna(), "uncovered",
                              np.where(table["duration"] > STICKY_MONTHS, "sticky", "flexible"))
    return table


def sticky_flexible(d: Data):
    """(12-month changes of the sticky and flexible indices by month, classification table) or (None, None)."""
    products, frequency = d.ine("cpi_products"), d.ine("cpi_product_frequency")
    if products is None or frequency is None or products.empty or frequency.empty:
        return None, None
    table = classify(products, frequency)
    if (table["group"] == "uncovered").all():
        return None, None
    merged = products.merge(table[["code", "group"]], on="code")
    merged["month"] = pd.to_datetime(merged["month"])
    merged["weighted"] = merged["weight"] * merged["index"]
    sums = merged.groupby(["month", "group"])[["weighted", "weight"]].sum()
    index = (sums["weighted"] / sums["weight"]).unstack("group").sort_index().asfreq("MS")
    changes = (index / index.shift(12) * 100 - 100).dropna(how="all")
    return changes, table


def sticky_panel(d: Data, f: F) -> Panel | None:
    t = f.t
    changes, table = sticky_flexible(d)
    if changes is None or changes.empty or not {"sticky", "flexible"} <= set(changes.columns):
        return None
    rest = changes["uncovered"] if "uncovered" in changes else None
    changes = changes[["sticky", "flexible"]].dropna()
    if changes.empty:
        return None
    when = changes.index[-1]
    sticky, flexible = float(changes.loc[when, "sticky"]), float(changes.loc[when, "flexible"])
    rest_es = rest_en = ""
    if rest is not None and when in rest.index and rest[when] == rest[when]:
        rest_es = (f" El resto de la canasta, sin microdatos (arriendos, servicios básicos, educación, telecomunicaciones y otros), subió "
                   f"{f.pct(float(rest[when]), 1)}.")
        rest_en = (f" The rest of the basket, without microdata (rent, utilities, education, telecoms and others), rose "
                   f"{f.pct(float(rest[when]), 1)}.")
    total = float(table["weight"].sum())
    covered = table[table["group"] != "uncovered"]
    sticky_share = float(covered.loc[covered["group"] == "sticky", "weight"].sum() / covered["weight"].sum() * 100)
    coverage = float(covered["weight"].sum() / total * 100)
    month = f.period(when, "MONTHLY")
    return Panel(
        t("Precios rígidos y flexibles", "Sticky and flexible prices"),
        t(f"En {month}, los precios rígidos (los que duran en promedio más de {f.num(STICKY_MONTHS, 1)} meses sin cambiar) "
          f"subieron {f.pct(sticky, 1)} en 12 meses y los flexibles {f.pct(flexible, 1)}. Los rígidos pesan "
          f"{f.pct(sticky_share, 0)} de la parte de la canasta que cubren los microdatos ({f.pct(coverage, 0)} del IPC)."
          + rest_es,
          f"In {month}, sticky prices (those that last more than {f.num(STICKY_MONTHS, 1)} months without changing, on "
          f"average) rose {f.pct(sticky, 1)} over 12 months and flexible prices {f.pct(flexible, 1)}. Sticky prices are "
          f"{f.pct(sticky_share, 0)} of the part of the basket the microdata cover ({f.pct(coverage, 0)} of the CPI)."
          + rest_en),
        [chart(f, "chart-sticky-flexible", t("Variación en 12 meses, %", "12-month change, %"),
               [(t("Rígidos", "Sticky"), changes["sticky"], 1), (t("Flexibles", "Flexible"), changes["flexible"], 2)],
               since="2025-01-01", rows=24, refs=[{"name": t("Meta", "Target"), "value": 3}])],
        t("Cálculo de ChileLatido, como el IPC de precios rígidos de la Fed de Atlanta: cada producto se clasifica por la "
          "frecuencia con que cambió su precio en los microdatos del INE (cotizaciones comparables desde 2024; duración "
          "implícita −1/ln(1 − frecuencia)), y cada grupo se agrega con las ponderaciones de la canasta 2023. Los productos "
          "que el INE no publica en microdatos (arriendos, servicios básicos, educación y otros) quedan fuera.",
          "ChileLatido's calculation, like the Atlanta Fed's sticky-price CPI: each product is classified by how often its "
          "price changed in INE's microdata (comparable quotes since 2024; implied duration −1/ln(1 − frequency)), and each "
          "group is aggregated with the 2023 basket weights. Products INE withholds from the microdata (rent, utilities, "
          "education and others) are left out."),
    )
