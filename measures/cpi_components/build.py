"""Contributions of the CPI's broad components to 12-month inflation (goods and services without volatile items,
volatile food, energy, other volatile items), rebuilt from the Banco Central's 2023-basket splice of the headline and
component indices (cpi_index_bcch, cpi_goods_sv_index, cpi_services_sv_index, cpi_food_volatile_index,
cpi_energy_volatile_index, cpi_rest_volatile_index) with plain pandas and numpy.

Within one INE basket (1998, 2008, 2013, 2018, 2023) the headline index is a fixed linear combination of the
component indices. The coefficients are fitted by least squares over the basket's months and the December before it.
For month t and s = t - 12, component i contributes a_i (I_i,t - I_i,s) / I_s, in percentage points times 100, or,
when a basket took over in December L between s and t, (a_old,i (I_i,L - I_i,s) + a_new,i (I_i,t - I_i,L)) / I_s.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from _common import benchmark, entry, series  # noqa: E402

PARTS = {
    "services_sv": "cpi_services_sv_index",
    "goods_sv": "cpi_goods_sv_index",
    "food_volatile": "cpi_food_volatile_index",
    "energy_volatile": "cpi_energy_volatile_index",
    "rest_volatile": "cpi_rest_volatile_index",
}
DECEMBERS = [pd.Timestamp(f"{year}-12-01") for year in (1998, 2008, 2013, 2018, 2023)]


def _frame(root: Path) -> pd.DataFrame:
    data = {name: series(root, key) for name, key in PARTS.items()}
    data["headline"] = series(root, "cpi_index_bcch")
    if any(s.empty for s in data.values()):
        return pd.DataFrame()
    return pd.DataFrame(data).dropna()


def _coefficients(frame: pd.DataFrame, december: pd.Timestamp, until: pd.Timestamp) -> tuple[np.ndarray, float]:
    window = frame[(frame.index >= december) & (frame.index <= until)]
    x = window[list(PARTS)].to_numpy(float)
    y = window["headline"].to_numpy(float)
    a = np.linalg.lstsq(x, y, rcond=None)[0]
    return a, float(np.abs(x @ a / y - 1).max() * 100)


def _fit(frame: pd.DataFrame, k: int) -> tuple[np.ndarray, float]:
    until = DECEMBERS[k + 1] if k + 1 < len(DECEMBERS) else frame.index[-1]
    return _coefficients(frame, DECEMBERS[k], until)


def build(root: Path) -> dict:
    frame = _frame(root)
    if frame.empty:
        return {}
    t = frame.index[-1]
    s = t - pd.DateOffset(months=12)
    if s not in frame.index:
        return {}
    k = max(i for i, december in enumerate(DECEMBERS) if december < t)
    a_new, gap = _fit(frame, k)
    now, then = frame.loc[t, list(PARTS)].to_numpy(float), frame.loc[s, list(PARTS)].to_numpy(float)
    base = frame.loc[s, "headline"]
    if s >= DECEMBERS[k]:
        parts = a_new * (now - then) / base * 100
    else:
        a_old, gap_old = _fit(frame, k - 1)
        mid = frame.loc[DECEMBERS[k], list(PARTS)].to_numpy(float)
        parts = (a_old * (mid - then) + a_new * (now - mid)) / base * 100
        gap = max(gap, gap_old)
    out = {f"cpi_component_contrib_{name}": entry(t, value) for name, value in zip(PARTS, parts)}
    out["cpi_component_contrib_total"] = entry(t, float(parts.sum()))
    out["cpi_component_fit_gap"] = entry(t, gap)
    return out


def benchmarks(root: Path) -> list:
    ours = build(root).get("cpi_component_contrib_total")
    published = series(root, "cpi_yoy")
    official = entry(pd.Timestamp(ours["date"]), published.get(pd.Timestamp(ours["date"]))) if ours else None
    return [benchmark("Suma de los aportes frente a la variación en 12 meses del IPC publicada por el INE",
                      "Sum of the contributions against INE's published 12-month CPI change",
                      ours, official, 0.15)]


if __name__ == "__main__":
    import json

    root = Path(__file__).resolve().parents[2] / "data"
    print(json.dumps({"build": build(root), "benchmarks": benchmarks(root)}, indent=1, ensure_ascii=False))
