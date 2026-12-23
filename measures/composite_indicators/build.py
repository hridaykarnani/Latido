"""Composite activity and inflation indicators, rebuilt from the committed series with plain pandas.

Each series is scored against its own history since January 2013 (or its whole history when that is shorter than two
years): (reading - median) / (1.4826 x median absolute deviation), signed so that higher means stronger activity or more
price pressure, capped at +-4. A month's composite is the average score, carrying a series' latest reading forward up
to two months, for months where at least 60% of the theme's series have a reading of their own.

Activity: non-mining IMACEC (12-month change; seasonally adjusted, 3 months annualized), real retail sales (IVDCM, 28
days against the same 28 days 52 weeks earlier, deflated by CPI goods), business confidence excluding mining (IMCE),
consumer confidence (IPEC), internet job ads (12-month change), the unemployment rate's 12-month change (inverted),
employment (12-month change), power generation and IMACON construction (12-month changes) and capital goods imports
(3 months against a year earlier).

Inflation: CPI, CPI excluding volatile items, its services and goods (12-month changes), core's seasonally adjusted
3-month annualized pace (STL), expected inflation 11 months ahead (EEE), 2-year inflation compensation from swaps (monthly average), firms' expected inflation (IMCE, commerce and
manufacturing averaged) and nominal wages (IR, 12-month change).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

from _common import entry, series  # noqa: E402

START = pd.Timestamp("2013-01-01")


def by_month(s: pd.Series) -> pd.Series:
    s = s.dropna().sort_index()
    if s.empty:
        return pd.Series(dtype=float, index=pd.DatetimeIndex([]))
    s.index = s.index.to_period("M").to_timestamp()
    return s[~s.index.duplicated(keep="last")]


def year_change(s: pd.Series) -> pd.Series:
    m = by_month(s)
    return (m / m.shift(12, freq="MS").reindex(m.index) * 100 - 100).dropna()


def real_retail(root: Path) -> pd.Series:
    sales = series(root, "ivdcm")
    goods = series(root, "cpi_goods")
    if len(sales) < 400 or len(goods) < 13:
        return pd.Series(dtype=float)
    window = sales.rolling("28D").mean()[sales.rolling("28D").count() == 28]
    earlier = window.reindex(window.index - pd.Timedelta(days=364)).to_numpy()
    nominal = pd.Series(window.to_numpy() / earlier * 100 - 100, index=window.index).dropna()
    inflation = goods.pct_change(12, fill_method=None).dropna()
    months = nominal.index.to_period("M").to_timestamp()
    g = [inflation[inflation.index <= m].iloc[-1] if (inflation.index <= m).any() else float("nan") for m in months]
    real = pd.Series((1 + nominal.to_numpy() / 100) / (1 + pd.Series(g).to_numpy()) * 100 - 100, index=nominal.index)
    return by_month(real.dropna())


def activity_inputs(root: Path) -> list[tuple[pd.Series, int]]:
    sa = by_month(series(root, "imacec_nonmining_sa"))
    three = sa.rolling(3, min_periods=3).mean()
    ann = ((three / three.shift(3, freq="MS").reindex(three.index)) ** 4 * 100 - 100).dropna()
    caps = by_month(series(root, "imports_capital")).asfreq("MS").rolling(3, min_periods=3).sum()
    rate = by_month(series(root, "unemployment"))
    return [
        (year_change(series(root, "imacec_nonmining")), 1),
        (ann, 1),
        (real_retail(root), 1),
        (by_month(series(root, "imce_nonmining")), 1),
        (by_month(series(root, "ipec")), 1),
        (year_change(series(root, "iali")), 1),
        ((rate - rate.shift(12, freq="MS").reindex(rate.index)).dropna(), -1),
        (year_change(series(root, "employed_sa")), 1),
        (year_change(series(root, "power_generation")), 1),
        (year_change(series(root, "imacon")), 1),
        ((caps / caps.shift(12) * 100 - 100).dropna(), 1),
    ]


def core_pace(root: Path) -> pd.Series:
    """CPI excluding volatile items, seasonally adjusted (STL on the log index from 2005: period 12, seasonal 23,
    robust), the last 3 months against the 3 before, annualized."""
    import numpy as np
    from statsmodels.tsa.seasonal import STL

    s = series(root, "cpi_core_sv")
    if s.empty:
        return by_month(s)
    s = by_month(s[s.index >= pd.Timestamp("2005-01-01")])
    if len(s) < 48:
        return by_month(pd.Series(dtype=float))
    s = s.asfreq("MS").interpolate(limit_area="inside")
    logs = np.log(s)
    adjusted = np.exp(logs - STL(logs, period=12, seasonal=23, robust=True).fit().seasonal)
    return ((adjusted / adjusted.shift(3)) ** 4 * 100 - 100).dropna()


def inflation_inputs(root: Path) -> list[tuple[pd.Series, int]]:
    swaps = pd.concat([series(root, "spc_2y"), series(root, "spc_2y_uf")], axis=1, join="inner").dropna()
    gap = swaps.iloc[:, 0] - swaps.iloc[:, 1] if swaps.shape[1] == 2 else pd.Series(dtype=float)
    compensation = by_month(gap.groupby(gap.index.to_period("M").to_timestamp()).mean()) if len(gap) else by_month(gap)
    firms = pd.concat([by_month(series(root, "imce_infl_commerce")), by_month(series(root, "imce_infl_industry"))],
                      axis=1).dropna().mean(axis=1)
    return [
        (by_month(series(root, "cpi_yoy")), 1),
        (by_month(series(root, "cpi_core_sv_yoy")), 1),
        (core_pace(root), 1),
        (by_month(series(root, "cpi_services_sv_yoy")), 1),
        (by_month(series(root, "cpi_goods_sv_yoy")), 1),
        (by_month(series(root, "eee_infl_11m")), 1),
        (compensation, 1),
        (firms, 1),
        (year_change(series(root, "wages_ir")), 1),
    ]


def composite(inputs: list[tuple[pd.Series, int]]) -> pd.Series:
    n = len(inputs)
    scores = {}
    for i, (s, sign) in enumerate(inputs):
        s = s.dropna()
        if len(s) < 24:
            continue
        base = s[s.index >= START]
        if len(base) < 24:
            base = s
        median = base.median()
        scale = 1.4826 * (base - median).abs().median()
        if not scale > 0:
            continue
        scores[i] = (sign * (s - median) / scale).clip(-4, 4)
    if len(scores) < 0.6 * n:
        return pd.Series(dtype=float)
    own = pd.DataFrame(scores).sort_index()
    own = own.reindex(pd.date_range(own.index.min(), own.index.max(), freq="MS"))
    held = own.ffill(limit=2)
    complete = own.notna().sum(axis=1) >= 0.6 * n
    last = complete[complete].index.max()
    out = held.mean(axis=1).where(held.notna().sum(axis=1) >= 0.6 * n)
    return out[(out.index <= last) & (out.index >= START)].dropna()


def build(root: Path) -> dict:
    out = {}
    for name, inputs in (("composite_activity", activity_inputs(root)), ("composite_inflation", inflation_inputs(root))):
        index = composite(inputs)
        if not index.empty:
            out[name] = entry(index.index[-1], float(index.iloc[-1]))
            year_ago = index.get(index.index[-1] - pd.DateOffset(months=12))
            if year_ago is not None:
                out[f"{name}_year_ago"] = entry(index.index[-1] - pd.DateOffset(months=12), float(year_ago))
    return out


if __name__ == "__main__":
    import json

    print(json.dumps(build(Path(__file__).resolve().parents[2] / "data"), indent=1))
