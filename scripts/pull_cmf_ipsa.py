"""Update the daily value of the IPSA index fund from the CMF into data/cmf/ipsa_fund.csv.

Usage:  python scripts/pull_cmf_ipsa.py [--full]
Runs in the bde workflow with every pull (and task cmf). The first run, or --full, reads the
history since 2020 in half-year requests; later runs read the last 40 days. Raw pages are archived
under data/vintages/web/ before they are read. Prints how closely the fund follows the Banco
Central's monthly IPSA: the monthly scaling factors and how much they move.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402
import requests  # noqa: E402

from chilelatido.cmf import FIRST_DAY, IPSA_FUND, fetch_fund_values, scale_to_monthly  # noqa: E402
from chilelatido.tidy import read_series  # noqa: E402
from chilelatido.vintage import VintageStore  # noqa: E402

OUT = ROOT / "data" / "cmf" / "ipsa_fund.csv"


def windows(start: date, end: date, days: int = 182):
    while start <= end:
        stop = min(start + timedelta(days=days - 1), end)
        yield start, stop
        start = stop + timedelta(days=1)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--full", action="store_true")
    args = parser.parse_args(argv)
    old = None
    if OUT.exists():
        frame = pd.read_csv(OUT, parse_dates=["date"])
        old = frame.set_index("date")["value"].sort_index()
    end = date.today() - timedelta(days=1)  # the CMF has no value for today yet
    start = FIRST_DAY if args.full or old is None or old.empty else (old.index[-1] - pd.Timedelta(days=40)).date()
    store, session = VintageStore(ROOT / "data" / "vintages"), requests.Session()
    parts, failures = [], []
    for first, last in windows(start, end):
        try:
            parts.append(fetch_fund_values(first, last, session, store))
        except (requests.RequestException, ValueError) as exc:
            failures.append(f"{first}–{last}: {type(exc).__name__}: {str(exc)[:120]}")
        time.sleep(2)
    for note in failures:
        print(f"Failed {note}")
    fresh = pd.concat([p for p in parts if len(p)]) if any(len(p) for p in parts) else pd.Series(dtype="float64")
    if fresh.empty:
        print("No values read; file unchanged.")
        return 1 if old is None else 0
    merged = fresh if old is None else pd.concat([old[~old.index.isin(fresh.index)], fresh]).sort_index()
    merged = merged[~merged.index.duplicated(keep="last")]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    merged.rename("value").rename_axis("date").to_frame().to_csv(OUT, date_format="%Y-%m-%d")
    OUT.with_name("source.json").write_text(json.dumps({
        "fund": IPSA_FUND, "source": "CMF, Estadísticas de Fondos Mutuos, valor cuota diario",
        "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "first_day": f"{merged.index[0]:%Y-%m-%d}", "last_day": f"{merged.index[-1]:%Y-%m-%d}",
    }, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{IPSA_FUND['name']}: {len(fresh):,} days read, {len(merged):,} kept; latest {merged.iloc[-1]:,.2f} "
          f"on {merged.index[-1]:%Y-%m-%d}")
    estimate, factors = scale_to_monthly(merged, read_series("ipsa", ROOT / "data" / "series"))
    if len(factors) > 1:
        moves = (factors.pct_change() * 100).dropna()
        print(f"Scaling factors (official monthly IPSA over the fund's monthly average): {len(factors)} months; "
              f"month-to-month change: median {moves.abs().median():.2f}%, largest {moves.abs().max():.2f}%")
        print(f"Latest estimate: {estimate.iloc[-1]:,.0f} on {estimate.index[-1]:%Y-%m-%d}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
