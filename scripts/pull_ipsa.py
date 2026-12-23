"""Read the IPSA's daily closes from findic.cl into data/licensed/ipsa_daily.csv (not committed).

Usage:  python scripts/pull_ipsa.py [--out data/licensed/ipsa_daily.csv] [--full]
Runs in the site workflow before the build. The file is kept between runs in the workflow's cache: the
first run (or --full) reads every year since 1989, one request per year; later runs read the latest 31
closes and the current year and merge them in, so a day findic.cl does not answer only delays the
update. Prints a check of the monthly averages against the Banco Central's monthly IPSA
(data/series/ipsa.csv). Exit codes: 0 with data (fresh or cached), 1 with neither.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402

from chilelatido.markets import (SOURCE, fetch_closes, history_years, largest_moves, merge_closes, read_closes,  # noqa: E402
                                 write_closes)
from chilelatido.tidy import read_series  # noqa: E402

FULL_HISTORY_START = "1990-01-31"  # a cached file that does not reach back this far is rebuilt from every year


def compare_with_bde(daily: pd.Series, monthly: pd.Series | None, months: int = 8) -> pd.DataFrame:
    """Monthly averages of the daily closes against the Banco Central's monthly IPSA, in percent."""
    if monthly is None:
        return pd.DataFrame()
    averages = daily.groupby(daily.index.to_period("M")).mean()
    official = monthly.copy()
    official.index = official.index.to_period("M")
    both = pd.DataFrame({"daily_average": averages, "bde": official}).dropna().tail(months)
    both["gap_pct"] = (both["daily_average"] / both["bde"] - 1) * 100
    return both


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", default=str(ROOT / "data" / "licensed" / "ipsa_daily.csv"))
    parser.add_argument("--full", action="store_true", help="read every year since 1989 again")
    args = parser.parse_args(argv)
    out = Path(args.out)
    cached = read_closes(out)
    full = args.full or cached is None or cached.index[0] > pd.Timestamp(FULL_HISTORY_START)
    years = history_years() if full else [date.today().year]
    try:
        fresh = fetch_closes(years)
    except RuntimeError as exc:
        print(f"::warning title=IPSA::{exc}; {'keeping the cached closes' if cached is not None else 'no closes'}")
        return 0 if cached is not None else 1
    daily = merge_closes(cached, fresh)
    write_closes(daily, out, {
        "source": SOURCE, "url": "https://findic.cl/api/ipsa",
        "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "first_day": f"{daily.index[0]:%Y-%m-%d}", "last_day": f"{daily.index[-1]:%Y-%m-%d}",
        "note": "Licensed index data (MSCI since September 1, 2026; S&P Dow Jones Indices before) read from findic.cl's "
                "public API (the Banco Central's daily series until August 31, 2026, another provider since); shown on "
                "the site, not redistributed.",
    })
    print(f"IPSA ({SOURCE}): {len(fresh):,} closes read ({fresh.index[0]:%Y-%m-%d} to {fresh.index[-1]:%Y-%m-%d}"
          f"{', every year' if full else ''}), {len(daily):,} kept; latest {daily.iloc[-1]:,.2f} on {daily.index[-1]:%Y-%m-%d}")
    by_year = daily.groupby(daily.index.year).agg(["first", "last", "min", "max", "count"])
    print("Closes by year (first, last, low, high, days):")
    print(by_year.round(2).to_string())
    print("Largest day-to-day moves, %:")
    print(largest_moves(daily).round(2).to_string())
    check = compare_with_bde(daily, read_series("ipsa", ROOT / "data" / "series"), months=400)
    if not check.empty:
        print("Monthly average of the daily closes against the Banco Central's monthly IPSA (largest gaps, then the latest):")
        print(check.reindex(check["gap_pct"].abs().sort_values(ascending=False).index[:10]).round(3).to_string())
        print(check.tail(8).round(3).to_string())
        worst = check.tail(8)["gap_pct"].abs().max()
        if worst > 0.5:
            print(f"::warning title=IPSA check::monthly averages differ from the Banco Central's by up to {worst:.2f}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
