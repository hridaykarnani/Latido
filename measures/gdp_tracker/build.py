"""GDP tracker: the quarter's GDP carried by the seasonally adjusted IMACEC (imacec_sa), the
Banco Central's monthly GDP proxy.

For the quarter of the latest IMACEC month, the months not yet published are held at the latest
level; the quarter's average against the previous quarter's average gives the growth at an annual
rate ((ratio)^4 - 1) and against the same quarter a year earlier the 12-month change.
Benchmark: for the latest quarter with official seasonally adjusted GDP (gdp_sa), the IMACEC's
quarterly growth at an annual rate against GDP's, within 2 points.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

from _common import benchmark, entry, series  # noqa: E402


def quarterly(root: Path):
    m = series(root, "imacec_sa")
    if len(m) < 15:
        return None, None, None
    m.index = m.index.to_period("M")
    last = m.index[-1]
    q_last = last.asfreq("Q")
    months = pd.period_range(m.index[0], q_last.asfreq("M", how="end"), freq="M")
    filled = m.reindex(months).ffill()
    quarters = filled.groupby(filled.index.asfreq("Q")).mean()
    return quarters, q_last, m


def build(root: Path) -> dict:
    quarters, q_last, _ = quarterly(root)
    if quarters is None:
        return {}
    when = q_last.asfreq("M", how="start").to_timestamp()
    return {"gdp_tracker_qoq": entry(when, ((quarters[q_last] / quarters[q_last - 1]) ** 4 - 1) * 100),
            "gdp_tracker_yoy": entry(when, (quarters[q_last] / quarters[q_last - 4] - 1) * 100)}


def benchmarks(root: Path) -> list:
    quarters, _, m = quarterly(root)
    gdp = series(root, "gdp_sa")
    if quarters is None or gdp.empty:
        return []
    gdp.index = gdp.index.to_period("Q")
    full = m.groupby(m.index.asfreq("Q")).size()
    common = [q for q in gdp.index if q in quarters.index and q - 1 in gdp.index and full.get(q, 0) == 3]
    if not common:
        return []
    q = common[-1]
    when = q.asfreq("M", how="start").to_timestamp()
    ours = ((quarters[q] / quarters[q - 1]) ** 4 - 1) * 100
    official = ((gdp[q] / gdp[q - 1]) ** 4 - 1) * 100
    return [benchmark("Seguimiento con el Imacec frente al PIB desestacionalizado oficial, último trimestre publicado",
                      "IMACEC tracker against official seasonally adjusted GDP, latest published quarter",
                      entry(when, ours), entry(when, official), 2.0)]


if __name__ == "__main__":
    import json

    root = Path(__file__).resolve().parents[2] / "data"
    print(json.dumps({"build": build(root), "benchmarks": benchmarks(root)}, indent=1, ensure_ascii=False))
