"""Offline tests for the surprise indices and policy surprises (Mercados, Sorpresas). Every series and meeting below is
synthetic, made up for the tests."""

import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from chilelatido.site.data import Data
from chilelatido.site.fmt import EN, ES, F
from chilelatido.tidy import write_series

ROOT = Path(__file__).resolve().parents[1]
TODAY = pd.Timestamp("2026-12-26")


def write_inputs(root: Path) -> None:
    rng = np.random.default_rng(11)
    months = pd.date_range("2010-01-01", "2026-11-01", freq="MS")
    expected = pd.Series(0.3 + 0.1 * np.sin(np.arange(len(months)) / 5.0), index=months).round(1)
    actual = (expected + rng.normal(0, 0.2, len(months))).round(1)
    write_series("cpi_var", actual, root / "series")
    # Two EOF rounds a month: only the last one of the month counts, so the first is set far off.
    rounds = []
    for when, value in expected.items():
        rounds.append((when + pd.Timedelta(days=9), value + 5.0))
        rounds.append((when + pd.Timedelta(days=22), value))
    write_series("eof_cpi", pd.Series(dict(rounds)), root / "series")
    imacec_months = pd.date_range("1999-01-01", "2026-10-01", freq="MS")
    level = 100 * np.exp(np.cumsum(0.003 + rng.normal(0, 0.006, len(imacec_months))))
    write_series("imacec", pd.Series(level, index=imacec_months), root / "series")
    yoy = pd.Series(level, index=imacec_months).pct_change(12) * 100
    survey = (yoy.dropna() + rng.normal(0, 1.0, len(yoy.dropna()))).round(1)
    survey.index = survey.index + pd.DateOffset(months=1)  # the survey of month m asks about m-1
    write_series("eee_imacec", survey, root / "series")
    # Policy: an EOF round five days before each meeting, one meeting with none in the three weeks before, and a
    # stretch of more than 80 days with no meeting listed.
    meetings = [("2024-01-30", 7.25), ("2024-03-12", 6.75), ("2024-04-30", 6.5), ("2024-09-03", 5.75),
                ("2024-10-17", 5.5), ("2024-12-17", 5.0), ("2025-01-28", 5.0)]
    eof = {"2024-01-25": 7.25, "2024-03-07": 7.0, "2024-04-02": 6.5, "2024-08-29": 5.75, "2024-10-12": 5.5,
           "2024-12-12": 5.125, "2025-01-23": 5.0}
    write_series("eof_tpm", pd.Series({pd.Timestamp(k): v for k, v in eof.items()}), root / "series")
    (root / "bcch").mkdir(parents=True, exist_ok=True)
    pd.DataFrame([{"date": d, "action": "", "change_bp": 0, "level": lv} for d, lv in meetings]).to_csv(
        root / "bcch" / "rpm.csv", index=False)
    days = pd.bdate_range("2024-01-02", "2025-02-28")
    swap = pd.Series(7.0, index=days)
    write_series("spc_90d", swap, root / "series")


def test_indices_standardize_cap_and_decay(tmp_path):
    from chilelatido.site.surprise_index import CAP, HALF_LIFE, surprises

    write_inputs(tmp_path)
    s = surprises(Data(tmp_path / "series"))
    cpi = s.cpi
    # The last round of each month counts, not the first (set 5 points away).
    assert (cpi["expected"] < 2).all()
    z = s.frame["z_cpi"].dropna()
    calm = cpi["surprise"][(cpi.index < "2020-03-01") | (cpi.index > "2021-12-01")]
    assert z.iloc[-1] == pytest.approx(np.clip(cpi["surprise"].iloc[-1] / calm.std(), -CAP, CAP))
    weights = 0.5 ** (np.arange(len(z))[::-1] / HALF_LIFE)
    assert s.frame["cpi"].dropna().iloc[-1] == pytest.approx((weights * z.to_numpy()).sum() / weights.sum())
    # The index starts with the sixth surprise.
    assert s.frame["cpi"].first_valid_index() == z.index[5]
    from chilelatido.site.surprise_index import standardized

    # A surprise in the COVID months is left out of the standard deviation and capped.
    months = pd.date_range("2018-01-01", "2020-06-01", freq="MS")
    small = pd.Series([0.1 if i % 2 else -0.1 for i in range(len(months))], index=months)
    small[pd.Timestamp("2020-05-01")] = 5.0
    out = standardized(small)
    assert out[pd.Timestamp("2020-05-01")] == CAP
    assert out[pd.Timestamp("2019-01-01")] == pytest.approx(-0.1 / small[small.index < "2020-03-01"].std())


