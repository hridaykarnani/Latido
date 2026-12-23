"""Shared readers for the measure rebuilds.

Each measures/<name>/build.py rebuilds a house measure from the files the pipeline commits
(data/series/<key>.csv with date and value, data/sp/contributors.csv) using plain pandas,
without the site's code, so the check compares two independent implementations.
"""

from __future__ import annotations

import math
from pathlib import Path

import pandas as pd


def series(root: Path, key: str) -> pd.Series:
    """data/series/<key>.csv as a float series indexed by date (empty if the file is missing)."""
    path = Path(root) / "series" / f"{key}.csv"
    if not path.exists():
        return pd.Series(dtype=float)
    frame = pd.read_csv(path, parse_dates=["date"])
    return pd.to_numeric(frame["value"], errors="coerce").set_axis(frame["date"]).dropna().sort_index()


def contributors(root: Path) -> pd.DataFrame:
    path = Path(root) / "sp" / "contributors.csv"
    if not path.exists():
        return pd.DataFrame()
    return pd.read_csv(path, parse_dates=["month"]).set_index("month").sort_index()


def entry(when, value) -> dict | None:
    if when is None or value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    return {"date": pd.Timestamp(when).strftime("%Y-%m-%d"), "value": float(value)}


def latest(s: pd.Series) -> dict | None:
    s = s.dropna()
    return entry(s.index[-1], s.iloc[-1]) if len(s) else None


def benchmark(label_es: str, label_en: str, ours: dict | None, official: dict | None, tolerance: float) -> dict | None:
    """Our number against a published one for the same date."""
    if ours is None or official is None or ours["date"] != official["date"]:
        return None
    gap = abs(ours["value"] - official["value"])
    return {"label_es": label_es, "label_en": label_en, "date": ours["date"], "ours": ours["value"],
            "official": official["value"], "tolerance": tolerance, "ok": gap <= tolerance}
