"""Bank credit after inflation: the 12-month change of total bank loans (loans_total, a stock in
pesos) deflated by the 12-month change of INE's CPI index (cpi_index), in percent."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

from _common import latest, series  # noqa: E402


def build(root: Path) -> dict:
    loans, prices = series(root, "loans_total"), series(root, "cpi_index")
    if loans.empty or prices.empty:
        return {}
    both = pd.DataFrame({"l": loans, "p": prices}).dropna()
    real = ((both["l"] / both["l"].shift(12)) / (both["p"] / both["p"].shift(12)) - 1) * 100
    return {"loans_real_yoy": latest(real)}


if __name__ == "__main__":
    import json

    print(json.dumps(build(Path(__file__).resolve().parents[2] / "data"), indent=1))
