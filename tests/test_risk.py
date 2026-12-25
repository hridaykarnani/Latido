"""The risk monitor, the recession signals' record and the tone of the monetary policy statements. Offline, on synthetic
series."""

import pandas as pd

from chilelatido.site.risk import Indicator, Signal, composite, record, score_of, scores, since_on, year_ago
from chilelatido.site.tone import (
    after_holds,
    examples,
    gap_text,
    lean_record,
    options_text,
    persistence,
    quotes,
    vote_text,
    with_lean,
)
from chilelatido.site.tone import record as tone_record


def test_percentiles_are_oriented_so_100_is_riskiest():
    s = pd.Series([1.0, 2.0, 3.0, 4.0], index=pd.date_range("2020-01-01", periods=4, freq="MS"))  # synthetic
    assert score_of(s, 4.0, 1) == 100.0
    assert score_of(s, 1.0, -1) == 100.0  # lower is riskier: the lowest value is the riskiest
    assert score_of(s, 2.0, 1) == 50.0
    assert list(scores(s, 1)) == [25.0, 50.0, 75.0, 100.0]
    assert list(scores(s, -1)) == [100.0, 75.0, 50.0, 25.0]


def test_a_year_earlier_needs_a_reading_near_that_date():
    s = pd.Series(range(8), index=pd.date_range("2024-01-01", periods=8, freq="QS"), dtype=float)  # synthetic
    when, value = year_ago(s)
    assert when == pd.Timestamp("2024-10-01") and value == 3.0


def quarters_on(start: str, flags: list[int]) -> Signal:
    months = pd.date_range(start, periods=3 * len(flags), freq="MS")
    on = pd.Series([bool(f) for f in flags for _ in range(3)], index=months)
    return Signal("x", "x", "x", on, on.astype(float), "", 0)


def test_the_record_counts_warnings_late_turns_and_false_alarms():
    # Synthetic: quarters from 2000Q1. On in 2000Q3 (a peak in 2001Q1 follows: warned), on again in 2004Q1 (no peak:
    # a false alarm), on in 2007Q3 (the peak was 2007Q1: late).
    flags = [0] * 40
    flags[2] = 1
    flags[16] = 1
    flags[30] = 1
    sig = quarters_on("2000-01-01", flags)
    peaks = [pd.Timestamp("2001-01-01"), pd.Timestamp("2007-01-01")]
    r = record(sig, peaks, pd.Timestamp("2010-01-01"))
    assert (r.judged, r.warned, r.late, r.false_alarms) == (2, 1, 1, 1)
    # A turn in the last year is not judged.
    assert record(sig, peaks, pd.Timestamp("2004-07-01")).false_alarms == 0


def test_since_on_finds_the_start_of_the_current_run():
    on = pd.Series([True, False, True, True], index=pd.date_range("2026-01-01", periods=4, freq="MS"))  # synthetic
    assert since_on(on) == pd.Timestamp("2026-03-01")
    assert since_on(on.iloc[:2]) is None


def test_the_average_keeps_every_area_in_the_latest_months():
    months = pd.date_range("2000-01-01", "2026-12-01", freq="MS")
    quarters = pd.date_range("2000-01-01", "2026-04-01", freq="QS")  # the quarterly one ends two quarters earlier
    found = [
        Indicator("m", "hogares", "m", "m", 1, pd.Series(range(len(months)), index=months, dtype=float), "MONTHLY"),
        Indicator("q", "fisco", "q", "q", 1, pd.Series(range(len(quarters)), index=quarters, dtype=float), "QUARTERLY"),
    ]  # synthetic
    overall, areas, _ = composite(found)
    assert overall.index[-1] == pd.Timestamp("2026-12-01")
    assert set(areas) == {"hogares", "fisco"}
    # December 2026 still averages both: the quarterly reading of April 2026 stands for up to six months after.
    assert areas["fisco"].index[-1] == pd.Timestamp("2026-12-01")


