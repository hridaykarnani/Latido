"""Update data/cne/fuel_prices.csv, retail fuel prices by region (nominal pesos per liter), from the Comisión Nacional
de Energía's monthly workbook (chilelatido.cne).

Usage:  python scripts/pull_cne.py
Runs with the morning pull and task cne. Reads the CNE's hydrocarbon statistics page, finds the newest workbook
"precios_comb_liquidos_en_el_pais-<date>.xlsx" and, when its address differs from the last one read (or
chilelatido.cne.FORMAT changed), downloads it
(archived under data/vintages/web/ before it is read), reads every fuel's sheet and writes one row per month and fuel
with a column per region. Prices left out by the checks are listed in data/cne/source.json with the workbook's
address, size and SHA-256. A workbook whose latest month is earlier than the saved file's is refused. Exit codes:
0 updated or unchanged, 1 the page or the workbook could not be read (the file is left as it was).
"""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402
import requests  # noqa: E402

from chilelatido.cne import FORMAT, PAGE, national, read_workbook, workbook_link  # noqa: E402
from chilelatido.vintage import VintageStore  # noqa: E402
from chilelatido.web import _decode, fetch  # noqa: E402

OUT = ROOT / "data" / "cne" / "fuel_prices.csv"
STATE = ROOT / "data" / "cne" / "source.json"


def main() -> int:
    store = VintageStore(ROOT / "data" / "vintages")
    session = requests.Session()
    try:
        page = fetch(PAGE, store, session)
    except requests.RequestException as exc:
        print(f"CNE page: {type(exc).__name__}. File left as it was.")
        return 1
    if page.status != 200:
        print(f"CNE page: HTTP {page.status}. File left as it was.")
        return 1
    found = workbook_link(_decode(page.content), PAGE)
    if found is None:
        print("CNE page: no fuel price workbook linked. File left as it was.")
        return 1
    url, dated = found
    state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    if state.get("url") == url and state.get("format") == FORMAT and OUT.exists():
        print(f"CNE: no new workbook ({url.rsplit('/', 1)[-1]}).")
        return 0
    try:
        got = fetch(url, store, session, timeout=90)
    except requests.RequestException as exc:
        print(f"CNE workbook: {type(exc).__name__}. File left as it was.")
        return 1
    if got.status != 200:
        print(f"CNE workbook: HTTP {got.status}. File left as it was.")
        return 1
    try:
        table, dropped = read_workbook(got.content)
    except (ValueError, KeyError, OSError) as exc:  # openpyxl raises KeyError or OSError on a broken file
        print(f"CNE workbook: {exc}. File left as it was.")
        return 1
    latest = table["month"].max()
    if OUT.exists():
        saved = pd.read_csv(OUT, parse_dates=["month"])["month"].max()
        if latest < saved:
            print(f"CNE workbook ends in {latest:%Y-%m}, before the saved file ({saved:%Y-%m}). File left as it was.")
            return 1
    OUT.parent.mkdir(parents=True, exist_ok=True)
    out = table.copy()
    out["month"] = pd.to_datetime(out["month"]).dt.strftime("%Y-%m-%d")
    out.to_csv(OUT, index=False, float_format="%.2f")
    STATE.write_text(json.dumps({
        "url": url, "format": FORMAT, "dated": f"{dated:%Y-%m-%d}", "bytes": len(got.content),
        "sha256": hashlib.sha256(got.content).hexdigest(),
        "read": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "latest": f"{latest:%Y-%m}", "left_out": dropped,
    }, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    lines = []
    for fuel, name in (("gasoline_93", "gasoline 93"), ("diesel", "diesel")):
        n = national(table, fuel).dropna(subset=["rm"])
        if n.empty:
            continue
        when = n.index[-1]
        year = n["rm"].get(when - pd.DateOffset(years=1))
        change = f", {(n['rm'].iloc[-1] / year - 1) * 100:+.1f}% in a year" if pd.notna(year) else ""
        lines.append(f"{name} {n['rm'].iloc[-1]:,.0f} $/l in the Región Metropolitana in {when:%Y-%m}{change}")
    print(f"CNE: {url.rsplit('/', 1)[-1]}, {table['month'].nunique()} months to {latest:%Y-%m}, "
          f"{table['fuel'].nunique()} fuels. " + ". ".join(lines) + f". {len(dropped)} prices left out by the checks.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
