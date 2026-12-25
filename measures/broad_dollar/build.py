"""Broad dollar, carried: the Fed's nominal broad dollar index (data/fred/dtwexbgs.csv, published weekly) carried past
its last value to the latest market day with the Fed's formula, the log change of each currency's price of the dollar
times its 2026 trade weight (registry/fed_dollar_weights.csv), from the Banco Central's daily parities
(data/series/fx_*.csv and usd_observed.csv). The Banco Central dates each parity by the day it applies, so each value
belongs to the date before it in its own file, the market's day. Currencies missing on a day are left out and the rest
reweighted, and a day needs 90% of the weight.
Benchmark: from each Friday of 2026 with the Fed's value, the index carried to the next Thursday against the Fed's own
value that Thursday, as the mean absolute gap in percent (published: 0, the tolerance is the gap allowed).

Rebuilt with plain pandas and numpy from the committed files."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from _common import benchmark, entry, series  # noqa: E402

WEIGHTS = Path(__file__).resolve().parents[2] / "registry" / "fed_dollar_weights.csv"
MIN_COVER = 0.9


def fed_index(root: Path) -> pd.Series:
    path = Path(root) / "fred" / "dtwexbgs.csv"
    if not path.exists():
        return pd.Series(dtype=float)
    frame = pd.read_csv(path, parse_dates=["date"])
    return pd.to_numeric(frame["value"], errors="coerce").set_axis(frame["date"]).dropna().sort_index()


def parities(root: Path) -> tuple[dict, pd.Series]:
    path = Path(root).parent / "registry" / "fed_dollar_weights.csv"
    path = path if path.exists() else WEIGHTS
    if not path.exists():
        return {}, pd.Series(dtype=float)
    weights = pd.read_csv(path).set_index("key")["weight"].astype(float)
    weights = weights / weights.sum()
    out = {}
    for key in weights.index:
        s = series(root, key)
        if len(s) >= 2:
            out[key] = pd.Series(s.to_numpy()[1:], index=s.index[:-1])  # the value belongs to the date before it
    return out, weights


def carried_change(par: dict, weights: pd.Series, start, end) -> float:
    logs, cover = 0.0, 0.0
    for key, w in weights.items():
        s = par.get(key)
        if s is None:
            continue
        a, b = s[s.index <= start], s[s.index <= end]
        if a.empty or b.empty:
            continue
        logs += w * np.log(b.iloc[-1] / a.iloc[-1])
        cover += w
    return logs / cover if cover >= MIN_COVER else float("nan")


def build(root: Path) -> dict:
    fed = fed_index(root)
    par, weights = parities(root)
    if fed.empty or not par:
        return {}
    last_day = fed.index[-1]
    days = sorted({d for s in par.values() for d in s.index if d > last_day})
    out = {"broad_dollar_fed_last": entry(last_day, fed.iloc[-1])}
    carried = [(d, fed.iloc[-1] * np.exp(carried_change(par, weights, last_day, d))) for d in days]
    carried = [(d, v) for d, v in carried if np.isfinite(v)]
    if carried:
        out["broad_dollar_carried"] = entry(*carried[-1])
    return {k: v for k, v in out.items() if v}


def benchmarks(root: Path) -> list:
    fed = fed_index(root)
    par, weights = parities(root)
    if fed.empty or not par:
        return []
    gaps, last = [], None
    for friday in fed["2026-01-01":].index[fed["2026-01-01":].index.dayofweek == 4]:
        thursday = friday + pd.Timedelta(days=6)
        if thursday not in fed.index:
            continue
        change = carried_change(par, weights, friday, thursday)
        if np.isfinite(change):
            gaps.append(abs(fed[friday] * np.exp(change) / fed[thursday] - 1) * 100)
            last = thursday
    if not gaps:
        return []
    ours = entry(last, float(np.mean(gaps)))
    return [b for b in [benchmark(
        "Dólar amplio llevado de viernes a jueves con las paridades del Banco Central, brecha media con la Reserva "
        "Federal en 2026, %",
        "Broad dollar carried from Friday to Thursday with the Banco Central's parities, mean gap to the Federal "
        "Reserve's in 2026, %", ours, entry(last, 0.0), 0.25)] if b]


if __name__ == "__main__":
    import json

    root = Path(__file__).resolve().parents[2] / "data"
    print(json.dumps({"values": build(root), "benchmarks": benchmarks(root)}, indent=1))
