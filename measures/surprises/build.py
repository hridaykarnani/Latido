"""Surprises against the Banco Central's surveys, for the latest month with both numbers.

CPI: INE's monthly change (cpi_var) minus the median of the last financial traders' survey
(EOF, eof_cpi) taken in the same month, which asks about that month.
IMACEC: the 12-month change of the IMACEC (imacec) minus the economists' survey median (EEE,
eee_imacec) of the following month, which asks about the month before it.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

from _common import entry, series  # noqa: E402


def build(root: Path) -> dict:
    out = {}
    actual, survey = series(root, "cpi_var"), series(root, "eof_cpi")
    if not actual.empty and not survey.empty:
        expected = survey.groupby(survey.index.to_period("M")).last()
        months = [m for m in actual.index.to_period("M") if m in expected.index]
        if months:
            m = months[-1]
            out["cpi_surprise"] = entry(m.to_timestamp(), actual[actual.index.to_period("M") == m].iloc[-1] - expected[m])
    index, eee = series(root, "imacec"), series(root, "eee_imacec")
    if not index.empty and not eee.empty:
        monthly = index.set_axis(index.index.to_period("M"))
        yoy = (monthly / monthly.shift(12) - 1) * 100
        about = eee.set_axis(eee.index.to_period("M") - 1)
        months = [m for m in yoy.dropna().index if m in about.index]
        if months:
            m = months[-1]
            out["imacec_surprise"] = entry(m.to_timestamp(), yoy[m] - about[m])
    return out


if __name__ == "__main__":
    import json

    print(json.dumps(build(Path(__file__).resolve().parents[2] / "data"), indent=1))
