"""The IPSA day by day and its change over a year. From the official daily closes the build reads from
the Santiago exchange's daily bulletins (data/licensed/ipsa_daily.csv, not committed: scripts/pull_ipsa.py;
a file from an earlier source, named in the JSON beside it, is ignored); otherwise
from the CMF's daily values of the ETF It Now MSCI IPSA fund (data/cmf/ipsa_fund.csv), scaled each
month so that the fund's average over its trading days equals the Banco Central's monthly IPSA
(data/series/ipsa.csv), with the last month's factor carried forward. Trading days: weekdays on which
the fund's value moved at least 0.003 percent (a holiday only accrues fees).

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


def _read(path: Path, column: str) -> pd.Series:
    if not path.exists():
        return pd.Series(dtype=float)
    frame = pd.read_csv(path, parse_dates=["date"])
    return pd.to_numeric(frame[column], errors="coerce").set_axis(frame["date"]).dropna().sort_index()


def cmf_estimate(root: Path) -> pd.Series:
    fund, monthly = _read(Path(root) / "cmf" / "ipsa_fund.csv", "value"), series(root, "ipsa")
    if fund.empty or monthly.empty:
        return pd.Series(dtype=float)
    weekdays = fund[fund.index.dayofweek < 5]
    step = (weekdays / weekdays.shift(1) - 1).abs() * 100
    days = weekdays[(step >= 0.003) | step.isna()]
    by_month = days.groupby(days.index.to_period("M")).mean()
    official = monthly.groupby(monthly.index.to_period("M")).last()
    factor = (official / by_month).dropna()
    if factor.empty:
        return pd.Series(dtype=float)
    per_day = pd.Series([factor.get(p, float("nan")) for p in days.index.to_period("M")], index=days.index).ffill()
    return (days * per_day).dropna()


def licensed_closes(root: Path) -> pd.Series:
    """The exchange's closes, or nothing when the file is missing or comes from another source."""
    import json

    path = Path(root) / "licensed" / "ipsa_daily.csv"
    meta = path.with_suffix(".json")
    source = json.loads(meta.read_text(encoding="utf-8")).get("source") if meta.exists() else None
    return _read(path, "close") if source == "Bolsa de Santiago" else pd.Series(dtype=float)


def closes(root: Path) -> pd.Series:
    licensed = licensed_closes(root)
    return licensed if len(licensed) else cmf_estimate(root)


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
    # Only the daily closes are an independent check; the CMF estimate matches the monthly IPSA by construction.
    daily, monthly = licensed_closes(root), series(root, "ipsa")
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
