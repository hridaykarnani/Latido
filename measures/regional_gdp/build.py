"""GDP growth by region: the last four quarters against the four before, from the Banco Central's quarterly
regional accounts (chained volumes, 2018 reference, unadjusted), for every region and their sum.

Keys: gdp_r01 ... gdp_r16 (regions, Banco Central codes) and gdp_regionalized (the regionalized subtotal).
Growth = (sum of the last four quarters / sum of the four before - 1) x 100, at the latest quarter.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

from _common import latest, series  # noqa: E402

REGIONS = [f"{n:02d}" for n in range(1, 17)]


def four_quarters(s: pd.Series) -> pd.Series:
    if len(s) < 8:
        return pd.Series(dtype=float)
    s = s.asfreq("QS")
    total = s.rolling(4).sum()
    return (total / total.shift(4) - 1) * 100


def build(root: Path) -> dict:
    out = {}
    for code in REGIONS:
        value = latest(four_quarters(series(root, f"gdp_r{code}")))
        if value is not None:
            out[f"gdp_region_{code}_4q"] = value
    total = latest(four_quarters(series(root, "gdp_regionalized")))
    if total is not None:
        out["gdp_regions_total_4q"] = total
    return out


if __name__ == "__main__":
    import json

    print(json.dumps(build(Path(__file__).resolve().parents[2] / "data"), indent=1))
