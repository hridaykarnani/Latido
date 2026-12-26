"""Surprise indices and policy surprises (Mercados, Sorpresas), rebuilt with plain pandas and numpy from the committed
files.

Data surprises: the CPI's monthly change (cpi_var) less the last traders' survey median of the same month (eof_cpi), and
the IMACEC's 12-month change (imacec) less the economists' survey median of the following month (eee_imacec), which asks
about the month before. Each is divided by the standard deviation of its surprises outside March 2020 to December 2021,
capped at 3 in absolute value, and the index is the average of all of them up to each month with weights 0.5 ** (k / 3),
k months back (a half-life of three months). On the site each index starts with its sixth surprise.

Policy surprises: each meeting's rate (data/bcch/rpm.csv) less the median of the last EOF "Próxima RPM" round
(eof_tpm) taken before the meeting and no more than 21 days before it, in basis points to one decimal."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from _common import entry, series  # noqa: E402

HALF_LIFE = 3.0
CAP = 3.0
MAX_DAYS = 21


def by_month(s: pd.Series) -> pd.Series:
    out = s.groupby(s.index.to_period("M")).last()
    return out


def index_value(surprise: pd.Series) -> tuple[pd.Timestamp, float]:
    surprise = surprise.dropna().sort_index()
    months = surprise.index.to_timestamp()
    calm = surprise[(months < pd.Timestamp("2020-03-01")) | (months > pd.Timestamp("2021-12-01"))]
    z = np.clip(surprise.to_numpy() / calm.std(ddof=1), -CAP, CAP)
    weights = 0.5 ** (np.arange(len(z))[::-1] / HALF_LIFE)
    return months[-1], float((weights * z).sum() / weights.sum())


def build(root: Path) -> dict:
    root = Path(root)
    out = {}
    cpi, eof_cpi = series(root, "cpi_var"), series(root, "eof_cpi")
    if len(cpi) and len(eof_cpi):
        out["surprise_index_cpi"] = entry(*index_value(by_month(cpi) - by_month(eof_cpi)))
    imacec, eee = series(root, "imacec"), series(root, "eee_imacec")
    if len(imacec) and len(eee):
        monthly = imacec.set_axis(imacec.index.to_period("M"))
        yoy = (monthly / monthly.shift(12) - 1) * 100
        about = eee.set_axis(eee.index.to_period("M") - 1)
        out["surprise_index_imacec"] = entry(*index_value(yoy - about))
    path = root / "bcch" / "rpm.csv"
    eof_tpm = series(root, "eof_tpm")
    if path.exists() and len(eof_tpm):
        meetings = pd.read_csv(path, parse_dates=["date"]).sort_values("date")
        rows = []
        for day, level in zip(meetings["date"], pd.to_numeric(meetings["level"], errors="coerce")):
            window = eof_tpm[(eof_tpm.index < day) & (eof_tpm.index >= day - pd.Timedelta(days=MAX_DAYS))]
            if len(window) and not np.isnan(level):
                rows.append((day, round((level - window.iloc[-1]) * 100, 1)))
        if rows:
            last_day = rows[-1][0]
            values = np.array([v for _, v in rows])
            out["surprise_policy_last_bp"] = entry(last_day, rows[-1][1])
            out["surprise_policy_count"] = entry(last_day, float((values != 0).sum()))
            out["surprise_policy_sum_bp"] = entry(last_day, float(values.sum()))
    return {k: v for k, v in out.items() if v is not None}


if __name__ == "__main__":
    import json

    print(json.dumps(build(Path(__file__).resolve().parents[2] / "data"), indent=1, ensure_ascii=False))
