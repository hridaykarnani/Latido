"""The tone of the Banco Central's monetary policy statements, rebuilt from the scored words.

data/bcch/rpm_terms.csv lists, for each meeting (month), every direction word scored and its sign (+1 hawkish, -1
dovish). Tone = (hawkish - dovish) / (hawkish + dovish), 0 when nothing was scored. Then how the tone lines up with the
decisions in data/bcch/rpm.csv: its correlation with the change in the TPM at the next meeting, and how often its sign
matched the direction of the next move. Benchmark: each statement's rate against the BDE's TPM in the week after the
meeting (key tpm)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

from _common import benchmark, entry, series  # noqa: E402


def meetings(root: Path) -> pd.DataFrame:
    path = Path(root) / "bcch" / "rpm.csv"
    if not path.exists():
        return pd.DataFrame()
    return pd.read_csv(path, parse_dates=["date"]).sort_values("date").reset_index(drop=True)


def tones(root: Path) -> pd.Series:
    """The tone of each meeting (by month, 'YYYY-MM') from its scored words."""
    path = Path(root) / "bcch" / "rpm_terms.csv"
    if not path.exists():
        return pd.Series(dtype=float)
    terms = pd.read_csv(path)
    hawk = terms[terms["sign"] > 0].groupby("month")["count"].sum()
    dove = terms[terms["sign"] < 0].groupby("month")["count"].sum()
    both = pd.concat({"h": hawk, "d": dove}, axis=1).fillna(0)
    return (both["h"] - both["d"]) / (both["h"] + both["d"])


def rate_checks(root: Path, frame: pd.DataFrame) -> pd.Series:
    """True for each statement whose rate is the TPM of the first day after the meeting within a week."""
    tpm = series(root, "tpm")
    ok = []
    for _, row in frame.iterrows():
        after = tpm[(tpm.index > row["date"]) & (tpm.index <= row["date"] + pd.Timedelta(days=7))]
        ok.append(len(after) > 0 and abs(after.iloc[0] - row["level"]) < 1e-6)
    return pd.Series(ok, index=frame.index)


def build(root: Path) -> dict:
    frame = meetings(root)
    if frame.empty:
        return {}
    frame = frame[rate_checks(root, frame)].reset_index(drop=True)
    tone = frame["month"].map(tones(root)).fillna(0.0)
    when = frame["date"].iloc[-1]
    out = {"rpm_tone_latest": entry(when, round(tone.iloc[-1], 4))}
    nxt = frame["change_bp"].shift(-1)
    out["rpm_tone_corr_next"] = entry(when, tone.corr(nxt))
    moved = pd.DataFrame({"tone": tone, "next": nxt}).dropna()
    moved = moved[moved["next"] != 0]
    out["rpm_tone_matched"] = entry(when, ((moved["tone"] > 0) == (moved["next"] > 0)).mean() * 100)
    return out


def benchmarks(root: Path) -> list:
    frame = meetings(root)
    if frame.empty:
        return []
    when = frame["date"].iloc[-1]
    share = rate_checks(root, frame).mean() * 100
    return [benchmark("Tasa de cada comunicado igual a la TPM de la BDE, % de los comunicados",
                      "Each statement's rate equal to the BDE's TPM, % of statements",
                      entry(when, share), entry(when, 100.0), 0.0)]


if __name__ == "__main__":
    import json

    root = Path(__file__).resolve().parents[2] / "data"
    print(json.dumps({"build": build(root), "benchmarks": benchmarks(root)}, indent=1, ensure_ascii=False))
