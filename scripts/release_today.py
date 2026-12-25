"""Whether the calendar lists a release today that updates the site, for the release-day pull.

The `bde` workflow's task `release` runs this first: a Claude scheduled task starts that task at 9:15 Santiago time on
weekdays, and the pull goes ahead only when a release that feeds the site's numbers came out today (by its time: 8:30
for the Banco Central's, INE's own for INE's, or with no time listed).

Usage:
  python scripts/release_today.py [--calendar registry/calendar.csv] [--now 2026-12-24T09:15:00-03:00]

Prints "task=pull" or "task=none" (the workflow appends it to $GITHUB_OUTPUT) and, on standard error, what it found.
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from chilelatido.releases import releases_today  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--calendar", default=str(ROOT / "registry" / "calendar.csv"))
    parser.add_argument("--now", default="", help="an ISO time with its offset (default: now)")
    args = parser.parse_args(argv)
    now = datetime.fromisoformat(args.now) if args.now else datetime.now(timezone.utc)
    path = Path(args.calendar)
    calendar = pd.read_csv(path, dtype=str).fillna("") if path.exists() else pd.DataFrame(
        columns=["date", "time", "source", "category", "release", "url"])
    found = releases_today(calendar, now)
    print("task=pull" if len(found) else "task=none")
    if len(found):
        for row in found.itertuples(index=False):
            print(f"{row.time or '(no time)'} {row.source}: {row.release}", file=sys.stderr)
    else:
        print("No release that updates the site today: no pull.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
