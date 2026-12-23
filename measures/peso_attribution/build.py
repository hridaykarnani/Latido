"""What moved the peso: the change in the peso's value in dollars over the last 52 weeks, split into the part of the
global dollar (the Federal Reserve's broad index, DTWEXBGS), the part of copper and the rest.

Rebuilt with plain pandas and numpy from the committed files: data/series/usd_observed.csv and copper_lme.csv (the
Banco Central dates both by the business day after the market's, so each moves back one business day) and
data/fred/dtwexbgs.csv. Weekly points: every seven days back from the last day the three share, the last value on or
before each day, none older than seven days. Each week's change is 100 times the log change. A least-squares fit with a
constant on the last 156 weekly changes gives each factor's coefficient. A factor's part is its coefficient times its
summed change over the last 52 weeks, the rest is the remainder, and the parts are rescaled to add up to the peso's
percentage change."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from _common import entry, series  # noqa: E402

WINDOW, SPAN = 156, 52


def fred(root: Path, name: str) -> pd.Series:
    path = Path(root) / "fred" / f"{name}.csv"
    if not path.exists():
        return pd.Series(dtype=float)
    frame = pd.read_csv(path, parse_dates=["date"])
    return pd.to_numeric(frame["value"], errors="coerce").set_axis(frame["date"]).dropna().sort_index()


def back_one_business_day(s: pd.Series) -> pd.Series:
    out = s.copy()
    days = []
    for day in s.index:
        prior = day - pd.Timedelta(days=1)
        while prior.weekday() >= 5:  # Saturday or Sunday
            prior -= pd.Timedelta(days=1)
        days.append(prior)
    out.index = pd.DatetimeIndex(days)
    return out


def as_of(s: pd.Series, day: pd.Timestamp) -> float:
    before = s.loc[:day]
    if before.empty or (day - before.index[-1]).days > 7:
        return float("nan")
    return float(before.iloc[-1])


def build(root: Path) -> dict:
    peso = series(root, "usd_observed")
    copper = series(root, "copper_lme")
    dollar = fred(root, "dtwexbgs")
    if peso.empty or copper.empty or dollar.empty:
        return {}
    data = {"peso": 1 / back_one_business_day(peso[peso > 0]), "dollar": dollar[dollar > 0],
            "copper": back_one_business_day(copper[copper > 0])}
    last = min(s.index.max() for s in data.values())
    days = [last - pd.Timedelta(weeks=k) for k in range(WINDOW + 1)][::-1]  # 157 points, 156 changes
    points = pd.DataFrame({k: [as_of(s, day) for day in days] for k, s in data.items()}, index=days)
    if points.isna().any().any():
        return {}
    changes = (np.log(points) * 100).diff().dropna()
    a = np.column_stack([np.ones(len(changes)), changes["dollar"], changes["copper"]])
    b = np.linalg.lstsq(a, changes["peso"].to_numpy(), rcond=None)[0]
    span = changes.iloc[-SPAN:]
    log_total = span["peso"].sum()
    parts = {"dollar": b[1] * span["dollar"].sum(), "copper": b[2] * span["copper"].sum()}
    parts["other"] = log_total - parts["dollar"] - parts["copper"]
    total = (np.exp(log_total / 100) - 1) * 100
    scale = total / log_total
    out = {"peso_52w_change": total, "peso_beta_dollar": b[1], "peso_beta_copper": b[2]}
    out.update({f"peso_part_{k}": v * scale for k, v in parts.items()})
    return {k: entry(last, float(v)) for k, v in out.items()}


if __name__ == "__main__":
    import json

    root = Path(__file__).resolve().parents[2] / "data"
    print(json.dumps(build(root), indent=2))
