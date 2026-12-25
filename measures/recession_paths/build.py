"""Recession comparison: the latest fall in seasonally adjusted GDP (gdp_sa) beside the deep past recessions.

Episodes: runs of two or more quarterly falls in GDP; the peak is the quarter before the first fall. Past episodes
whose lowest GDP within twelve quarters of the peak was at least 2% below it are compared (1998, 2008, 2019). The
current episode starts at the highest GDP of the last eight quarters when the latest GDP is below it.

Values compared: GDP's change from the peak at the current episode's latest quarter k, for the current episode and for
each past one at the same k; and the change in the seasonally adjusted unemployment rate (INE's historical series,
unemployment_hist, adjusted by STL on the rate: period 12, seasonal 23, robust, averaged by calendar quarter)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402
from statsmodels.tsa.seasonal import STL  # noqa: E402

from _common import entry, series  # noqa: E402


def episodes(gdp: pd.Series) -> tuple[list[pd.Timestamp], pd.Timestamp | None]:
    g = gdp.dropna().sort_index()
    falling = g.diff() < 0
    peaks, i = [], 1
    while i < len(g):
        if falling.iloc[i]:
            j = i
            while j + 1 < len(g) and falling.iloc[j + 1]:
                j += 1
            if j > i:
                peak = g.index[i - 1]
                later = g[(g.index > peak) & (g.index <= peak + pd.DateOffset(months=36))]
                if later.min() / g[peak] - 1 <= -0.02:
                    peaks.append(peak)
            i = j + 1
        else:
            i += 1
    recent = g.iloc[-8:]
    current = recent.idxmax()
    if current == g.index[-1] or any(abs((current - p).days) <= 366 for p in peaks):
        current = None
    return peaks, current


def change(s: pd.Series, peak: pd.Timestamp, k: int, how: str) -> float | None:
    when = peak + pd.DateOffset(months=3 * k)
    if peak not in s.index or when not in s.index:
        return None
    return (s[when] / s[peak] - 1) * 100 if how == "index" else s[when] - s[peak]


def unemployment_sa(root: Path) -> pd.Series:
    u = series(root, "unemployment_hist")
    if len(u) < 48:
        return pd.Series(dtype=float)
    u = u.asfreq("MS").interpolate(limit_area="inside")
    adjusted = u - STL(u.astype(float), period=12, seasonal=23, robust=True).fit().seasonal
    q = adjusted.groupby(adjusted.index.to_period("Q")).agg(["mean", "count"])
    q = q[q["count"] == 3]["mean"]
    q.index = q.index.to_timestamp()
    return q


def build(root: Path) -> dict:
    gdp = series(root, "gdp_sa")
    if len(gdp) < 24:
        return {}
    peaks, current = episodes(gdp)
    if current is None:
        return {}
    k = len(gdp[gdp.index > current])
    out = {"recession_current_gdp": entry(current + pd.DateOffset(months=3 * k), change(gdp, current, k, "index"))}
    for peak in peaks:
        value = change(gdp, peak, k, "index")
        if value is not None:
            out[f"recession_{peak.year}_gdp"] = entry(current + pd.DateOffset(months=3 * k), value)
    u = unemployment_sa(root)
    k_u = len(u[u.index > current]) if not u.empty else 0
    value = change(u, current, k_u, "points") if k_u > 0 else None
    if value is not None:
        out["recession_current_unemployment"] = entry(current + pd.DateOffset(months=3 * k_u), value)
    return out


if __name__ == "__main__":
    import json

    print(json.dumps(build(Path(__file__).resolve().parents[2] / "data"), indent=1))
