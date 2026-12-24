"""INE's production and commerce indices on Actividad (chilelatido.site.production), and the commodity index's longer
history (chilelatido.site.trade). The data here are synthetic."""

import numpy as np
import pandas as pd

from chilelatido.site.data import Data
from chilelatido.site.fmt import EN, ES, F
from chilelatido.site.production import ine_production_panel, production_rows
from chilelatido.site.trade import rebased, spliced
from chilelatido.tidy import write_series


def monthly(start, values):
    return pd.Series(np.asarray(values, dtype=float), index=pd.date_range(start, periods=len(values), freq="MS"))


def test_the_panel_reads_each_index_against_a_year_earlier(tmp_path):
    root = tmp_path / "series"
    for key, end in (("ine_industrial_production", 96.7), ("ine_mining_production", 94.1),
                     ("ine_manufacturing_production", 97.9), ("ine_utilities_production", 100.8),
                     ("ine_commerce_activity", 98.3)):
        write_series(key, monthly("2025-10-01", [100.0] * 12 + [end]), root)  # October 2025 to October 2026
    d = Data(root)
    panel = ine_production_panel(d, F(ES))
    assert "En oct 2026, la producción industrial del INE cayó 3,3% en 12 meses" in panel.reading
    assert "la minera cayó 5,9%" in panel.reading and "electricidad, gas y agua subió 0,8%" in panel.reading
    english = ine_production_panel(d, F(EN))
    assert "Commercial activity fell 1.7%" in english.reading and ";" not in english.reading
    assert [r.label for r in production_rows(d, F(ES))] == ["Producción industrial (INE), variación en 12 meses",
                                                             "Actividad del comercio (IAC), variación en 12 meses"]


def test_copper_reaches_back_with_its_monthly_averages_and_the_index_keeps_all_its_history():
    daily = pd.Series([3.70, 3.80], index=pd.to_datetime(["2012-10-05", "2012-10-08"]))
    monthly_avg = monthly("2012-07-01", [3.4, 3.5, 3.6, 3.7])  # July to October 2012
    joined = spliced(daily, monthly_avg)
    assert list(joined.index[:3]) == [pd.Timestamp("2012-07-01"), pd.Timestamp("2012-08-01"), pd.Timestamp("2012-09-01")]
    assert joined.index[3] == pd.Timestamp("2012-10-05")  # October comes from the daily prices
    prices = pd.Series([50.0, 100.0, 100.0, 150.0], index=pd.to_datetime(["2018-06-01", "2019-03-01", "2019-09-01", "2026-12-01"]))
    index = rebased(prices)
    assert index.iloc[0] == 50.0 and index.iloc[-1] == 150.0  # before and after the 2019 base
    assert rebased(prices[prices.index.year != 2019]) is None
