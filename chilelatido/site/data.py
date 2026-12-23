"""Data access for the site: tidy series, their frequencies, INE outputs, the calendar and release dates."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from chilelatido.calendar import COLUMNS, read_calendar
from chilelatido.releases import Releases
from chilelatido.site.fmt import DASH, F
from chilelatido.tidy import read_meta, read_series

ROOT = Path(__file__).resolve().parents[2]


class Data:
    """Reads tidy series and their frequencies; caches each file once."""

    def __init__(self, root: str | Path, calendar_path: str | Path | None = None):
        self.root = Path(root)
        self.meta = read_meta(self.root)
        self.calendar = read_calendar(calendar_path) if calendar_path else pd.DataFrame(columns=COLUMNS)
        self.releases = Releases(self.calendar, self.meta)
        self._cache: dict[str, pd.Series | None] = {}

    def __call__(self, key: str) -> pd.Series | None:
        if key not in self._cache:
            series = read_series(key, self.root)
            self._cache[key] = series if series is not None and len(series) else None
        return self._cache[key]

    def freq(self, key: str) -> str:
        return self.meta.loc[key, "frequency"] if key in self.meta.index else ""

    def as_of(self) -> str:
        if self.meta.empty or "changed_at" not in self.meta:
            return ""
        stamps = [s for s in self.meta["changed_at"] if s]
        return max(stamps) if stamps else ""

    def ine(self, name: str) -> pd.DataFrame | None:
        """A CSV from data/ine/ (beside data/series/), or None."""
        path = self.root.parent / "ine" / f"{name}.csv"
        return pd.read_csv(path) if path.exists() else None

    def ipsa_daily(self) -> pd.Series | None:
        """The IPSA's daily closes (data/licensed/ipsa_daily.csv, read from Yahoo Finance and not committed), or None."""
        if "_ipsa_daily" not in self._cache:
            from chilelatido.markets import read_closes

            self._cache["_ipsa_daily"] = read_closes(self.root.parent / "licensed" / "ipsa_daily.csv")
        return self._cache["_ipsa_daily"]

    def sp(self) -> pd.DataFrame | None:
        """Formal jobs (data/sp/contributors.csv): total and by contract type, indexed by month."""
        path = self.root.parent / "sp" / "contributors.csv"
        if not path.exists():
            return None
        frame = pd.read_csv(path, parse_dates=["month"]).set_index("month").sort_index()
        return frame if not frame.empty else None

    def sp_seen(self, f: F, when) -> str:
        """When the latest SP month first appeared in a pull (Santiago date), or a dash."""
        import json

        path = self.root.parent / "sp" / "source.json"
        if when is None or not path.exists():
            return DASH
        state = json.loads(path.read_text())
        if state.get("last_month") != pd.Timestamp(when).strftime("%Y-%m") or not state.get("last_month_seen_at"):
            return DASH
        stamp = pd.Timestamp(state["last_month_seen_at"])
        stamp = stamp.tz_localize("UTC") if stamp.tzinfo is None else stamp
        return f.short_day(stamp.tz_convert("America/Santiago").date())

    def released(self, f: F, key: str, when) -> str:
        """When the figure for ``when`` was released: a date, 'daily', or a dash."""
        if when is None:
            return DASH
        day, how = self.releases.lookup(key, pd.Timestamp(when), self.freq(key) or "MONTHLY")
        if how == "daily":
            return f.t("a diario", "daily")
        return f.short_day(day) if day is not None else DASH
