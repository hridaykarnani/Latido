"""Real-time out-of-sample comparison of index designs. Usage: python run_all.py VARIANT [VARIANT ...]"""
import warnings; warnings.filterwarnings("ignore")
import sys, time, json
sys.path.insert(0, ".")
import pandas as pd
from panel import Data, ROOT, month_mean, spread
from build import available, factor_index, channel_index, channel_index_eq, zavg_index
from evaluate import run, summary, histories

d = Data(ROOT / "data" / "series")
p = pd.read_pickle("/tmp/fci_panel.pkl")  # python -c "from panel import load; load().to_pickle('/tmp/fci_panel.pkl')"
p["tpm"] = month_mean(d("tpm"))
p["term_spread"] = spread(month_mean(d("bcp_10y")), month_mean(d("pdbc_90d")))
usd = month_mean(d("usd_observed")); p["fx_change_m"] = 100 * (usd / usd.shift(1) - 1)
p = p["1997-01":]
TARGET = sys.argv[1] if sys.argv[1] in ("nonmining", "total") else "nonmining"
key = {"nonmining": "imacec_nonmining_sa", "total": "imacec_sa"}[TARGET]
level = d(key).dropna(); level.index = level.index.to_period("M").to_timestamp()

STANCE = ["policy_gap", "real_slope_long", "long_rate_change"]
CREDIT = ["lending_standards", "mortgage_spread", "commercial_spread", "deposit_market_spread", "bank_spread_30_89"]
LOCAL = ["log_embig_chile", "ipsa_drawdown", "fx_vol_float", "fx_depreciation"]
EXTERNAL = ["ebp", "ofr_fsi", "dollar_change", "us_real_10y"]
CH4 = {"stance": STANCE, "credit": CREDIT, "local": LOCAL, "external": EXTERNAL}
CH5 = {"policy": ["policy_gap", "real_slope_long"], "long": ["long_rate_change", "nominal_10y_change", "us_10y_change"],
       "credit": CREDIT, "local": LOCAL, "external": ["ebp", "ofr_fsi", "dollar_change"]}
PAPER = ["tpm", "term_spread", "embig_chile", "fx_vol_float", "credit_growth", "ofr_fsi", "ebp", "fx_change_m", "commercial_spread"]
ALL = STANCE + CREDIT + LOCAL + EXTERNAL

CH4V2 = {"stance": ["policy_gap", "real_slope_long", "long_rate_change"],
         "credit": ["lending_standards", "mortgage_spread", "commercial_spread"],
         "local": ["log_embig_chile", "ipsa_drawdown", "fx_vol_float", "fx_depreciation"],
         "external": ["ebp", "ofr_fsi", "dollar_change", "us_10y_change"]}
ALLV2 = sum(CH4V2.values(), [])

V3A = {"stance": ["policy_gap", "real_slope_long"], "credit": ["lending_standards", "mortgage_spread"],
       "local": ["log_embig_chile", "ipsa_drawdown", "fx_vol_float", "fx_depreciation"],
       "external": ["ebp", "ofr_fsi", "dollar_change"]}
V3B = {"stance": ["policy_gap", "real_slope_long"],
       "credit": ["bls_consumer", "bls_mortgage", "bls_large", "bls_sme", "mortgage_spread"],
       "local": ["log_embig_chile", "ipsa_drawdown", "ipsa_real", "fx_vol_float", "fx_depreciation", "stress_local"],
       "external": ["ebp", "ofr_fsi", "ofr_em", "dollar_change"]}

V3C = {**V3A, "local": ["log_embig_chile", "ipsa_real", "fx_vol_float", "fx_depreciation"]}
V3D = {**V3A, "credit": ["bls_consumer", "bls_mortgage", "bls_large", "bls_sme", "mortgage_spread"]}

