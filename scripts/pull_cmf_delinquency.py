"""Update data/cmf/delinquency.csv, the share of bank loans 90 days or more overdue by portfolio (banking system, %),
from the CMF's monthly workbooks (chilelatido.banks).

Usage:  python scripts/pull_cmf_delinquency.py [--seconds 240]
Runs with the morning pull and task cmf. Reads the CMF's listing, then every workbook from chilelatido.banks.FIRST (January 2022) not read yet (or replaced: a new
address), newest first, within the time budget, so a first run that stops early carries on at the next one. Each
workbook is archived under data/vintages/web/ before it is read and dated by its own title. Workbooks that do not read
(older layouts) are recorded in data/cmf/delinquency_source.json as unusable and not tried again, until
chilelatido.banks.FORMAT changes, which reads them all again. Exit codes: 0
updated or unchanged, 1 the listing could not be read (the file is left as it was).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402
import requests  # noqa: E402

from chilelatido.banks import COLUMNS, FIRST, FORMAT, LISTING, read_workbook, workbook_links  # noqa: E402
from chilelatido.vintage import VintageStore  # noqa: E402
from chilelatido.web import _decode, fetch  # noqa: E402

OUT = ROOT / "data" / "cmf" / "delinquency.csv"
STATE = ROOT / "data" / "cmf" / "delinquency_source.json"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seconds", type=float, default=240, help="time budget for reading workbooks")
    args = parser.parse_args()
    started = time.monotonic()
    store = VintageStore(ROOT / "data" / "vintages")
    session = requests.Session()
    try:
        page = fetch(LISTING, store, session)
    except requests.RequestException as exc:
        print(f"CMF listing: {type(exc).__name__}; file left as it was.")
        return 1
    if page.status != 200:
        print(f"CMF listing: HTTP {page.status}; file left as it was.")
        return 1
    links = {m: u for m, u in workbook_links(_decode(page.content), LISTING).items() if m >= FIRST}
    if not links:
        print("CMF listing: no workbook found; file left as it was.")
        return 1
    print(f"CMF listing: {len(links)} workbooks, {min(links):%Y-%m} to {max(links):%Y-%m}.")
    state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    fresh = state.get("format") != FORMAT  # the reader changed: read every workbook again
    if fresh:
        state = {"format": FORMAT, "workbooks": {}, "unusable": {}}
    table = (pd.read_csv(OUT, parse_dates=["month"]).set_index("month") if OUT.exists() and not fresh
             else pd.DataFrame(columns=COLUMNS))
    rows, read, failed = {}, 0, 0
    for month in sorted(links, reverse=True):
        key, url = month.strftime("%Y-%m"), links[month]
        if state["workbooks"].get(key, {}).get("url") == url or state["unusable"].get(key) == url:
            continue
        if time.monotonic() - started > args.seconds:
            print("Time budget spent: the rest at the next run.")
            break
        try:
            got = fetch(url, store, session, timeout=60)
        except requests.RequestException as exc:
            print(f"{key}: {type(exc).__name__}")
            failed += 1
            continue
        if got.status != 200:
            print(f"{key}: HTTP {got.status}")
            failed += 1
            continue
        try:
            when, values = read_workbook(got.content)
        except (ValueError, KeyError, OSError) as exc:  # openpyxl raises KeyError or OSError on a broken file
            print(f"{key}: {exc}")
            state["unusable"][key] = url
            continue
        if when != month:
            print(f"{key}: the workbook is dated {when:%Y-%m}; its own date is kept")
        rows[when] = values
        state["workbooks"][key] = {"url": url, "sha256": hashlib.sha256(got.content).hexdigest(),
                                   "month": f"{when:%Y-%m}"}
        read += 1
    if not rows and not fresh and not state["unusable"]:
        print("No new workbook.")
        return 0
    if rows:
        new = pd.DataFrame.from_dict(rows, orient="index")[COLUMNS]
        new.index.name = "month"
        table = pd.concat([table[~table.index.isin(new.index)], new]).sort_index() if len(table) else new.sort_index()
        OUT.parent.mkdir(parents=True, exist_ok=True)
        out = table.reset_index()
        out["month"] = pd.to_datetime(out["month"]).dt.strftime("%Y-%m-%d")
        out.to_csv(OUT, index=False, float_format="%.4f")
        latest = table.iloc[-1]
        print(f"Read {read} workbooks ({failed} failed). {table.index[-1]:%Y-%m}: {latest['total']:.2f}% of loans 90 days "
              f"or more overdue (consumer {latest['consumer']:.2f}%, housing {latest['housing']:.2f}%, commercial "
              f"{latest['commercial']:.2f}%). {len(table)} months, {table.index[0]:%Y-%m} to {table.index[-1]:%Y-%m}.")
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
