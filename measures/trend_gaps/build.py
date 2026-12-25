"""Gaps to the pre-October-2019 trend: for each series, a straight line through its logarithm over the five years to
September 2019 (monthly series) or the third quarter of 2019 (quarterly), carried forward; the gap is
100 x (actual / trend - 1) at the latest date. Time is year + (month - 1) / 12.

Series: seasonally adjusted national accounts (gdp_nonmining_sa, gdp_sa, consumption_private_sa, investment_sa,
exports_gs_sa); real gross national disposable income (gndi_real) as sums of four quarters; GDP per weekly hour worked
(gdp_q over INE's hours, data/ine/ene_hours.csv) as averages of four quarters; employed_sa; real wages (wages_ir over
cpi_index) as a 12-month moving average; and cpi_index."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from _common import entry, series  # noqa: E402

END = {"M": pd.Timestamp("2019-09-01"), "Q": pd.Timestamp("2019-07-01")}


def gap(s: pd.Series, freq: str) -> dict | None:
    if s.empty or not isinstance(s.index, pd.DatetimeIndex):
        return None
    s = s.dropna().sort_index()
    end = END[freq]
    start = end - pd.DateOffset(years=5) + pd.DateOffset(months=1 if freq == "M" else 3)
    window = s[(s.index >= start) & (s.index <= end)]
    if len(window) < (60 if freq == "M" else 20) or (s <= 0).any():
        return None
    t = lambda idx: np.asarray(idx.year + (idx.month - 1) / 12, dtype=float)  # noqa: E731
    slope, intercept = np.polyfit(t(window.index), np.log(window.values.astype(float)), 1)
    last = s.index[-1]
    trend = np.exp(intercept + slope * t(pd.DatetimeIndex([last])))[0]
    return entry(last, (s.iloc[-1] / trend - 1) * 100)


def hours(root: Path) -> pd.Series:
    path = Path(root) / "ine" / "ene_hours.csv"
    if not path.exists():
        return pd.Series(dtype=float)
    h = pd.read_csv(path, parse_dates=["month"]).set_index("month").sort_index()
    q = h[h.index.month.isin([3, 6, 9, 12])]
    worked = q["employed_reporting_hours"] * q["hours_effective"]
    worked.index = worked.index - pd.DateOffset(months=2)
    return worked.dropna()


def build(root: Path) -> dict:
    out = {}
    for key in ("gdp_nonmining_sa", "gdp_sa", "consumption_private_sa", "investment_sa", "exports_gs_sa"):
        g = gap(series(root, key), "Q")
        if g:
            out[f"trend_gap_{key}"] = g
    income = series(root, "gndi_real")
    g = gap(income.asfreq("QS").rolling(4).sum().dropna(), "Q") if not income.empty else None
    if g:
        out["trend_gap_national_income"] = g
    gdp, worked = series(root, "gdp_q"), hours(root)
    per_hour = (gdp / worked).dropna() if not gdp.empty and not worked.empty else pd.Series(dtype=float)
    if len(per_hour) > 8:
        g = gap(per_hour.asfreq("QS").rolling(4).mean().dropna(), "Q")
        if g:
            out["trend_gap_per_hour"] = g
    g = gap(series(root, "employed_sa"), "M")
    if g:
        out["trend_gap_employed_sa"] = g
    wages, cpi = series(root, "wages_ir"), series(root, "cpi_index")
    both = pd.concat([wages, cpi], axis=1, join="inner").dropna() if not wages.empty and not cpi.empty else pd.DataFrame()
    g = gap((both.iloc[:, 0] / both.iloc[:, 1] * 100).rolling(12).mean().dropna(), "M") if not both.empty else None
    if g:
        out["trend_gap_real_wages"] = g
    g = gap(series(root, "cpi_index"), "M")
    if g:
        out["trend_gap_cpi_index"] = g
    return out


if __name__ == "__main__":
    import json

    print(json.dumps(build(Path(__file__).resolve().parents[2] / "data"), indent=1))
