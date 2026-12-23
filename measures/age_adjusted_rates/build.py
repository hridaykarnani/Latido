"""Participation and employment rates with the age structure of 2019, from INE's ENE table by age group
(data/ine/ene_ages.csv: month, age, population, labor_force, employed, in thousands).

weight of group g = mean over the moving quarters ending in 2019 of population_g / sum of populations
adjusted rate = sum over g of weight_g * (labor force_g / population_g), in percent (employed for employment)
Benchmark: the actual participation rate implied by the groups (sum of labor forces over sum of populations)
against the national rate the BDE carries for the same quarter (labor force over the labor force plus those
outside it), which also checks that the six groups cover the population aged 15 and over.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

from _common import benchmark, entry, latest, series  # noqa: E402

GROUPS = [f"inactive_{sex}{age}" for sex in "hm" for age in range(15, 75, 5)]


def tables(root: Path):
    path = Path(root) / "ine" / "ene_ages.csv"
    if not path.exists():
        return None
    long = pd.read_csv(path, parse_dates=["month"])
    return {k: long.pivot(index="month", columns="age", values=k) for k in ("population", "labor_force", "employed")}


def build(root: Path) -> dict:
    t = tables(root)
    if t is None:
        return {}
    population = t["population"]
    base = population[population.index.year == 2019]
    weights = base.div(base.sum(axis=1), axis=0).mean()
    out = {}
    for key, level in (("participation_age_adjusted", "labor_force"), ("employment_age_adjusted", "employed")):
        rate = (t[level] / population).mul(weights, axis=1).sum(axis=1, min_count=len(weights)) * 100
        out[key] = latest(rate)
    prime = ["25-34", "35-44", "45-54"]  # Econvitals' prime-age employment rate: employed over population aged 25 to 54
    out["prime_age_employment_rate"] = latest(t["employed"][prime].sum(axis=1, min_count=3)
                                              / population[prime].sum(axis=1, min_count=3) * 100)
    return out


def benchmarks(root: Path) -> list:
    t = tables(root)
    if t is None:
        return []
    actual = t["labor_force"].sum(axis=1) / t["population"].sum(axis=1) * 100
    force = series(root, "labor_force_nsa")
    outside = [series(root, key) for key in GROUPS]
    if force.empty or any(s.empty for s in outside):
        return []
    national = force / (force + pd.concat(outside, axis=1).sum(axis=1, min_count=24)) * 100
    when = actual.index[-1]
    if when not in national.index:
        return []
    return [b for b in [benchmark("Participación de los seis tramos de edad frente a la de la BDE, mismo trimestre",
                                  "Participation of the six age groups against the BDE's, same quarter",
                                  entry(when, actual[when]), entry(when, national[when]), 0.01)] if b is not None]


if __name__ == "__main__":
    import json

    root = Path(__file__).resolve().parents[2] / "data"
    print(json.dumps({"build": build(root), "benchmarks": benchmarks(root)}, indent=1, ensure_ascii=False))
