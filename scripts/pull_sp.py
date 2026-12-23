"""Update data/sp/contributors.csv from the Superintendencia de Pensiones' spreadsheets.

Usage:  python scripts/pull_sp.py
Runs in the bde workflow (the morning pull and task sp). Both spreadsheets are archived raw
under data/vintages/web/ before they are read. The output has one row per month of accrual:
total contributors to the unemployment insurance and, where available, by contract type.
data/sp/source.json records the files' digests and when the latest month first appeared.
Exit codes: 0 updated or unchanged, 1 a download or a layout check failed (nothing written).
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

from chilelatido.sp import BY_CONTRACT_URL, TOTAL_URL, combine, read_by_contract, read_total  # noqa: E402
from chilelatido.vintage import VintageStore  # noqa: E402
from chilelatido.web import fetch  # noqa: E402

OUT = ROOT / "data" / "sp" / "contributors.csv"
STATE = ROOT / "data" / "sp" / "source.json"


def main() -> int:
    store = VintageStore(ROOT / "data" / "vintages")
    session = requests.Session()
    files = {}
    for url in (TOTAL_URL, BY_CONTRACT_URL):
        got = fetch(url, store, session, timeout=120)
        if got.status != 200 or len(got.content) < 1000:
            print(f"Download failed: status {got.status}, {len(got.content):,} bytes from {url}")
            return 1
        files[url] = got.content
    digest = hashlib.sha256(b"".join(files[u] for u in (TOTAL_URL, BY_CONTRACT_URL))).hexdigest()
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    if state.get("sha256") == digest and OUT.exists():
        print(f"Unchanged since {state.get('retrieved_at', '?')}; nothing to do.")
        return 0
    try:
        table = combine(read_total(files[TOTAL_URL]), read_by_contract(files[BY_CONTRACT_URL]))
    except ValueError as exc:
        print(f"Layout check failed: {exc}")
        return 1
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    last_month = f"{table.index.max():%Y-%m}"
    seen = state.get("last_month_seen_at", "") if state.get("last_month") == last_month else (now if state else "")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    table.reset_index().assign(month=lambda t: t["month"].dt.strftime("%Y-%m-%d")).to_csv(OUT, index=False)
    STATE.write_text(json.dumps({
        "urls": [TOTAL_URL, BY_CONTRACT_URL], "sha256": digest, "retrieved_at": now,
        "first_month": f"{table.index.min():%Y-%m}", "last_month": last_month, "last_month_seen_at": seen,
    }, indent=1) + "\n")
    print(f"Wrote {len(table)} months to {OUT.relative_to(ROOT)}; latest:")
    recent = table.tail(4).copy()
    recent["12m_change_%"] = (table["total"] / table["total"].shift(12) - 1).mul(100).round(2).tail(4)
    print(recent.to_string())
    return 0


if __name__ == "__main__":
    sys.exit(main())
