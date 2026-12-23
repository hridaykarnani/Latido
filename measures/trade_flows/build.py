"""Trade flows: the 12-month trade balance (goods exports FOB minus goods imports FOB, US$ millions,
exports_total and imports_fob) and the change of the last four weekly export periods against the
same periods a year earlier (exports_weekly; the Banco Central's weekly periods end on the 7th,
15th, 23rd and the month's last day, so a year earlier means the same calendar days).
Benchmark: the four weekly periods of the latest complete month add up to that month's exports."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

from _common import benchmark, entry, latest, series  # noqa: E402


def build(root: Path) -> dict:
    out = {}
    exports, imports = series(root, "exports_total"), series(root, "imports_fob")
    if not exports.empty and not imports.empty:
        both = pd.DataFrame({"x": exports, "m": imports}).dropna()
        out["trade_balance_12m"] = latest((both["x"] - both["m"]).rolling(12).sum())
    weekly = series(root, "exports_weekly")
    if len(weekly) > 60:
        recent = weekly.iloc[-4:]
        before = weekly.reindex(recent.index - pd.DateOffset(years=1))
        if before.notna().all():
            out["exports_4w_change"] = entry(recent.index[-1], (recent.sum() / before.sum() - 1) * 100)
    return {k: v for k, v in out.items() if v}


def benchmarks(root: Path) -> list:
    weekly, monthly = series(root, "exports_weekly"), series(root, "exports_total")
    if weekly.empty or monthly.empty:
        return []
    month = monthly.index[-1]
    inside = weekly[(weekly.index >= month) & (weekly.index < month + pd.DateOffset(months=1))]
    return [benchmark("Suma de los períodos semanales del mes frente a las exportaciones mensuales",
                      "Sum of the month's weekly periods against monthly exports",
                      entry(month, float(inside.sum())), entry(month, float(monthly.iloc[-1])), 0.005 * float(monthly.iloc[-1]))]


if __name__ == "__main__":
    import json

    root = Path(__file__).resolve().parents[2] / "data"
    print(json.dumps({"build": build(root), "benchmarks": benchmarks(root)}, indent=1, ensure_ascii=False))