# December 26, 2026: the 5-year local-currency sovereign spread (IMF) joins local markets, from the review of the
# Federal Reserve's and the IMF's indices. v4_both also adds the 10-year BCU's volatility (MOVE's counterpart), which
# rule 4 leaves out (the BCU 10-year is already the long real rate), for the record.
V4 = {**V3C, "local": V3C["local"] + ["sov_local_5y"]}
FINAL = V4
VARIANTS = {
    "v4_zavg": lambda q: channel_index_eq(q, V4)["fci"],
    "v4_both": lambda q: channel_index_eq(q, {**V3C, "local": V3C["local"] + ["sov_local_5y", "rates_vol_bcu10"]})["fci"],
    "v4_vol_only": lambda q: channel_index_eq(q, {**V3C, "local": V3C["local"] + ["rates_vol_bcu10"]})["fci"],
    "v4_ppca": lambda q: channel_index(q, V4, isotropic=True)["fci"],
    "v4_single": lambda q: factor_index(q, sum(V4.values(), []), isotropic=True)["fci"],
    "v4_factor_all": lambda q: factor_index(q, sum(V4.values(), []))["fci"],
    **{f"v4_no_{k}": (lambda k: lambda q: channel_index_eq(q, {c: v for c, v in V4.items() if c != k})["fci"])(k)
       for k in V4},
    "v3c_single": lambda q: factor_index(q, sum(V3C.values(), []), isotropic=True)["fci"],
    **{f"v3c_only_{k}": (lambda k: lambda q: zavg_index(q, V3C[k]))(k) for k in V3C},
    **{f"v3c_no_{k}": (lambda k: lambda q: channel_index_eq(q, {c: v for c, v in V3C.items() if c != k})["fci"])(k)
       for k in V3C},
    "v3a_factor": lambda q: channel_index(q, V3A)["fci"],
    "v3c_zavg": lambda q: channel_index_eq(q, V3C)["fci"],
    "v3c_ppca": lambda q: channel_index(q, V3C, isotropic=True)["fci"],
    "v3c_factor": lambda q: channel_index(q, V3C)["fci"],
    "v3d_zavg": lambda q: channel_index_eq(q, V3D)["fci"],
    "v3d_ppca": lambda q: channel_index(q, V3D, isotropic=True)["fci"],
    "v3a_single": lambda q: factor_index(q, sum(V3A.values(), []), isotropic=True)["fci"],
    "v3a_zavg": lambda q: channel_index_eq(q, V3A)["fci"],
    "v3a_ppca": lambda q: channel_index(q, V3A, isotropic=True)["fci"],
    "v3b_zavg": lambda q: channel_index_eq(q, V3B)["fci"],
    "v3b_ppca": lambda q: channel_index(q, V3B, isotropic=True)["fci"],
    "v3b_single": lambda q: factor_index(q, sum(V3B.values(), []), isotropic=True)["fci"],
    "v2_zavg": lambda q: channel_index_eq(q, CH4V2)["fci"],
    "v2_factor": lambda q: channel_index(q, CH4V2)["fci"],
    "v2_single": lambda q: factor_index(q, ALLV2)["fci"],
    "all_factor": lambda q: factor_index(q, ALL)["fci"],
    "paper_like": lambda q: factor_index(q, PAPER)["fci"],
    "paper_pca": lambda q: factor_index(q, PAPER, isotropic=True)["fci"],
    "ch4_factor": lambda q: channel_index(q, CH4)["fci"],
    "ch4_zavg": lambda q: channel_index_eq(q, CH4)["fci"],
    "ch5_factor": lambda q: channel_index(q, CH5)["fci"],
    "stress_only": lambda q: channel_index(q, {"local": LOCAL, "external": EXTERNAL})["fci"],
    "stance_only": lambda q: factor_index(q, ["policy_gap", "real_slope_long"])["fci"],
    "zavg_no_trend_credit": lambda q: channel_index_eq(q, {**CH4, "credit": ["lending_standards", "mortgage_spread",
                                                                         "commercial_spread"]})["fci"],
    "zavg_no_us_real": lambda q: channel_index_eq(q, {**CH4, "external": ["ebp", "ofr_fsi", "dollar_change"]})["fci"],
    "zavg_no_long_change": lambda q: channel_index_eq(q, {**CH4, "stance": ["policy_gap", "real_slope_long"]})["fci"],
    "zavg_three": lambda q: channel_index_eq(q, {k: v for k, v in CH4.items() if k != "stance"})["fci"],
    "credit_only": lambda q: factor_index(q, CREDIT)["fci"],
    "local_only": lambda q: factor_index(q, LOCAL)["fci"],
    "external_only": lambda q: factor_index(q, EXTERNAL)["fci"],
}
CARRY_EDGE = "carry" in sys.argv
TAG = "carry" if CARRY_EDGE else "raw"
names = [a for a in sys.argv[1:] if a in VARIANTS] or list(VARIANTS)
last = level.index[-1]
for name in names:
    t0 = time.time()
    fn = VARIANTS[name]
    hist = histories(lambda t: fn(available(p, t, carry=CARRY_EDGE)), "2006-01", last.strftime("%Y-%m"))
    pd.to_pickle(hist, f"/tmp/hist_{TARGET}_{TAG}_{name}.pkl")
    for h in (3, 6, 12):
        r = run(name, hist, level, h, "2006-01")
        r.forecasts.to_pickle(f"/tmp/fc2_{TARGET}_{TAG}_{name}_{h}.pkl")
        s = summary(r); s2 = summary(r, exclude_covid=False)
        print(json.dumps({k: (round(v, 3) if isinstance(v, float) else v) for k, v in {**s, "rmse_all": s2["rmse_ratio"],
              "q10_all": s2["q10_ratio"]}.items()}), flush=True)
    print(name, "secs", round(time.time() - t0), flush=True)
