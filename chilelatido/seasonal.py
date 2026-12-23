"""Seasonal adjustment for the CPI's recent pace, a house measure: neither INE nor the Banco Central publishes a
seasonally adjusted CPI in the BDE.

The adjustment is STL (seasonal-trend decomposition by LOESS, Cleveland et al. 1990, as statsmodels implements it) on
the log of the index: period 12, a seasonal smoother of 23 months, so the pattern can drift slowly as baskets change,
and the robust fit, which keeps one-off jumps out of the seasonal pattern. The adjusted index is the index divided by
its seasonal factor. Its 12-month changes stay within a few hundredths of a point of the published ones, which is the
check that the adjustment only moves months within the year.

Like any seasonal adjustment, the latest months are revised as new data come in.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

PERIOD = 12
SEASONAL = 23
START = pd.Timestamp("2005-01-01")


def adjust(index: pd.Series | None, start: pd.Timestamp = START) -> pd.Series | None:
    """The seasonally adjusted index, by month, from ``start`` (needs at least four full years)."""
    from statsmodels.tsa.seasonal import STL

    if index is None:
        return None
    s = index.dropna().sort_index()
    s = s[s.index >= start]
    if len(s) < 4 * PERIOD:
        return None
    s = s.copy()
    s.index = s.index.to_period("M").to_timestamp()
    s = s[~s.index.duplicated(keep="last")].asfreq("MS")
    if s.isna().any():
        s = s.interpolate(limit_area="inside")
    logs = np.log(s.astype(float))
    fit = STL(logs, period=PERIOD, seasonal=SEASONAL, robust=True).fit()
    return np.exp(logs - fit.seasonal)


def annualized(adjusted: pd.Series | None, months: int = 3) -> pd.Series | None:
    """The change over the last ``months`` months of an adjusted index, at an annual rate, %."""
    if adjusted is None:
        return None
    return (((adjusted / adjusted.shift(months)) ** (12 / months) - 1) * 100).dropna()
