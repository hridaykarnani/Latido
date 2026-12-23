"""The central government's balance over 12 months as a percent of GDP: total revenue minus total
spending (fiscal_revenue, fiscal_spending; CLP millions), summed over the last 12 months, over
nominal GDP of the four quarters ending with the month's quarter (gdp_nominal_q; CLP billions),
or the latest four quarters for months after the last published quarter."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

from _common import entry, series  # noqa: E402


def build(root: Path) -> dict:
    revenue, spending, gdp = series(root, "fiscal_revenue"), series(root, "fiscal_spending"), series(root, "gdp_nominal_q")
    if revenue.empty or spending.empty or len(gdp) < 4:
        return {}
    balance = (revenue - spending).dropna()
    balance.index = balance.index.to_period("M")
    balance = balance.reindex(pd.period_range(balance.index[0], balance.index[-1], freq="M"))
    twelve = balance.rolling(12, min_periods=12).sum().dropna()
    gdp.index = gdp.index.to_period("Q")
    four = gdp.rolling(4, min_periods=4).sum().dropna()
    m = twelve.index[-1]
    quarter = m.asfreq("Q")
    denominator = four[quarter] if quarter in four.index else four.iloc[-1]
    return {"fiscal_balance_gdp": entry(m.to_timestamp(), twelve[m] / (denominator * 1000) * 100)}


if __name__ == "__main__":
    import json

    print(json.dumps(build(Path(__file__).resolve().parents[2] / "data"), indent=1))
