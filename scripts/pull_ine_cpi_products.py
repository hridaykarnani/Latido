"""Download INE's CPI table by product (2023 basket), archive it, and update the trend measures.

Usage:  python scripts/pull_ine_cpi_products.py
Runs in the bde workflow with the morning pull (and task cpi). Writes:
  data/ine/cpi_products.csv     month, code, name, weight, index for every product
  data/ine/cpi_underlying.csv   by month: products, mean (equals the headline 12-month change),
                                weighted median, trimmed mean (10% of the weight off each end)
                                and the share of the basket up more than 3% in 12 months
  data/ine/cpi_products_source.json  which file they came from
Nothing is rewritten when the file has not changed.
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

from chilelatido.ine import cpi_products, products_url, read_cpi_table, underlying  # noqa: E402
from chilelatido.vintage import VintageStore  # noqa: E402
from chilelatido.web import USER_AGENT, check_url  # noqa: E402

OUT = ROOT / "data" / "ine"
STATE = OUT / "cpi_products_source.json"


def main() -> int:
    store = VintageStore(ROOT / "data" / "vintages")
    session = requests.Session()
    url = check_url(products_url(session, store))
    response = session.get(url, timeout=120, headers={"User-Agent": USER_AGENT})
    if response.status_code != 200 or len(response.content) < 10_000:
        print(f"Download failed: status {response.status_code}, {len(response.content):,} bytes from {url}")
        return 1
    digest = hashlib.sha256(response.content).hexdigest()
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    if state.get("sha256") == digest and (OUT / "cpi_underlying.csv").exists():
        print(f"Unchanged since {state.get('retrieved_at', '?')} ({len(response.content):,} bytes); nothing to do.")
        return 0
    store.save_bytes("web", "ine_cpi_products", response.content, meta={"url": url, "status": response.status_code})
    table = read_cpi_table(response.content)
    print(f"Table: {len(table):,} rows; levels {table['level'].value_counts().to_dict()}")
    products = cpi_products(table)
    months = products["month"].drop_duplicates().sort_values()
    print(f"Products: {products['code'].nunique()} from {months.iloc[0]:%Y-%m} to {months.iloc[-1]:%Y-%m}; "
          f"weights add up to {products.groupby('code')['weight'].last().sum():.3f}")
    print(products[products["month"] == months.iloc[-1]].head(5).to_string(index=False))
    trend = underlying(products)
    general = table[table["level"] == "general"].set_index("month")["yoy"]
    if not trend.empty:
        trend["headline"] = trend["month"].map(lambda m: general.get(m))
        gap = (trend["mean"] - trend["headline"]).abs().max()
        print(f"Weighted mean of product changes against INE's headline: largest gap {gap:.3f} pp")
        trend = trend.drop(columns="headline")
    OUT.mkdir(parents=True, exist_ok=True)
    out = products.copy()
    out["month"] = out["month"].dt.strftime("%Y-%m-%d")
    out.to_csv(OUT / "cpi_products.csv", index=False)
    trend.to_csv(OUT / "cpi_underlying.csv", index=False)
    STATE.write_text(json.dumps({
        "url": url, "sha256": digest, "bytes": len(response.content),
        "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "first_month": f"{months.iloc[0]:%Y-%m}", "last_month": f"{months.iloc[-1]:%Y-%m}",
    }, indent=1) + "\n")
    print(f"Wrote {len(trend)} months of trend measures; latest:")
    print(trend.tail(4).to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
