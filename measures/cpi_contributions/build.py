"""Contributions of the 13 CPI divisions to 12-month inflation, rebuilt from the BDE's
division indices and 2023-basket weights (cpi_div01..13, cpi_w01..13).

contribution_i = w_i (I_i,t - I_i,t-12) / sum_j w_j I_j,t-12, in percentage points;
the contributions add up to the 12-month change of the weighted index, which should
match INE's published 12-month CPI change (cpi_yoy) up to rounding.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

from _common import benchmark, entry, latest, series  # noqa: E402

DIVISIONS = range(1, 14)


def _inputs(root: Path):
    indices = {n: series(root, f"cpi_div{n:02d}") for n in DIVISIONS}
    weights = {n: series(root, f"cpi_w{n:02d}") for n in DIVISIONS}
    if any(s.empty for s in [*indices.values(), *weights.values()]):
        return None, None
    return pd.DataFrame(indices).dropna(), {n: float(w.iloc[-1]) for n, w in weights.items()}


def build(root: Path) -> dict:
    frame, w = _inputs(root)
    if frame is None or frame.empty:
        return {}
    t = frame.index[-1]
    t12 = t - pd.DateOffset(months=12)
    if t12 not in frame.index:
        return {}
    base = sum(w[n] * frame.loc[t12, n] for n in DIVISIONS)
    out = {}
    for n in DIVISIONS:
        out[f"cpi_contribution_div{n:02d}"] = entry(t, w[n] * (frame.loc[t, n] - frame.loc[t12, n]) / base * 100)
    out["cpi_contributions_total"] = entry(t, sum(v["value"] for v in out.values()))
    weighted = sum(frame[n] * w[n] for n in DIVISIONS) / sum(w.values())
    out["cpi_headline_from_divisions"] = latest((weighted / weighted.shift(12) - 1) * 100)
    return out


def benchmarks(root: Path) -> list:
    ours = build(root).get("cpi_contributions_total")
    published = series(root, "cpi_yoy")
    official = entry(pd.Timestamp(ours["date"]), published.get(pd.Timestamp(ours["date"]))) if ours else None
    return [benchmark("Suma de los aportes frente a la variación en 12 meses del IPC publicada por el INE",
                      "Sum of the contributions against INE's published 12-month CPI change",
                      ours, official, 0.15)]


if __name__ == "__main__":
    import json

    root = Path(__file__).resolve().parents[2] / "data"
    print(json.dumps({"build": build(root), "benchmarks": benchmarks(root)}, indent=1, ensure_ascii=False))
