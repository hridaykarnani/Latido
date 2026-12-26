"""Financial conditions indices for the comparison, in real time: each indicator only as published by month t.

Indicators come from panel.py (signed so that higher is tighter). LAGS gives how many months after its month each
indicator is published (0 for market data and surveys, 1 for monthly bank data and the excess bond premium, quarterly
bank lending survey results a month after the quarter ends).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from model import fit, scores

LAGS = {
    "policy_gap": 0, "real_slope": 0, "real_slope_long": 0, "long_rate_change": 0, "nominal_10y_change": 0, "real_policy_rate": 0, "real_10y_change": 0, "nominal_slope": 0,
    "term_spread": 0, "tpm": 0,
    "lending_standards": "quarter", "mortgage_spread": 1, "commercial_spread": 1, "commercial_spread_tpm": 1,
    "deposit_market_spread": 0, "bank_spread_30_89": 1, "credit_growth": 1, "gross_spread": 1,
    "log_embig_chile": 0, "embig_chile": 0, "ipsa_drawdown": 0, "ipsa_real": 0, "fx_vol_float": 0, "fx_depreciation": 0,
    "fx_change_m": 0,
    "ebp": 1, "ofr_fsi": 0, "ofr_volatility": 0, "dollar_change": 0, "us_10y_change": 0, "us_real_10y": 0, "ebp_gz": 1,
    "bls_consumer": "quarter", "bls_mortgage": "quarter", "bls_large": "quarter", "bls_sme": "quarter",
    "stress_local": 0, "ofr_em": 0, "log_embig_em": 0, "onshore_spread": 0, "house_prices_real": "quarter",
    "sov_local_5y": 0, "sov_local_2y": 0, "sov_local_10y": 0, "rates_vol_bcu10": 0, "rates_vol_bcp5": 0,
    "rates_vol_bcp2": 0, "term_spread_nominal": 0, "npl_ratio": "quarter", "bls_spreads": "quarter",
}


CARRY = {"quarter": 5, "monthly": 3}  # months a published value is carried at the ragged edge


def carried(panel: pd.DataFrame) -> pd.DataFrame:
    """Each indicator's last published value carried forward over the latest months it is missing (the ragged edge
    only, never inside its history): up to five months for the quarterly survey, three for monthly data."""
    out = panel.copy()
    for col in out.columns:
        s = out[col]
        last = s.last_valid_index()
        if last is None:
            continue
        limit = CARRY["quarter"] if LAGS.get(col) == "quarter" else CARRY["monthly"]
        tail = s.index > last
        fill = s.ffill(limit=limit)
        out.loc[tail, col] = fill[tail]
    return out


def available(panel: pd.DataFrame, t: pd.Timestamp, carry: bool = False) -> pd.DataFrame:
    """The panel as known at the end of month t (with carry=True, latest values carried at the ragged edge)."""
    out = panel[panel.index <= t].copy()
    for col in out.columns:
        lag = LAGS.get(col, 0)
        if lag == "quarter":
            # a quarter's survey is out the month after the quarter ends: at t, quarters ending before t's month
            q_end = (out.index.to_period("Q").to_timestamp(how="end")).normalize()
            out.loc[q_end + pd.Timedelta(days=1) > t, col] = np.nan
        elif lag:
            out.loc[out.index > t - pd.DateOffset(months=lag), col] = np.nan
    return carried(out) if carry else out


def standardized(s: pd.Series) -> pd.Series:
    return (s - s.mean()) / s.std()


def factor_index(panel: pd.DataFrame, cols: list[str], isotropic: bool = False) -> pd.DataFrame:
    """One-factor index (Bartlett score) and contributions on the given columns, standardized to mean 0 and sd 1."""
    sub = panel[cols].dropna(how="all")
    f = fit(sub, isotropic=isotropic)
    sc = scores(f, sub)
    m, s = sc["fci"].mean(), sc["fci"].std()
    sc["fci"] = (sc["fci"] - m) / s
    for c in cols:
        sc[f"c_{c}"] = sc[f"c_{c}"] / s
    sc["se"] = sc["se"] / s
    sc.attrs["fit"] = f
    sc.attrs["shift"] = m / s  # the contributions add up to fci + shift
    return sc


def channel_index(panel: pd.DataFrame, channels: dict[str, list[str]], weights: dict[str, float] | None = None,
                  min_share: float = 0.5, isotropic: bool = False) -> pd.DataFrame:
    """Each channel's one-factor index (one indicator alone: its z-score), standardized, then a weighted average of the
    channels observed in each month (weights renormalized), standardized again. Months with less than min_share of the
    total weight observed are left out."""
    parts = {}
    for name, cols in channels.items():
        cols = [c for c in cols if c in panel and panel[c].notna().any()]
        if not cols:
            continue
        if len(cols) == 1:
            parts[name] = standardized(panel[cols[0]])
        else:
            parts[name] = factor_index(panel, cols, isotropic=isotropic)["fci"]
    frame = pd.DataFrame(parts)
    w = pd.Series(weights or {k: 1.0 for k in frame.columns}).reindex(frame.columns).fillna(0.0)
    have = frame.notna()
    share = (have * w).sum(axis=1) / w.sum()
    avg = (frame.fillna(0) * w).sum(axis=1) / (have * w).sum(axis=1)
    avg[share < min_share] = np.nan
    frame["fci"] = standardized(avg)
    return frame


def zavg_index(panel: pd.DataFrame, cols: list[str]) -> pd.Series:
    """The average of the indicators' z-scores (each over its own history), standardized."""
    z = (panel[cols] - panel[cols].mean()) / panel[cols].std()
    return standardized(z.mean(axis=1, skipna=True))


