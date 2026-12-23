"""Sticky and flexible prices, as the Atlanta Fed's sticky-price CPI: each product of INE's 2023-basket CPI table
(data/ine/cpi_products.csv) is classified by its implied price duration in INE's microdata
(data/ine/cpi_product_frequency.csv; matched by code, else by upper-case name): longer than 4.3 months is sticky, the rest
flexible, and products without microdata are left out. Each group's index is sum(weight x index) / sum(weight) by month;
the measure is its change against 12 months earlier, in percent, at the latest month.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

from _common import latest  # noqa: E402

THRESHOLD = 4.3


def build(root: Path) -> dict:
    products_path = Path(root) / "ine" / "cpi_products.csv"
    frequency_path = Path(root) / "ine" / "cpi_product_frequency.csv"
    if not products_path.exists() or not frequency_path.exists():
        return {}
    products = pd.read_csv(products_path, dtype={"code": str})
    frequency = pd.read_csv(frequency_path, dtype={"code": str})
    durations_by_code, durations_by_name = {}, {}
    for row in frequency.itertuples():
        duration = math.inf if row.frequency <= 0 else row.duration_months
        if isinstance(row.code, str) and row.code and row.code not in durations_by_code:
            durations_by_code[row.code] = duration
        name = str(row.name).strip().upper() if isinstance(row.name, str) else ""
        if name and name not in durations_by_name:
            durations_by_name[name] = duration
    groups = {}
    for row in products.drop_duplicates("code").itertuples():
        duration = durations_by_code.get(row.code, durations_by_name.get(str(row.name).strip().upper()))
        if duration is not None and not (isinstance(duration, float) and math.isnan(duration)):
            groups[row.code] = "sticky" if duration > THRESHOLD else "flexible"
    products = products[products["code"].isin(groups)].copy()
    products["group"] = products["code"].map(groups)
    products["month"] = pd.to_datetime(products["month"])
    out = {}
    for group, name in (("sticky", "cpi_sticky_yoy"), ("flexible", "cpi_flexible_yoy")):
        part = products[products["group"] == group]
        if part.empty:
            continue
        index = (part["weight"] * part["index"]).groupby(part["month"]).sum() / part.groupby("month")["weight"].sum()
        index = index.sort_index().asfreq("MS")
        value = latest((index / index.shift(12) - 1) * 100)
        if value is not None:
            out[name] = value
    return out


if __name__ == "__main__":
    import json

    print(json.dumps(build(Path(__file__).resolve().parents[2] / "data"), indent=1))
