"""Offline tests for the measure checks (scripts/check_measures.py). All series here are synthetic."""

import importlib.util
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from chilelatido import site
from chilelatido.tidy import write_series

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("check_measures", ROOT / "scripts" / "check_measures.py")
check_measures = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_measures)


def monthly(values, start="2024-01-01"):
    return pd.Series(values, index=pd.date_range(start, periods=len(values), freq="MS"), dtype=float)


def synthetic_data(root: Path) -> Path:
    series = root / "series"
    n = 30
    write_series("employed_nsa", monthly([9000 + 5 * i for i in range(n)]), series)
    write_series("labor_force_nsa", monthly([9900 + 4 * i for i in range(n)]), series)
    for sex in "hm":
        for age in range(15, 75, 5):
            write_series(f"inactive_{sex}{age}", monthly([250 + age / 10 + i for i in range(n)]), series)
    write_series("cpi_var", monthly([0.3] * (n - 1) + [0.5]), series)
    eof = pd.Series([0.2, 0.3], index=pd.to_datetime(["2026-06-02", "2026-06-18"]))
    write_series("eof_cpi", eof, series)
    (root / "sp").mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"month": pd.date_range("2024-01-01", periods=n, freq="MS").strftime("%Y-%m-%d"),
                  "total": [5_000_000 + 1000 * i for i in range(n)]}).to_csv(root / "sp" / "contributors.csv", index=False)
    return root


def test_rebuilds_match_the_site_and_skip_missing_data(tmp_path):
    data = synthetic_data(tmp_path / "data")
    report = check_measures.check(data)
    status = {r["key"]: r["status"] for r in report["results"]}
    assert status["employment_rate"] == "ok" and status["participation_rate"] == "ok"
    assert status["formal_jobs_yoy"] == "ok"
    assert status["cpi_surprise"] == "ok"
    assert status["breakeven_2y"] == "skipped" and status["cpi_contributions_total"] == "skipped"
    surprise = next(r for r in report["results"] if r["key"] == "cpi_surprise")
    assert surprise["rebuilt"]["date"] == "2026-06-01" and abs(surprise["rebuilt"]["value"] - 0.2) < 1e-9
    # 1 - employment/participation is the unemployment rate; no published series here, so no benchmark.
    assert report["ok"] and report["benchmarks"] == []


def test_a_rebuild_that_disagrees_is_a_mismatch(tmp_path):
    data = synthetic_data(tmp_path / "data")
    measures = tmp_path / "measures"
    shutil.copytree(ROOT / "measures", measures)
    build = measures / "formal_jobs" / "build.py"
    build.write_text(build.read_text().replace("(total.loc[t] / before - 1) * 100", "(total.loc[t] / before - 1) * 101"))
    report = check_measures.check(data, measures)
    status = {r["key"]: r["status"] for r in report["results"]}
    assert status["formal_jobs_yoy"] == "mismatch" and not report["ok"]


def test_methods_page_shows_the_check(tmp_path):
    data = synthetic_data(tmp_path / "data")
    report = check_measures.check(data)
    report = json.loads(json.dumps(report))
    site.build(data / "series", tmp_path / "out", now=datetime(2026, 12, 23, tzinfo=timezone.utc),
               calendar_path=tmp_path / "none.csv", checks=report)
    page = (tmp_path / "out" / "metodos" / "index.html").read_text()
    spanish, english = page.split('<div class="lang-version" lang="en" hidden>')
    assert 'id="verificacion"' in spanish and "Coinciden las 3 medidas" in spanish
    assert "Tasas de ocupación y participación" not in spanish.split('id="verificacion"')[1]  # only failures are listed
    assert 'id="en-verificacion"' in english and "All 3 measures match" in english


