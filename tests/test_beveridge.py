"""Offline tests for the Beveridge curve (chilelatido.site.trackers.beveridge and its panel). Every number is synthetic."""

import json

import pandas as pd
import pytest

from chilelatido.site.charts import xy_chart
from chilelatido.site.data import Data
from chilelatido.site.fmt import EN, ES, F
from chilelatido.site.tracker_panels import beveridge_panel
from chilelatido.site.trackers import beveridge
from chilelatido.tidy import write_series

MONTHS = pd.date_range("2017-01-01", "2026-10-01", freq="MS")


def write_labor(root, ads_level=100.0, rate=8.0, employed=9000.0):
    """Constant ads, rate and employment, except where a test changes them."""
    write_series("iali", pd.Series(ads_level, index=MONTHS), root)
    write_series("unemployment", pd.Series(rate, index=MONTHS), root)
    write_series("employed_sa", pd.Series(employed, index=MONTHS), root)


def test_ads_per_labor_force_is_indexed_to_2019(tmp_path):
    write_labor(tmp_path)
    ads = pd.Series(100.0, index=MONTHS)
    ads[ads.index >= "2026-01-01"] = 80.0  # ads fall a fifth
    write_series("iali", ads, tmp_path)
    curve = beveridge(Data(tmp_path))
    assert curve.loc["2019", "ads"].round(9).eq(100).all()
    assert round(curve.loc["2026-10-01", "ads"], 9) == 80.0  # same labor force: ads per person fall a fifth
    assert curve.index[0] == pd.Timestamp("2017-03-01")  # the 3-month average needs three months


def test_a_bigger_labor_force_means_fewer_ads_per_person(tmp_path):
    write_labor(tmp_path)
    employed = pd.Series(9000.0, index=MONTHS)
    employed[employed.index >= "2026-01-01"] = 9900.0  # 10% more employed, same rate: labor force 10% larger
    write_series("employed_sa", employed, tmp_path)
    curve = beveridge(Data(tmp_path))
    assert round(curve.loc["2026-10-01", "ads"], 6) == round(100 / 1.1, 6)
    assert curve.loc["2026-10-01", "unemployment"] == 8.0


def test_no_curve_without_2019(tmp_path):
    late = MONTHS[MONTHS >= "2020-01-01"]
    for key, value in (("iali", 100.0), ("unemployment", 8.0), ("employed_sa", 9000.0)):
        write_series(key, pd.Series(value, index=late), tmp_path)
    assert beveridge(Data(tmp_path)) is None


def test_panel_reading_and_periods(tmp_path):
    write_labor(tmp_path)
    rate = pd.Series(8.0, index=MONTHS)
    rate[rate.index >= "2026-01-01"] = 9.5
    write_series("unemployment", rate, tmp_path)
    d = Data(tmp_path)
    es = beveridge_panel(d, F(ES))
    assert "En oct 2026, la tasa de desocupación era 9,5%" in es.reading
    assert "Un año antes eran 8,0%" in es.reading
    en = beveridge_panel(d, F(EN))
    assert "In Oct 2026, the unemployment rate was 9.5%" in en.reading
    spec = en.charts[0].spec
    assert [s["name"] for s in spec["series"]] == ["2017–2019", "2020–2021", "Since 2022"]
    # Each later period starts from the previous one's last point, so the path has no gaps.
    first, second = spec["series"][0], spec["series"][1]
    assert second["bridge"] is True and second["points"][0] == first["points"][-1]
    assert "bridge" not in first


def test_xy_chart_table_csv_and_slots():
    f = F(EN)
    when = pd.date_range("2025-01-01", periods=4, freq="MS")
    x = pd.Series([8.0, 8.5, 9.0, 9.5], index=when)
    y = pd.Series([100.0, 90.0, 80.0, 70.0], index=when)
    c = xy_chart(f, "chart-test", "Test", x, y, [("All", when[0], None, 1)], x_label="Rate, %", y_label="Ads")
    assert c.id == "en-chart-test"
    assert c.table_head == ["Period", "Ads", "Rate, %"]
    assert c.table_rows[0] == ["Apr 2025", "70", "9.5%"]  # most recent first
    assert c.csv.splitlines()[0] == "date,Ads,\"Rate, %\""
    assert json.loads(c.spec_json)["xy"]["x"]["label"] == "Rate, %"
    with pytest.raises(ValueError):
        xy_chart(f, "chart-test", "Test", x, y, [("All", when[0], None, 5)], x_label="Rate, %", y_label="Ads")
