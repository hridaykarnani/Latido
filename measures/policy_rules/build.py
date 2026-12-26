"""Policy rules: the TPM against Taylor-type rules, rebuilt with plain pandas and numpy from the committed files,
with its own Hodrick-Prescott filter (a dense solve of (I + lambda D'D) tau = y, D the second-difference matrix).

Rule: neutral + 1.5 (inflation - 3) + b gap, b = 0.5 (Taylor 1993) or 1 (Taylor 1999). Neutral: the midpoint of the
Banco Central's range in force each month (registry/neutral_rate.csv), from its first row. Inflation: the EEE's
expected inflation 11 months ahead (the month's survey, the last value of each month) or the CPI excluding volatile
items over 12 months (cpi_core_sv_yoy). Gap: 100 log of the seasonally adjusted non-mining IMACEC less 100 log of its
HP trend (lambda 129,600), each month's filter run on the data up to that month. The latest month is the survey's;
core inflation and the gap carry their last value up to two months into it."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from _common import entry, series  # noqa: E402

LAMBDA = 129_600.0
REGISTRY = Path(__file__).resolve().parents[2] / "registry" / "neutral_rate.csv"


def hp_trend(y: np.ndarray, lamb: float = LAMBDA) -> np.ndarray:
    n = len(y)
    second = np.zeros((n - 2, n))
    for i in range(n - 2):
        second[i, i:i + 3] = (1.0, -2.0, 1.0)
    return np.linalg.solve(np.eye(n) + lamb * second.T @ second, y)


def month_start(s: pd.Series) -> pd.Series:
    return s.set_axis(s.index.to_period("M").to_timestamp())


def last_of_month(s: pd.Series) -> pd.Series:
    out = s.groupby(s.index.to_period("M")).last()
    return out.set_axis(out.index.to_timestamp())


def build(root: Path, neutral_path: Path = REGISTRY) -> dict:
    root = Path(root)
    if not Path(neutral_path).exists():
        return {}
    neutral = pd.read_csv(neutral_path, parse_dates=["from"]).sort_values("from").set_index("from")["point"]
    tpm, expected = series(root, "tpm"), series(root, "eee_infl_11m")
    core, level = series(root, "cpi_core_sv_yoy"), series(root, "imacec_nonmining_sa")
    if min(len(tpm), len(expected), len(core), len(level)) == 0:
        return {}
    first = neutral.index[0]
    log_level = 100 * np.log(month_start(level).sort_index())
    gap = {}
    for i, when in enumerate(log_level.index):
        if when >= first:
            y = log_level.iloc[: i + 1].to_numpy()
            gap[when] = y[-1] - hp_trend(y)[-1]
    gap = pd.Series(gap)
    expected = last_of_month(expected)
    core = month_start(core)
    latest = expected.index.max()
    months = pd.date_range(first, latest, freq="MS")

    def carry(s: pd.Series) -> pd.Series:
        out = s.reindex(months)
        last = s.index.max()
        tail = (months > last) & (months <= last + pd.DateOffset(months=2))
        out[tail] = s[last]
        return out

    frame = pd.DataFrame({"tpm": last_of_month(tpm).reindex(months),
                          "neutral": neutral.reindex(neutral.index.union(months)).ffill().reindex(months),
                          "expected": expected.reindex(months), "core": carry(core), "gap": carry(gap)})
    for name, b in (("taylor", 0.5), ("balanced", 1.0)):
        for measure in ("expected", "core"):
            frame[f"{name}_{measure}"] = frame["neutral"] + 1.5 * (frame[measure] - 3) + b * frame["gap"]
    row = frame.loc[latest]
    out = {"rules_gap": entry(latest, row["gap"]), "rules_neutral": entry(latest, row["neutral"])}
    for name in ("taylor", "balanced"):
        for measure in ("expected", "core"):
            out[f"rules_{name}_{measure}"] = entry(latest, row[f"{name}_{measure}"])
    for when in ("2021-10-01", "2023-06-01"):
        stamp = pd.Timestamp(when)
        if stamp in frame.index:
            out[f"rules_taylor_expected_{when[:7].replace('-', '_')}"] = entry(stamp, frame.loc[stamp, "taylor_expected"])
    return {k: v for k, v in out.items() if v is not None}


if __name__ == "__main__":
    import json

    data = Path(__file__).resolve().parents[2] / "data"
    print(json.dumps({"build": build(data)}, indent=1, ensure_ascii=False))
