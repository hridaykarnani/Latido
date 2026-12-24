"""Supermarket sales and tourism on Actividad (chilelatido.site.consumption). All data here are synthetic."""

import re

import numpy as np
import pandas as pd

from chilelatido.site.consumption import (consumption_rows, supermarket_panel, tourism_section, twelve_month_sum,
                                          ytd_change)
from chilelatido.site.data import Data
from chilelatido.site.fmt import EN, ES, F
from chilelatido.tidy import write_series


def monthly(start: str, values) -> pd.Series:
    return pd.Series(np.asarray(values, dtype=float), index=pd.date_range(start, periods=len(values), freq="MS"))


def test_year_to_date_matches_the_same_months_a_year_earlier():
    s = monthly("2025-01-01", [100.0] * 12 + [102.0] * 10)  # January 2025 to October 2026
    assert abs(ytd_change(s) - 2.0) < 1e-9
    assert ytd_change(s.drop(pd.Timestamp("2025-03-01"))) is None  # a missing month: no partial comparison


def test_twelve_month_sum_leaves_a_gap_rather_than_a_short_sum():
    s = monthly("2024-01-01", range(1, 25))
    total = twelve_month_sum(s)
    assert total.index[0] == pd.Timestamp("2024-12-01") and total.iloc[0] == sum(range(1, 13))
    gappy = twelve_month_sum(s.drop(pd.Timestamp("2024-06-01")))
    assert gappy.index[0] == pd.Timestamp("2025-06-01")


def test_panels_read_the_latest_month_in_both_languages(tmp_path):
    root = tmp_path / "series"
    months = 12 * 11  # November 2015 to October 2026
    original = monthly("2015-11-01", 100 + np.arange(months) * 0.05)
    write_series("supermarket_sales_real", original, root)
    write_series("supermarket_sales_real_sa", monthly("2015-11-01", 100 + np.arange(months) * 0.05), root)
    stays = monthly("2016-07-01", [2.0e6] * 120 + [2.02e6] * 4)  # July 2016 to October 2026
    write_series("tourism_overnight_stays", stays, root)
    write_series("tourism_arrivals", monthly("2016-07-01", [1.0e6] * 124), root)
    write_series("tourism_room_occupancy", monthly("2016-07-01", [40.0] * 124), root)
    d = Data(root)
    es, en = F(ES), F(EN)
    panel = supermarket_panel(d, es)
    assert panel.title == "Ventas de supermercados" and "oct 2026" in panel.reading
    assert "mayores que un año antes" in panel.reading and ";" not in panel.reading
    section = tourism_section(d, en)
    assert section.id == "turismo" and [p.title for p in section.panels] == ["Overnight stays", "Arrivals and occupancy"]
    assert "2.02 million overnight stays" in section.panels[0].reading and "1.0% more" in section.panels[0].reading
    assert "24.0 million in 2019" in re.sub(r"\s+", " ", section.panels[0].reading)
    labels = [row.label for row in consumption_rows(d, es)]
    assert labels == ["Ventas de supermercados (ISUP), variación en 12 meses",
                      "Pernoctaciones en alojamiento turístico, variación en 12 meses"]


def test_the_sections_stay_off_without_their_data(tmp_path):
    d = Data(tmp_path / "series")
    assert supermarket_panel(d, F(ES)) is None and tourism_section(d, F(ES)) is None and consumption_rows(d, F(ES)) == []
