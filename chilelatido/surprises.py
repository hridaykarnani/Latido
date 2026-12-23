"""Surprises: first numbers against the Banco Central's own survey medians.

CPI: the financial traders' survey (EOF) asks for the CPI change of the month it is taken
in ("mes actual"); the CPI for month m comes out early in month m+1. The surprise for m is
the actual monthly change minus the median of the last EOF round taken in month m.

IMACEC: the economists' survey (EEE) of month m asks for the IMACEC of month m-1 ("un mes
atrás"), which comes out at the start of month m+1. The surprise for m-1 is the actual
12-month change minus that median.

The actual values come from the current data, which for IMACEC include revisions; the
archive keeps first prints from December 2026 on, so the measure can switch to them.
"""

from __future__ import annotations

import pandas as pd


def cpi_surprises(actual_mom: pd.Series, eof_current_month: pd.Series) -> pd.DataFrame:
    """One row per CPI month: actual, expected (last EOF round in that month), surprise, survey date."""
    eof = eof_current_month.dropna()
    rounds = eof.groupby(eof.index.to_period("M"))
    expected = rounds.last()
    survey_day = pd.Series(eof.index, index=eof.index).groupby(eof.index.to_period("M")).last()
    actual = actual_mom.dropna().copy()
    actual.index = actual.index.to_period("M")
    out = pd.DataFrame({"actual": actual, "expected": expected, "survey": survey_day}).dropna()
    out["surprise"] = out["actual"] - out["expected"]
    out.index = out.index.to_timestamp()
    out.index.name = "month"
    return out


def imacec_surprises(actual_index: pd.Series, eee_one_month_back: pd.Series) -> pd.DataFrame:
    """One row per IMACEC month: actual 12-month change, EEE median, surprise."""
    index = actual_index.dropna()
    yoy = (index / index.shift(12) - 1) * 100
    yoy.index = yoy.index.to_period("M")
    eee = eee_one_month_back.dropna().copy()
    eee.index = eee.index.to_period("M") - 1  # the survey of month m is about m-1
    out = pd.DataFrame({"actual": yoy, "expected": eee}).dropna()
    out["surprise"] = out["actual"] - out["expected"]
    out.index = out.index.to_timestamp()
    out.index.name = "month"
    return out
