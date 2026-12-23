"""The CPI's recent pace: the last three months against the three before, seasonally adjusted and annualized, for the
CPI excluding volatile items (cpi_core_sv) and its services and goods (cpi_services_sv_index, cpi_goods_sv_index), all
from the Banco Central's 2023-basket splice.

Seasonal adjustment: STL on the log of the index from January 2005 (period 12, seasonal smoother 23, robust), as
statsmodels implements it; the adjusted index is the index over its seasonal factor. Rebuilt here with its own reading
of the files. Benchmark: the adjusted index's 12-month change against the published 12-month change of the CPI
excluding volatile items (cpi_core_sv_yoy), which the adjustment should leave nearly unchanged.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from _common import benchmark, entry, latest, series  # noqa: E402

KEYS = {"core_sv": "cpi_core_sv", "services_sv": "cpi_services_sv_index", "goods_sv": "cpi_goods_sv_index"}


def adjusted(root: Path, key: str) -> pd.Series:
    from statsmodels.tsa.seasonal import STL

    s = series(root, key)
    if s.empty:
        return pd.Series(dtype=float)
    s = s[s.index >= pd.Timestamp("2005-01-01")]
    if len(s) < 48:
        return pd.Series(dtype=float)
    s.index = s.index.to_period("M").to_timestamp()
    s = s[~s.index.duplicated(keep="last")].asfreq("MS").interpolate(limit_area="inside")
    logs = np.log(s)
    return np.exp(logs - STL(logs, period=12, seasonal=23, robust=True).fit().seasonal)


def build(root: Path) -> dict:
    out = {}
    for name, key in KEYS.items():
        sa = adjusted(root, key)
        if sa.empty:
            continue
        out[f"cpi_pace_3m_{name}"] = latest(((sa / sa.shift(3)) ** 4 - 1) * 100)
    return out


def benchmarks(root: Path) -> list:
    sa = adjusted(root, "cpi_core_sv")
    if sa.empty:
        return []
    ours = latest((sa / sa.shift(12) - 1) * 100)
    published = series(root, "cpi_core_sv_yoy")
    official = entry(pd.Timestamp(ours["date"]), published.get(pd.Timestamp(ours["date"]))) if ours else None
    return [benchmark("Sin volátiles desestacionalizado, variación en 12 meses, frente a la publicada",
                      "Seasonally adjusted core, 12-month change, against the published one",
                      ours, official, 0.1)]


if __name__ == "__main__":
    import json

    root = Path(__file__).resolve().parents[2] / "data"
    print(json.dumps({"build": build(root), "benchmarks": benchmarks(root)}, indent=1, ensure_ascii=False))
