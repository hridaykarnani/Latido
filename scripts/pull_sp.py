"""Update data/sp/contributors.csv from the Superintendencia de Pensiones' spreadsheets.

Usage:  python scripts/pull_sp.py
Runs in the bde workflow (the morning pull and task sp). It also updates data/sp/claims.csv, the accepted claims for
unemployment-insurance benefits (solicitudes1.xlsx), data/sp/extra_payments_trigger.csv and data/sp/pay.csv, the
contributors' average and median taxable pay (remuneracion.xls), each on its own: a failure there leaves the
contributors alone.
Both contributors spreadsheets are archived raw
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

from chilelatido.sp import (BY_CONTRACT_URL, CLAIMS_URL, PAY_URL, TOTAL_URL, TRIGGER_URL, combine,  # noqa: E402
                            read_by_contract, read_claims, read_pay, read_total, read_trigger)
from chilelatido.vintage import VintageStore  # noqa: E402
from chilelatido.web import fetch  # noqa: E402

OUT = ROOT / "data" / "sp" / "contributors.csv"
STATE = ROOT / "data" / "sp" / "source.json"
CLAIMS_OUT = ROOT / "data" / "sp" / "claims.csv"
CLAIMS_STATE = ROOT / "data" / "sp" / "claims_source.json"


def update_claims(store: VintageStore, session: requests.Session) -> None:
    """Accepted unemployment-insurance claims (data/sp/claims.csv); a failure here is reported and leaves the
    contributors alone."""
    got = fetch(CLAIMS_URL, store, session, timeout=120)
    if got.status != 200 or len(got.content) < 1000:
        print(f"Claims: download failed, status {got.status}, {len(got.content):,} bytes")
        return
    digest = hashlib.sha256(got.content).hexdigest()
    state = json.loads(CLAIMS_STATE.read_text()) if CLAIMS_STATE.exists() else {}
    if state.get("sha256") == digest and CLAIMS_OUT.exists():
        print(f"Claims unchanged since {state.get('retrieved_at', '?')}.")
        return
    try:
        claims = read_claims(got.content)
    except ValueError as exc:
        print(f"Claims: layout check failed: {exc}")
        return
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    last_month = f"{claims.index.max():%Y-%m}"
    seen = state.get("last_month_seen_at", "") if state.get("last_month") == last_month else (now if state else "")
    CLAIMS_OUT.parent.mkdir(parents=True, exist_ok=True)
    claims.rename_axis("month").reset_index().assign(month=lambda t: t["month"].dt.strftime("%Y-%m-%d")).to_csv(
        CLAIMS_OUT, index=False)
    CLAIMS_STATE.write_text(json.dumps({"url": CLAIMS_URL, "sha256": digest, "retrieved_at": now,
                                        "first_month": f"{claims.index.min():%Y-%m}", "last_month": last_month,
                                        "last_month_seen_at": seen}, indent=1) + "\n")
    recent = claims.tail(4).to_frame()
    recent["12m_change_%"] = (claims / claims.shift(12) - 1).mul(100).round(2).tail(4)
    print(f"Claims: wrote {len(claims)} months to {CLAIMS_OUT.relative_to(ROOT)}; latest:")
    print(recent.to_string())


PAY_OUT = ROOT / "data" / "sp" / "pay.csv"
PAY_STATE = ROOT / "data" / "sp" / "pay_source.json"


def update_pay(store: VintageStore, session: requests.Session) -> None:
    """Average and median taxable pay of the contributors (data/sp/pay.csv); a failure here is reported and leaves the
    other files alone."""
    got = fetch(PAY_URL, store, session, timeout=120)
    if got.status != 200 or len(got.content) < 1000:
        print(f"Taxable pay: download failed, status {got.status}, {len(got.content):,} bytes")
        return
    digest = hashlib.sha256(got.content).hexdigest()
    state = json.loads(PAY_STATE.read_text()) if PAY_STATE.exists() else {}
    if state.get("sha256") == digest and PAY_OUT.exists():
        print(f"Taxable pay unchanged since {state.get('retrieved_at', '?')}.")
        return
    try:
        pay = read_pay(got.content)
    except ValueError as exc:
        print(f"Taxable pay: layout check failed: {exc}")
        return
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    last_month = f"{pay.index.max():%Y-%m}"
    seen = state.get("last_month_seen_at", "") if state.get("last_month") == last_month else (now if state else "")
    PAY_OUT.parent.mkdir(parents=True, exist_ok=True)
    pay.reset_index().assign(month=lambda t: t["month"].dt.strftime("%Y-%m-%d")).to_csv(PAY_OUT, index=False,
                                                                                         float_format="%.1f")
    PAY_STATE.write_text(json.dumps({"url": PAY_URL, "sha256": digest, "retrieved_at": now,
                                     "first_month": f"{pay.index.min():%Y-%m}", "last_month": last_month,
                                     "last_month_seen_at": seen}, indent=1) + "\n")
    recent = pay[["avg_total", "med_total", "med_men", "med_women"]].tail(4).copy()
    recent["avg_12m_%"] = (pay["avg_total"] / pay["avg_total"].shift(12) - 1).mul(100).round(2).tail(4)
    recent["med_12m_%"] = (pay["med_total"] / pay["med_total"].shift(12) - 1).mul(100).round(2).tail(4)
    print(f"Taxable pay: wrote {len(pay)} months to {PAY_OUT.relative_to(ROOT)}; latest:")
    print(recent.round(0).to_string())


TRIGGER_OUT = ROOT / "data" / "sp" / "extra_payments_trigger.csv"


def update_trigger(store: VintageStore, session: requests.Session) -> None:
    """The extra-payments trigger (data/sp/extra_payments_trigger.csv); a failure here is reported and changes nothing."""
    got = fetch(TRIGGER_URL, store, session, timeout=120)
    if got.status != 200 or len(got.content) < 1000:
        print(f"Extra-payments trigger: download failed, status {got.status}, {len(got.content):,} bytes")
        return
    try:
        table = read_trigger(got.content)
    except ValueError as exc:
        print(f"Extra-payments trigger: layout check failed: {exc}")
        return
    TRIGGER_OUT.parent.mkdir(parents=True, exist_ok=True)
    table.reset_index().assign(month=lambda t: t["month"].dt.strftime("%Y-%m-%d")).round(6).to_csv(TRIGGER_OUT, index=False)
    print(f"Extra-payments trigger: {len(table)} quarters; latest:")
    print(table.tail(3).round(2).to_string())


def main() -> int:
    store = VintageStore(ROOT / "data" / "vintages")
    session = requests.Session()
    update_claims(store, session)
    update_trigger(store, session)
    update_pay(store, session)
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
