"""Out-of-sample tests of financial conditions indices against activity (the seasonally adjusted IMACEC).

At each forecast origin t (end of month t) the index is estimated again with the data available then (each indicator
lagged by its publication delay), the forecasting regressions are fitted on the months before t whose outcome is
known, and the forecast is made for growth from t-1 (the last IMACEC known at t) to t+h. Point forecasts by OLS and
the 10th and 50th percentiles by quantile regression, against a benchmark without the index. COVID months (March 2020
to December 2021) are kept out of every fit; scores are given with and without them.
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass, field
from typing import Callable

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats

warnings.filterwarnings("ignore")

COVID = (pd.Timestamp("2020-03-01"), pd.Timestamp("2021-12-01"))


def growth_target(level: pd.Series, h: int) -> pd.Series:
    """Annualized average growth from t-1 to t+h, in percent, dated t."""
    lg = np.log(level)
    return (1200 / (h + 1)) * (lg.shift(-h) - lg.shift(1))


def controls(level: pd.Series) -> pd.DataFrame:
    """What is known at t about activity: growth over the 3 and 12 months to t-1 (annualized, percent)."""
    lg = np.log(level)
    return pd.DataFrame({"g3": 400 * (lg.shift(1) - lg.shift(4)), "g12": 100 * (lg.shift(1) - lg.shift(13))})


def covid_touch(index: pd.DatetimeIndex, h: int) -> np.ndarray:
    """Months whose target window (t-1 to t+h) overlaps March 2020 to December 2021."""
    start = index - pd.DateOffset(months=1)
    end = index + pd.DateOffset(months=h)
    return np.asarray((end >= COVID[0]) & (start <= COVID[1]))


@dataclass
class Result:
    name: str
    h: int
    forecasts: pd.DataFrame = field(default_factory=pd.DataFrame)  # origin, y, base, model, q10b, q10m, q50b, q50m


def tick(u: np.ndarray, tau: float) -> np.ndarray:
    return np.where(u >= 0, tau * u, (tau - 1) * u)


def clark_west(y: np.ndarray, f_base: np.ndarray, f_model: np.ndarray, h: int) -> tuple[float, float]:
    """Clark and West (2007) test for nested models: t statistic (Newey-West, h-1 lags) and one-sided p value."""
    adj = (y - f_base) ** 2 - ((y - f_model) ** 2 - (f_base - f_model) ** 2)
    n = len(adj)
    x = np.ones((n, 1))
    res = sm.OLS(adj, x).fit(cov_type="HAC", cov_kwds={"maxlags": max(h, 1)})
    t = float(res.tvalues[0])
    return t, float(1 - stats.norm.cdf(t))


def dm_tick(y: np.ndarray, q_base: np.ndarray, q_model: np.ndarray, tau: float, h: int) -> tuple[float, float]:
    """Diebold-Mariano on tick losses (positive t: the model's loss is smaller), Newey-West variance."""
    d = tick(y - q_base, tau) - tick(y - q_model, tau)
    res = sm.OLS(d, np.ones((len(d), 1))).fit(cov_type="HAC", cov_kwds={"maxlags": max(h, 1)})
    t = float(res.tvalues[0])
    return t, float(1 - stats.norm.cdf(t))


def histories(index_at: Callable[[pd.Timestamp], pd.Series], first_origin: str, last_origin: str) -> dict:
    """The index's history as estimated at each origin, computed once and shared by every horizon."""
    return {t: index_at(t) for t in pd.date_range(first_origin, last_origin, freq="MS")}


def run(name: str, index_at, level: pd.Series, h: int,
        first_origin: str, last_origin: str | None = None, min_train: int = 60) -> Result:
    """index_at(t) returns the index's history as estimated with the data available at t (one value a month), or
    index_at is a dict of such histories by origin (from histories())."""
    y_all = growth_target(level, h)
    x_all = controls(level)
    origins = pd.date_range(first_origin, last_origin or y_all.dropna().index[-1], freq="MS")
    rows = []
    for t in origins:
        if t not in y_all.index or np.isnan(y_all.get(t, np.nan)):
            continue
        idx = index_at.get(t) if isinstance(index_at, dict) else index_at(t)
        if idx is None or t not in idx.index or np.isnan(idx.loc[t]):
            continue
        frame = x_all.join(idx.rename("fci")).join(y_all.rename("y"))
        known = frame.index <= t - pd.DateOffset(months=h + 1)  # outcome known by t
        train = frame[known].dropna()
        train = train[~covid_touch(train.index, h)]
        if len(train) < min_train:
            continue
        xb = sm.add_constant(train[["g3", "g12"]])
        xm = sm.add_constant(train[["g3", "g12", "fci"]])
        now = frame.loc[[t]]
        nb = sm.add_constant(now[["g3", "g12"]], has_constant="add")
        nm = sm.add_constant(now[["g3", "g12", "fci"]], has_constant="add")
        if nb.isna().any(axis=None) or nm.isna().any(axis=None):
            continue
        ob = sm.OLS(train["y"], xb).fit()
        om = sm.OLS(train["y"], xm).fit()
        row = {"origin": t, "y": frame.loc[t, "y"], "base": float(np.asarray(ob.predict(nb))[0]), "model": float(np.asarray(om.predict(nm))[0]),
               "fci": float(now["fci"].iloc[0])}
        for tau in (0.1, 0.5):
            qb = sm.QuantReg(train["y"], xb).fit(q=tau, max_iter=5000)
            qm = sm.QuantReg(train["y"], xm).fit(q=tau, max_iter=5000)
            row[f"q{int(tau * 100)}b"] = float(np.asarray(qb.predict(nb))[0])
            row[f"q{int(tau * 100)}m"] = float(np.asarray(qm.predict(nm))[0])
        rows.append(row)
    return Result(name, h, pd.DataFrame(rows).set_index("origin"))


def summary(r: Result, exclude_covid: bool = True) -> dict:
    f = r.forecasts.dropna()
    if exclude_covid:
        f = f[~covid_touch(f.index, r.h)]
    y = f["y"].to_numpy()
    eb, em = y - f["base"].to_numpy(), y - f["model"].to_numpy()
    cw_t, cw_p = clark_west(y, f["base"].to_numpy(), f["model"].to_numpy(), r.h)
    out = {"name": r.name, "h": r.h, "n": len(f), "rmse_ratio": float(np.sqrt((em ** 2).mean() / (eb ** 2).mean())),
           "mae_ratio": float(np.abs(em).mean() / np.abs(eb).mean()), "cw_t": cw_t, "cw_p": cw_p}
    for tau in (0.1, 0.5):
        k = int(tau * 100)
        lb = tick(y - f[f"q{k}b"].to_numpy(), tau).mean()
        lm = tick(y - f[f"q{k}m"].to_numpy(), tau).mean()
        t, p = dm_tick(y, f[f"q{k}b"].to_numpy(), f[f"q{k}m"].to_numpy(), tau, r.h)
        out[f"q{k}_ratio"] = float(lm / lb)
        out[f"q{k}_t"] = t
        out[f"q{k}_p"] = p
    return out
