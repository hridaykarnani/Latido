"""The TVP-FAVAR of Koop and Korobilis (2014), the starting point paper's third method, on the final design's twelve
indicators, compared with equal weights (README, "The TVP-FAVAR").

Model (Koop and Korobilis 2014, section 2, and the starting point's equations 3 and 4):
    x_t = lam_y_t y_t + lam_f_t f_t + v_t,                     v_t ~ N(0, V_t), V_t diagonal
    w_t = [y_t, f_t] = c_t + B_t,1 w_t-1 + ... + B_t,p w_t-p + e_t,   e_t ~ N(0, Q_t)
x_t are the indicators (each signed so that up is tighter and standardized), y_t the macro block (inflation and IMACEC
growth, as the starting point had it), f_t the index. Loadings and VAR coefficients follow random walks whose
innovation variances are set by forgetting factors (0.99), and V_t and Q_t are exponentially weighted moving averages
(decay 0.96), the values Koop and Korobilis fix.

Estimation (their section 2.2, after Doz, Giannone and Reichlin 2011):
1. f~_t, the principal components estimate of the factor (probabilistic principal components by EM, model.fit with
   isotropic=True, so the unbalanced panel needs no imputation).
2. Given f~, each indicator's time-varying regression on [y_t, f~_t] and the TVP-VAR on [y_t, f~_t], by Kalman filters
   with forgetting factors.
3. Given those parameters, f_t by the Kalman filter on the state space of w_t: the index in month t uses data up to t,
   as Koop and Korobilis report it. A month's macro data that are not out yet are left to the filter.

The index's implicit weights in month t: once y_t is known, the filter moves f_t by each indicator in proportion to
lam_f_it / V_it, so its weights are those ratios normalized over the indicators observed, as in a factor model's score.

Usage: python tvp_favar.py [panel.pkl]  (the panel from panel.load, as run_all.py). Writes results/tvp_*.csv.
"""

from __future__ import annotations

import sys
import warnings
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from build import additive_index, available  # noqa: E402
from model import fit, scores  # noqa: E402
from panel import ROOT, Data  # noqa: E402

CHANNELS = {"stance": ["policy_gap", "real_slope_long"], "credit": ["lending_standards", "mortgage_spread"],
            "local": ["log_embig_chile", "ipsa_real", "fx_vol_float", "fx_depreciation", "sov_local_5y"],
            "external": ["ebp", "ofr_fsi", "dollar_change"]}
COLS = sum(CHANNELS.values(), [])

FORGET = 0.99  # forgetting factor for loadings and VAR coefficients (Koop and Korobilis's kappa_3 = kappa_4)
DECAY = 0.96   # EWMA decay for V_t and Q_t (their lambda_1 = lambda_2)
LAGS = 3       # monthly VAR lags (a quarter, the starting point's defactoring used up to three)
PRIOR = 4.0    # prior variance of loadings, intercepts and the initial state (theirs)
EXACT = 1e-6   # measurement variance of the macro block, which is observed
BURN_IN = "2005-01"  # weights are reported from here: the filters' first two years (2003-2004 for the credit
                     # indicators) are transients


# --- the macro block ------------------------------------------------------------------------------------------------

def macro(d: Data, spec: str = "monthly") -> pd.DataFrame:
    """y_t: inflation and IMACEC growth. "monthly" as the starting point's ImacecG: the seasonally adjusted IMACEC's
    monthly log change and the CPI's monthly change (INE's, seasonality removed by calendar-month means). "annual":
    both over 12 months. Percent."""
    imacec_sa = d("imacec_sa").dropna()
    imacec = d("imacec").dropna()
    cpi = d("cpi_var_hist").dropna()
    for s in (imacec_sa, imacec, cpi):
        s.index = s.index.to_period("M").to_timestamp()
    if spec == "monthly":
        growth = 100 * np.log(imacec_sa).diff()
        infl = cpi
    else:
        growth = 100 * (imacec / imacec.shift(12) - 1)
        level = (1 + cpi / 100).cumprod()
        infl = 100 * (level / level.shift(12) - 1)
    return pd.DataFrame({"inflation": infl, "growth": growth})["1990-01":]


def deseasonalize(y: pd.DataFrame) -> pd.DataFrame:
    """Monthly inflation less its calendar-month mean over the window (the window's data only, so real time)."""
    out = y.copy()
    s = out["inflation"].dropna()
    means = s.groupby(s.index.month).transform("mean") - s.mean()
    out.loc[s.index, "inflation"] = s - means
    return out


