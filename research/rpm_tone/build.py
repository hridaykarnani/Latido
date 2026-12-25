"""The tone of the Banco Central's monetary policy statements and minutes, rebuilt from the scored words.

data/bcch/rpm_terms.csv lists, for each meeting (date) and document (statement or minutes), every direction word scored
and its sign (+1 hawkish, -1 dovish). Tone = (hawkish - dovish) / (hawkish + dovish), 0 when a document had no scored
word. Then how the tone lines up with the decisions in data/bcch/rpm.csv: its correlation with the change in the TPM at
the next meeting, and how often its sign matched the direction of the next move. The same for the options each minutes
says were weighed (rpm.csv's options, basis points): their lean, the sign of their average, against the next decision,
a meeting whose options lean neither way counting as a miss. Only statements whose rate is the BDE's TPM in the week
after the meeting count (key tpm), and that check is the benchmark."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "measures"))  # the shared readers

import pandas as pd  # noqa: E402

from _common import benchmark, entry, series  # noqa: E402


def meetings(root: Path) -> pd.DataFrame:
    path = Path(root) / "bcch" / "rpm.csv"
    if not path.exists():
        return pd.DataFrame()
    frame = pd.read_csv(path, dtype={"date": str})
    if "date" not in frame:
        return pd.DataFrame()
    frame["when"] = pd.to_datetime(frame["date"])
    return frame.sort_values("when").reset_index(drop=True)


def tones(root: Path, source: str) -> pd.Series:
    """Each meeting's tone (by date, 'YYYY-MM-DD') for one kind of document, from its scored words."""
    path = Path(root) / "bcch" / "rpm_terms.csv"
    if not path.exists():
        return pd.Series(dtype=float)
    terms = pd.read_csv(path, dtype={"date": str})
    terms = terms[terms["source"] == source]
    hawk = terms[terms["sign"] > 0].groupby("date")["count"].sum()
    dove = terms[terms["sign"] < 0].groupby("date")["count"].sum()
    both = pd.concat({"h": hawk, "d": dove}, axis=1).fillna(0)
    return ((both["h"] - both["d"]) / (both["h"] + both["d"])).round(4)  # as data/bcch/rpm.csv keeps it


def rate_checks(root: Path, frame: pd.DataFrame) -> pd.Series:
    """True for each statement whose rate is the TPM of the first day after the meeting within a week."""
    tpm = series(root, "tpm")
    ok = []
    for _, row in frame.iterrows():
        after = tpm[(tpm.index > row["when"]) & (tpm.index <= row["when"] + pd.Timedelta(days=7))]
        ok.append(len(after) > 0 and abs(after.iloc[0] - row["level"]) < 1e-6)
    return pd.Series(ok, index=frame.index)


def against_decisions(tone: pd.Series, change: pd.Series) -> tuple[float, float]:
    """(correlation with the next meeting's change, % of next moves whose direction the tone's sign matched)."""
    nxt = change.shift(-1)
    both = tone.notna() & nxt.notna()
    moved = both & (nxt != 0)
    share = ((tone[moved] > 0) == (nxt[moved] > 0)).mean() * 100
    return tone[both].corr(nxt[both]), share


def build(root: Path) -> dict:
    frame = meetings(root)
    if frame.empty:
        return {}
    frame = frame[rate_checks(root, frame)].reset_index(drop=True)
    when = frame["when"].iloc[-1]
    change = frame["change_bp"].astype(float)
    statement = frame["date"].map(tones(root, "statement")).fillna(0.0)
    has_minutes = frame["minutes_url"].fillna("").astype(str).str.startswith("http")
    minutes = frame["date"].map(tones(root, "minutes")).where(has_minutes)
    minutes = minutes.where(~(has_minutes & minutes.isna()), 0.0)
    out = {"rpm_tone_latest": entry(when, statement.iloc[-1])}
    corr, share = against_decisions(statement, change)
    out["rpm_tone_corr_next"] = entry(when, corr)
    out["rpm_tone_matched"] = entry(when, share)
    m = minutes.dropna()
    if len(m):
        out["rpm_minutes_tone_latest"] = entry(frame["when"][m.index[-1]], m.iloc[-1])
        if len(m) >= 8:
            out["rpm_minutes_corr_next"] = entry(when, against_decisions(minutes, change)[0])
    if "options" in frame:
        lean = frame["options"].apply(options_lean)
        if lean.notna().sum() >= 8:
            nxt = change.shift(-1)
            both = lean.notna() & nxt.notna()
            moved = both & (nxt != 0)
            calls = moved & (lean != 0)
            right = ((lean[calls] > 0) == (nxt[calls] > 0)).sum()
            out["rpm_options_corr_next"] = entry(when, lean[both].corr(nxt[both]))
            out["rpm_options_matched"] = entry(when, right / moved.sum() * 100)  # a meeting leaning neither way: a miss
    return out


def options_lean(value) -> float:
    """The options a minutes weighed ('0 +25 +50', basis points): +1 when their average is above zero, -1 below, 0 at
    zero, NaN without minutes."""
    if not isinstance(value, str) or not value.strip():
        return float("nan")
    values = [int(x) for x in value.split()]
    mean = sum(values) / len(values)
    return float((mean > 0) - (mean < 0))


def benchmarks(root: Path) -> list:
    frame = meetings(root)
    if frame.empty:
        return []
    when = frame["when"].iloc[-1].strftime("%Y-%m-%d")
    share = rate_checks(root, frame).mean() * 100
    return [benchmark("Tasa de cada comunicado igual a la TPM de la BDE, % de los comunicados",
                      "Each statement's rate equal to the BDE's TPM, % of statements",
                      entry(when, share), entry(when, 100.0), 0.0)]


if __name__ == "__main__":
    import json

    root = Path(__file__).resolve().parents[2] / "data"
    print(json.dumps({"build": build(root), "benchmarks": benchmarks(root)}, indent=1, ensure_ascii=False))
