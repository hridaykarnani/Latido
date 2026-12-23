"""Formal jobs: contributors to the unemployment insurance (Superintendencia de Pensiones,
data/sp/contributors.csv), 12-month change of the total, in percent."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

from _common import contributors, entry  # noqa: E402


def build(root: Path) -> dict:
    frame = contributors(root)
    if frame.empty or "total" not in frame:
        return {}
    total = frame["total"].dropna()
    if total.empty:
        return {}
    t = total.index[-1]
    before = total.get(t - pd.DateOffset(months=12))
    if before is None:
        return {}
    return {"formal_jobs_yoy": entry(t, (total.loc[t] / before - 1) * 100)}


if __name__ == "__main__":
    import json

    print(json.dumps(build(Path(__file__).resolve().parents[2] / "data"), indent=1))
