"""The next IMACEC: the site's two-stage estimate of the IMACEC's 12-month change (total and non-mining), its
out-of-sample record from January 2022 and the latest estimates.

Rebuilt with plain pandas and numpy (and the holidays package for Chile's holidays) from data/series: imacec,
imacec_nonmining, eee_imacec, eee_imacec_nonmining, INE's ine_mining_production, ine_manufacturing_production,
ine_utilities_production and ine_retail_activity, and GDP at current prices gdp_nominal_q, gdp_nominal_mining_q,
gdp_nominal_manufacturing_q, gdp_nominal_utilities_q and gdp_nominal_commerce_q (quarterly).

Month t is estimated by least squares with a constant on the months before t that have every variable, leaving out
March 2020 to December 2021 and needing 36 months. Variables: the non-mining 12-month change in t-1, business days in t
less those in t-12 (Monday to Friday, less holidays), the EEE median taken in t+1 (which asks about t) and, in the
stage with INE's indices, each index's 12-month change times its sector's share of GDP at current prices in the
calendar year before t (two years before in January; retail takes commerce's share), divided by one minus mining's
share in the non-mining model, which leaves mining out. Errors are actual minus estimate from January 2022."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "measures"))  # the shared readers

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from _common import entry, series  # noqa: E402

FIRST, RECORD_FROM = pd.Period("2013-01", "M"), pd.Period("2022-01", "M")
GAP = (pd.Period("2020-03", "M"), pd.Period("2021-12", "M"))
INDICES = {"min": ("ine_mining_production", "gdp_nominal_mining_q"),
           "man": ("ine_manufacturing_production", "gdp_nominal_manufacturing_q"),
           "util": ("ine_utilities_production", "gdp_nominal_utilities_q"),
           "ret": ("ine_retail_activity", "gdp_nominal_commerce_q")}
SPECS = {("total", "ine"): ["lag", "days", "w_min", "w_man", "w_util", "w_ret", "eee"],
         ("nonmining", "ine"): ["lag", "days", "x_man", "x_util", "x_ret", "eee"],
         ("total", "early"): ["lag", "days", "eee"],
         ("nonmining", "early"): ["lag", "days", "eee"]}


def by_month(s: pd.Series) -> pd.Series:
    if s.empty:
        return pd.Series(dtype=float, index=pd.PeriodIndex([], freq="M"))
    s = s.copy()
    s.index = s.index.to_period("M")
    return s[~s.index.duplicated(keep="last")]


def twelve_months(s: pd.Series) -> pd.Series:
    s = by_month(s)
    return (s / s.shift(12, freq="M") - 1).dropna() * 100


def weekdays_less_holidays(months: pd.PeriodIndex) -> pd.Series:
    import holidays

    off = pd.DatetimeIndex(sorted(holidays.Chile(years=range(months.min().year - 1, months.max().year + 2))))
    rule = pd.offsets.CustomBusinessDay(holidays=off)
    return pd.Series([len(pd.date_range(m.start_time, m.end_time.normalize(), freq=rule)) for m in months],
                     index=months)


def yearly_share(part: pd.Series, total: pd.Series) -> dict:
    if part.empty or total.empty:
        return {}

    def full_years(s):
        counts = s.groupby(s.index.year).count()
        return s.groupby(s.index.year).sum()[counts == 4]
    ratio = (full_years(part) / full_years(total)).dropna()
    return ratio.to_dict()


def build(root: Path) -> dict:
    total, nonmining = twelve_months(series(root, "imacec")), twelve_months(series(root, "imacec_nonmining"))
    eee, eee_nm = by_month(series(root, "eee_imacec")), by_month(series(root, "eee_imacec_nonmining"))
    if total.empty or nonmining.empty or eee.empty:
        return {}
    months = pd.period_range(min(total.index.min(), nonmining.index.min()), total.index.max() + 2, freq="M")
    x = pd.DataFrame(index=months)
    x["total"], x["nonmining"] = total, nonmining
    x["lag"] = nonmining.shift(1, freq="M")
    days = weekdays_less_holidays(pd.period_range(months.min() - 12, months.max(), freq="M"))
    x["days"] = (days - days.shift(12, freq="M")).reindex(months)
    x["eee"] = eee.shift(-1, freq="M")
    x["eee_nm"] = eee_nm.shift(-1, freq="M")
    gdp = series(root, "gdp_nominal_q")
    weights = {}
    for name, (index, sector) in INDICES.items():
        share = yearly_share(series(root, sector), gdp)
        weights[name] = pd.Series([share.get(m.year - 2 if m.month == 1 else m.year - 1, np.nan) for m in months],
                                  index=months)
        x["w_" + name] = weights[name] * twelve_months(series(root, index)).reindex(months)
    for name in ("man", "util", "ret"):
        x["x_" + name] = x["w_" + name] / (1 - weights["min"])

    def fit(target, stage, t):
        cols = SPECS[(target, stage)]
        if x.loc[t, cols].isna().any():
            return np.nan
        past = x.loc[x.index < t, [target] + cols].dropna()
        past = past[(past.index < GAP[0]) | (past.index > GAP[1])]
        if len(past) < 36:
            return np.nan
        a = np.column_stack([np.ones(len(past)), past[cols].to_numpy(float)])
        coef = np.linalg.solve(a.T @ a, a.T @ past[target].to_numpy(float))
        return float(coef[0] + x.loc[t, cols].to_numpy(float) @ coef[1:])

    last = total.index.max()
    out = {}
    for target in ("nonmining", "total"):
        actual = x[target].loc[FIRST:last].dropna()
        bench = x["eee" if target == "total" else "eee_nm"]
        for stage in ("ine", "early"):
            path = pd.Series({t: fit(target, stage, t) for t in actual.index}).dropna()
            errors = (actual - path).loc[RECORD_FROM:].dropna()
            out[f"nowcast_{target}_{stage}_mae"] = entry(errors.index[-1].to_timestamp(), errors.abs().mean())
            out[f"nowcast_{target}_{stage}_last"] = entry(path.index[-1].to_timestamp(), path.iloc[-1])
            out[f"nowcast_{target}_{stage}_next"] = entry((last + 1).to_timestamp(), fit(target, stage, last + 1))
            if stage == "ine":
                survey = (actual - bench.reindex(path.index)).loc[RECORD_FROM:].dropna()
                out[f"nowcast_{target}_eee_mae"] = entry(survey.index[-1].to_timestamp(), survey.abs().mean())
    return {k: v for k, v in out.items() if v is not None}


if __name__ == "__main__":
    import json

    root = Path(__file__).resolve().parents[2] / "data"
    print(json.dumps(build(root), indent=2))
