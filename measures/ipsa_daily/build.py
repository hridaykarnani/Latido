"""The IPSA's daily close and its change over a year, from the daily closes read from Yahoo
Finance (data/licensed/ipsa_daily.csv, which is not committed: run scripts/pull_ipsa.py first).

12-month change: the latest close against the last close on or before the same day a year
earlier (365 days). Benchmark: the average of the daily closes in the latest month that both
have, against the Banco Central's monthly IPSA (data/series/ipsa.csv), which is a monthly
average of the same closes; they should agree within 0.3 percent.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

from _common import benchmark, entry, series  # noqa: E402


def closes(root: Path) -> pd.Series:
    path = Path(root) / "licensed" / "ipsa_daily.csv"
    if not path.exists():
        return pd.Series(dtype=float)
    frame = pd.read_csv(path, parse_dates=["date"])
    return pd.to_numeric(frame["close"], errors="coerce").set_axis(frame["date"]).dropna().sort_index()


def build(root: Path) -> dict:
    daily = closes(root)
    if len(daily) < 2:
        return {}
    t, value = daily.index[-1], float(daily.iloc[-1])
    before = daily[daily.index <= t - pd.Timedelta(days=365)]
    out = {"ipsa_close": entry(t, value)}
    if len(before):
        out["ipsa_yoy"] = entry(t, (value / before.iloc[-1] - 1) * 100)
    return out


def benchmarks(root: Path) -> list:
    daily, monthly = closes(root), series(root, "ipsa")
    if daily.empty or monthly.empty:
        return []
    averages = daily.groupby(daily.index.to_period("M")).mean()
    official = monthly.set_axis(monthly.index.to_period("M"))
    common = [m for m in official.index if m in averages.index]
    if not common:
        return []
    m = common[-1]
    when = m.to_timestamp()
    return [benchmark("Promedio mensual de los cierres diarios frente al IPSA mensual del Banco Central",
                      "Monthly average of the daily closes against the Banco Central's monthly IPSA",
                      entry(when, averages[m]), entry(when, official[m]), 0.003 * float(official[m]))]


if __name__ == "__main__":
    import json

    root = Path(__file__).resolve().parents[2] / "data"
    print(json.dumps({"build": build(root), "benchmarks": benchmarks(root)}, indent=1, ensure_ascii=False))
