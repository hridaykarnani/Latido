"""Offline tests for trend unit labor costs (chilelatido.site.labor_costs). Every number is synthetic."""

import numpy as np
import pandas as pd
import pytest

from chilelatido.site.data import Data
from chilelatido.site.fmt import EN, ES, F
from chilelatido.site.labor_costs import trend_productivity, ulc_panel, unit_labor_costs
from chilelatido.tidy import write_series


def write_economy(tmp_path, productivity=2.0, ir=6.0, icl=8.0):
    """Hours constant, GDP growing at ``productivity`` % a year, so GDP per hour does too; wage indices growing at
    ``ir`` and ``icl`` % a year."""
    root = tmp_path / "series"
    ine = tmp_path / "ine"
    ine.mkdir()
    quarters = pd.date_range("2010-01-01", "2026-07-01", freq="QS")
    years = (quarters.year - 2010) + (quarters.month - 1) / 12
    write_series("gdp_q", pd.Series(1000 * (1 + productivity / 100) ** years, index=quarters), root)
    months = pd.date_range("2010-03-01", "2026-10-01", freq="MS")
    pd.DataFrame({"month": months.strftime("%Y-%m-%d"), "employed": 8000.0, "employed_reporting_hours": 8000.0,
                  "hours_effective": 40.0}).to_csv(ine / "ene_hours.csv", index=False)
    wage_months = pd.date_range("2015-01-01", "2026-10-01", freq="MS")
    t = np.arange(len(wage_months)) / 12
    write_series("wages_ir", pd.Series(100 * (1 + ir / 100) ** t, index=wage_months), root)
    write_series("labor_cost_icl", pd.Series(100 * (1 + icl / 100) ** t, index=wage_months), root)
    return root


def test_trend_productivity_is_the_2010_2019_rate(tmp_path):
    root = write_economy(tmp_path, productivity=2.0)
    assert trend_productivity(Data(root)) == pytest.approx(2.0, abs=1e-9)


def test_unit_labor_costs_are_wages_less_trend_productivity(tmp_path):
    root = write_economy(tmp_path, productivity=2.0, ir=6.0, icl=8.0)
    frame, trend = unit_labor_costs(Data(root))
    assert frame["wages"].iloc[-1] == pytest.approx(7.0, abs=1e-9)
    assert frame["ulc"].iloc[-1] == pytest.approx(5.0, abs=1e-9)
    assert frame.index[-1] == pd.Timestamp("2026-10-01")


def test_panel_reads_in_both_languages(tmp_path):
    root = write_economy(tmp_path)
    es, en = ulc_panel(Data(root), F(ES)), ulc_panel(Data(root), F(EN))
    assert "los salarios nominales subieron 7,0%" in es.reading and "creció 5,0%" in es.reading
    assert "trend unit labor costs grew 5.0%" in en.reading
    assert es.charts[0].spec["refs"][0]["value"] == 3


def test_no_panel_without_hours(tmp_path):
    root = write_economy(tmp_path)
    (tmp_path / "ine" / "ene_hours.csv").unlink()
    assert ulc_panel(Data(root), F(ES)) is None