def test_trend_rebuild_matches_the_pipeline(tmp_path):
    """Synthetic products: the site reads the pipeline's file, the rebuild starts from the products."""
    import numpy as np

    from chilelatido.ine import underlying

    data = synthetic_data(tmp_path / "data")
    rng = np.random.default_rng(7)
    months = pd.date_range("2024-01-01", periods=15, freq="MS")
    rows = []
    for k in range(80):
        growth, weight = rng.normal(0.003, 0.004), float(rng.uniform(0.2, 3.0))
        for i, month in enumerate(months):
            rows.append({"month": month, "code": f"1.1.1.1.{k}", "name": f"Producto {k}", "weight": weight,
                         "index": round(100 * (1 + growth) ** i, 2)})
    products = pd.DataFrame(rows)
    (data / "ine").mkdir(parents=True, exist_ok=True)
    products.assign(month=products["month"].dt.strftime("%Y-%m-%d")).to_csv(data / "ine" / "cpi_products.csv", index=False)
    underlying(products).to_csv(data / "ine" / "cpi_underlying.csv", index=False)
    report = check_measures.check(data)
    status = {r["key"]: r["status"] for r in report["results"]}
    assert status["cpi_trend_median"] == "ok" and status["cpi_trend_trimmed_mean"] == "ok"
    assert status["cpi_trend_share_above_3"] == "ok"


def test_ipsa_estimate_rebuild_matches_the_site(tmp_path):
    """Synthetic fund values and monthly IPSA: the site's estimate and the rebuild agree."""
    import numpy as np

    data = synthetic_data(tmp_path / "data")
    days = pd.date_range("2025-01-01", "2026-12-21", freq="D")
    rng = np.random.default_rng(3)
    values = 4000 * np.cumprod(1 + rng.normal(0.0004, 0.01, len(days)))
    values[days.dayofweek >= 5] = np.nan  # the fund repeats Friday less fees on weekends
    fund = pd.Series(values, index=days).ffill() * (1 - 0.000001 * (days.dayofweek >= 5))
    (data / "cmf").mkdir(parents=True, exist_ok=True)
    fund.rename("value").rename_axis("date").to_frame().to_csv(data / "cmf" / "ipsa_fund.csv", date_format="%Y-%m-%d")
    months = pd.date_range("2025-01-01", "2026-11-01", freq="MS")
    write_series("ipsa", pd.Series(np.linspace(9000, 11000, len(months)), index=months), data / "series")
    report = check_measures.check(data)
    status = {r["key"]: r["status"] for r in report["results"]}
    assert status["ipsa_close"] == "ok" and status["ipsa_yoy"] == "ok"


def test_real_retail_divides_by_goods_inflation(tmp_path):
    from chilelatido.site.data import Data
    from chilelatido.site.home import real_retail_yoy, retail_yoy

    series = tmp_path / "series"
    days = pd.date_range("2024-01-01", "2026-03-31", freq="D")
    growth = (1.08) ** ((days - days[0]).days / 365)  # synthetic: sales grow 8% a year
    write_series("ivdcm", pd.Series(100 * growth, index=days), series)
    write_series("cpi_goods", monthly([100 * 1.04 ** (i / 12) for i in range(27)]), series)  # synthetic: 4% a year
    d = Data(series)
    nominal, real = retail_yoy(d), real_retail_yoy(d)
    assert abs(nominal.iloc[-1] - 8.0) < 0.05
    assert abs(real.iloc[-1] - (1.08 / 1.04 - 1) * 100) < 0.05
    report = check_measures.check(tmp_path)
    status = {r["key"]: r["status"] for r in report["results"]}
    assert status["retail_28d_yoy"] == "ok" and status["retail_28d_real_yoy"] == "ok"


def test_verification_lists_only_what_fails():
    from chilelatido.site.fmt import ES, F
    from chilelatido.site.pages import verification_topic

    def row(folder, status):  # synthetic check results
        return {"folder": folder, "status": status, "title_es": folder.capitalize(), "title_en": folder.capitalize()}

    passing = {"checked_at": "2026-12-24T01:28:00+00:00", "results": [row("uno", "ok"), row("dos", "ok")],
               "benchmarks": [{"ok": True, "date": "2026-11-01", "label_es": "IPC", "label_en": "CPI", "ours": 4.83,
                               "official": 4.8, "tolerance": 0.1}]}
    topic = verification_topic(F(ES), passing)
    assert topic.items == []
    assert topic.paragraphs[1].endswith("Coinciden las 2 medidas y la comparación con una cifra oficial.")
    failing = dict(passing, results=[row("uno", "ok"), row("dos", "mismatch")])
    topic = verification_topic(F(ES), failing)
    assert topic.items == ["Dos: no coincide."] and "Coinciden 1 de 2 medidas. Fallan:" in topic.paragraphs[1]
