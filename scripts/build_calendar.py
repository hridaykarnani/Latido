"""Update registry/calendar.csv from the BCCh statistical calendar and INE's agenda.

Usage:  python scripts/build_calendar.py [--years 2026,2027]
Default years: this year and, from October on, next year. Runs in the bde workflow (pull
task); raw pages and responses are archived under data/vintages/web/ before parsing.
Exit codes: 0 updated, 1 nothing could be read (the file is left as it was).
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import requests  # noqa: E402

from chilelatido.calendar import fetch_bcch, fetch_ine, fetch_ine_year, merge, read_calendar  # noqa: E402
from chilelatido.vintage import VintageStore  # noqa: E402

OUT = ROOT / "registry" / "calendar.csv"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--years", help="comma-separated BCCh calendar years")
    parser.add_argument("--vintages", default=str(ROOT / "data" / "vintages"))
    args = parser.parse_args(argv)
    today = date.today()
    years = [int(y) for y in args.years.split(",")] if args.years else [today.year] + ([today.year + 1] if today.month >= 10 else [])
    store = VintageStore(args.vintages)
    session = requests.Session()

    events, notes = [], []
    bcch_years = []
    try:
        bcch, bcch_notes = fetch_bcch(years, store, session)
        events += bcch
        notes += bcch_notes
        bcch_years = sorted({int(e.date[:4]) for e in bcch})
    except requests.RequestException as exc:
        notes.append(f"BCCh page failed: {type(exc).__name__}")
    year_events, ine_years = [], []
    try:
        year_events = fetch_ine_year(store, session)
        ine_years = sorted({int(e.date[:4]) for e in year_events})
    except (requests.RequestException, ValueError) as exc:
        notes.append(f"INE yearly calendar failed: {type(exc).__name__}")
    ine_months = []
    try:
        ine = fetch_ine(store, session, today)
        events += ine
        ine_months = sorted({e.date[:7] for e in ine})
    except requests.RequestException as exc:
        notes.append(f"INE agenda failed: {type(exc).__name__}")

    for note in notes:
        print(note)
    if not events and not year_events:
        print("Nothing read; calendar unchanged.")
        return 1
    # The yearly PDF first, then the agenda page, which wins for the months it shows.
    calendar = merge(read_calendar(OUT), year_events, bcch_years=[], ine_months=[], ine_years=ine_years)
    calendar = merge(calendar, events, bcch_years=bcch_years, ine_months=ine_months)
    calendar.to_csv(OUT, index=False)
    # INE publishes next year's calendar at the end of December. Flag it in the run's annotations
    # if it has not been read by then, in case the file moved.
    ine_dates = calendar.loc[calendar["source"] == "INE", "date"]
    wanted = today.year + 1 if (today.month, today.day) == (12, 31) else today.year
    if not ine_dates.str.startswith(str(wanted)).any():
        print(f"::warning title=INE calendar::No INE releases for {wanted} in the calendar yet; check whether INE "
              "moved its yearly calendar file.")
    counts = calendar.groupby("source").size().to_dict()
    print(f"Calendar: {len(calendar)} releases ({', '.join(f'{k} {v}' for k, v in counts.items())}); "
          f"BCCh years {bcch_years}, INE year {ine_years} and months {ine_months}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
