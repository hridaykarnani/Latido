"""Tidy series files: one CSV per registry key, the data behind the site.

Layout: data/series/<key>.csv with columns date (YYYY-MM-DD) and value, sorted by date,
missing observations dropped; data/series/_meta.csv describes each file (code, titles,
dates, the digest of the raw response it came from and when the data last changed).
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

DEFAULT_ROOT = Path("data") / "series"
META_FILE = "_meta.csv"
META_COLUMNS = [
    "key",
    "code",
    "frequency",
    "title_es",
    "title_en",
    "first_date",
    "last_date",
    "n_obs",
    "raw_sha256",
    "changed_at",
    "last_seen",
]


def series_path(key: str, root: str | Path = DEFAULT_ROOT) -> Path:
    return Path(root) / f"{key}.csv"


def read_series(key: str, root: str | Path = DEFAULT_ROOT) -> pd.Series | None:
    """The stored series for ``key`` (float values on a DatetimeIndex), or None if absent."""
    path = series_path(key, root)
    if not path.exists():
        return None
    frame = pd.read_csv(path, parse_dates=["date"])
    return pd.Series(
        frame["value"].astype("float64").to_numpy(),
        index=pd.DatetimeIndex(frame["date"], name="date"),
        name=key,
    )


def write_series(key: str, series: pd.Series, root: str | Path = DEFAULT_ROOT) -> Path:
    path = series_path(key, root)
    path.parent.mkdir(parents=True, exist_ok=True)
    clean = series.dropna().sort_index()
    clean = clean[~clean.index.duplicated(keep="last")]
    frame = pd.DataFrame({"date": clean.index.strftime("%Y-%m-%d"), "value": clean.to_numpy()})
    frame.to_csv(path, index=False)
    return path


def read_meta(root: str | Path = DEFAULT_ROOT) -> pd.DataFrame:
    path = Path(root) / META_FILE
    if not path.exists():
        return pd.DataFrame(columns=META_COLUMNS).set_index("key")
    return pd.read_csv(path, dtype=str).fillna("").set_index("key")


def write_meta(meta: pd.DataFrame, root: str | Path = DEFAULT_ROOT) -> Path:
    path = Path(root) / META_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    out = meta.reset_index().reindex(columns=META_COLUMNS).fillna("").sort_values("key")
    out.to_csv(path, index=False)
    return path