def standardize(frame: pd.DataFrame) -> pd.DataFrame:
    return (frame - frame.mean()) / frame.std()


# --- step 1: principal components -----------------------------------------------------------------------------------

def principal_components(x: pd.DataFrame) -> pd.Series:
    """One factor by probabilistic principal components on the unbalanced panel, standardized, up = tighter."""
    f = fit(x, isotropic=True)
    sc = scores(f, x)["fci"]
    sc = (sc - sc.mean()) / sc.std()
    if sc.corr(x.mean(axis=1)) < 0:
        sc = -sc
    return sc


# --- step 2: time-varying parameters given the factor ---------------------------------------------------------------

def loadings_filter(x: np.ndarray, z: np.ndarray, forget: float = FORGET, decay: float = DECAY
                    ) -> tuple[np.ndarray, np.ndarray]:
    """Each indicator's random-walk regression x_it = z_t theta_it + v_it by the Kalman filter with a forgetting factor
    and an EWMA variance. Returns theta (T, n, k) and V (T, n), NaN before an indicator's first observation. A month
    without the indicator or the regressors carries the prediction."""
    t_len, n = x.shape
    k = z.shape[1]
    theta = np.full((t_len, n, k), np.nan)
    var = np.full((t_len, n), np.nan)
    for i in range(n):
        b = np.zeros(k)
        p = PRIOR * np.eye(k)
        v = 1.0
        started = False
        for t in range(t_len):
            ok = not np.isnan(x[t, i]) and not np.isnan(z[t]).any()
            if not started and not ok:
                continue
            started = True
            p = p / forget
            if ok:
                zt = z[t]
                err = x[t, i] - zt @ b
                v = max(decay * v + (1 - decay) * err ** 2, 1e-3)
                f = zt @ p @ zt + v
                gain = p @ zt / f
                b = b + gain * err
                p = p - np.outer(gain, zt @ p)
            theta[t, i] = b
            var[t, i] = v
    return theta, var


def lagged(w: np.ndarray, lags: int) -> np.ndarray:
    """Regressors [1, w_t-1, ..., w_t-p] by month (NaN where a lag is missing)."""
    t_len, m = w.shape
    out = np.full((t_len, 1 + m * lags), np.nan)
    out[:, 0] = 1.0
    for j in range(1, lags + 1):
        out[j:, 1 + (j - 1) * m: 1 + j * m] = w[:-j]
    return out


def var_filter(w: np.ndarray, lags: int = LAGS, forget: float = FORGET, decay: float = DECAY
               ) -> tuple[np.ndarray, np.ndarray]:
    """The TVP-VAR w_t = C_t r_t + e_t, coefficients by the Kalman filter with a forgetting factor (prior: Minnesota-like
    variances, 4 for intercepts and 0.1 / j^2 for lag j, as Koop and Korobilis) and Q_t by EWMA. Returns the
    coefficients (T, m, 1 + m p) and Q (T, m, m)."""
    t_len, m = w.shape
    r = lagged(w, lags)
    k = r.shape[1]
    prior = np.concatenate([[PRIOR]] + [[0.1 / j ** 2] * m for j in range(1, lags + 1)])
    beta = np.zeros(m * k)
    p = np.diag(np.tile(prior, m))
    q = np.eye(m)
    coef = np.full((t_len, m, k), np.nan)
    cov = np.full((t_len, m, m), np.nan)
    started = False
    for t in range(t_len):
        ok = not np.isnan(w[t]).any() and not np.isnan(r[t]).any()
        if not started and not ok:
            continue
        started = True
        p = p / forget
        if ok:
            zt = np.kron(np.eye(m), r[t])  # (m, m k): equation by equation, same regressors
            err = w[t] - zt @ beta
            q = decay * q + (1 - decay) * np.outer(err, err)
            q = q + 1e-6 * np.eye(m)
            f = zt @ p @ zt.T + q
            gain = p @ zt.T @ np.linalg.inv(f)
            beta = beta + gain @ err
            p = p - gain @ zt @ p
            p = (p + p.T) / 2
        coef[t] = beta.reshape(m, k)
        cov[t] = q
    return coef, cov


# --- step 3: the factor given the parameters ------------------------------------------------------------------------

@dataclass
class Result:
    fci: pd.Series                # f_t|t, standardized over the window
    weights: pd.DataFrame         # implicit weights lam_f / V, normalized over the indicators observed
    loadings: pd.DataFrame        # lam_f_t (the starting point's "time varying eigenvectors")
    start: pd.Series              # step 1's principal components


