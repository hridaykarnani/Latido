"""Retail sales (the BCCh's daily IVDCM): the average of the last 28 days against the same
28 days 52 weeks earlier, so weekdays line up. In percent."""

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
    change = pd.Series(window.to_numpy() / earlier * 100 - 100, index=window.index)
    return {"retail_28d_yoy": latest(change)}


if __name__ == "__main__":
    import json

    print(json.dumps(build(Path(__file__).resolve().parents[2] / "data"), indent=1))