def test_policy_surprises_use_the_last_eof_within_three_weeks(tmp_path):
    from chilelatido.site.surprise_index import surprises

    write_inputs(tmp_path)
    policy = surprises(Data(tmp_path / "series")).policy
    frame = policy.frame
    # 2024-04-30: the only round before it (April 2) is 28 days old, so the meeting is left out and named.
    assert policy.skipped == [pd.Timestamp("2024-04-30")]
    assert pd.Timestamp("2024-04-30") not in frame.index
    assert frame.loc["2024-03-12", "surprise_bp"] == -25 and frame.loc["2024-03-12", "survey"] == pd.Timestamp("2024-03-07")
    assert frame.loc["2024-12-17", "surprise_bp"] == pytest.approx(-12.5)
    assert (frame.drop([pd.Timestamp("2024-03-12"), pd.Timestamp("2024-12-17")])["surprise_bp"] == 0).all()
    assert policy.gaps == [(pd.Timestamp("2024-04-30"), pd.Timestamp("2024-09-03"))]


def test_readings_in_both_languages(tmp_path):
    from chilelatido.site.surprise_index import data_reading, policy_note, policy_reading, surprises

    write_inputs(tmp_path)
    d = Data(tmp_path / "series")
    s = surprises(d)
    es, en = F(ES, today=TODAY), F(EN, today=TODAY)
    assert "EOF" in data_reading(es, s) and "EEE" in data_reading(en, s)
    text = policy_reading(es, s.policy)
    assert "28 ene 2025" in text and "lo que esperaba la mediana" in text
    assert "La vez anterior en que la decisión difirió de la EOF fue el 17 dic 2024 (−12,5 pb)" in text
    assert "difirió de su mediana en 2: 0 con una TPM más alta que la esperada y 2 con una más baja" in text
    assert "The last time before that a decision differed from the EOF was Dec 17, 2024 (−12.5 bp)" in policy_reading(en, s.policy)
    note = policy_note(es, d, s.policy)
    assert "30 abr 2024" in note and "sin una EOF" in note and ";" not in note
    # The median between two moves is named in the note (the table of meetings is gone, December 26, 2026).
    assert "The median can fall between two moves, as it did on Dec 17, 2024" in policy_note(en, d, s.policy)
    assert "−12,5 pb)." in note


def test_swap_reaction_needs_enough_meetings(tmp_path):
    from chilelatido.site.surprise_index import surprises, swap_reaction

    write_inputs(tmp_path)
    d = Data(tmp_path / "series")
    # Six meetings are too few to report a correlation.
    assert swap_reaction(d, surprises(d).policy.frame) is None


def test_site_and_rebuild_agree(tmp_path):
    from chilelatido.site.surprise_index import surprise_measures

    write_inputs(tmp_path)
    site = surprise_measures(Data(tmp_path / "series"))
    spec = importlib.util.spec_from_file_location("surprise_build", ROOT / "measures" / "surprise_index" / "build.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    rebuilt = module.build(tmp_path)
    assert set(site) == set(rebuilt) == {"surprise_index_cpi", "surprise_index_imacec", "surprise_policy_last_bp",
                                         "surprise_policy_count", "surprise_policy_sum_bp"}
    for key, value in site.items():
        assert rebuilt[key]["date"] == value["date"]
        assert rebuilt[key]["value"] == pytest.approx(value["value"], abs=1e-9)
