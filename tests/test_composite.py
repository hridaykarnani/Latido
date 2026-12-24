"""Offline tests for the composite activity and inflation indicators (chilelatido.site.composite). Every number is
synthetic."""

import numpy as np
import pandas as pd
import pytest

from chilelatido.site import composite as cm
from chilelatido.site.data import Data
from chilelatido.site.fmt import EN, ES, F
from chilelatido.tidy import write_series

MONTHS = pd.date_range("2012-01-01", "2026-10-01", freq="MS")


def test_robust_z_uses_the_median_and_scaled_mad_since_2013():
    values = pd.Series(np.arange(len(MONTHS), dtype=float), index=MONTHS)
    values[values.index < "2013-01-01"] = 1000.0  # before 2013: ignored by the base
    z, median, scale = cm.robust_z(values)
    base = values[values.index >= "2013-01-01"]
    assert median == base.median()
    assert scale == pytest.approx(cm.SCALE * (base - base.median()).abs().median())
    assert z.iloc[-1] == pytest.approx((values.iloc[-1] - median) / scale)
    assert z.max() == cm.CAP  # the 2012 readings are capped
    inverted, _, _ = cm.robust_z(values, sign=-1)
    assert inverted.iloc[-1] == pytest.approx(-z.iloc[-1])


def test_a_series_that_never_moves_cannot_be_scored():
    z, median, scale = cm.robust_z(pd.Series(3.0, index=MONTHS))
    assert z.empty and median == 3.0 and scale == 0


def test_a_short_series_is_scored_against_its_whole_history():
    short = pd.Series(np.arange(20, dtype=float), index=MONTHS[-20:])
    _, median, _ = cm.robust_z(short)
    assert median == short.median()


@pytest.fixture
def themes(monkeypatch):
    """Three synthetic activity series (c stops two months early) and three inflation series."""
    def component(key, sign=1):
        return cm.Component(key, key, key, "%", sign, lambda d, k=key: cm.monthly(d(k)), key, key)

    monkeypatch.setitem(cm.THEMES, "activity", [component("a1"), component("a2"), component("a3", sign=-1)])
    monkeypatch.setitem(cm.THEMES, "inflation", [component("i1"), component("i2"), component("i3")])


def write_themes(root, last_activity=-1.0, last_inflation=1.0):
    rng = np.random.default_rng(11)
    for key in ("a1", "a2", "a3", "i1", "i2", "i3"):
        s = pd.Series(rng.normal(0, 1, len(MONTHS)), index=MONTHS)
        if key == "a3":
            s = s.iloc[:-2]  # released later: two months behind
        write_series(key, s, root)
    return rng


def test_composite_averages_scores_and_carries_a_late_series(tmp_path, themes):
    write_themes(tmp_path)
    comp = cm.composite(Data(tmp_path), "activity")
    last = comp.index.index[-1]
    assert last == MONTHS[-1]  # a1 and a2 have October: two of three is more than 60%
    a3 = comp.scores["a3"]
    assert a3[MONTHS[-1]] == a3[MONTHS[-3]]  # carried two months
    expected = np.mean([comp.scores[k][last] for k in ("a1", "a2", "a3")])
    assert comp.index.iloc[-1] == pytest.approx(expected)
    assert comp.index.index[0] == cm.BASE_START


def test_a_month_needs_most_series_with_their_own_reading(tmp_path, themes):
    write_themes(tmp_path)
    # Only a1 has data for one more month: one of three is under 60%, so the composite still ends in October.
    longer = pd.date_range("2012-01-01", "2026-11-01", freq="MS")
    write_series("a1", pd.Series(np.random.default_rng(5).normal(0, 1, len(longer)), index=longer), tmp_path)
    comp = cm.composite(Data(tmp_path), "activity")
    assert comp.index.index[-1] == MONTHS[-1]


