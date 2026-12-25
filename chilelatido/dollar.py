"""The Federal Reserve's nominal broad dollar index (H.10) carried day by day past its weekly release.

The Fed publishes the index once a week, on Mondays at 16:15 New York time, with daily values through the Friday
before, so by Thursday its newest value is six days old. Between releases the site carries it forward with the Fed's
own formula, I_t = I_{t-1} x prod_j (e_jt / e_j,t-1) ** w_j (e_jt the price of the dollar in currency j, w_j the
currency's share of the Fed's total trade weights), applied to the Banco Central's daily parities (BDE F072.<ccy>.USD,
keys ``fx_*``, and the dólar observado for the peso). The weights are the Fed's column for 2026, in use since February
2, 2026 (``registry/fed_dollar_weights.csv``, from federalreserve.gov/releases/h10/weights): 26 currencies, every one
in the BDE.

The Banco Central dates its parities, like the observed dollar, by the business day they apply, the one after the
market's, so each value moves back to the previous date in its own series (``market_days``). Each Monday the Fed's
values replace the days the site had carried. ``replica`` builds the house index over the whole period, for the
benchmark in measures/broad_dollar: its changes against the Fed's own.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

WEIGHTS_FILE = Path(__file__).resolve().parents[1] / "registry" / "fed_dollar_weights.csv"


def weights(path=WEIGHTS_FILE) -> pd.Series:
    """The Fed's trade weights by series key, as shares that add up to 1."""
    frame = pd.read_csv(path)
    series = frame.set_index("key")["weight"].astype(float)
    return series / series.sum()


def market_days(series: pd.Series | None) -> pd.Series | None:
    """A Banco Central daily series moved from the day each value applies to the market's day: the date before it in
    the series itself (the observed dollar dated Monday December 28, 2026 is the average of Thursday 24's trades)."""
    if series is None or len(series) < 2:
        return None
    series = series.dropna().sort_index()
    return pd.Series(series.to_numpy()[1:], index=series.index[:-1], name=series.name)


def log_change(parities: dict[str, pd.Series], w: pd.Series, start, end) -> tuple[float, float]:
    """The weighted log change of the dollar from ``start`` to ``end`` (each parity at its last value on or before the
    date) and the weight share it covers. Parities missing at either date are left out and the rest reweighted."""
    total, covered = 0.0, 0.0
    for key, share in w.items():
        s = parities.get(key)
        if s is None or s.empty:
            continue
        a, b = s[s.index <= start], s[s.index <= end]
        if a.empty or b.empty or a.iloc[-1] <= 0 or b.iloc[-1] <= 0:
            continue
        total += share * np.log(b.iloc[-1] / a.iloc[-1])
        covered += share
    return (total / covered if covered else float("nan")), covered


def extend(fed: pd.Series | None, parities: dict[str, pd.Series], w: pd.Series, min_cover: float = 0.9) -> pd.Series | None:
    """The Fed's index, then each later market day the parities cover (at least ``min_cover`` of the weights) as the
    Fed's last value times the weighted change since the Fed's last day."""
    if fed is None or fed.empty:
        return fed
    fed = fed.dropna().sort_index()
    anchor_day, anchor = fed.index[-1], fed.iloc[-1]
    days = sorted({d for s in parities.values() if s is not None for d in s.index if d > anchor_day})
    later = {}
    for day in days:
        change, covered = log_change(parities, w, anchor_day, day)
        if covered >= min_cover and np.isfinite(change):
            later[day] = anchor * np.exp(change)
    if not later:
        return fed
    return pd.concat([fed, pd.Series(later)]).sort_index().rename(fed.name)


def replica(parities: dict[str, pd.Series], w: pd.Series, start, base: float = 100.0, min_cover: float = 0.9) -> pd.Series:
    """The house index from ``start`` (= ``base``), chained day by day over the days the parities share."""
    frame = pd.DataFrame({k: s for k, s in parities.items() if k in w.index and s is not None})
    frame = frame[frame.index >= pd.Timestamp(start)].sort_index().ffill()
    logs = np.log(frame).diff()
    share = w.reindex(frame.columns).fillna(0)
    covered = logs.notna().mul(share, axis=1).sum(axis=1)
    step = logs.fillna(0).mul(share, axis=1).sum(axis=1) / covered.where(covered >= min_cover)
    step.iloc[0] = 0.0
    return (base * np.exp(step.fillna(0).cumsum())).rename("replica")