def channel_index_eq(panel: pd.DataFrame, channels: dict[str, list[str]], min_share: float = 0.5) -> pd.DataFrame:
    """Like channel_index, but each channel is the plain average of its indicators' z-scores."""
    parts = {}
    for name, cols in channels.items():
        cols = [c for c in cols if c in panel and panel[c].notna().any()]
        if cols:
            parts[name] = zavg_index(panel, cols)
    frame = pd.DataFrame(parts)
    have = frame.notna()
    share = have.sum(axis=1) / len(frame.columns)
    avg = frame.mean(axis=1, skipna=True)
    avg[share < min_share] = np.nan
    frame["fci"] = standardized(avg)
    return frame


def additive_index(panel: pd.DataFrame, channels: dict[str, list[str]], min_share: float = 0.5) -> pd.DataFrame:
    """The index as the site computes it, with contributions that add up to it exactly.

    Each indicator is a z-score over its own history. A channel is the average of its indicators observed in the month,
    divided by that average's standard deviation over the whole sample (so every channel swings about as much). The
    index is the average of the channels observed (at least min_share of them), divided by its own standard deviation.
    Nothing is re-centered, so zero means every indicator at its historical average, and each indicator's contribution
    is its z-score times its weight in the month: 1 / (S * channels observed * S_c * indicators of c observed).
    """
    z = (panel - panel.mean()) / panel.std()
    raw, scale, counts = {}, {}, {}
    for name, cols in channels.items():
        cols = [c for c in cols if c in z]
        n = z[cols].notna().sum(axis=1)
        avg = z[cols].sum(axis=1, min_count=1) / n.replace(0, np.nan)
        scale[name] = avg.std()
        raw[name] = avg / scale[name]
        counts[name] = n
    frame = pd.DataFrame(raw)
    have = frame.notna().sum(axis=1)
    mean = frame.sum(axis=1, min_count=1) / have.replace(0, np.nan)
    mean[have < min_share * len(channels)] = np.nan
    s = mean.std()
    out = pd.DataFrame({"fci": mean / s, "channels": have})
    for name, cols in channels.items():
        cols = [c for c in cols if c in z]
        w = 1.0 / (s * have.replace(0, np.nan) * scale[name] * counts[name].replace(0, np.nan))
        for c in cols:
            out[f"c_{c}"] = (z[c] * w).where(out["fci"].notna())
        out[f"ch_{name}"] = out[[f"c_{c}" for c in cols]].sum(axis=1, min_count=1)
    out.attrs.update(scale=scale, s=s)
    return out
