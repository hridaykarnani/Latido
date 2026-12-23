"""Real wages: the 12-month change of INE's nominal wage index (IR, wages_ir) deflated by
the 12-month change of INE's CPI index (cpi_index).

real = (W_t / W_t-12) / (P_t / P_t-12) - 1, in percent.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

from _common import latest, series  # noqa: E402


def build(root: Path) -> dict:
    wages, prices = series(root, "wages_ir"), series(root, "cpi_index")
    if wages.empty or prices.empty:
        return {}
    frame = pd.concat([wages.rename("w"), prices.rename("p")], axis=1, join="inner").dropna()
    year_ago = frame.shift(freq=pd.DateOffset(months=12)).reindex(frame.index)
    real = ((frame["w"] / year_ago["w"]) / (frame["p"] / year_ago["p"]) - 1) * 100
    return {"real_wages_yoy": latest(real)}


if __name__ == "__main__":
    import json

    print(json.dumps(build(Path(__file__).resolve().parents[2] / "data"), indent=1))
