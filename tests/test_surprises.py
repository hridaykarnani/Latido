"""Tests for chilelatido.surprises. The series are synthetic."""

import pandas as pd
import pytest

from chilelatido.surprises import cpi_surprises, imacec_surprises


def test_cpi_uses_the_last_eof_round_of_the_month():
    actual = pd.Series([0.6, 0.5], index=pd.to_datetime(["2026-11-01", "2026-12-01"]))
    eof = pd.Series([0.3, 0.4, -0.1], index=pd.to_datetime(["2026-11-03", "2026-11-11", "2026-12-10"]))
    out = cpi_surprises(actual, eof)
    nov = out.loc["2026-11-01"]
    assert nov["expected"] == 0.4 and nov["surprise"] == pytest.approx(0.2)
    assert nov["survey"] == pd.Timestamp("2026-11-11")
    assert out.loc["2026-12-01", "surprise"] == pytest.approx(0.6)


def test_imacec_survey_of_month_m_is_about_m_minus_one():
    idx = pd.date_range("2025-10-01", "2026-10-01", freq="MS")
    actual = pd.Series([100.0] * 12 + [98.3], index=idx)
    eee = pd.Series([0.0], index=pd.to_datetime(["2026-11-01"]))
    out = imacec_surprises(actual, eee)
    assert list(out.index) == [pd.Timestamp("2026-10-01")]
    assert out.iloc[0]["surprise"] == pytest.approx(-1.7)
