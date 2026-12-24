"""Tidy series files: one CSV per registry key, the data behind the site.

Layout: data/series/<key>.csv with columns date (YYYY-MM-DD) and value, sorted by date,
missing observations dropped; data/series/_meta.csv describes each file (code, titles,
dates, the digest of the raw response it came from and when the data last changed), and
data/series/_checked.json says when a full pull last checked them, changed or not.
"""

from __future__ import annotations

import csv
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


CHECKED_FILE = "_checked.json"


def write_checked(when: str, checked: int, changed: int, failed: int, root: str | Path = DEFAULT_ROOT) -> Path:
    """When a full pull last checked the registry (data/series/_checked.json), with how many series it checked,
    how many had changed and how many failed. The site's dateline uses it, so a morning with no new figures still
    reads as checked that day."""
    import json

    path = Path(root) / CHECKED_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {"checked_at": when, "checked": checked, "changed": changed, "failed": failed}
    path.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    return path


ARRIVALS_FILE = "_arrivals.csv"
ARRIVAL_COLUMNS = ["key", "period", "seen_at", "not_seen_at"]


def append_arrivals(rows: list[dict], root: str | Path = DEFAULT_ROOT) -> Path | None:
    """Log new observations as they reach the BDE (data/series/_arrivals.csv, appended, never rewritten): the series,
    the observation's date, the pull that first saw it and the last full check before it, which had not. Joined with
    the release calendar, it says how long each release takes to reach the BDE (chilelatido.releases.arrival_lags)."""
    if not rows:
        return None
    path = Path(root) / ARRIVALS_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=ARRIVAL_COLUMNS)
        if new:
            writer.writeheader()
        for row in rows:
            writer.writerow({c: row.get(c, "") for c in ARRIVAL_COLUMNS})
    return path


def read_arrivals(root: str | Path = DEFAULT_ROOT) -> pd.DataFrame:
    path = Path(root) / ARRIVALS_FILE
    if not path.exists():
        return pd.DataFrame(columns=ARRIVAL_COLUMNS)
    return pd.read_csv(path, dtype=str).fillna("")


def read_checked(root: str | Path = DEFAULT_ROOT) -> str:
    """The time of the last full check (ISO, UTC), or "" when there is none."""
    import json

    path = Path(root) / CHECKED_FILE
    try:
        return str(json.loads(path.read_text(encoding="utf-8")).get("checked_at", "")) if path.exists() else ""
    except (ValueError, AttributeError):
        return ""
