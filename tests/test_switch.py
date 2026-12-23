"""Offline tests for the levels/changes switch (chilelatido.site.charts.Switch). Every series here is synthetic."""

import re
from datetime import datetime, timezone

import pandas as pd

from chilelatido import site
from chilelatido.site.charts import chart, level_change, year_change
from chilelatido.site.fmt import EN, ES, F
from chilelatido.tidy import write_series

NOW = datetime(2026, 12, 23, 12, tzinfo=timezone.utc)


def test_year_change_matches_dates_not_positions():
    s = pd.Series([100.0, 101.0, 102.0, 110.0, 111.0], index=pd.to_datetime(
        ["2024-01-01", "2024-02-01", "2024-03-01", "2025-01-01", "2025-03-01"]))  # February 2025 is missing
    out = year_change(s, "MONTHLY")
    assert round(out["2025-01-01"], 6) == 10.0
    assert round(out["2025-03-01"], 6) == round((111 / 102 - 1) * 100, 6)  # March against March, not against February
    assert "2025-02-01" not in out.index


def test_year_change_for_daily_series_takes_the_last_day_within_a_week():
    days = pd.to_datetime(["2025-12-19", "2026-12-21", "2026-12-22"])  # 2025-12-20 and 21 fell on a weekend
    s = pd.Series([1000.0, 1100.0, 1210.0], index=days)
    out = year_change(s, "DAILY")
    assert round(out["2026-12-21"], 6) == 10.0  # against December 19, 2025
    far = pd.Series([1000.0, 1100.0], index=pd.to_datetime(["2025-12-01", "2026-12-21"]))
    assert year_change(far, "DAILY").empty  # three weeks away: no change rather than a wrong one


def test_level_change_keeps_the_button_order():
    s = pd.Series(range(1, 30), index=pd.date_range("2024-01-01", periods=29, freq="MS"), dtype=float)
    f = F(ES)
    level = chart(f, "chart-x", "Nivel", [("X", s, 1)], since="2024-01-01", unit="")
    change = chart(f, "chart-x-change", "Variación", [("X", year_change(s, "MONTHLY"), 1)], since="2024-01-01")
    first = level_change(f, level, change)
    assert first.labels == ["Nivel", "Variación en 12 meses"] and first.default == 0 and first.id == "es-chart-x"
    second = level_change(F(EN), level, change, default="change")
    assert second.labels == ["Level", "12-month change"] and second.default == 1
    assert second.id == "es-chart-x-change" and second.key == "chart-x"  # the key never changes with the default


def test_site_renders_both_views_and_their_files(tmp_path):
    root = tmp_path / "series"
    months = pd.date_range("2017-01-01", "2026-10-01", freq="MS")
    for key in ("imacec_nonmining_sa", "imacec_sa", "imacec_mining_sa", "imacec_nonmining", "imacec"):
        write_series(key, pd.Series([100.0 + i * 0.2 for i in range(len(months))], index=months), root)
    site.build(root, tmp_path / "out", now=NOW, calendar_path=tmp_path / "none.csv")
    page = (tmp_path / "out" / "actividad" / "index.html").read_text()
    group = re.search(r'<div class="chart-switch" data-key="chart-imacec-levels">(.*?)</figure>\s*</div>', page, re.S)
    assert group, "the IMACEC chart should come as a switch"
    html = group.group(1)
    assert '<div class="view-buttons" role="group" aria-label="Ver como" hidden>' in html
    assert re.search(r'<button type="button" data-view="0" aria-pressed="true">Nivel</button>', html)
    assert re.search(r'<button type="button" data-view="1" aria-pressed="false">Variación en 12 meses</button>', html)
    assert '<figure class="chart" data-view="0">' in html and '<figure class="chart" data-view="1" hidden>' in html
    for name in ("es-chart-imacec-levels", "es-chart-imacec-changes", "en-chart-imacec-levels", "en-chart-imacec-changes"):
        assert (tmp_path / "out" / "actividad" / "datos" / f"{name}.csv").exists()
    changes = (tmp_path / "out" / "actividad" / "datos" / "en-chart-imacec-changes.csv").read_text().splitlines()
    assert changes[0] == "date,Non-mining,Total,Mining"
