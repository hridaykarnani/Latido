"""Offline tests for the median of nine underlying inflation readings (chilelatido.site.underlying). Every number is
synthetic."""

import numpy as np
import pandas as pd
import pytest

from chilelatido.site.data import Data
from chilelatido.site.fmt import EN, ES, F
from chilelatido.site.underlying import underlying_median, underlying_panel
from chilelatido.tidy import write_series

MONTHS = pd.date_range("2009-12-01", "2026-11-01", freq="MS")


def steady(rate):
    years = np.arange(len(MONTHS)) / 12
    return pd.Series(100 * (1 + rate / 100) ** years, index=MONTHS)


def write_measures(root, cpi=4.0, sae=3.5, sv=4.1):
    write_series("cpi_index", steady(cpi), root)
    write_series("cpi_sae", steady(sae), root)
    write_series("cpi_core_sv", steady(sv), root)


def test_gaps_bring_each_measure_to_the_headline_trend(tmp_path):
    write_measures(tmp_path)
    median, shifted, gaps = underlying_median(Data(tmp_path))
    assert gaps["cpi_index"] == 0.0
    assert gaps["cpi_sae"] == pytest.approx(-0.5, abs=1e-6)
    assert gaps["cpi_core_sv"] == pytest.approx(0.1, abs=1e-6)
    assert median.iloc[-1] == pytest.approx(4.0, abs=1e-3)
    assert shifted.shape[1] == 9


def noisy(series, seed):
    """A little month-to-month noise (0.005%): a perfectly smooth series leaves the robust STL fit only rounding errors
    to weigh, and those differ from one processor to another."""
    return series * np.exp(np.random.default_rng(seed).normal(0, 0.00005, len(series)))


def test_the_median_ignores_one_measure_running_away(tmp_path):
    write_series("cpi_index", noisy(steady(4.0), 1), tmp_path)
    write_series("cpi_core_sv", noisy(steady(4.1), 2), tmp_path)
    sae = noisy(steady(3.5), 3)
    sae[sae.index >= "2026-01-01"] *= np.exp(np.arange((sae.index >= "2026-01-01").sum()) * 0.01)  # SAE jumps in 2026
    write_series("cpi_sae", sae, tmp_path)
    median, shifted, _ = underlying_median(Data(tmp_path))
    last = shifted.iloc[-1]
    assert last[("cpi_sae", 3)] > 10  # one measure far above the rest
    assert median.iloc[-1] == pytest.approx(4.0, abs=0.2)  # the median stays with the others


def test_panel_reads_in_both_languages(tmp_path):
    write_measures(tmp_path)
    es, en = underlying_panel(Data(tmp_path), F(ES)), underlying_panel(Data(tmp_path), F(EN))
    assert "La mediana de nueve lecturas de la inflación de fondo fue 4,0% en nov 2026" in es.reading
    assert "The median of nine readings of underlying inflation was 4.0% in Nov 2026" in en.reading
    assert "sin alimentos ni energía, SAE, +0,50 pp" in es.footnote


def test_no_panel_without_a_measure(tmp_path):
    write_measures(tmp_path)
    (tmp_path / "cpi_sae.csv").unlink()
    assert underlying_panel(Data(tmp_path), F(ES)) is None
