"""Update data/dt/dismissals.csv, workers named in termination notices each month (all causes and the firm's needs,
art. 161 inc. 1), from the Dirección del Trabajo's monthly reports (chilelatido.dt).

Usage:  python scripts/pull_dt.py [--years 4]
Runs with the morning pull and task dt. Reads the DT's listing of reports, then the newest report and, going back
three months at a time for --years years, the reports whose Cuadro 1 covers earlier months, each read once (a report
whose address changes is read again). Pages and PDFs are archived under data/vintages/web/ before they are read. A
report's Cuadro 1 must end in the report's own month. Each month comes from the newest report that covers it.
data/dt/source.json records each report read (address, SHA-256, the months it covered) and the ones without a usable
Cuadro 1 (older reports may not have it). Exit codes: 0 updated or unchanged, 1 the listing or the newest report could
not be read (the file is left as it was).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402
import requests  # noqa: E402

from chilelatido.dt import COLUMNS, LISTING, merge, parse_summary, report_pdfs  # noqa: E402
from chilelatido.vintage import VintageStore  # noqa: E402
from chilelatido.web import _decode, fetch, pdf_text  # noqa: E402

OUT = ROOT / "data" / "dt" / "dismissals.csv"
STATE = ROOT / "data" / "dt" / "source.json"


def load_state() -> dict:
    if STATE.exists():
        return json.loads(STATE.read_text(encoding="utf-8"))
    return {"reports": {}, "unusable": {}}


def load_table() -> dict[pd.Timestamp, pd.DataFrame]:
    """The saved rows, grouped by the report they came from."""
    if not OUT.exists():
        return {}
    table = pd.read_csv(OUT, parse_dates=["month"]).set_index("month")
    return {pd.Timestamp(r): g[COLUMNS] for r, g in table.groupby("report")}


def wanted(months: list[pd.Timestamp], years: int) -> list[pd.Timestamp]:
    """The newest report and those three, six, nine... months earlier that the listing has, for ``years`` years.
    Each Cuadro 1 covers twelve months, so the steps overlap: a report without a usable table (some have none, the
    March 2026 one has another layout) leaves no gap when a neighbor has it."""
    if not months:
        return []
    newest = max(months)
    picks = [newest]
    for k in range(1, 4 * years + 1):
        target = newest - pd.DateOffset(months=3 * k)
        if target in months:
            picks.append(target)
    return picks


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--years", type=int, default=4, help="years of reports to read back from the newest")
    args = parser.parse_args()
    store = VintageStore(ROOT / "data" / "vintages")
    session = requests.Session()
    try:
        page = fetch(LISTING, store, session)
    except requests.RequestException as exc:
        print(f"DT listing: {type(exc).__name__}; file left as it was.")
        return 1
    if page.status != 200:
        print(f"DT listing: HTTP {page.status}; file left as it was.")
        return 1
    links = report_pdfs(_decode(page.content), LISTING)
    if not links:
        print("DT listing: no report found; file left as it was.")
        return 1
    print(f"DT listing: {len(links)} reports, {min(links):%Y-%m} to {max(links):%Y-%m}.")
    state, reports = load_state(), load_table()
    changed = False
    for month in wanted(sorted(links), args.years):
        key, url = month.strftime("%Y-%m"), links[month]
        if state["reports"].get(key, {}).get("url") == url or state["unusable"].get(key) == url:
            continue
        try:
            pdf = fetch(url, store, session, timeout=180)
        except requests.RequestException as exc:
            print(f"{key}: {type(exc).__name__}")
            if month == max(links):
                return 1
            continue
        if pdf.status != 200 or pdf.content[:5] != b"%PDF-":
            print(f"{key}: HTTP {pdf.status}, not a PDF")
            continue
        try:
            frame = parse_summary(pdf_text(pdf.content))
            if frame.index[-1] != month:
                raise ValueError(f"Cuadro 1 ends in {frame.index[-1]:%Y-%m}, not in the report's month")
        except ValueError as exc:
            print(f"{key}: {exc}")
            state["unusable"][key] = url
            changed = True
            if month == max(links):
                print("The newest report has no usable Cuadro 1; file left as it was.")
                _save_state(state)
                return 1
            continue
        reports[month] = frame
        state["reports"][key] = {"url": url, "sha256": hashlib.sha256(pdf.content).hexdigest(),
                                 "first": f"{frame.index[0]:%Y-%m}", "last": f"{frame.index[-1]:%Y-%m}",
                                 "read": datetime.now(timezone.utc).strftime("%Y-%m-%d")}
        changed = True
        latest = frame.iloc[-1]
        print(f"{key}: {len(frame)} months; {frame.index[-1]:%Y-%m}: {latest['total']:,.0f} notices, "
              f"{latest['art161']:,.0f} for the firm's needs ({latest['art161_yoy']:+.1f}% on a year earlier).")
    if not changed:
        print("No new report.")
        return 0
    table = merge(reports)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    out = table.reset_index().rename(columns={"index": "month"})
    out["month"] = pd.to_datetime(out["month"]).dt.strftime("%Y-%m-%d")
    for col in ("total", "art161"):
        out[col] = out[col].round().astype(int)
    out.to_csv(OUT, index=False)
    _save_state(state)
    print(f"Wrote {OUT.relative_to(ROOT)}: {len(out)} months, {out['month'].iloc[0][:7]} to {out['month'].iloc[-1][:7]}.")
    return 0


def _save_state(state: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
