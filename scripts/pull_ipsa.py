"""Read the IPSA's daily closes from the Santiago exchange's daily bulletins into data/licensed/ipsa_daily.csv.

Usage:  python scripts/pull_ipsa.py [--out data/licensed/ipsa_daily.csv] [--start 2020-12-01] [--seconds 300]
Runs in the site workflow before the build. The exchange (Bolsa de Santiago, part of nuam) publishes after each
trading day a bulletin with the IPSA's official close (chilelatido.bolsa). The script reads the bulletins of the
weekdays from --start to today that the file lacks, newest first, for at most --seconds, so a missing or old file
fills in over a few runs while each run stays short; a weekday older than three days without a bulletin is not asked
for again. Now and then a bulletin prints a provisional close; the next day's printed change reveals it, and the close
it implies replaces it (chilelatido.bolsa.reconcile; the file keeps the printed one in column "printed"). The PDFs (about 400 KB
a day) are not archived: their address, size and SHA-256 go in the JSON beside the closes, as for INE's ENE databases.
The file is kept between runs in the workflow's cache and never committed: index data are licensed.
Prints the latest closes and the monthly averages against the Banco Central's monthly IPSA (data/series/ipsa.csv).
Exit codes: 0 with closes (new or kept), 1 with none.
"""

from __future__ import annotations

import argparse
import hashlib
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402
import requests  # noqa: E402

from chilelatido.bolsa import SOURCE, bulletin_url, change_gaps, parse_bulletin, reconcile  # noqa: E402
from chilelatido.markets import largest_moves, merge_closes, read_closes, read_meta, write_closes  # noqa: E402
from chilelatido.tidy import read_series  # noqa: E402
from chilelatido.web import USER_AGENT, check_url  # noqa: E402

START = "2020-12-01"  # the exchange's bulletins are at their address from at least December 2020
HOLIDAY_AFTER_DAYS = 3  # a weekday this old without a bulletin had no trading


def santiago_today() -> date:
    return datetime.now(ZoneInfo("America/Santiago")).date()


def wanted_days(start: date, today: date, have: set, no_bulletin: set) -> list[date]:
    """Weekdays from ``start`` to ``today`` without a close or a known absence, newest first."""
    days = pd.bdate_range(start, today)
    return [d.date() for d in reversed(days) if d.date() not in have and d.date() not in no_bulletin]


def fetch(session: requests.Session, day: date, tries: int = 2) -> requests.Response | None:
    url = check_url(bulletin_url(day))
    for attempt in range(tries):
        try:
            return session.get(url, headers={"User-Agent": USER_AGENT}, timeout=60)
        except requests.RequestException as exc:
            print(f"{day}: {type(exc).__name__}")
            time.sleep(3 * (attempt + 1))
    return None