def test_compass_names_the_quadrant_and_draws_both_indicators(tmp_path, themes):
    write_themes(tmp_path)
    for key in ("a1", "a2"):  # weak activity, high inflation in the latest months
        s = pd.read_csv(tmp_path / f"{key}.csv", parse_dates=["date"]).set_index("date")["value"]
        s.iloc[-3:] = -5.0
        write_series(key, s, tmp_path)
    for key in ("i1", "i2", "i3"):
        s = pd.read_csv(tmp_path / f"{key}.csv", parse_dates=["date"]).set_index("date")["value"]
        s.iloc[-3:] = 5.0
        write_series(key, s, tmp_path)
    for lang, words in ((ES, "menos actividad y más inflación que lo típico"),
                        (EN, "weaker activity and higher inflation than typical")):
        panel = cm.compass_panel(Data(tmp_path), F(lang))
        assert words in panel.reading and ";" not in panel.reading
        spec = panel.charts[0].spec
        assert "xy" not in spec and len(spec["series"]) == 2  # activity and inflation over time
        assert spec["refs"] == [{"name": "", "value": 0}]
        # The note says the series are standardized, with the equation on one line (non-breaking spaces).
        note = panel.footnote
        equation = "z = (x − mediana) / (1,4826 × DAM)" if lang == ES else "z = (x − median) / (1.4826 × MAD)"
        assert equation.replace(" ", "\u00a0") in note
        assert ("se estandariza" if lang == ES else "is standardized") in note
        assert "Econvitals" not in note and ";" not in note


def test_extreme_since_finds_the_last_month_as_far_from_typical():
    s = pd.Series([0.0, -1.0, 0.5] + [0.2] * 12 + [-0.8], index=pd.date_range("2024-01-01", periods=16, freq="MS"))
    assert cm.extreme_since(s) == ("since", pd.Timestamp("2024-02-01"))
    s.iloc[-1] = -1.5
    assert cm.extreme_since(s) == ("record", None)
    s.iloc[-1] = 0.1
    assert cm.extreme_since(s) is None  # not as far from typical as a month in the last year


def test_sections_read_in_both_languages(tmp_path, themes):
    write_themes(tmp_path)
    es = cm.composite_section(Data(tmp_path), F(ES), "inflation")
    en = cm.composite_section(Data(tmp_path), F(EN), "inflation")
    assert "Puntaje más bajo" in es.panels[0].reading and "Lowest score" in en.panels[0].reading
    assert es.id == en.id == "compuesto-inflacion"
    assert len(es.grids[0].rows) == 3


def test_the_table_shows_what_goes_into_the_indicators_latest_month(tmp_path, themes):
    write_themes(tmp_path)
    # a1 is out a month early: the indicator still ends in October, so the table shows a1's October reading, a3 (two
    # months behind) carries its August reading, and the scores average to the indicator.
    longer = pd.date_range("2012-01-01", "2026-11-01", freq="MS")
    a1 = pd.Series(np.random.default_rng(5).normal(0, 1, len(longer)), index=longer)
    write_series("a1", a1, tmp_path)
    comp = cm.composite(Data(tmp_path), "activity")
    assert comp.index.index[-1] == MONTHS[-1]
    grid = cm.components_grid(F(EN), comp)
    assert [row[2] for row in grid.rows] == ["Oct 2026", "Oct 2026", "Aug 2026"]
    assert grid.title == "The indicator's series in Oct 2026"
    scores = [comp.scores[k][MONTHS[-1]] for k in ("a1", "a2", "a3")]
    assert [row[3] for row in grid.rows] == [F(EN).num(z, 1, signed=True) for z in scores]
    assert np.mean(scores) == pytest.approx(comp.index.iloc[-1])


def test_every_series_has_names_for_tables_and_sentences():
    for c in cm.ACTIVITY + cm.INFLATION:
        assert c.es and c.en and c.es_in and c.en_in and c.sign in (1, -1)
    assert len(cm.ACTIVITY) == 11 and len(cm.INFLATION) == 9
    assert cm.lower_first("Imacec no minero") == "Imacec no minero"
    assert cm.lower_first("IPC sin volátiles") == "IPC sin volátiles"
    assert cm.lower_first("Ventas minoristas") == "ventas minoristas"
