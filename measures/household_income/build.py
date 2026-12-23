"""Households' real disposable income: the Banco Central's nominal gross disposable income of households and NPISHs
(hh_disposable_income, quarterly flow) divided quarter by quarter by the private consumption deflator
(consumption_deflator, original series), summed over the last four quarters and compared with the four before, in
percent, at the latest quarter both series have.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from _common import latest, series  # noqa: E402


def build(root: Path) -> dict:
    income, deflator = series(root, "hh_disposable_income"), series(root, "consumption_deflator")
    real = (income / deflator).dropna()
    if len(real) < 8:
        return {}
    four = real.asfreq("QS").rolling(4).sum()
    value = latest((four / four.shift(4) - 1) * 100)
    return {"household_real_income_4q": value} if value is not None else {}


if __name__ == "__main__":
    import json

    print(json.dumps(build(Path(__file__).resolve().parents[2] / "data"), indent=1))
