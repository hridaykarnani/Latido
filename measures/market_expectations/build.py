"""What market prices imply: the 2-year inflation compensation and the swap-implied path
of the overnight rate.

Inflation compensation: the 2-year peso swap rate minus the 2-year UF swap rate (spc_2y,
spc_2y_uf), on their latest common day.
Swap path: SPC swaps fix the average overnight rate over their term, so the average
expected between tenors t1 and t2 is (r2 t2 - r1 t1) / (t2 - t1), with the 90-day,
180-day, 360-day and 2-year swaps on their latest common day.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

from _common import entry, latest, series  # noqa: E402

TENORS = [(0.25, "spc_90d"), (0.5, "spc_180d"), (1.0, "spc_360d"), (2.0, "spc_2y")]


def build(root: Path) -> dict:
    out = {}
    nominal, real = series(root, "spc_2y"), series(root, "spc_2y_uf")
    if not nominal.empty and not real.empty:
        both = pd.concat([nominal.rename("n"), real.rename("r")], axis=1, join="inner").dropna()
        out["breakeven_2y"] = latest(both["n"] - both["r"])
    swaps = pd.concat([series(root, key).rename(t) for t, key in TENORS], axis=1, join="inner").dropna()
    if not swaps.empty:
        day = swaps.index[-1]
        previous_t, previous_r = 0.0, None
        for t, _ in TENORS:
            r = float(swaps.loc[day, t])
            rate = r if previous_r is None else (r * t - previous_r * previous_t) / (t - previous_t)
            out[f"swap_forward_{previous_t:g}_{t:g}y"] = entry(day, rate)
            previous_t, previous_r = t, r
    return {k: v for k, v in out.items() if v}


if __name__ == "__main__":
    import json

    print(json.dumps(build(Path(__file__).resolve().parents[2] / "data"), indent=1))
