"""Why equal weights: the estimated alternatives on the final design's twelve indicators (README, "Why equal
weights"). Writes results/weights_by_window.csv, results/weights_versions.csv and prints the tables.

1. Co-movement weights: a one-factor model by maximum likelihood (model.fit) and probabilistic principal components
   (one noise variance for all, isotropic=True), each indicator's share of the Bartlett-score weights, summed by
   channel, estimated with the data up to the end of 2008, 2011, ... 2026.
2. Impact weights: the four channels (each the average of its indicators' z-scores, standardized over the window)
   regressed together on annualized non-mining IMACEC growth over the next 12 months (from t-1 to t+12), with growth
   over the 3 and 12 months to t-1 as controls, from January 2003 (all four channels) to the window's end less the
   horizon, pandemic windows left out. Weight = minus the coefficient, negatives set to zero, normalized. The same
   regression with HAC t statistics over 2003-2019 and 2003-2026.
3. Revisions: each version's history as estimated with data up to 2011, 2016 and 2021 against the same months as
   estimated with all the data.
4. Agreement: correlations between versions, and with the IMF's index for Chile (GFSR April 2017, data/imf).

Usage: python weights.py [panel.pkl]  (the panel from panel.load, as run_all.py)
"""

from __future__ import annotations

import sys
import warnings
from pathlib import Path

import pandas as pd
import statsmodels.api as sm

warnings.filterwarnings("ignore")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from build import additive_index, factor_index  # noqa: E402
from evaluate import controls, covid_touch, growth_target  # noqa: E402
from model import fit  # noqa: E402
from panel import ROOT, Data  # noqa: E402

CHANNELS = {"stance": ["policy_gap", "real_slope_long"], "credit": ["lending_standards", "mortgage_spread"],
            "local": ["log_embig_chile", "ipsa_real", "fx_vol_float", "fx_depreciation", "sov_local_5y"],
            "external": ["ebp", "ofr_fsi", "dollar_change"]}
COLS = sum(CHANNELS.values(), [])
ENDS = ["2008-12", "2011-12", "2014-12", "2017-12", "2019-12", "2022-12", "2026-11"]


def plain(s: pd.Series) -> pd.Series:
    s = s.copy()
    s.attrs = {}
    return s


def equal(q: pd.DataFrame) -> pd.Series:
    return plain(additive_index(q, CHANNELS, min_share=0.75)["fci"])


def factor(q: pd.DataFrame, isotropic: bool) -> pd.Series:
    return plain(factor_index(q, COLS, isotropic=isotropic)["fci"])


def factor_shares(q: pd.DataFrame, isotropic: bool) -> dict[str, float]:
    f = fit(q[COLS], isotropic=isotropic)
    w = pd.Series(f.lam / f.psi, index=COLS)
    w = w / w.abs().sum()
    out = {k: float(w[c].sum()) for k, c in CHANNELS.items()}
    out["largest"] = f"{w.abs().idxmax()} {w.abs().max():.2f}"
    return out


def channel_frame(q: pd.DataFrame) -> pd.DataFrame:
    z = (q - q.mean()) / q.std()
    return pd.DataFrame({k: z[c].mean(axis=1) / z[c].mean(axis=1).std() for k, c in CHANNELS.items()})


def impact(q: pd.DataFrame, level: pd.Series, end: str, h: int = 12) -> dict[str, float]:
    y = growth_target(level, h).rename("y")
    frame = controls(level).join(channel_frame(q)).join(y).dropna()
    frame = frame[(frame.index >= "2003-01-01") & (frame.index <= pd.Timestamp(end) - pd.DateOffset(months=h + 1))]
    frame = frame[~covid_touch(frame.index, h)]
    r = sm.OLS(frame["y"], sm.add_constant(frame[["g3", "g12"] + list(CHANNELS)])).fit()
    b = (-r.params[list(CHANNELS)]).clip(lower=0)
    return {k: float(b[k] / b.sum()) for k in CHANNELS} | {"n": len(frame)}


def main(panel_path: str = "/tmp/fci_panel.pkl") -> None:
    d = Data(ROOT / "data" / "series")
    p = pd.read_pickle(panel_path)["1997-01":"2026-12"][COLS]
    level = d("imacec_nonmining_sa").dropna()
    level.index = level.index.to_period("M").to_timestamp()
    rows = []
    for end in ENDS:
        q = p[:end]
        for label, values in (("ML factor", factor_shares(q, False)), ("PPCA", factor_shares(q, True)),
                              ("impact", impact(q, level, end))):
            rows.append({"window_end": end, "method": label, **values})
    by_window = pd.DataFrame(rows)
    (HERE / "results").mkdir(exist_ok=True)
    by_window.to_csv(HERE / "results" / "weights_by_window.csv", index=False, float_format="%.3f")
    pd.set_option("display.width", 200)
    print(by_window.to_string(index=False, float_format=lambda v: f"{v:.2f}"))

    print("\nChannels' effect on non-mining growth over the next 12 months (pp per sd, HAC t):")
    y = growth_target(level, 12).rename("y")
    frame = controls(level).join(channel_frame(p)).join(y).dropna()
    frame = frame[~covid_touch(frame.index, 12)]
    for start, end in (("2003-01", "2019-12"), ("2003-01", "2026-12")):
        sample = frame[start:end]
        r = sm.OLS(sample["y"], sm.add_constant(sample[["g3", "g12"] + list(CHANNELS)])).fit(
            cov_type="HAC", cov_kwds={"maxlags": 13})
        print(f"  {start} to {end} (n={len(sample)}): "
              + "  ".join(f"{k} {r.params[k]:+.2f} (t {r.tvalues[k]:+.1f})" for k in CHANNELS))

    versions = {"equal": equal, "ML factor": lambda q: factor(q, False), "PPCA": lambda q: factor(q, True)}
    full = {k: fn(p) for k, fn in versions.items()}
    print("\nRevisions: the history as estimated then against now")
    out = []
    for name, fn in versions.items():
        for end in ("2011-12", "2016-12", "2021-12"):
            both = pd.concat([fn(p[:end]).rename("then"), full[name].rename("now")], axis=1).dropna()
            gap = both["now"] - both["then"]
            out.append({"version": name, "data_to": end, "mean_abs_change": gap.abs().mean(), "max_abs_change":
                        gap.abs().max(), "corr": both.corr().iloc[0, 1]})
    revisions = pd.DataFrame(out)
    print(revisions.to_string(index=False, float_format=lambda v: f"{v:.3f}"))

    frame = pd.DataFrame(full)
    imf_path = ROOT / "data" / "imf" / "fci_chile.csv"
    agree = {"corr_with_equal": frame.corr()["equal"]}
    if imf_path.exists():
        imf = pd.read_csv(imf_path, parse_dates=["date"]).set_index("date")["fci"]
        both = frame.join(imf.rename("imf"), how="inner")
        agree["corr_with_imf"] = both.corr()["imf"].drop("imf")
        agree["corr_with_imf_12m_changes"] = (both - both.shift(12)).dropna().corr()["imf"].drop("imf")
        print(f"\nIMF overlap: {both.index[0]:%Y-%m} to {both.index[-1]:%Y-%m}")
    agreement = pd.DataFrame(agree)
    print(agreement.to_string(float_format=lambda v: f"{v:.3f}"))
    revisions.merge(agreement, left_on="version", right_index=True).to_csv(
        HERE / "results" / "weights_versions.csv", index=False, float_format="%.3f")


if __name__ == "__main__":
    main(*sys.argv[1:2])
