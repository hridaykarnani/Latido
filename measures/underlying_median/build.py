"""The median of nine readings of underlying inflation, after Econvitals' "ecumenical" measure.

Measures: INE's CPI (cpi_index) and CPI excluding food and energy (cpi_sae), and the Banco Central's CPI excluding
volatile items (cpi_core_sv). Horizons: the last 3 and 6 months, seasonally adjusted (STL on the log index from 2005 or
the series' start, period 12, seasonal 23, robust) and annualized, and the last 12 months (unadjusted). Each measure is
shifted by its average gap to the CPI's 12-month change in 2010-2019; the reading is the median of the nine numbers, for
months with at least seven of them."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from _common import entry, latest, series  # noqa: E402

KEYS = ["cpi_index", "cpi_sae", "cpi_core_sv"]


def by_month(s: pd.Series) -> pd.Series:
    s = s.copy()
    s.index = s.index.to_period("M").to_timestamp()
    return s[~s.index.duplicated(keep="last")]


def nine(root: Path) -> pd.DataFrame:
    from statsmodels.tsa.seasonal import STL

    columns = {}
    for key in KEYS:
        index = series(root, key)
        if index.empty:
            return pd.DataFrame()
        index = by_month(index)
        fit_from = index[index.index >= max(index.index.min(), pd.Timestamp("2005-01-01"))]
        fit_from = fit_from.asfreq("MS").interpolate(limit_area="inside")
        logs = np.log(fit_from)
        adjusted = np.exp(logs - STL(logs, period=12, seasonal=23, robust=True).fit().seasonal)
        for months in (3, 6):
            columns[(key, months)] = ((adjusted / adjusted.shift(months)) ** (12 / months) * 100 - 100).dropna()
        columns[(key, 12)] = (index / index.shift(12, freq="MS").reindex(index.index) * 100 - 100).dropna()
    frame = pd.DataFrame(columns).sort_index()
    headline = frame[("cpi_index", 12)]
    for key in KEYS[1:]:
        gap = (frame[(key, 12)] - headline).loc["2010":"2019"].mean()
        for months in (3, 6, 12):
            frame[(key, months)] = frame[(key, months)] - gap
    return frame


def build(root: Path) -> dict:
    frame = nine(root)
    if frame.empty:
        return {}
    median = frame.median(axis=1)[frame.notna().sum(axis=1) >= 7].dropna()
    out = {"underlying_median": latest(median)}
    ago = median.index[-1] - pd.DateOffset(months=12)
    if ago in median.index:
        out["underlying_median_year_ago"] = entry(ago, float(median.loc[ago]))
    return out


if __name__ == "__main__":
    import json

    print(json.dumps(build(Path(__file__).resolve().parents[2] / "data"), indent=1))
