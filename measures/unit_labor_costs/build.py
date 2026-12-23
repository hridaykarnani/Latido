"""Trend unit labor costs: wage growth (the average of the 12-month changes of INE's wage index, wages_ir, and labor
cost index, labor_cost_icl) less trend productivity growth, the annual rate of growth of GDP per hour worked between
its 2010 and 2019 yearly averages.

GDP per hour: quarterly GDP (gdp_q, chained volumes) over weekly hours worked in the calendar quarter, from INE's ENE
(data/ine/ene_hours.csv: the moving quarters ending in March, June, September and December, employed reporting hours
times actual hours)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

from _common import entry, latest, series  # noqa: E402


def year_change(s: pd.Series) -> pd.Series:
    if s.empty:
        return s
    s = s.copy()
    s.index = s.index.to_period("M").to_timestamp()
    s = s[~s.index.duplicated(keep="last")]
    return (s / s.shift(12, freq="MS").reindex(s.index) * 100 - 100).dropna()


def trend(root: Path) -> float:
    path = Path(root) / "ine" / "ene_hours.csv"
    gdp = series(root, "gdp_q")
    if not path.exists() or gdp.empty:
        return float("nan")
    hours = pd.read_csv(path, parse_dates=["month"]).set_index("month").sort_index()
    quarters = hours[hours.index.month.isin([3, 6, 9, 12])]
    worked = (quarters["employed_reporting_hours"] * quarters["hours_effective"]).rename("hours")
    worked.index = worked.index - pd.DateOffset(months=2)  # dated by the quarter's first month, like gdp_q
    per_hour = (gdp / worked).dropna()
    yearly = per_hour.groupby(per_hour.index.year).agg(["mean", "count"])
    if any(y not in yearly.index or yearly.loc[y, "count"] < 4 for y in (2010, 2019)):
        return float("nan")
    return float(((yearly.loc[2019, "mean"] / yearly.loc[2010, "mean"]) ** (1 / 9) - 1) * 100)


def build(root: Path) -> dict:
    ir, icl = year_change(series(root, "wages_ir")), year_change(series(root, "labor_cost_icl"))
    g = trend(root)
    if ir.empty or icl.empty or g != g:
        return {}
    wages = pd.concat([ir, icl], axis=1, sort=True).dropna().mean(axis=1)
    out = {"ulc_trend": latest(wages - g), "ulc_wages": latest(wages)}
    if out["ulc_trend"]:
        out["ulc_productivity_trend"] = entry(pd.Timestamp(out["ulc_trend"]["date"]), g)
    return out


if __name__ == "__main__":
    import json

    print(json.dumps(build(Path(__file__).resolve().parents[2] / "data"), indent=1))