def compare_with_bde(daily: pd.Series, monthly: pd.Series | None, months: int = 8) -> pd.DataFrame:
    """Monthly averages of the daily closes against the Banco Central's monthly IPSA, in percent (whole months only)."""
    if monthly is None or daily.empty:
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
    parser.add_argument("--start", default=START, help="first day wanted (YYYY-MM-DD)")
    parser.add_argument("--seconds", type=float, default=300, help="stop asking for bulletins after this long")
    parser.add_argument("--pause", type=float, default=0.3, help="seconds between requests")
    args = parser.parse_args(argv)
    out = Path(args.out)
    meta = read_meta(out) if read_meta(out).get("source") == SOURCE else {}
    # The closes as printed (before corrections); a file from an earlier source is replaced, not merged.
    cached = None
    if meta:
        cached = read_closes(out, column="printed")
        cached = cached if cached is not None else read_closes(out)
    cached_changes = read_closes(out, column="change") if meta else None
    no_bulletin = {date.fromisoformat(d) for d in meta.get("no_bulletin", [])}
    files = dict(meta.get("files", {}))
    today = santiago_today()
    have = {d.date() for d in cached.index} if cached is not None else set()
    todo = wanted_days(date.fromisoformat(args.start), today, have, no_bulletin)
    session, started = requests.Session(), time.monotonic()
    new, changes, problems, asked = {}, {}, [], 0
    for day in todo:
        if time.monotonic() - started > args.seconds:
            break
        asked += 1
        response = fetch(session, day)
        time.sleep(args.pause)
        if response is None:
            continue
        if response.status_code == 404:
            if (today - day).days > HOLIDAY_AFTER_DAYS:
                no_bulletin.add(day)
            continue
        if response.status_code != 200:
            problems.append(f"{day}: HTTP {response.status_code}")
            continue
        try:
            close = parse_bulletin(response.content, day)
        except ValueError as exc:
            problems.append(f"{day}: {exc}")
            continue
        new[pd.Timestamp(day)], changes[pd.Timestamp(day)] = close.value, close.change
        files[day.isoformat()] = {"url": bulletin_url(day), "bytes": len(response.content),
                                  "sha256": hashlib.sha256(response.content).hexdigest(),
                                  # when the exchange posted it: the evening email (19:30 Santiago) needs the day's
                                  # close, so the run logs this to measure how early the bulletin appears
                                  "last_modified": (getattr(response, "headers", None) or {}).get("Last-Modified")}
    left = len(todo) - asked
    fresh = pd.Series(new, dtype="float64").sort_index()
    daily = merge_closes(cached, fresh) if len(fresh) else cached
    if daily is None or daily.empty:
        print(f"::warning title=IPSA::no closes from the exchange's bulletins ({asked} asked); "
              + ("; ".join(problems[:5]) or "none found"))
        return 1
    all_changes = merge_closes(cached_changes, pd.Series(changes, dtype="float64").sort_index()) if changes else cached_changes
    printed = daily
    daily, corrected = reconcile(printed, all_changes)
    write_closes(daily, out, {
        "source": SOURCE, "url": bulletin_url(daily.index[-1].date()),
        "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "first_day": f"{daily.index[0]:%Y-%m-%d}", "last_day": f"{daily.index[-1]:%Y-%m-%d}",
        "start": args.start, "complete": left == 0,
        "note": "Licensed index data (MSCI since September 1, 2026; S&P Dow Jones Indices before): the official closes "
                "in the Bolsa de Santiago's daily bulletins; shown on the site, not redistributed.",
        "no_bulletin": sorted(d.isoformat() for d in no_bulletin),
        "corrected": {f"{d:%Y-%m-%d}": {"printed": a, "close": b} for d, (a, b) in sorted(corrected.items())},
        "files": dict(sorted(files.items())),
    }, all_changes, printed)
    print(f"IPSA ({SOURCE}): {len(fresh)} new closes from {asked} bulletins asked; {len(daily):,} closes from "
          f"{daily.index[0]:%Y-%m-%d} to {daily.index[-1]:%Y-%m-%d}; latest {daily.iloc[-1]:,.2f}"
          + (f"; {left} days still to read" if left else "; complete"))
    for day_key in sorted(k for k in files if k >= (today - timedelta(days=3)).isoformat()):
        posted = files[day_key].get("last_modified")
        if posted and pd.Timestamp(day_key) in new:
            print(f"IPSA bulletin of {day_key} posted {posted} (Last-Modified)")
    for problem in problems[:10]:
        print(f"::warning title=IPSA bulletin::{problem}")
    if corrected:
        print(f"{len(corrected)} provisional closes corrected from the next day's printed change: " + ", ".join(
            f"{d:%Y-%m-%d} {a:,.2f} to {b:,.2f}" for d, (a, b) in list(corrected.items())[-5:]))
    gaps = change_gaps(daily, all_changes if all_changes is not None else pd.Series(dtype=float),
                       {d for d in no_bulletin})
    if gaps:
        print(f"::warning title=IPSA check::{len(gaps)} closes differ from the daily change printed beside them: "
              + ", ".join(f"{d:%Y-%m-%d} ({v[0]:+.2f}% against {v[1]:+.2f}%)" for d, v in list(gaps.items())[:5]))
    print("Largest day-to-day moves, %:")
    print(largest_moves(daily).round(2).to_string())
    check = compare_with_bde(daily, read_series("ipsa", ROOT / "data" / "series"))
    if not check.empty:
        print("Monthly average of the daily closes against the Banco Central's monthly IPSA:")
        print(check.round(3).to_string())
        full_months = check[[p.end_time.date() < today for p in check.index]]
        worst = full_months["gap_pct"].abs().max() if len(full_months) else 0.0
        if left == 0 and worst > 0.5:
            print(f"::warning title=IPSA check::monthly averages differ from the Banco Central's by up to {worst:.2f}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
