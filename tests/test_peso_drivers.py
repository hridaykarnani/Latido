"""Offline tests for the peso attribution (Internacional, Monedas) and the nominal GDP tile. Every series below is
synthetic, made up for the tests."""

import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from pandas.tseries.offsets import BDay

from chilelatido.site.data import Data
from chilelatido.site.fmt import EN, ES, F
from chilelatido.tidy import write_series

ROOT = Path(__file__).resolve().parents[1]


def write_markets(root: Path, beta_dollar=-1.2, beta_copper=0.2, noise=0.002, seed=7):
    """Weekday random walks for the broad dollar and copper, and a peso that follows them with known coefficients.
    The Banco Central's series are dated one business day after the market's, as the real ones are."""
    rng = np.random.default_rng(seed)
    days = pd.bdate_range("2019-01-01", "2026-12-18")
    log_dollar = np.cumsum(rng.normal(0, 0.003, len(days))) + np.log(110)
    log_copper = np.cumsum(rng.normal(0, 0.012, len(days))) + np.log(4)
    log_peso = beta_dollar * (log_dollar - log_dollar[0]) + beta_copper * (log_copper - log_copper[0]) \
        + np.cumsum(rng.normal(0, noise, len(days))) + np.log(1 / 800)
    fred = root / "fred"
    fred.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"date": days.strftime("%Y-%m-%d"), "value": np.exp(log_dollar)}).to_csv(fred / "dtwexbgs.csv", index=False)
    bcch_days = days + BDay(1)
    write_series("usd_observed", pd.Series(1 / np.exp(log_peso), index=bcch_days), root / "series")
    write_series("copper_lme", pd.Series(np.exp(log_copper), index=bcch_days), root / "series")
    return days


def load_rebuild():
    path = ROOT / "measures" / "peso_attribution" / "build.py"
    spec = importlib.util.spec_from_file_location("peso_rebuild", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_coefficients_are_recovered_and_the_parts_add_up(tmp_path):
    from chilelatido.site.peso_drivers import peso_split

    write_markets(tmp_path)
    s = peso_split(Data(tmp_path / "series"))
    assert s.end == pd.Timestamp("2026-12-18")  # back on the market's day
    assert s.betas["dollar"] == pytest.approx(-1.2, abs=0.05) and s.betas["copper"] == pytest.approx(0.2, abs=0.02)
    assert sum(s.parts.values()) == pytest.approx(s.total, abs=1e-9)
    assert s.r2 > 0.7  # the synthetic noise leaves about a fifth unexplained
    # The dollar's part carries the sign of its coefficient times the dollar's move.
    assert np.sign(s.parts["dollar"]) == -np.sign(s.moves["dollar"])
    assert s.history.index[-1] == s.end and abs(s.history["total"].iloc[-1] - s.total) < 1e-9


def test_site_and_rebuild_agree(tmp_path):
    from chilelatido.site.peso_drivers import peso_measures

    write_markets(tmp_path)
    site = peso_measures(Data(tmp_path / "series"))
    rebuilt = load_rebuild().build(tmp_path)
    assert set(site) == set(rebuilt) == {"peso_52w_change", "peso_part_dollar", "peso_part_copper", "peso_part_other",
                                         "peso_beta_dollar", "peso_beta_copper"}
    for key in site:
        assert site[key]["date"] == rebuilt[key]["date"] == "2026-12-18"
        assert site[key]["value"] == pytest.approx(rebuilt[key]["value"], abs=1e-9), key


def test_reading_in_both_languages(tmp_path):
    from chilelatido.site.peso_drivers import peso_panel

    write_markets(tmp_path)
    d = Data(tmp_path / "series")
    es, en = peso_panel(d, F(ES)), peso_panel(d, F(EN))
    assert es.reading.startswith("En las 52 semanas al 18 dic 2026, el peso ")
    assert "índice amplio de la Reserva Federal" in es.reading and "Los demás factores" in es.reading
    assert en.reading.startswith("In the 52 weeks to Dec 18, 2026, the peso ")
    assert ";" not in es.reading + en.reading + es.footnote + en.footnote
    view = es.charts[0]
    assert [s["kind"] for s in view.spec["series"]] == ["stack", "stack", "stack", "total"]
    assert [s["slot"] for s in view.spec["series"]] == [1, 2, 0, 0]


def test_without_the_dollar_index_there_is_no_split(tmp_path):
    from chilelatido.site.peso_drivers import peso_split

    write_markets(tmp_path)
    (tmp_path / "fred" / "dtwexbgs.csv").unlink()
    assert peso_split(Data(tmp_path / "series")) is None


def test_nominal_gdp_splits_into_prices_and_volume(tmp_path):
    from chilelatido.site.home import nominal_gdp, tiles

    quarters = pd.date_range("2024-01-01", periods=11, freq="QS")
    real = pd.Series([100.0] * 7 + [101.0, 100.0, 99.0, 98.9], index=quarters)
    deflator = pd.Series(np.linspace(1.0, 1.2, 11), index=quarters)
    write_series("gdp_q", real, tmp_path / "series")
    write_series("gdp_nominal_q", real * deflator * 1000, tmp_path / "series")
    g = nominal_gdp(Data(tmp_path / "series"))
    assert g.when == pd.Timestamp("2026-07-01")
    assert g.volume == pytest.approx((98.9 / 100.0 - 1) * 100)
    assert g.prices == pytest.approx((deflator.iloc[-1] / deflator.iloc[-5] - 1) * 100)
    assert (1 + g.growth / 100) == pytest.approx((1 + g.volume / 100) * (1 + g.prices / 100))
    assert g.four_quarters == pytest.approx(float((real * deflator * 1000).iloc[-4:].sum()))
    tile = next(t for t in tiles(Data(tmp_path / "series"), F(ES)) if t.label == "PIB nominal")
    assert tile.basis == "a/a" and tile.basis_title == "frente al mismo trimestre del año anterior"
    assert tile.detail.startswith(f"precios +{g.prices:.1f}".replace(".", ",") + "%, volumen −1,1%")
