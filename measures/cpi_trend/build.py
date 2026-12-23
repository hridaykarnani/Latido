"""Trend measures of 12-month inflation across the CPI's products (2023 basket), rebuilt from
INE's indices by product (data/ine/cpi_products.csv: month, code, name, weight, index).

For the latest month m with an index a year earlier: each product's 12-month change
x_i = I_i,m / I_i,m-12 - 1 is weighted by w_i I_i,m-12 (basket weight times last year's index),
so that the weighted mean of the x_i is the CPI's 12-month change. Then:
- weighted median: the change at which the cumulative weight, products sorted by change, reaches half;
- trimmed mean: the weighted mean of the middle 80% of the weight (10% off each end, the boundary
  products counting in part);
- share above 3%: the weight of the products whose change exceeds 3%.
Benchmark: the untrimmed weighted mean against INE's published 12-month CPI change (cpi_yoy).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from _common import benchmark, entry, series  # noqa: E402


def latest_changes(root: Path):
    path = Path(root) / "ine" / "cpi_products.csv"
    if not path.exists():
        return None
    frame = pd.read_csv(path, parse_dates=["month"], dtype={"code": str})
    index = frame.pivot_table(index="month", columns="code", values="index")
    weight = frame.sort_values("month").groupby("code")["weight"].last()
    months = [m for m in index.index if m - pd.DateOffset(months=12) in index.index]
    if not months:
        return None
    m = months[-1]
    now, then = index.loc[m], index.loc[m - pd.DateOffset(months=12)]
    keep = now.notna() & then.notna() & weight.reindex(now.index).notna()
    x = (now[keep] / then[keep] - 1) * 100
    w = weight.reindex(now.index)[keep] * then[keep]
    order = np.argsort(x.to_numpy(), kind="stable")
    return m, x.to_numpy()[order], (w.to_numpy() / w.sum())[order]


def build(root: Path) -> dict:
    found = latest_changes(root)
    if found is None:
        return {}
    m, x, w = found
    top = np.cumsum(w)
    bottom = top - w
    median_at = int(np.argmax(top >= 0.5 - 1e-12))
    median = (x[median_at] + x[median_at + 1]) / 2 if abs(top[median_at] - 0.5) < 1e-9 else x[median_at]
    kept = np.clip(np.minimum(top, 0.9) - np.maximum(bottom, 0.1), 0, None)
    return {"cpi_trend_median": entry(m, median),
            "cpi_trend_trimmed_mean": entry(m, float((x * kept).sum() / kept.sum())),
            "cpi_trend_share_above_3": entry(m, float(w[x > 3].sum() * 100))}


def benchmarks(root: Path) -> list:
    found = latest_changes(root)
    if found is None:
        return []
    m, x, w = found
    published = series(root, "cpi_yoy")
    return [benchmark("Promedio ponderado de las variaciones de los productos frente a la variación en 12 meses del IPC del INE",
                      "Weighted average of the products' changes against INE's 12-month CPI change",
                      entry(m, float((x * w).sum())), entry(m, published.get(m)) if m in published.index else None, 0.06)]


if __name__ == "__main__":
    import json

    root = Path(__file__).resolve().parents[2] / "data"
    print(json.dumps({"build": build(root), "benchmarks": benchmarks(root)}, indent=1, ensure_ascii=False))
