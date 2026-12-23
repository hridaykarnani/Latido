"""Offline tests for the building-permits panel (chilelatido.site.tracker_panels.permits_panel). Every number is synthetic."""

import pandas as pd

from chilelatido.site.data import Data
from chilelatido.site.fmt import DASH, EN, ES, F
from chilelatido.site.tracker_panels import permits_panel, twelve_month_sum, year_to_date
from chilelatido.tidy import write_series


def monthly(start: str, end: str, value: float) -> pd.Series:
    return pd.Series(value, index=pd.date_range(start, end, freq="MS"))


def test_twelve_month_sum_needs_twelve_months():
    s = monthly("2025-01-01", "2025-12-01", 10.0)
    sums = twelve_month_sum(s)
    assert list(sums.index) == [pd.Timestamp("2025-12-01")] and sums.iloc[0] == 120.0
    assert twelve_month_sum(s.drop(pd.Timestamp("2025-06-01"))).empty  # a missing month breaks every window over it


def test_year_to_date_compares_the_same_months():
    s = pd.concat([monthly("2025-01-01", "2025-12-01", 10.0), monthly("2026-01-01", "2026-10-01", 11.0)])
    assert year_to_date(s, pd.Timestamp("2026-10-01")) == (110.0, 100.0)
    assert year_to_date(s.drop(pd.Timestamp("2025-03-01")), pd.Timestamp("2026-10-01")) is None


def write_permits(root, end="2026-10-01"):
    dwellings = monthly("2014-01-01", end, 10_000.0)
    dwellings[dwellings.index >= "2026-01-01"] = 6_000.0  # 40% fewer this year
    write_series("permits_dwellings", dwellings, root)
    write_series("permits_area_total", monthly("2014-01-01", end, 900_000.0), root)
    for key in ("permits_area_housing", "permits_area_industry", "permits_area_services"):
        write_series(key, monthly("2014-01-01", end, 300_000.0), root)


def test_panel_reading(tmp_path):
    write_permits(tmp_path)
    d = Data(tmp_path)
    es = permits_panel(d, F(ES)).reading
    assert es.startswith("En enero–octubre de 2026 se autorizaron 60,0 mil viviendas en obras nuevas, −40,0% respecto del "
                         "mismo período de 2025.")
    assert "frente a un promedio de 120 mil al año entre 2015 y 2019" in es
    assert "sumó 9,0 millones de m², 0,0%" in es or "sumó 9,0 millones de m², +0,0%" in es
    en = permits_panel(d, F(EN))
    assert en.reading.startswith("In January–October 2026, 60.0 thousand dwellings were authorized in new works, −40.0% "
                                 "from the same months of 2025.")
    assert [s["name"] for s in en.charts[1].views[0].spec["series"]] == ["Housing", "Industry, commerce and finance", "Services"]
    assert en.charts[1].labels == ["Level", "12-month change"] and en.charts[1].default == 0


def test_panel_in_january(tmp_path):
    write_permits(tmp_path, end="2026-01-01")
    reading = permits_panel(Data(tmp_path), F(ES)).reading
    assert reading.startswith("En enero de 2026 se autorizaron 6,0 mil viviendas en obras nuevas, −40,0% respecto de enero "
                              "de 2025.")


def test_row_for_the_activity_table(tmp_path):
    from chilelatido.site.tracker_panels import permits_row

    write_permits(tmp_path)
    row = permits_row(Data(tmp_path), F(EN))
    assert (row.value, row.period) == ("−40.0%", "Oct 2026")
    assert row.change == "60.0 thousand, vs the same months a year earlier"
    assert row.released == DASH  # no calendar and no pull has seen it: a dash, never a typed date
