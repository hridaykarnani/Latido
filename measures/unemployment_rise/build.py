"""The rise in unemployment from its low (in the spirit of the Sahm rule): INE's seasonally adjusted
unemployment rate (unemployment, moving quarters) minus its lowest value in the previous 12 months, in
percentage points, at the latest month.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from _common import latest, series  # noqa: E402


def build(root: Path) -> dict:
    rate = series(root, "unemployment")
    if len(rate) < 13:
        return {}
    rate = rate.asfreq("MS")
    low = rate.rolling(12, min_periods=12).min().shift(1)
    value = latest(rate - low)
    return {"unemployment_rise_from_low": value} if value is not None else {}


if __name__ == "__main__":
    import json

    print(json.dumps(build(Path(__file__).resolve().parents[2] / "data"), indent=1))
