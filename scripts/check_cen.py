"""Check the CEN key: is it set, does the public information API (SIP) accept it, and what does a day look like.

Usage:  python scripts/check_cen.py [--date YYYY-MM-DD]
Reads the key from CEN_SIP_KEY and never prints it. Asks generacion-real/v3/getDailySum for a recent day (by default
the day before yesterday, Santiago time, since the last days are published with a lag) and shows the HTTP status,
the shape of the answer and the day's total by technology. Exit codes: 0 the key works, 1 it does not, 2 no key.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from chilelatido.cen import CENClient, daily_total, get_key, redact  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=(datetime.now(timezone(timedelta(hours=-3))).date() - timedelta(days=2)).isoformat())
    args = parser.parse_args(argv)
    key = get_key()
    if not key:
        print("No key: the secret CEN_SIP_KEY is empty or missing in this run.")
        return 2
    print(f"Key present ({len(key)} characters). Day asked: {args.date}.")
    client = CENClient(key)
    answer = client.get("/generacion-real/v3/getDailySum", date=args.date)
    print(f"generacion-real/v3/getDailySum: HTTP {answer.status}" + (f" ({answer.error})" if answer.error else ""))
    if answer.status != 200:
        return 1
    total, parts = daily_total(answer)
    shape = type(answer.data).__name__
    sample = json.dumps(answer.data, ensure_ascii=False)[:600]
    print(f"Answer: {shape}; first characters: {redact(sample, key)}")
    if total is not None:
        print(f"Total {total:,.1f} over {len(parts)} technologies: " +
              ", ".join(f"{name} {value:,.1f}" for name, value in sorted(parts.items(), key=lambda kv: -kv[1])[:8]))
    demand = client.get("/demanda-real-estimada/v4/findByDate", startDate=args.date, endDate=args.date, page=1, limit=5)
    print(f"demanda-real-estimada/v4/findByDate: HTTP {demand.status}" + (f" ({demand.error})" if demand.error else ""))
    if demand.status == 200:
        print("First characters: " + redact(json.dumps(demand.data, ensure_ascii=False)[:600], key))
    return 0


if __name__ == "__main__":
    sys.exit(main())
