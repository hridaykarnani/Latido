"""Download INE's CPI price microdata, archive it, and update data/ine/cpi_price_changes*.csv.

Usage:  python scripts/pull_ine_cpi.py
Runs in the bde workflow (task ine, and on Sundays). The zip is archived raw under
data/vintages/web/ine_cpi_microdata/ before it is read. The output is a monthly,
unweighted measure of price setting: the share of comparable quotes whose price changed,
rose or fell, and the median size of the changes (see chilelatido.ine.price_changes).
"""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import requests  # noqa: E402

from chilelatido.ine import (division_number, microdata_url, price_changes, product_frequency,  # noqa: E402
                             read_cpi_microdata)
from chilelatido.vintage import VintageStore  # noqa: E402
from chilelatido.web import USER_AGENT, check_url  # noqa: E402

OUT = ROOT / "data" / "ine" / "cpi_price_changes.csv"
OUT_DIVISIONS = ROOT / "data" / "ine" / "cpi_price_changes_by_division.csv"
OUT_PRODUCTS = ROOT / "data" / "ine" / "cpi_product_frequency.csv"  # how often each product's price changes
STATE = ROOT / "data" / "ine" / "cpi_microdata_source.json"  # which file the output came from


def main() -> int:
    store = VintageStore(ROOT / "data" / "vintages")
    session = requests.Session()
    url = check_url(microdata_url(session, store))
    response = session.get(url, timeout=180, headers={"User-Agent": USER_AGENT})
    if response.status_code != 200 or response.content[:2] != b"PK":
        print(f"Download failed: status {response.status_code}, {len(response.content):,} bytes from {url}")
        return 1
    digest = hashlib.sha256(response.content).hexdigest()
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    if state.get("sha256") == digest and OUT.exists() and OUT_DIVISIONS.exists() and OUT_PRODUCTS.exists():
        print(f"Unchanged since {state.get('retrieved_at', '?')} ({len(response.content):,} bytes); nothing to do.")
        return 0
    store.save_bytes("web", "ine_cpi_microdata", response.content, meta={"url": url, "status": response.status_code})
    long = read_cpi_microdata(response.content)
    months = long["month"].drop_duplicates().sort_values()
    print(f"Microdata: {len(long):,} outlet-variety-months, {long['FUENTE'].nunique():,} outlets, "
          f"{months.iloc[0]:%Y-%m} to {months.iloc[-1]:%Y-%m}, {long['price'].notna().sum():,} prices")
    summary = price_changes(long)
    products = product_frequency(long)
    products.to_csv(OUT_PRODUCTS, index=False)
    print(f"Product frequencies: {len(products)} products, {(products['code'] == '').sum()} without a numeric code; "
          f"examples of the microdata's codes: "
          + "; ".join(f"{r.DIVISION}|{r.GRUPO}|{r.CLASE}|{r.SUBCLASE}|{r.PRODUCTO} {r.Glosa_Producto}"
                      for r in long.drop_duplicates("PRODUCTO").head(5).itertuples()))
    table = ROOT / "data" / "ine" / "cpi_products.csv"
    if table.exists():
        import pandas as pd

        codes = set(pd.read_csv(table, usecols=["code"], dtype=str)["code"])
        print(f"{products['code'].isin(codes).sum()} of {len(products)} microdata products match a code of the CPI table "
              f"({len(codes)} products there).")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    summary.to_csv(OUT, index=False)
    long["DIVISION"] = long["DIVISION"].map(division_number)
    by_division = price_changes(long, by="DIVISION")
    by_division.to_csv(OUT_DIVISIONS, index=False)
    STATE.write_text(json.dumps({
        "url": url, "sha256": digest, "bytes": len(response.content),
        "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "first_month": f"{months.iloc[0]:%Y-%m}", "last_month": f"{months.iloc[-1]:%Y-%m}",
    }, indent=1) + "\n")
    print(f"Wrote {len(summary)} months to {OUT.relative_to(ROOT)}; latest:")
    print(summary.tail(6).to_string(index=False))
    latest = by_division[by_division["month"] == by_division["month"].max()]
    print(f"By division, {latest['month'].iloc[0] if len(latest) else '?'}:")
    print(latest[["division", "example", "quotes", "share_changed", "median_abs_change_pct"]].to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
