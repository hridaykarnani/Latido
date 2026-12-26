"""Screen the candidate indicators with rules that never look at activity (the forecasting target):

1. coverage: first month and number of months, within the index's window (from January 1997);
2. trend: the share of the indicator's variance a straight time trend explains (R2), and the gap between the means of
   its first and second halves in standard deviations, so that a series drifting for structural reasons (a usury cap,
   falling world rates) is not read as conditions loosening or tightening for decades;
3. coherence: the average correlation with the other indicators of its channel (12-month changes of levels are not
   used here, the indicators are taken as signed in panel.py, higher is tighter).

Usage: python screen.py [panel.pkl]  (prints a table; the panel comes from panel.load)
"""

from __future__ import annotations

import sys

import numpy as np
import pandas as pd

CHANNELS = {
    "stance": ["policy_gap", "real_slope_long", "real_slope", "real_policy_rate", "swap_gap", "tpm_vs_pdbc",
               "long_rate_change", "nominal_10y_change", "real_10y_change", "term_spread_nominal"],
    "credit": ["lending_standards", "bls_consumer", "bls_mortgage", "bls_large", "bls_sme", "mortgage_spread",
               "commercial_spread", "consumer_spread", "gross_spread", "bank_spread_30_89", "deposit_market_spread",
               "funding_spread", "interbank_gap", "onshore_spread", "credit_growth", "npl_ratio", "bls_spreads"],
    "local": ["log_embig_chile", "ipsa_real", "ipsa_drawdown", "fx_vol_float", "fx_depreciation", "stress_local",
              "house_prices_real", "sov_local_5y", "sov_local_2y", "sov_local_10y", "rates_vol_bcu10", "rates_vol_bcp5",
              "rates_vol_bcp2", "deposit_market_spread_local", "interbank_gap_local"],
    "external": ["ebp", "ebp_gz", "ofr_fsi", "ofr_em", "ofr_volatility", "log_embig_em", "dollar_change",
                 "us_10y_change", "us_real_10y"],
}

# The indicators kept, by channel (research/fci/README.md explains the choice). The 5-year local-currency sovereign
# spread joined local markets on December 26, 2026, from the Federal Reserve's and the IMF's lists.
CORE = {"stance": ["policy_gap", "real_slope_long"],
        "credit": ["lending_standards", "mortgage_spread"],
        "local": ["log_embig_chile", "ipsa_real", "fx_vol_float", "fx_depreciation", "sov_local_5y"],
        "external": ["ebp", "ofr_fsi", "dollar_change"]}

# Candidates built from the same underlying series as a kept indicator: their coherence is measured against the
# channel's other indicators only, so a near copy does not look coherent because of its twin.
SAME_SOURCE = {"real_slope": "real_slope_long", "real_policy_rate": "real_slope_long", "swap_gap": "policy_gap",
               "tpm_vs_pdbc": "policy_gap", "bls_consumer": "lending_standards", "bls_mortgage": "lending_standards",
               "bls_large": "lending_standards", "bls_sme": "lending_standards", "ipsa_drawdown": "ipsa_real",
               "ebp_gz": "ebp", "ofr_em": "ofr_fsi", "ofr_volatility": "ofr_fsi", "stress_local": None,
               "sov_local_2y": "sov_local_5y", "sov_local_10y": "sov_local_5y", "rates_vol_bcp5": "rates_vol_bcu10",
               "rates_vol_bcp2": "rates_vol_bcu10", "bls_spreads": "lending_standards",
               "term_spread_nominal": "policy_gap"}


def trend_stats(s: pd.Series) -> tuple[float, float]:
    s = s.dropna()
    t = np.arange(len(s), dtype=float)
    r = np.corrcoef(t, s.to_numpy())[0, 1]
    half = len(s) // 2
    gap = (s.iloc[half:].mean() - s.iloc[:half].mean()) / s.std()
    return r ** 2, gap


def coherence(panel: pd.DataFrame, col: str, others: list[str], min_overlap: int = 36) -> float:
    vals = []
    for o in others:
        if o == col or o not in panel:
            continue
        both = panel[[col, o]].dropna()
        if len(both) >= min_overlap:
            vals.append(both.corr().iloc[0, 1])
    return float(np.mean(vals)) if vals else np.nan


def table(panel: pd.DataFrame, core: dict[str, list[str]]) -> pd.DataFrame:
    """One row per candidate: coverage, trend and its coherence with the core indicators of its channel."""
    rows = []
    for channel, cols in CHANNELS.items():
        for col in cols:
            if col not in panel or panel[col].notna().sum() < 24:
                continue
            s = panel[col].dropna()
            r2, gap = trend_stats(s)
            twin = SAME_SOURCE.get(col)
            others = [c for c in core[channel] if c != twin]
            rows.append({"channel": channel, "indicator": col, "first": s.index[0].strftime("%Y-%m"), "months": len(s),
                         "trend_r2": round(r2, 2), "half_gap_sd": round(gap, 2),
                         "coherence": round(coherence(panel, col, others), 2), "kept": col in core[channel]})
    return pd.DataFrame(rows)


if __name__ == "__main__":
    from panel import load

    panel = pd.read_pickle(sys.argv[1]) if len(sys.argv) > 1 else load()
    panel = panel[panel.index >= "1997-01-01"]  # the index's window
    # The money-market spreads, tested against credit above, are also tested against local markets (December 2026):
    # the Federal Reserve's stress indices group them with volatility and risk.
    panel["deposit_market_spread_local"] = panel["deposit_market_spread"]
    panel["interbank_gap_local"] = panel["interbank_gap"]
    pd.set_option("display.width", 200)
    out = table(panel, CORE)
    print(out.to_string(index=False))
    out.to_csv("results/screen.csv", index=False)
