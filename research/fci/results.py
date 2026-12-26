"""Collect the out-of-sample scores of every design compared (run_all.py writes their forecasts) into
results/oos.csv, results/oos_subperiods.csv and the final design's forecasts into results/forecasts_final.csv.

Usage: python results.py [forecast folder, default /tmp]
"""

from __future__ import annotations

import sys
import warnings
from pathlib import Path

import pandas as pd

warnings.filterwarnings("ignore")
sys.path.insert(0, str(Path(__file__).resolve().parent))

from evaluate import Result, summary  # noqa: E402

HERE = Path(__file__).resolve().parent
FINAL = "v4_zavg"

# Every design compared, in the order the note discusses them. Earlier steps of the search are kept on purpose: the
# final design was chosen among them, and the record says so.
DESIGNS = {
    "paper_like": "Benchmark: one factor (maximum likelihood) on nine indicators like the starting point's (TPM, "
                  "term spread, EMBIG, peso volatility, credit growth, the peso's monthly change, commercial spread, "
                  "with the OFR index and the excess bond premium in place of the VIX and the NFCI)",
    "paper_pca": "The same nine, probabilistic principal components (the starting point's method)",
    "all_factor": "One factor (maximum likelihood) on 16 candidates before screening",
    "ch4_zavg": "Four channels, equal weights, 16 candidates before screening",
    "ch4_factor": "Four channels, a factor within each, 16 candidates before screening",
    "v2_zavg": "Four channels, equal weights, 14 candidates (trending bank spreads dropped)",
    "v2_factor": "Four channels, a factor within each, the same 14",
    "v2_single": "One factor on the same 14",
    "v3a_zavg": "Screened set with the IPSA's drawdown in place of its real change",
    "v3d_zavg": "Screened set with the bank survey's four segments as four indicators",
    "v3b_zavg": "Every candidate that passes the trend and coherence rules, composites included (18)",
    "v3c_zavg": "The 11 screened indicators of December 25, 2026, four channels, equal weights within and across",
    "v3c_ppca": "The same 11, probabilistic principal components within each channel",
    "v3c_factor": "The same 11, a maximum-likelihood factor within each channel",
    "v3c_single": "The same 11, one factor (probabilistic principal components), no channels",
    "v3c_no_stance": "Final without the monetary policy channel",
    "v3c_no_credit": "Final without the credit channel",
    "v3c_no_local": "Final without the local markets channel",
    "v3c_no_external": "Final without the external channel",
    "v3c_only_stance": "Monetary policy channel alone",
    "v3c_only_credit": "Credit channel alone (from 2003: fewer forecasts)",
    "v3c_only_local": "Local markets channel alone",
    "v3c_only_external": "External channel alone",
    FINAL: "FINAL (December 26, 2026): the 11 plus the 5-year local-currency sovereign spread in local markets (12), "
           "four channels, equal weights within and across channels",
    "v4_both": "Final plus the 10-year BCU's realized volatility in local markets (13)",
    "v4_vol_only": "The 11 of December 25 plus the 10-year BCU's realized volatility (12)",
    "v4_ppca": "The final 12, probabilistic principal components within each channel, channels equal",
    "v4_single": "The final 12, one factor (probabilistic principal components), no channels",
    "v4_factor_all": "The final 12, one factor (maximum likelihood), no channels",
    "v4_no_stance": "Final without the monetary policy channel",
    "v4_no_credit": "Final without the credit channel",
    "v4_no_local": "Final without the local markets channel",
    "v4_no_external": "Final without the external channel",
    "tvp_favar": "The final 12 in the TVP-FAVAR of Koop and Korobilis (2014), the starting point's third method: "
                 "time-varying loadings and VAR (forgetting factor 0.99, EWMA 0.96), purged of monthly inflation and "
                 "IMACEC growth, filtered factor (tvp_favar.py)",
    "tvp_nopurge": "The same TVP-FAVAR without the purge (the indicators load on the factor alone)",
}
PERIODS = (("2006-2015", "2006-01", "2015-12"), ("2016-2026", "2016-01", "2026-12"))


def load(folder: Path, target: str, name: str, h: int) -> pd.DataFrame | None:
    path = folder / f"fc2_{target}_carry_{name}_{h}.pkl"
    return pd.read_pickle(path) if path.exists() else None


def row(target: str, name: str, h: int, r: Result, period: str = "all") -> dict:
    s, s_all = summary(r), summary(r, exclude_covid=False)
    return {"target": target, "design": name, "h": h, "period": period, "n": s["n"],
            "rmse_ratio": round(s["rmse_ratio"], 3), "mae_ratio": round(s["mae_ratio"], 3),
            "cw_t": round(s["cw_t"], 2), "cw_p": round(s["cw_p"], 3),
            "q10_ratio": round(s["q10_ratio"], 3), "q10_p": round(s["q10_p"], 3),
            "q50_ratio": round(s["q50_ratio"], 3), "q50_p": round(s["q50_p"], 3),
            "rmse_ratio_with_covid": round(s_all["rmse_ratio"], 3), "description": DESIGNS[name]}


def main(folder: Path) -> None:
    rows, subs = [], []
    for target in ("nonmining", "total"):
        for name in DESIGNS:
            for h in (3, 6, 12):
                f = load(folder, target, name, h)
                if f is None:
                    continue
                rows.append(row(target, name, h, Result(name, h, f)))
                for label, start, end in PERIODS:
                    subs.append(row(target, name, h, Result(name, h, f.loc[start:end]), label))
                if name == FINAL:
                    out = f.assign(target=target, h=h)
                    out.to_csv(HERE / "results" / f"forecasts_final_{target}_{h}.csv", float_format="%.4f")
    (HERE / "results").mkdir(exist_ok=True)
    pd.DataFrame(rows).to_csv(HERE / "results" / "oos.csv", index=False)
    pd.DataFrame(subs).to_csv(HERE / "results" / "oos_subperiods.csv", index=False)
    print(pd.DataFrame(rows)[["target", "design", "h", "n", "rmse_ratio", "cw_p", "q10_ratio", "q50_ratio"]]
          .to_string(index=False))


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/tmp"))