def test_tone_agreement_and_votes():
    from chilelatido.site.fmt import ES, F

    dates = pd.date_range("2030-01-01", periods=10, freq="45D")
    frame = pd.DataFrame({"tone": [0.5, 0.6, -0.2, -0.5, -0.6, 0.0, 0.4, 0.7, -0.3, 0.1],
                          "change_bp": [0, 25, 50, 0, -25, -25, 0, 25, 25, 0]}, index=dates)  # synthetic
    fit = tone_record(frame)
    assert (fit.meetings, fit.moves, fit.matched, fit.share) == (10, 6, 6, 100.0)
    assert fit.up_avg == 31.25  # next changes after a hawkish tone: 25, 50, 25, 25 (the last meeting has no next)
    assert fit.down_avg == -12.5  # after a dovish tone: 0, -25, -25, 0 (a tone of exactly 0 is neither)
    # The plain rule repeats the last move's direction: the first move has none before it, and it misses both turns.
    assert persistence(frame) == (3, 5)
    f = F(ES)
    row = {"unanimous": "no", "dissent_bp": 50.0}
    assert vote_text(f, row) == "Dividida, un voto por subir 50 pb"
    assert vote_text(f, {"unanimous": "yes", "dissent_bp": float("nan")}) == "Unánime"
    gaps = pd.DataFrame(index=pd.to_datetime(["2030-01-10", "2030-03-01", "2030-09-01"]))
    assert "1 mar 2030" in gap_text(f, gaps, "es") and "1 sept 2030" in gap_text(f, gaps, "es")


def test_the_reading_quotes_short_phrases_of_each_sign():
    from chilelatido.site.fmt import EN, ES, F

    when = pd.Timestamp("2031-03-26")
    phrases = pd.DataFrame({  # synthetic
        "date": [when] * 6 + [pd.Timestamp("2031-01-28")],
        "source": ["statement"] * 5 + ["minutes", "statement"],
        "sign": [1, 1, -1, 1, 1, -1, -1],
        "phrase": ["La inflación ha aumentado", "la mayor inflación, en un contexto", "la debilidad del consumo",
                   "la inflación ha aumentado", "las presiones inflacionarias siguen elevadas", "la menor actividad",
                   "otra reunión"],
    })
    hawkish, dovish = examples(phrases, when)
    # Within one clause first, no repeats, two at most, only this statement's.
    assert hawkish == ["La inflación ha aumentado", "las presiones inflacionarias siguen elevadas"]
    assert dovish == ["la debilidad del consumo"]
    assert quotes(F(ES), hawkish) == "«la inflación ha aumentado» y «las presiones inflacionarias siguen elevadas»"
    assert quotes(F(EN), dovish) == "“la debilidad del consumo”"
    assert examples(None, when) == ([], [])


def test_options_read_as_a_sentence_in_both_languages():
    from chilelatido.site.fmt import EN, ES, F

    assert options_text(F(ES), [0, 25, 50]) == "Mantener o subir 25 o 50 pb"
    assert options_text(F(EN), [-100, -75]) == "Cut 75 or 100 bp"
    assert options_text(F(ES), [0]) == "Mantener"
    assert options_text(F(ES), [75, 100, 125, 150]) == "Subir 75, 100, 125 o 150 pb"
    assert options_text(F(ES), None) == "–"


def test_what_came_after_holds_by_the_options_weighed():
    dates = pd.date_range("2031-01-15", periods=6, freq="45D")  # synthetic meetings
    frame = pd.DataFrame({"change_bp": [0, 25, 0, 0, -25, 0], "options": ["0 +25", "0 +25", "0", "-25 0", "-25", "0"]},
                         index=dates)
    rows = {kind: rest for kind, *rest in after_holds(frame)}
    assert rows["up"] == [1, 1, 0, 0]  # one hold with a rise on the table, then a rise
    assert rows["down"] == [1, 0, 0, 1]
    assert rows["none"] == [1, 0, 1, 0]  # the last hold has no next meeting
    lean = lean_record(with_lean(pd.concat([frame] * 2).set_axis(pd.date_range("2031-01-15", periods=12, freq="45D"))))
    assert lean.moves == 4 and lean.matched == 4 and lean.silent == 0