def factor_filter(x: np.ndarray, y: np.ndarray, theta: np.ndarray, var: np.ndarray, coef: np.ndarray,
                  cov: np.ndarray, f0: np.ndarray, lags: int = LAGS, purge: bool = True) -> np.ndarray:
    """f_t|t from the state space of S_t = [w_t, ..., w_t-p+1], w_t = [y_t, f_t]: y_t observed (when out), x_t through
    the loadings. Returns f_t|t (T,). Months before the parameters exist take the principal components (f0)."""
    t_len, n = x.shape
    s = y.shape[1]
    m = s + 1
    dim = m * lags
    state = np.zeros(dim)
    pcov = PRIOR * np.eye(dim)
    out = np.full(t_len, np.nan)
    begun = False
    for t in range(t_len):
        have_par = not np.isnan(coef[t]).any()
        if not begun:
            if not have_par:
                out[t] = f0[t]
                continue
            begun = True
            # start from the data: the lags of w from y and the principal components
            for j in range(lags):
                if t - j - 1 >= 0:
                    state[j * m: j * m + s] = np.nan_to_num(y[t - j - 1])
                    state[j * m + s] = np.nan_to_num(f0[t - j - 1])
        # prediction
        c = coef[t]
        a = np.zeros((dim, dim))
        a[:m, :] = c[:, 1:]
        if lags > 1:
            a[m:, :-m] = np.eye(dim - m)
        const = np.zeros(dim)
        const[:m] = c[:, 0]
        state = const + a @ state
        g = np.zeros((dim, m))
        g[:m, :m] = np.eye(m)
        pcov = a @ pcov @ a.T + g @ cov[t] @ g.T
        # measurement: observed macro variables and indicators
        rows, obs, noise = [], [], []
        for j in range(s):
            if not np.isnan(y[t, j]):
                h = np.zeros(dim)
                h[j] = 1.0
                rows.append(h)
                obs.append(y[t, j])
                noise.append(EXACT)
        for i in range(n):
            if np.isnan(x[t, i]) or np.isnan(theta[t, i]).any():
                continue
            h = np.zeros(dim)
            if purge:
                h[:s] = theta[t, i, :s]
            h[s] = theta[t, i, s] if purge else theta[t, i, -1]
            rows.append(h)
            obs.append(x[t, i])
            noise.append(var[t, i])
        if rows:
            hm = np.array(rows)
            f = hm @ pcov @ hm.T + np.diag(noise)
            gain = pcov @ hm.T @ np.linalg.inv(f)
            state = state + gain @ (np.array(obs) - hm @ state)
            pcov = pcov - gain @ hm @ pcov
            pcov = (pcov + pcov.T) / 2
        out[t] = state[s]
    return out


def estimate(x: pd.DataFrame, y: pd.DataFrame, lags: int = LAGS, purge: bool = True,
             forget: float = FORGET, decay: float = DECAY) -> Result:
    """The three steps on one window. x: indicators (signed, up = tighter), y: the macro block, same months. With
    purge=False the indicators load on the factor alone (no lam_y), the macro block stays in the VAR."""
    x = standardize(x)
    y = standardize(y.reindex(x.index))
    f0 = principal_components(x)
    z = np.column_stack([y.to_numpy(), f0.to_numpy()]) if purge else f0.to_numpy()[:, None]
    theta, var = loadings_filter(x.to_numpy(), z, forget, decay)
    if not purge:  # keep the layout [lam_y..., lam_f] with lam_y = 0
        theta = np.concatenate([np.zeros(theta.shape[:2] + (y.shape[1],)), theta], axis=2)
    w = np.column_stack([y.to_numpy(), f0.to_numpy()])
    coef, cov = var_filter(w, lags, forget, decay)
    f = factor_filter(x.to_numpy(), y.to_numpy(), theta, var, coef, cov, f0.to_numpy(), lags, purge=True)
    fci = pd.Series(f, index=x.index)
    if fci.corr(f0) < 0:
        fci = -fci
    fci = (fci - fci.mean()) / fci.std()
    lam_f = theta[:, :, -1]
    ratio = np.where(np.isnan(x.to_numpy()), np.nan, lam_f / var)
    weights = pd.DataFrame(ratio / np.nansum(np.abs(ratio), axis=1, keepdims=True), index=x.index, columns=x.columns)
    return Result(fci, weights, pd.DataFrame(lam_f, index=x.index, columns=x.columns), f0)


