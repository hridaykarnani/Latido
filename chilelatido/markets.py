"""The IPSA's daily closes: the file they live in and the helpers around it.

The Banco Central publishes the IPSA in its statistical database only as a monthly average. The daily closes come from
the index's owner, the Santiago exchange, which prints each day's official close in its daily bulletin
(chilelatido.bolsa; scripts/pull_ipsa.py reads them). Index data are licensed (MSCI calculates the IPSA since
September 1, 2026; S&P Dow Jones Indices did before), so, like Econvitals with the S&P 500, Latido shows the closes on
the site and does not commit or publish the file: it lives in data/licensed/ (gitignored) and, in GitHub Actions, in
the site workflow's cache.

Earlier sources, given up: Yahoo Finance answers HTTP 429 to GitHub's runners, and making the request look like a
browser to get past that was blocked by a safety check; findic.cl republished the exchange's closes without naming its
source after August 31, 2026.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

SOURCE = "Bolsa de Santiago"


def largest_moves(series: pd.Series, n: int = 5) -> pd.Series:
    """The ``n`` largest day-to-day changes in percent, to spot a change of base or a broken value."""
    moves = (series / series.shift(1) - 1).dropna() * 100
    return moves.reindex(moves.abs().sort_values(ascending=False).index[:n])


def read_closes(path: str | Path, column: str = "close") -> pd.Series | None:
    path = Path(path)
    if not path.exists():
        return None
    frame = pd.read_csv(path, parse_dates=["date"])
    if column not in frame:
        return None
    series = pd.to_numeric(frame[column], errors="coerce").set_axis(frame["date"]).dropna().sort_index()
    return series if len(series) else None


def read_meta(path: str | Path) -> dict:
    """The JSON written beside a closes file by write_closes, or {}."""
    meta = Path(path).with_suffix(".json")
    try:
        return json.loads(meta.read_text(encoding="utf-8")) if meta.exists() else {}
    except ValueError:
        return {}


def merge_closes(old: pd.Series | None, new: pd.Series) -> pd.Series:
    """New closes win on the days both have; days only the old file has are kept."""
    if old is None or old.empty:
        return new
    merged = pd.concat([old[~old.index.isin(new.index)], new]).sort_index()
    merged.index.name = "date"
    return merged


def write_closes(series: pd.Series, path: str | Path, meta: dict, changes: pd.Series | None = None,
                 printed: pd.Series | None = None) -> None:
    """The closes with a JSON beside them; when given, the closes as the source printed them (before corrections) and
    each day's change as it printed it, in percent."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    frame = series.rename("close").rename_axis("date").to_frame()
    if printed is not None:
        frame["printed"] = printed.reindex(frame.index)
    if changes is not None:
        frame["change"] = changes.reindex(frame.index)
    frame.to_csv(path, date_format="%Y-%m-%d")
    path.with_suffix(".json").write_text(json.dumps(meta, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
