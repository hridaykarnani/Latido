"""Offline tests for the CPI components' contributions (chilelatido.site.cpi_parts) and the other stacked
contributions on the trade and employment pages. Every number is synthetic."""

import numpy as np
import pandas as pd

from chilelatido.site import cpi_parts as cp
from chilelatido.site.data import Data
from chilelatido.site.fmt import EN, ES, F
from chilelatido.site.trade import contrib3, yoy3
from chilelatido.tidy import write_series

KEYS = [key for key, *_ in cp.COMPONENTS]
MONTHS = pd.date_range("2008-12-01", "2026-11-01", freq="MS")
SHARES = {  # synthetic basket shares at each link month (they add up to 1)
    1: [0.30, 0.30, 0.12, 0.08, 0.20],
    2: [0.34, 0.26, 0.13, 0.08, 0.19],
    3: [0.37, 0.25, 0.13, 0.07, 0.18],
    4: [0.35, 0.27, 0.15, 0.08, 0.15],
}


def synthetic(root, noisy_basket: int | None = None):
    """Component indices that grow at different steady rates with a wobble, and a headline that is an exact
    fixed-weight combination of them within each basket, linked in December as INE does. Returns the coefficients."""
    rng = np.random.default_rng(7)
    growth = [0.004, 0.002, 0.003, 0.005, 0.001]
    comps = {}
    for i, key in enumerate(KEYS):
        steps = growth[i] + rng.normal(0, 0.004, len(MONTHS))
        comps[key] = pd.Series(100 * np.exp(np.cumsum(steps)), index=MONTHS)
    frame = pd.DataFrame(comps)
    headline = pd.Series(index=MONTHS, dtype=float)
    coefs, level = {}, 100.0
    for k in (1, 2, 3, 4):
        link = cp.LINKS[k]
        at_link = frame.loc[link].to_numpy()
        coefs[k] = level * np.array(SHARES[k]) / at_link  # the new basket starts at the old one's level
        end = cp.LINKS[k + 1] if k + 1 < len(cp.LINKS) else MONTHS[-1]
        months = frame.index[(frame.index >= link) & (frame.index <= end)]
        headline[months] = frame.loc[months].to_numpy() @ coefs[k]
        level = headline[end]
    if noisy_basket is not None:
        link = cp.LINKS[noisy_basket]
        inside = headline.index[(headline.index > link) & (headline.index < cp.LINKS[noisy_basket + 1])]
        headline[inside] *= 1 + rng.normal(0, 0.003, len(inside))  # 0.3% noise: this basket no longer fits
    for key, s in comps.items():
        write_series(key, s, root)
    write_series(cp.HEADLINE, headline, root)
    return coefs, frame, headline


def test_the_fit_recovers_each_baskets_coefficients(tmp_path):
    coefs, _, _ = synthetic(tmp_path)
    weights = cp.basket_weights(cp.inputs(Data(tmp_path)))
    assert set(weights) == {1, 2, 3, 4}  # the 1998 basket has no data here
    for k, (fitted, gap) in weights.items():
        assert np.allclose(fitted, coefs[k], rtol=1e-8)
        assert gap < 1e-8


def test_contributions_add_up_to_the_headline_even_across_a_basket_change(tmp_path):
    synthetic(tmp_path)
    parts = cp.contributions(Data(tmp_path))
    assert parts.index[0] == pd.Timestamp("2009-12-01")
    assert (parts["total"] - parts["headline"]).abs().max() < 1e-9
    assert (parts[KEYS].sum(axis=1) - parts["total"]).abs().max() < 1e-9
    assert pd.Timestamp("2014-06-01") in parts.index  # from June 2013 (2008 basket) to June 2014 (2013 basket)


def test_within_a_basket_a_contribution_is_its_coefficient_times_its_change(tmp_path):
    coefs, frame, headline = synthetic(tmp_path)
    parts = cp.contributions(Data(tmp_path))
    t, s = pd.Timestamp("2026-11-01"), pd.Timestamp("2025-11-01")
    expected = coefs[4] * (frame.loc[t] - frame.loc[s]).to_numpy() / headline[s] * 100
    assert np.allclose(parts.loc[t, KEYS].to_numpy(float), expected, atol=1e-9)


def test_across_a_basket_change_the_december_link_splits_the_contribution(tmp_path):
    coefs, frame, headline = synthetic(tmp_path)
    parts = cp.contributions(Data(tmp_path))
    t, s, link = pd.Timestamp("2024-03-01"), pd.Timestamp("2023-03-01"), pd.Timestamp("2023-12-01")
    expected = (coefs[3] * (frame.loc[link] - frame.loc[s]).to_numpy()
                + coefs[4] * (frame.loc[t] - frame.loc[link]).to_numpy()) / headline[s] * 100
    assert np.allclose(parts.loc[t, KEYS].to_numpy(float), expected, atol=1e-9)


def test_a_basket_that_does_not_fit_is_left_out(tmp_path):
    synthetic(tmp_path, noisy_basket=2)  # the 2013 basket, January 2014 to December 2018
    weights = cp.basket_weights(cp.inputs(Data(tmp_path)))
    assert weights[2][1] > cp.MAX_FIT_GAP
    parts = cp.contributions(Data(tmp_path))
    assert not ((parts.index > pd.Timestamp("2014-01-01")) & (parts.index <= pd.Timestamp("2019-11-01"))).any()
    assert pd.Timestamp("2013-12-01") in parts.index and pd.Timestamp("2019-12-01") in parts.index


def test_shares_at_the_link_month_are_the_basket_weights(tmp_path):
    synthetic(tmp_path)
    shares = cp.basket_shares(Data(tmp_path))
    for k, values in shares.items():
        assert np.allclose([values[key] for key in KEYS], np.array(SHARES[k]) * 100, atol=1e-6)


def test_panel_lists_every_component_in_both_languages(tmp_path):
    synthetic(tmp_path)
    for lang, words in ((ES, ["los servicios sin volátiles", "la energía", "el resto de los volátiles"]),
                        (EN, ["services excluding volatile items", "energy", "the other volatile items"])):
        panel = cp.cpi_parts_panel(Data(tmp_path), F(lang))
        assert all(w in panel.reading for w in words)
        spec = panel.charts[0].spec
        assert [s["kind"] for s in spec["series"]] == ["stack"] * 5 + ["total"]
        assert [s["slot"] for s in spec["series"]] == [1, 2, 3, 4, 0, 0]
        assert spec["refs"][0]["label"] in ("Meta 3%", "Target 3%")


def test_panel_needs_every_index(tmp_path):
    synthetic(tmp_path)
    (tmp_path / "cpi_energy_volatile_index.csv").unlink()
    assert cp.cpi_parts_panel(Data(tmp_path), F(ES)) is None


def test_trade_parts_add_up_to_the_totals_three_month_change():
    months = pd.date_range("2020-01-01", periods=40, freq="MS")
    rng = np.random.default_rng(3)
    parts = [pd.Series(rng.uniform(100, 900, len(months)), index=months) for _ in range(4)]
    total = sum(parts)
    added = sum(contrib3(p, total) for p in parts)
    assert (added - yoy3(total)).abs().max() < 1e-9
    assert contrib3(None, total) is None
