"""Apparent labor productivity: real GDP per weekly hour worked and per person employed, 12-month changes.

GDP: the Banco Central's quarterly GDP at chained prices (gdp_q, dated by the quarter's first month).
Labor: INE's ENE hours table (data/ine/ene_hours.csv), moving quarters ending in March, June, September
and December, which are calendar quarters. Weekly hours = people who reported hours x average effective
weekly hours (absent workers included). Change = value / value four quarters earlier - 1, in percent.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

from _common import latest, series  # noqa: E402


def frame(root: Path) -> pd.DataFrame:
    path = Path(root) / "ine" / "ene_hours.csv"
    gdp = series(root, "gdp_q")
    if not path.exists() or gdp.empty:
        return pd.DataFrame()
    hours = pd.read_csv(path, parse_dates=["month"]).set_index("month")
    quarters = hours[hours.index.month % 3 == 0]
    starts = quarters.index - pd.offsets.MonthBegin(2)
    labor = pd.DataFrame({"employed": quarters["employed"].to_numpy(),
                          "hours": (quarters["employed_reporting_hours"] * quarters["hours_effective"]).to_numpy()},
                         index=starts)
    out = labor.join(gdp.rename("gdp"), how="inner").dropna()
    out["per_hour"] = out["gdp"] / out["hours"]
    out["per_worker"] = out["gdp"] / out["employed"]
    return out


def build(root: Path) -> dict:
    f = frame(root)
    if len(f) < 5:
        return {}
    change = lambda s: (s / s.shift(4) - 1) * 100  # noqa: E731
    return {"productivity_hour_yoy": latest(change(f["per_hour"])),
            "productivity_worker_yoy": latest(change(f["per_worker"]))}


if __name__ == "__main__":
    import json

    print(json.dumps(build(Path(__file__).resolve().parents[2] / "data"), indent=1))