# --- comparisons ----------------------------------------------------------------------------------------------------

def equal(q: pd.DataFrame) -> pd.Series:
    s = additive_index(q, CHANNELS, min_share=0.75)["fci"].copy()
    s.attrs = {}
    return s


def channel_shares(weights: pd.DataFrame, start: str = BURN_IN) -> pd.DataFrame:
    """Each channel's share of the implicit weights by month, from `start` (the filters' first two years are
    transients: each indicator's loading starts at zero with a wide prior). Weights are normalized over the indicators
    observed that month, the ones the filter used."""
    w = weights[start:]
    return pd.DataFrame({k: w[c].sum(axis=1, min_count=1) for k, c in CHANNELS.items()}).dropna(how="all")


def window(p: pd.DataFrame, y: pd.DataFrame, end: str, spec: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    q = p[:end]
    yy = y[:end]
    if spec == "monthly":
        yy = deseasonalize(yy)
    return q, yy.reindex(q.index)


def fmt(v: float) -> str:
    return f"{v:.3f}"


def main(panel_path: str = "/tmp/fci_panel.pkl") -> None:
    d = Data(ROOT / "data" / "series")
    p = pd.read_pickle(panel_path)["1997-01":"2026-12"][COLS]
    p = p[p.notna().any(axis=1)]
    out_dir = HERE / "results"
    out_dir.mkdir(exist_ok=True)
    imf_path = ROOT / "data" / "imf" / "fci_chile.csv"
    imf = pd.read_csv(imf_path, parse_dates=["date"]).set_index("date")["fci"] if imf_path.exists() else None
    eq = equal(p)
    pd.set_option("display.width", 220)

    versions = {  # name: (macro block, purge, EWMA decay)
        "TVP-FAVAR": ("monthly", True, DECAY),
        "TVP-FAVAR, 12-month macro": ("annual", True, DECAY),
        "TVP, no purge": ("monthly", False, DECAY),
        "TVP-FAVAR, decay 0.99": ("monthly", True, 0.99),
    }
    results = {}
    for name, (spec, purge, decay) in versions.items():
        q, yy = window(p, macro(d, spec), "2026-12", spec)
        results[name] = estimate(q, yy, purge=purge, decay=decay)
    base = results["TVP-FAVAR"]

    # 1. agreement with equal weights and with the IMF's index (itself a TVP-FAVAR purged of activity and inflation)
    frame = pd.DataFrame({"equal": eq, **{k: r.fci for k, r in results.items()},
                          "principal components (step 1)": base.start})
    common = frame.dropna()
    agree = pd.DataFrame({"corr_with_equal": common.corr()["equal"],
                          "corr_12m_changes_with_equal": (common - common.shift(12)).dropna().corr()["equal"]})
    if imf is not None:
        both = frame.join(imf.rename("imf"), how="inner").dropna()
        agree["corr_with_imf"] = both.corr()["imf"].drop("imf")
        agree["corr_with_imf_12m_changes"] = (both - both.shift(12)).dropna().corr()["imf"].drop("imf")
    print(f"1. Agreement ({common.index[0]:%Y-%m} to {common.index[-1]:%Y-%m}; IMF: 1999-01 to 2016-06)")
    print(agree.to_string(float_format=fmt))

    # 2. implicit weights by channel (equal weights: a quarter each by construction)
    rows = []
    print(f"\n2. Channel shares of the implicit weights, {BURN_IN} to {p.index[-1]:%Y-%m}")
    for name in ("TVP-FAVAR", "TVP-FAVAR, decay 0.99"):
        sh = channel_shares(results[name].weights)
        for k in CHANNELS:
            s = sh[k]
            rows.append({"version": name, "channel": k, "mean": s.mean(), "min": s.min(), "min_month": f"{s.idxmin():%Y-%m}",
                         "max": s.max(), "max_month": f"{s.idxmax():%Y-%m}", "2008-12": s.asof(pd.Timestamp("2008-12-01")),
                         "2022-11": s.asof(pd.Timestamp("2022-11-01")), "latest": s.iloc[-1],
                         "months_below_10pct": (s < 0.10).mean()})
    shares = pd.DataFrame(rows)
    print(shares.to_string(index=False, float_format=lambda v: f"{v:.2f}"))
    loads = base.loadings[BURN_IN:]
    weights = base.weights[BURN_IN:]
    ranges = pd.DataFrame({"loading_min": loads.min(), "loading_max": loads.max(),
                           "weight_min": weights.min(), "weight_max": weights.max(), "weight_mean": weights.mean()})
    print("\nLoadings (the starting point's \"time varying eigenvectors\") against the implicit weights, TVP-FAVAR:")
    print(ranges.to_string(float_format=lambda v: f"{v:.2f}"))

    # 3. revisions: the history as estimated with the data up to then against now
    out = []
    for name in ("TVP-FAVAR", "equal"):
        for end in ("2011-12", "2016-12", "2021-12"):
            if name == "equal":
                then, now = equal(p[:end]), eq
            else:
                q, yy = window(p, macro(d, "monthly"), end, "monthly")
                then, now = estimate(q, yy).fci, base.fci
            both = pd.concat([then.rename("then"), now.rename("now")], axis=1).dropna()
            gap = both["now"] - both["then"]
            out.append({"version": name, "data_to": end, "mean_abs_change": gap.abs().mean(),
                        "max_abs_change": gap.abs().max(), "corr": both.corr().iloc[0, 1]})
    revisions = pd.DataFrame(out)
    print("\n3. Revisions: the history estimated with data to then, against now")
    print(revisions.to_string(index=False, float_format=fmt))

    # 4. episodes
    months = ["1998-10", "2001-09", "2008-12", "2011-09", "2020-04", "2022-11", "2025-09", "2026-11"]
    ep = pd.DataFrame({k: frame[k] for k in ("equal", "TVP-FAVAR", "principal components (step 1)")})
    pct = ep.rank(pct=True) * 100
    table = pd.DataFrame({f"{k}": ep[k].reindex(pd.to_datetime(months)).round(2) for k in ep}
                         | {f"{k} percentile": pct[k].reindex(pd.to_datetime(months)).round(0) for k in ep})
    table.index = months
    print("\n4. Episodes (standard deviations; percentile in the index's own history)")
    print(table.to_string())

    # 5. robustness of the TVP-FAVAR to its own settings
    y = window(p, macro(d, "monthly"), "2026-12", "monthly")[1]
    checks = {"1 lag": dict(lags=1), "6 lags": dict(lags=6), "forgetting 0.98": dict(forget=0.98),
              "forgetting 0.995": dict(forget=0.995), "EWMA decay 0.99": dict(decay=0.99)}
    rob = {label: pd.concat([estimate(p, y, **kw).fci, base.fci], axis=1).dropna().corr().iloc[0, 1]
           for label, kw in checks.items()}
    print("\n5. Correlation with the baseline TVP-FAVAR:", ", ".join(f"{k} {v:.3f}" for k, v in rob.items()))

    frame.to_csv(out_dir / "tvp_indices.csv", float_format="%.4f", index_label="month")
    agree.to_csv(out_dir / "tvp_agreement.csv", float_format="%.3f", index_label="version")
    shares.to_csv(out_dir / "tvp_channel_shares.csv", index=False, float_format="%.3f")
    revisions.to_csv(out_dir / "tvp_revisions.csv", index=False, float_format="%.3f")
    table.to_csv(out_dir / "tvp_episodes.csv", index_label="month")
    base.loadings.to_csv(out_dir / "tvp_loadings.csv", float_format="%.4f", index_label="month")
    base.weights.to_csv(out_dir / "tvp_weights.csv", float_format="%.4f", index_label="month")


def realtime(spec: str = "monthly", purge: bool = True, first: str = "2006-01", panel_path: str = "/tmp/fci_panel.pkl",
             carry: bool = True) -> dict:
    """The index's history as estimated at each origin with the data published by then (indicators by build.available,
    latest values carried at the ragged edge as in the final design's test, the macro block through the month before),
    for evaluate.run."""
    d = Data(ROOT / "data" / "series")
    p = pd.read_pickle(panel_path)["1997-01":"2026-12"][COLS]
    y_all = macro(d, spec)
    level = d("imacec_nonmining_sa").dropna()
    last = level.index[-1].to_period("M").to_timestamp()
    hist = {}
    for t in pd.date_range(first, last, freq="MS"):
        q = available(p, t, carry=carry)
        q = q[q.notna().any(axis=1)]
        yy = y_all[: t - pd.DateOffset(months=1)]
        if spec == "monthly":
            yy = deseasonalize(yy)
        hist[t] = estimate(q, yy.reindex(q.index), purge=purge).fci
    return hist


if __name__ == "__main__":
    main(*sys.argv[1:2])
