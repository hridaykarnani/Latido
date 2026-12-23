"""Offline tests for the front page build. The synthetic series are made up for the tests."""

import json
import re
from datetime import datetime, timezone

import pandas as pd

from chilelatido import site
from chilelatido.tidy import write_meta, write_series

NOW = datetime(2026, 12, 23, 12, tzinfo=timezone.utc)


def test_page_builds_with_no_data(tmp_path):
    path = site.build(tmp_path / "series", tmp_path / "out", now=NOW)
    page = path.read_text()
    assert page.count('class="tile"') == 24  # twelve per language
    assert page.count('class="q-card"') == 8
    assert '<div class="lang-version" lang="es">' in page
    assert '<div class="lang-version" lang="en" hidden>' in page
    assert not re.search(r"\bnan\b", page, re.IGNORECASE)


def synthetic_monthly(start, values):
    return pd.Series(values, index=pd.date_range(start, periods=len(values), freq="MS"), dtype=float)


def test_page_uses_the_series_it_finds(tmp_path):
    root = tmp_path / "series"
    write_series("cpi_yoy", synthetic_monthly("2025-01-01", [4.0] * 22 + [4.8]), root)
    write_series("cpi_var", synthetic_monthly("2025-01-01", [0.3] * 22 + [0.6]), root)
    tpm_idx = pd.date_range("2026-12-01", "2026-12-23", freq="D")
    write_series("tpm", pd.Series([4.5] * 15 + [4.75] * 8, index=tpm_idx), root)
    meta = pd.DataFrame(
        {"key": ["cpi_yoy", "cpi_var", "tpm"], "frequency": ["MONTHLY", "MONTHLY", "DAILY"]}
    ).assign(**{c: "" for c in ["code", "title_es", "title_en", "first_date", "last_date", "n_obs", "raw_sha256"]})
    meta["changed_at"] = "2026-12-23T00:08:00+00:00"
    write_meta(meta.set_index("key"), root)
    page = site.build(root, tmp_path / "out", now=NOW).read_text()
    assert '<p class="tile-value">4.8%</p>' in page and '<p class="tile-value">4,8%</p>' in page
    assert "+25 bp, effective Dec 16, 2026" in page
    assert "+25 pb, vigente desde el 16 dic 2026" in page
    assert "Data as of Dec 23, 2026, 00:08 UTC" in page and "Datos al 23 dic 2026, 00:08 UTC" in page
    assert page.index('lang="es"') < page.index('lang="en" hidden')
    for spec in re.findall(r'<script type="application/json" class="chart-spec">(.*?)</script>', page, re.S):
        json.loads(spec)


def test_chart_json_cannot_close_its_script_tag():
    chart = site.Chart("x", "t", {"series": [{"name": "</script><b>"}]}, [], [])
    assert "</script>" not in str(chart.spec_json)
    assert json.loads(str(chart.spec_json))["series"][0]["name"] == "</script><b>"


def test_coming_up_lists_key_releases_only(tmp_path):
    cal = tmp_path / "calendar.csv"
    pd.DataFrame([
        {"date": "2026-12-24", "time": "09:00", "source": "INE", "category": "", "url": "",
         "release": "Índice de Precios de Productor (IPP), período noviembre 2026"},
        {"date": "2026-12-28", "time": "", "source": "BCCh", "category": "", "url": "", "release": "Comercio exterior semanal"},
        {"date": "2027-03-01", "time": "", "source": "BCCh", "category": "", "url": "", "release": "IMACEC - enero 2027"},
    ]).to_csv(cal, index=False)
    items = site.upcoming(cal, datetime(2026, 12, 23).date())
    assert [i.release[:30] for i in items] == ["Índice de Precios de Productor"]
    assert items[0].day == "Thu Dec 24" and items[0].time == "09:00"


def test_spanish_formats():
    f = site.F(site.ES)
    assert f.num(1010.87, 2) == "1.010,87"
    assert f.pct(-1.0, signed=True) == "−1,0%"
    assert f.bp(25) == "+25 pb" and f.bp(0.2) == "sin cambio"
    assert f.period(pd.Timestamp("2026-07-01"), "QUARTERLY") == "3er trim. 2026"
    assert f.day(pd.Timestamp("2026-12-16")) == "16 dic 2026"
    assert f.rolling_quarter(pd.Timestamp("2027-01-01")) == "nov 2026–ene 2027"
    assert f.updown(1.5) == "un alza de 1,5 puntos"
    en = site.F(site.EN)
    assert en.num(1010.87, 2) == "1,010.87" and en.updown(-0.3) == "down 0.3 points"
