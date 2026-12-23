"""Transformations used on the site: growth rates, changes and period labels.

All functions take a float Series on a DatetimeIndex (as read by chilelatido.tidy) and
return a new Series or a plain value; none of them reads files or the network.
BDE dates mark the start of the period: 2026-10-01 is October 2026 for monthly series
and the third quarter for quarterly ones (2026-07-01).
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

PERIODS_PER_YEAR = {"MONTHLY": 12, "QUARTERLY": 4}
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def pct_change(series: pd.Series, periods: int) -> pd.Series:
    """Percent change over ``periods`` observations, on a regular monthly or quarterly series."""
    return (series / series.shift(periods) - 1.0) * 100.0


def yoy(series: pd.Series, frequency: str) -> pd.Series:
    """12-month (or 4-quarter) percent change. Daily series compare with the last value a year earlier."""
    if frequency in PERIODS_PER_YEAR:
        return pct_change(series, PERIODS_PER_YEAR[frequency])
    earlier = series.reindex(series.index - pd.DateOffset(years=1), method="ffill")
    return pd.Series((series.to_numpy() / earlier.to_numpy() - 1.0) * 100.0, index=series.index)


def annualized(series: pd.Series, periods: int, frequency: str) -> pd.Series:
    """Compound annualized percent change over ``periods`` observations (3-month, q/q saar...)."""
    per_year = PERIODS_PER_YEAR[frequency]
    return ((series / series.shift(periods)) ** (per_year / periods) - 1.0) * 100.0


def value_days_ago(series: pd.Series, days: int) -> float:
    """The last value on or before ``days`` calendar days before the latest observation."""
    target = series.index[-1] - pd.Timedelta(days=days)
    earlier = series[series.index <= target]
    return float(earlier.iloc[-1]) if len(earlier) else float("nan")


@dataclass
class StepChange:
    date: pd.Timestamp  # first day at the new level
    level: float
    change: float  # new level minus the previous one


def last_step(series: pd.Series) -> StepChange | None:
    """The most recent change in a step series such as the policy rate."""
    clean = series.dropna()
    moves = clean[clean.diff().fillna(0) != 0]
    if moves.empty:
        return None
    when = moves.index[-1]
    before = clean[clean.index < when].iloc[-1]
    return StepChange(date=when, level=float(clean.loc[when]), change=float(clean.loc[when] - before))


@dataclass
class Cycle:
    """A run of policy-rate moves in one direction."""
    direction: int  # +1 hikes, -1 cuts
    start: pd.Timestamp  # first day after the first move
    end: pd.Timestamp  # first day after the last move
    moves: int
    from_level: float  # before the first move
    to_level: float  # after the last move


def policy_cycles(series: pd.Series) -> list[Cycle]:
    """Moves of a step series grouped into runs in the same direction, oldest first."""
    clean = series.dropna()
    diff = clean.diff()
    moves = diff[diff.fillna(0) != 0]
    cycles: list[Cycle] = []
    for when, change in moves.items():
        sign = 1 if change > 0 else -1
        level = float(clean.loc[when])
        if cycles and cycles[-1].direction == sign:
            last = cycles[-1]
            cycles[-1] = Cycle(sign, last.start, when, last.moves + 1, last.from_level, level)
        else:
            cycles.append(Cycle(sign, when, when, 1, level - float(change), level))
    return cycles


def period_label(when: pd.Timestamp, frequency: str) -> str:
    if frequency == "QUARTERLY":
        return f"Q{(when.month - 1) // 3 + 1} {when.year}"
    if frequency == "MONTHLY":
        return f"{MONTHS[when.month - 1]} {when.year}"
    if frequency == "ANNUAL":
        return str(when.year)
    return f"{MONTHS[when.month - 1]} {when.day}, {when.year}"


def rolling_quarter_label(when: pd.Timestamp) -> str:
    """ENE rates are three-month averages dated by their last month: 2026-10 is Aug-Oct 2026."""
    start = when - pd.DateOffset(months=2)
    if start.year == when.year:
        return f"{MONTHS[start.month - 1]}–{MONTHS[when.month - 1]} {when.year}"
    return f"{MONTHS[start.month - 1]} {start.year}–{MONTHS[when.month - 1]} {when.year}"


def swap_forwards(rates: dict[float, float]) -> list[tuple[float, float, float]]:
    """Average rates implied between consecutive swap tenors (years -> percent).

    SPC swaps fix the average overnight (cámara) rate over their term, so the rate
    expected between t1 and t2 is about (r2*t2 - r1*t1) / (t2 - t1). Simple interest,
    term premia included: a rough guide to the priced path, not a forecast.
    Returns (start, end, rate) triples; the first segment starts at 0.
    """
    tenors = sorted(rates)
    out = []
    previous_t, previous_r = 0.0, None
    for t in tenors:
        r = rates[t]
        if previous_r is None:
            out.append((0.0, t, r))
        else:
            out.append((previous_t, t, (r * t - previous_r * previous_t) / (t - previous_t)))
        previous_t, previous_r = t, r
    return out
