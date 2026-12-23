"""Tests for chilelatido.metrics. All series are synthetic."""

import math

import pandas as pd
import pytest

from chilelatido import metrics


def monthly(values, start="2024-01-01"):
    return pd.Series(values, index=pd.date_range(start, periods=len(values), freq="MS"), dtype=float)


def test_yoy_monthly():
    s = monthly([100.0] * 12 + [104.8])
    assert metrics.yoy(s, "MONTHLY").iloc[-1] == pytest.approx(4.8)


def test_yoy_daily_uses_last_value_a_year_earlier():
    idx = pd.to_datetime(["2025-12-19", "2025-12-22", "2026-12-22"])  # 2025-12-21 was a Sunday
    s = pd.Series([1000.0, 1000.0, 1010.0], index=idx)
    assert metrics.yoy(s, "DAILY").iloc[-1] == pytest.approx(1.0)


def test_annualized_quarterly_is_compounded():
    s = pd.Series([100.0, 101.0], index=pd.to_datetime(["2026-04-01", "2026-07-01"]))
    assert metrics.annualized(s, 1, "QUARTERLY").iloc[-1] == pytest.approx((1.01**4 - 1) * 100)


def test_three_month_annualized():
    s = monthly([100.0, 100.5, 101.0, 101.5])
    assert metrics.annualized(s, 3, "MONTHLY").iloc[-1] == pytest.approx((1.015**4 - 1) * 100)


def test_value_days_ago_steps_back_to_a_business_day():
    idx = pd.to_datetime(["2026-11-20", "2026-11-24", "2026-12-23"])
    s = pd.Series([1.0, 2.0, 3.0], index=idx)
    assert metrics.value_days_ago(s, 30) == 1.0  # 2026-11-23 falls back to Nov 20
    assert math.isnan(metrics.value_days_ago(s, 400))


def test_last_step_finds_the_latest_move():
    idx = pd.date_range("2026-12-10", periods=8, freq="D")
    s = pd.Series([4.5, 4.5, 4.5, 4.5, 4.5, 4.5, 4.75, 4.75], index=idx)
    step = metrics.last_step(s)
    assert step.date == pd.Timestamp("2026-12-16")
    assert step.level == 4.75 and step.change == pytest.approx(0.25)
    assert metrics.last_step(pd.Series([1.0, 1.0], index=idx[:2])) is None


def test_period_labels():
    assert metrics.period_label(pd.Timestamp("2026-07-01"), "QUARTERLY") == "Q3 2026"
    assert metrics.period_label(pd.Timestamp("2026-11-01"), "MONTHLY") == "Nov 2026"
    assert metrics.period_label(pd.Timestamp("2026-12-23"), "DAILY") == "Dec 23, 2026"
    assert metrics.rolling_quarter_label(pd.Timestamp("2026-10-01")) == "Aug–Oct 2026"
    assert metrics.rolling_quarter_label(pd.Timestamp("2027-01-01")) == "Nov 2026–Jan 2027"


def test_swap_forwards():
    segments = metrics.swap_forwards({0.25: 4.8, 0.5: 4.9, 1.0: 5.0})
    assert segments[0] == (0.0, 0.25, 4.8)
    assert segments[1][2] == pytest.approx((4.9 * 0.5 - 4.8 * 0.25) / 0.25)
    assert segments[2][:2] == (0.5, 1.0)


def test_policy_cycles_group_moves_by_direction():
    from chilelatido.metrics import policy_cycles

    days = pd.date_range("2025-01-01", periods=10, freq="D")
    rate = pd.Series([5.0, 5.0, 4.75, 4.75, 4.5, 4.5, 4.5, 4.75, 5.0, 5.0], index=days)  # synthetic
    cycles = policy_cycles(rate)
    assert [(c.direction, c.moves, c.from_level, c.to_level) for c in cycles] == [(-1, 2, 5.0, 4.5), (1, 2, 4.5, 5.0)]
    assert cycles[0].start == days[2] and cycles[0].end == days[4] and cycles[1].start == days[7]
    assert policy_cycles(pd.Series([4.0, 4.0], index=days[:2])) == []
