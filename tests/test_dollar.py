"""Offline tests for chilelatido.dollar. The parities and index values are synthetic, made up for the tests."""

import numpy as np
import pandas as pd
import pytest

from chilelatido import dollar

DAYS = pd.to_datetime(["2026-12-17", "2026-12-18", "2026-12-21", "2026-12-22"])


def test_the_weights_file_covers_the_feds_26_currencies():
    w = dollar.weights()
    assert len(w) == 26 and w.sum() == pytest.approx(1)
    assert w.idxmax() == "fx_eur" and "usd_observed" in w.index


def test_banco_central_values_move_back_to_the_market_day():
    # dated by the day they apply: Monday the 28th carries Thursday the 24th's trades (Friday the 25th is a holiday)
    s = pd.Series([1.0, 2.0, 3.0], index=pd.to_datetime(["2026-12-23", "2026-12-24", "2026-12-28"]))
    moved = dollar.market_days(s)
    assert list(moved.index.strftime("%m-%d")) == ["12-23", "12-24"]
    assert list(moved) == [2.0, 3.0]


def test_the_index_is_carried_with_the_weighted_change_since_the_feds_last_day():
    w = pd.Series({"a": 0.75, "b": 0.25})
    fed = pd.Series([100.0, 101.0], index=DAYS[:2])
    parities = {"a": pd.Series([1.0, 1.0, 1.10, 1.21], index=DAYS),  # the dollar 10% then 21% stronger against a
                "b": pd.Series([5.0, 5.0, 5.0, 5.0], index=DAYS)}
    out = dollar.extend(fed, parities, w)
    assert list(out.index) == list(DAYS)
    assert out.iloc[1] == 101.0  # the Fed's own value is kept
    assert out.iloc[2] == pytest.approx(101.0 * np.exp(0.75 * np.log(1.10)))
    assert out.iloc[3] == pytest.approx(101.0 * np.exp(0.75 * np.log(1.21)))


def test_days_the_parities_cover_too_little_are_not_carried():
    w = pd.Series({"a": 0.5, "b": 0.5})
    fed = pd.Series([100.0], index=DAYS[1:2])
    parities = {"a": pd.Series([1.0, 1.1], index=DAYS[1:3]), "b": pd.Series([2.0], index=DAYS[1:2])}
    out = dollar.extend(fed, parities, w)
    assert out.index[-1] == DAYS[2]  # b carries its last value forward, so the day is covered
    out = dollar.extend(fed, {"a": parities["a"]}, w)
    assert out.index[-1] == DAYS[1]  # half the weight is not enough


def test_the_replica_chains_daily_weighted_changes():
    w = pd.Series({"a": 0.5, "b": 0.5})
    parities = {"a": pd.Series([1.0, 1.1, 1.21], index=DAYS[:3]), "b": pd.Series([2.0, 2.0, 2.0], index=DAYS[:3])}
    rep = dollar.replica(parities, w, "2026-12-17")
    assert rep.iloc[0] == 100
    assert rep.iloc[-1] == pytest.approx(100 * np.exp(0.5 * np.log(1.21)))
