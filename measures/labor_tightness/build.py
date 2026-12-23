"""Job ads per unemployed person: INE's internet job-ads index (iali, 3-month average) over the
seasonally adjusted number of unemployed, employed_sa × u / (100 − u) with u the seasonally
adjusted unemployment rate (unemployment), as an index with the 2019 average = 100."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

from _common import latest, series  # noqa: E402


def build(root: Path) -> dict:
    ads, employed, rate = series(root, "iali"), series(root, "employed_sa"), series(root, "unemployment")
    if ads.empty or employed.empty or rate.empty:
        return {}
    frame = pd.DataFrame({"ads": ads.rolling(3).mean(), "e": employed, "u": rate}).dropna()
    ratio = frame["ads"] / (frame["e"] * frame["u"] / (100 - frame["u"]))
    base = ratio[ratio.index.year == 2019].mean()
    return {"job_ads_per_unemployed": latest(ratio / base * 100)}


if __name__ == "__main__":
    import json

    print(json.dumps(build(Path(__file__).resolve().parents[2] / "data"), indent=1))
