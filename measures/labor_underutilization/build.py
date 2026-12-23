"""Broad labor underutilization (SU1 to SU4) and the informal employment rate, rebuilt from the levels
in INE's ENE tables (data/ine/ene_underutilization.csv and ene_informality.csv, thousands of people,
moving quarters dated by their last month).

With DO unemployed, ID available starters, FT labor force, TPI involuntary part-time workers,
FTP potential labor force and FTA = FT + ID + FTP the extended labor force:
  SU1 = (DO + ID) / (FT + ID)           SU2 = (DO + ID + TPI) / (FT + ID)
  SU3 = (DO + ID + FTP) / FTA           SU4 = (DO + ID + TPI + FTP) / FTA
  informal employment rate = informal / (formal + informal)
Benchmarks: the rebuilt SU4 and informality rate against the rates INE prints in the same tables,
and the table's unemployment rate against the unadjusted rate INE publishes through the BDE
(unemployment_nsa) for the same quarter, which also checks how the quarters are dated.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

from _common import benchmark, entry, latest, series  # noqa: E402


def table(root: Path, name: str) -> pd.DataFrame:
    path = Path(root) / "ine" / f"ene_{name}.csv"
    if not path.exists():
        return pd.DataFrame()
    return pd.read_csv(path, parse_dates=["month"]).set_index("month").sort_index()


def rebuilt(root: Path) -> pd.DataFrame:
    t = table(root, "underutilization")
    if t.empty:
        return t
    starters, force = t["unemployed"] + t["available_starters"], t["labor_force"] + t["available_starters"]
    extended = t["labor_force"] + t["available_starters"] + t["potential_labor_force"]
    return pd.DataFrame({
        "su1": starters / force * 100,
        "su2": (starters + t["involuntary_part_time"]) / force * 100,
        "su3": (starters + t["potential_labor_force"]) / extended * 100,
        "su4": (starters + t["involuntary_part_time"] + t["potential_labor_force"]) / extended * 100,
    })


def informality(root: Path) -> pd.Series:
    t = table(root, "informality")
    if t.empty:
        return pd.Series(dtype=float)
    return t["informal"] / (t["formal"] + t["informal"]) * 100


def build(root: Path) -> dict:
    out = {}
    rates = rebuilt(root)
    if not rates.empty:
        for key in ("su3", "su4"):
            out[key] = latest(rates[key])
    rate = informality(root)
    if len(rate):
        out["informality_rate"] = latest(rate)
    return {k: v for k, v in out.items() if v is not None}


def benchmarks(root: Path) -> list:
    out = []
    t, rates = table(root, "underutilization"), rebuilt(root)
    if not rates.empty:
        out.append(benchmark("SU4 recalculada con los niveles frente a la tasa impresa por el INE",
                             "SU4 rebuilt from the levels against the rate INE prints", latest(rates["su4"]),
                             latest(t["su4"]), 0.01))
        published = series(root, "unemployment_nsa")
        last = t["unemployment_rate"].dropna()
        if len(last) and last.index[-1] in published.index:
            when = last.index[-1]
            out.append(benchmark("Desocupación del cuadro del INE frente a la tasa sin desestacionalizar de la BDE, mismo trimestre",
                                 "Unemployment in INE's table against the BDE's unadjusted rate, same quarter",
                                 entry(when, last.iloc[-1]), entry(when, published[when]), 0.01))
    rate, informal = informality(root), table(root, "informality")
    if len(rate):
        out.append(benchmark("Tasa de ocupación informal recalculada frente a la impresa por el INE",
                             "Informal employment rate rebuilt against the rate INE prints", latest(rate),
                             latest(informal["informality_rate"]), 0.01))
    return [b for b in out if b is not None]


if __name__ == "__main__":
    import json

    root = Path(__file__).resolve().parents[2] / "data"
    print(json.dumps({"build": build(root), "benchmarks": benchmarks(root)}, indent=1, ensure_ascii=False))
