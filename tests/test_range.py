"""Offline tests for long chart histories, the compact data encoding, the page's shared data store and the
sovereign-spread section. Every series here is synthetic."""

import json
import re
from datetime import datetime, timezone

import pandas as pd

from chilelatido import site
from chilelatido.site.charts import chart, default_view, encode, thin_daily
from chilelatido.site.data import Data
from chilelatido.site.fmt import EN, ES, F
from chilelatido.site.pages import share_chart_data
from chilelatido.tidy import write_series

NOW = datetime(2026, 12, 23, 12, tzinfo=timezone.utc)


def decode(item):
    day, out = 0, []
    for gap, value in zip(item["t"], item["v"]):
        day += gap
        out.append(((pd.Timestamp("1970-01-01") + pd.Timedelta(days=day)).strftime("%Y-%m-%d"), value))
    return out


def test_encode_round_trips_dates_and_values():
    s = pd.Series([1.0, 2.123456789, 3.5], index=pd.to_datetime(["2026-01-01", "2026-02-01", "2026-12-23"]))
    item = encode(s)
    assert decode(item) == [("2026-01-01", 1), ("2026-02-01", 2.12346), ("2026-12-23", 3.5)]


def test_charts_carry_history_and_open_on_a_longer_view():
    months = pd.date_range("1995-01-01", "2026-10-01", freq="MS")
    s = pd.Series(range(len(months)), index=months, dtype=float)
    c = chart(F(ES), "chart-x", "x", [("X", s, 1)], since="2023-01-01", unit="")
    item = c.spec["series"][0]
    assert decode(item)[0][0] == "1995-01-01"  # the data reach back to the start (HISTORY_START is 1990)
    assert c.spec["view"] == "2016-10-01" and c.spec["range"] is True  # ten years, not since 2023
    bars = chart(F(ES), "chart-b", "b", [("B", s, 1, "bars")], since="2023-01-01")
    assert bars.spec["view"] == "2021-10-01"  # bar charts open on five years
    assert len(c.table_rows) == 24  # the table still lists the most recent rows


def test_dots_keep_their_window():
    s = pd.Series([1.0, 2.0], index=pd.to_datetime(["2026-06-01", "2027-06-01"]))
    c = chart(F(EN), "chart-d", "d", [("D", s, 1, "dots")], since="2026-01-01")
    assert "view" not in c.spec and "range" not in c.spec


def test_daily_history_is_thinned_before_the_last_six_years():
    days = pd.bdate_range("2000-01-03", "2026-12-22")
    s = pd.Series(1.0, index=days)
    thin = thin_daily(s, pd.Timestamp("2020-12-22"))
    old = thin[thin.index < pd.Timestamp("2020-12-01")]
    assert (old.index.day == 15).all() and len(old) == 251  # one point a month, January 2000 to November 2020
    assert len(thin[thin.index >= pd.Timestamp("2020-12-22")]) == len(s[s.index >= pd.Timestamp("2020-12-22")])


def test_default_view_never_starts_before_the_data():
    first, last = pd.Timestamp("2024-01-01"), pd.Timestamp("2026-10-01")
    assert default_view(pd.Timestamp("2025-01-01"), first, last, {"line"}, False) == first


def test_the_page_stores_each_charts_numbers_once(tmp_path):
    s = pd.Series([1.0, 2.0, 3.0], index=pd.to_datetime(["2024-01-01", "2025-01-01", "2026-01-01"]))
    es = chart(F(ES), "chart-x", "x", [("X", s, 1)], since="2024-01-01")
    en = chart(F(EN), "chart-x", "x", [("X", s, 1)], since="2024-01-01")
    store = share_chart_data([es, en])
    assert len(store) == 1
    key = es.page_spec["series"][0]["d"]
    assert en.page_spec["series"][0]["d"] == key and "t" not in es.page_spec["series"][0]
    assert "t" in es.spec["series"][0]  # the chart's own spec is left as it was
    assert json.loads(str(es.spec_json))["series"][0]["d"] == key


def test_built_pages_carry_the_store(tmp_path):
    root = tmp_path / "series"
    months = pd.date_range("2000-01-01", "2026-10-01", freq="MS")
    for key in ("imacec_nonmining_sa", "imacec_sa", "imacec_mining_sa", "imacec_nonmining", "imacec"):
        write_series(key, pd.Series([100.0 + i * 0.1 for i in range(len(months))], index=months), root)
    site.build(root, tmp_path / "out", now=NOW, calendar_path=tmp_path / "none.csv")
    page = (tmp_path / "out" / "actividad" / "index.html").read_text()
    store = json.loads(re.search(r'<script type="application/json" id="chart-data">(.*?)</script>', page, re.S).group(1))
    specs = [json.loads(x) for x in re.findall(r'<script type="application/json" class="chart-spec">(.*?)</script>', page, re.S)]
    refs = {item["d"] for spec in specs for item in spec.get("series", []) if "d" in item}
    assert refs and refs <= set(store)


def test_sovereign_risk_section(tmp_path):
    from chilelatido.site.sections import sovereign_risk_section

    days = pd.bdate_range("2024-01-01", "2026-12-18")
    frame = pd.DataFrame({"chile": 100.0, "peru": 130.0, "colombia": 250.0, "mexico": 240.0}, index=days)
    frame.index.name = "date"
    (tmp_path / "bcrp").mkdir()
    frame.to_csv(tmp_path / "bcrp" / "embig.csv")
    section = sovereign_risk_section(Data(tmp_path / "series"), F(EN))
    reading = section.panels[0].reading
    assert reading.startswith("On Dec 18, 2026, Chile's dollar sovereign bonds yielded 100 bp more than US Treasuries")
    assert "It was the lowest among its Pacific Alliance peers: Peru 130 bp, Mexico 240 bp, Colombia 250 bp." in reading


def test_committed_data_give_strict_json_everywhere(tmp_path):
    """JSON.parse rejects NaN and Infinity, and one bad value would blank every chart on the page."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    calendar = root / "registry" / "calendar.csv"
    site.build(root / "data" / "series", tmp_path / "out", now=NOW, calendar_path=calendar if calendar.exists() else None)

    def strict(text):
        return json.loads(text, parse_constant=lambda c: (_ for _ in ()).throw(ValueError(c)))

    for page in sorted((tmp_path / "out").rglob("index.html")):
        html = page.read_text()
        for block in re.findall(r'<script type="application/json"[^>]*>(.*?)</script>', html, re.S):
            strict(block)
