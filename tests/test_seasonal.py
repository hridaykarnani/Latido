"""Offline tests for the house seasonal adjustment (chilelatido.seasonal) and the recent-pace panel
(chilelatido.site.momentum). Every number is synthetic."""

import numpy as np
import pandas as pd
import pytest

from chilelatido.seasonal import adjust, annualized
from chilelatido.site.data import Data
from chilelatido.site.fmt import EN, ES, F
from chilelatido.site.momentum import momentum_panel, pace_sentence
from chilelatido.tidy import write_series

MONTHS = pd.date_range("2005-01-01", "2026-11-01", freq="MS")
PATTERN = np.array([0.4, -0.2, 0.9, 0.3, 0.1, -0.1, 0.2, 0.0, -0.3, 0.1, -0.6, -0.8])  # % a month, adds up to 0


def seasonal_index(trend_rate=3.0):
    """An index growing at ``trend_rate`` % a year with a fixed monthly pattern on top."""
    monthly = np.full(len(MONTHS), np.log(1 + trend_rate / 100) / 12)
    monthly += PATTERN[MONTHS.month - 1] / 100
    return pd.Series(100 * np.exp(np.cumsum(monthly)), index=MONTHS)


def test_adjustment_removes_a_fixed_pattern():
    sa = adjust(seasonal_index())
    pace = annualized(sa)
    assert (pace["2008":] - 3.0).abs().max() < 0.05  # a steady 3% once the pattern is out
    raw = seasonal_index()
    raw_pace = ((raw / raw.shift(3)) ** 4 - 1) * 100
    assert (raw_pace["2008":] - 3.0).abs().max() > 1  # without the adjustment, the pattern shows


def test_twelve_month_changes_survive_the_adjustment():
    raw = seasonal_index(4.0)
    sa = adjust(raw)
    gap = (sa / sa.shift(12) - raw / raw.shift(12)).dropna() * 100
    assert gap.abs().max() < 0.05


def test_short_or_missing_series_are_not_adjusted():
    assert adjust(None) is None
    assert adjust(seasonal_index().iloc[-30:]) is None
    assert annualized(None) is None


def write_indices(root, core_rate=3.0):
    write_series("cpi_core_sv", seasonal_index(core_rate), root)
    write_series("cpi_services_sv_index", seasonal_index(4.0), root)
    write_series("cpi_goods_sv_index", seasonal_index(2.0), root)


def test_panel_reads_the_pace_in_both_languages(tmp_path):
    write_indices(tmp_path)
    es = momentum_panel(Data(tmp_path), F(ES))
    en = momentum_panel(Data(tmp_path), F(EN))
    assert "ritmo anualizado de 3,0%" in es.reading and "los servicios a 4,0% y los bienes a 2,0%" in es.reading
    assert "annualized 3.0%" in en.reading
    assert [s["slot"] for s in es.charts[0].spec["series"]] == [1, 2, 3]
    assert "3,0%" in pace_sentence(Data(tmp_path), F(ES))


def test_no_panel_without_the_core_index(tmp_path):
    write_series("cpi_services_sv_index", seasonal_index(4.0), tmp_path)
    assert momentum_panel(Data(tmp_path), F(ES)) is None
    assert pace_sentence(Data(tmp_path), F(ES)) == ""
