"""Offline tests for the long-rate decomposition (Mercados, Tasas largas). Every series below is synthetic, made up
for the tests."""

import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from chilelatido.site.data import Data
from chilelatido.site.fmt import EN, ES, F
from chilelatido.tidy import write_series

ROOT = Path(__file__).resolve().parents[1]


def write_yields(root: Path):
    days = pd.bdate_range("2023-01-02", "2026-12-21")
    n = len(days)
    real = pd.Series(np.linspace(2.0, 2.7, n), index=days)
    compensation = pd.Series(np.linspace(3.0, 3.3, n), index=days)
    us = pd.Series(np.linspace(4.0, 5.0, n), index=days)
    # The UF bond does not trade every day: every third day is missing, as thin trading leaves gaps.
    write_series("bcu_10y", real[np.arange(n) % 3 != 1], root / "series")
    write_series("bcp_10y", (real + compensation).round(6), root / "series")
    fred = root / "fred"
    fred.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"date": days.strftime("%Y-%m-%d"), "value": us.round(6)}).to_csv(fred / "dgs10.csv", index=False)


def load_rebuild():
    spec = importlib.util.spec_from_file_location("long_rates_rebuild", ROOT / "measures" / "long_rates" / "build.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_parts_add_up_on_shared_days(tmp_path):
    from chilelatido.site.long_rates import long_rates

    write_yields(tmp_path)
    r = long_rates(Data(tmp_path / "series"))
    assert r.when == pd.Timestamp("2026-12-21") and r.ago <= r.when - pd.DateOffset(years=1)
    assert r.nominal == pytest.approx(r.real + r.compensation)
    assert r.change["nominal"] == pytest.approx(r.change["real"] + r.change["compensation"])
    assert r.change["nominal"] == pytest.approx(r.change["us"] + r.change["spread"])
    assert r.spread == pytest.approx((r.nominal - r.us) * 100)
    assert (r.parts["nominal"] - r.parts["real"] - r.parts["compensation"]).abs().max() < 1e-9


def test_site_and_rebuild_agree(tmp_path):
    from chilelatido.site.long_rates import long_rates_measures

    write_yields(tmp_path)
    site = long_rates_measures(Data(tmp_path / "series"))
    rebuilt = load_rebuild().build(tmp_path)
    assert set(site) == set(rebuilt) and len(site) == 10
    for key in site:
        assert site[key]["date"] == rebuilt[key]["date"]
        assert site[key]["value"] == pytest.approx(rebuilt[key]["value"], abs=1e-9), key


def test_readings_in_both_languages(tmp_path):
    from chilelatido.site.long_rates import long_rates_section

    write_yields(tmp_path)
    d = Data(tmp_path / "series")
    es, en = long_rates_section(d, F(ES)), long_rates_section(d, F(EN))
    assert es.panels[0].reading.startswith("El 21 dic 2026, la tasa en pesos a 10 años era ")
    assert "de compensación inflacionaria. En un año subió " in es.panels[0].reading
    assert "superaba la del Tesoro de Estados Unidos" in es.panels[1].reading
    assert en.panels[1].reading.startswith("The Chilean 10-year yield was ")
    text = " ".join(p.reading + p.footnote for p in es.panels + en.panels)
    assert ";" not in text
    stack = es.panels[0].charts[0]
    assert [s["kind"] for s in stack.spec["series"]] == ["stack", "stack", "total"]


def test_without_the_treasury_there_is_no_section(tmp_path):
    from chilelatido.site.long_rates import long_rates_section

    write_yields(tmp_path)
    (tmp_path / "fred" / "dgs10.csv").unlink()
    assert long_rates_section(Data(tmp_path / "series"), F(ES)) is None
