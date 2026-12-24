"""How long each release took to reach the Banco Central's database (BDE), from the pulls' log of arrivals.

Every full pull logs the series whose latest observation moved forward (`data/series/_arrivals.csv`: the pull that
first saw it and the last check before, which had not). Joined with the release calendar, that brackets each
release's delay: at least the hours to the last check without it, at most the hours to the pull with it. INE's figures
reach the BDE after INE publishes them, which is what decides whether to read some of them from INE directly.

Usage:
  python scripts/release_lags.py [--days 60] [--markdown]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from chilelatido.releases import arrival_lags  # noqa: E402
from chilelatido.tidy import read_arrivals, read_meta  # noqa: E402


def lag_table(series_root: Path, calendar_path: Path, days: int, today: pd.Timestamp | None = None) -> pd.DataFrame:
    arrivals = read_arrivals(series_root)
    calendar = pd.read_csv(calendar_path, dtype=str).fillna("") if calendar_path.exists() else pd.DataFrame(
        columns=["date", "time", "source", "category", "release", "url"])
    meta = read_meta(series_root)
    frequencies = meta["frequency"].to_dict() if "frequency" in meta.columns else {}
    table = arrival_lags(arrivals, calendar, frequencies)
    if table.empty:
        return table
    today = today or pd.Timestamp.now(tz="America/Santiago")
    return table[table["released"] >= today - pd.Timedelta(days=days)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--days", type=int, default=60)
    parser.add_argument("--markdown", action="store_true", help="a Markdown table, for the job summary")
    args = parser.parse_args(argv)
    table = lag_table(ROOT / "data" / "series", ROOT / "registry" / "calendar.csv", args.days)
    if table.empty:
        print("No release has reached the BDE since the log began.")
        return 0
    stamp = lambda t: t.strftime("%Y-%m-%d %H:%M") if t is not None and not pd.isna(t) else "–"  # noqa: E731
    if args.markdown:
        print("| Release | Published | Last check without it | First pull with it | Lag, hours |")
        print("|---|---|---|---|---|")
    for row in table.itertuples(index=False):
        lag = f"{row.hours_min:g} to {row.hours_max:g}"
        cells = [row.release, stamp(row.released), stamp(row.not_seen_at), stamp(row.seen_at), lag]
        print(("| " + " | ".join(cells) + " |") if args.markdown else "  ".join(cells))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
