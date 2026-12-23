"""Employment and participation rates from INE's employment survey (ENE), unadjusted.

The working-age population (15 and over) is the labor force plus the population outside it,
summed over the 24 sex and age groups the BDE publishes (inactive_h15..h70, inactive_m15..m70).
employment rate = employed / population; participation rate = labor force / population.
Check: 1 - employment / participation is the unemployment rate, which INE publishes.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

from _common import benchmark, latest, series  # noqa: E402

GROUPS = [f"inactive_{sex}{age}" for sex in "hm" for age in range(15, 75, 5)]


def rates(root: Path):
    employed, force = series(root, "employed_nsa"), series(root, "labor_force_nsa")
    outside = [series(root, key) for key in GROUPS]
    if employed.empty or force.empty or any(s.empty for s in outside):
        return None, None
    frame = pd.concat([employed.rename("e"), force.rename("lf"), pd.concat(outside, axis=1).sum(axis=1, min_count=24)
                       .rename("out")], axis=1).dropna()
    population = frame["lf"] + frame["out"]
    return frame["e"] / population * 100, frame["lf"] / population * 100


def build(root: Path) -> dict:
    employment, participation = rates(root)
    if employment is None:
        return {}
    return {"employment_rate": latest(employment), "participation_rate": latest(participation)}


def benchmarks(root: Path) -> list:
    employment, participation = rates(root)
    if employment is None:
        return []
    implied = latest((1 - employment / participation) * 100)
    published = series(root, "unemployment_nsa")
    official = latest(published[published.index == pd.Timestamp(implied["date"])]) if implied else None
    return [benchmark("Desocupación implícita (1 − ocupación / participación) frente a la tasa publicada por el INE",
                      "Implied unemployment (1 − employment / participation) against INE's published rate",
                      implied, official, 0.01)]


if __name__ == "__main__":
    import json

    root = Path(__file__).resolve().parents[2] / "data"
    print(json.dumps({"build": build(root), "benchmarks": benchmarks(root)}, indent=1, ensure_ascii=False))
