"""Retail sales (the BCCh's daily IVDCM): the average of the last 28 days against the same
28 days 52 weeks earlier, so weekdays line up. In percent.

Real: (1 + nominal) / (1 + g) - 1, where g is the 12-month change of INE's CPI goods index
(cpi_goods) in the month of each date, or in the latest published month after it."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

from _common import latest, series  # noqa: E402


def build(root: Path) -> dict:
    sales = series(root, "ivdcm")
    if len(sales) < 400:
        return {}
    window = sales.rolling("28D").mean()
    count = sales.rolling("28D").count()
    window = window[count == 28]  # full windows only
    earlier = window.reindex(window.index - pd.Timedelta(days=364)).to_numpy()
    change = pd.Series(window.to_numpy() / earlier * 100 - 100, index=window.index).dropna()
    out = {"retail_28d_yoy": latest(change)}
    goods = series(root, "cpi_goods")
    if len(goods) > 12:
        inflation = goods.pct_change(12, fill_method=None).dropna()
        months = change.index.to_period("M").to_timestamp()
        g = [inflation[inflation.index <= m].iloc[-1] if (inflation.index <= m).any() else float("nan") for m in months]
        real = pd.Series((1 + change.to_numpy() / 100) / (1 + pd.Series(g).to_numpy()) * 100 - 100, index=change.index)
        out["retail_28d_real_yoy"] = latest(real)
    return out


if __name__ == "__main__":
    import json

    print(json.dumps(build(Path(__file__).resolve().parents[2] / "data"), indent=1))
