"""Long rates: the 10-year yield in pesos (bcp_10y) as the 10-year yield in UF (bcu_10y, real) plus inflation
compensation, and against the 10-year Treasury yield (data/fred/dgs10.csv), on the last day the three share, with each
change over a year from the last day they share a year earlier or before (in basis points).

Rebuilt with plain pandas from the committed files."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

from _common import entry, series  # noqa: E402


def treasury(root: Path) -> pd.Series:
    path = Path(root) / "fred" / "dgs10.csv"
    if not path.exists():
        return pd.Series(dtype=float)
    frame = pd.read_csv(path, parse_dates=["date"])
    return pd.to_numeric(frame["value"], errors="coerce").set_axis(frame["date"]).dropna().sort_index()


def build(root: Path) -> dict:
    nominal, real, us = series(root, "bcp_10y"), series(root, "bcu_10y"), treasury(root)
    if nominal.empty or real.empty or us.empty:
        return {}
    days = nominal.index.intersection(real.index).intersection(us.index).sort_values()
    if len(days) == 0:
        return {}
    today = days[-1]
    earlier = days[days <= today - pd.DateOffset(years=1)]
    if len(earlier) == 0:
        return {}
    then = earlier[-1]
    now = {"nominal": nominal[today], "real": real[today], "us": us[today]}
    before = {"nominal": nominal[then], "real": real[then], "us": us[then]}
    out = {
        "long_nominal_10y": now["nominal"],
        "long_real_10y": now["real"],
        "long_compensation_10y": now["nominal"] - now["real"],
        "long_us_10y": now["us"],
        "long_spread_us_bp": (now["nominal"] - now["us"]) * 100,
        "long_change_nominal_bp": (now["nominal"] - before["nominal"]) * 100,
        "long_change_real_bp": (now["real"] - before["real"]) * 100,
        "long_change_us_bp": (now["us"] - before["us"]) * 100,
        "long_change_compensation_bp": ((now["nominal"] - now["real"]) - (before["nominal"] - before["real"])) * 100,
        "long_change_spread_bp": ((now["nominal"] - now["us"]) - (before["nominal"] - before["us"])) * 100,
    }
    return {k: entry(today, float(v)) for k, v in out.items()}


if __name__ == "__main__":
    import json

    root = Path(__file__).resolve().parents[2] / "data"
    print(json.dumps(build(root), indent=2))
