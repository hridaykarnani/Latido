"""Warn about registry series whose latest observation is older than their usual publication lag.

Usage:  python scripts/check_staleness.py [--today YYYY-MM-DD]
Runs in the bde workflow after each pull. A series that stops updating usually means the source discontinued it or
changed its code; the run then shows a warning annotation naming it. The age is counted from the end of the latest
period (month, quarter or year), and each frequency has a default limit, with longer limits for series known to come
out late. Always exits 0: these are warnings, not failures.
"""

from __future__ import annotations

import argparse
import fnmatch
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]

LIMITS = {"DAILY": 12, "MONTHLY": 100, "QUARTERLY": 200, "ANNUAL": 550}  # days after the period ends

# Series that come out later than their frequency's default (patterns match registry keys).
SLOW = {
    "eof_*": 45,  # the traders' survey runs around each monetary policy meeting
    "*_weekly": 25,  # weekly trade flows, dated by week
    "stress_*": 25,
    "ivdcm": 75,  # experimental daily retail sales, published with a lag
    "delinquent_*": 150,
    "power_generation": 120,
    "imacon": 120,
    "epu_*": 200,
    "ppi_*": 100,
    "gdp_r*": 210, "gdp_regionalized": 210,  # regional accounts, about three months after each quarter
    "hh_*": 200,
    "home_sales": 300, "ipv": 300,
    "intl_gdp_*": 210,  # the international table adds other countries' GDP a few months late
    "intl_*": 150,
    "bls_*": 200,
}

# Series that stop by design: the 2023 basket's weights, and the survey's expectations for a year that has ended.
FIXED = ["cpi_w*", "eee_gdp_*", "prc_8y"]  # prc_8y: the PRC stopped in 2002 (the BCU replaced it)


def period_end(when: pd.Timestamp, frequency: str) -> pd.Timestamp:
    if frequency == "MONTHLY":
        return when + pd.offsets.MonthEnd(0)
    if frequency == "QUARTERLY":
        return when + pd.offsets.QuarterEnd(0)
    if frequency == "ANNUAL":
        return when + pd.offsets.YearEnd(0)
    return when


def limit_for(key: str, frequency: str) -> int | None:
    if any(fnmatch.fnmatch(key, pattern) for pattern in FIXED):
        return None
    for pattern, days in SLOW.items():
        if fnmatch.fnmatch(key, pattern):
            return days
    return LIMITS.get(frequency, 400)


def stale(meta: pd.DataFrame, today: pd.Timestamp) -> list[tuple[str, str, int, int]]:
    """(key, last date, age in days, limit) for every series past its limit."""
    out = []
    for row in meta.itertuples():
        if not isinstance(row.last_date, str) or not row.last_date:
            continue
        limit = limit_for(row.key, row.frequency)
        if limit is None:
            continue
        age = (today - period_end(pd.Timestamp(row.last_date), row.frequency)).days
        if age > limit:
            out.append((row.key, row.last_date, age, limit))
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--today", default=None)
    args = parser.parse_args(argv)
    path = ROOT / "data" / "series" / "_meta.csv"
    if not path.exists():
        print("No data/series/_meta.csv yet.")
        return 0
    meta = pd.read_csv(path, dtype=str).fillna("")
    today = pd.Timestamp(args.today) if args.today else pd.Timestamp.now(tz="UTC").tz_localize(None).normalize()
    late = stale(meta, today)
    if not late:
        print(f"All {len(meta)} series are within their usual lags.")
        return 0
    for key, last, age, limit in late:
        print(f"::warning title=Stale series::{key}: latest observation {last}, {age} days old (usual limit {limit}). "
              f"Check whether the source discontinued it or changed its code.")
    print(f"{len(late)} of {len(meta)} series are older than usual.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
