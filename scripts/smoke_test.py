"""Check that your BDE token works: fetch the observed dollar for the last 30 days.

Usage:  python scripts/smoke_test.py
Needs:  BCCHAPI_TOKEN in the environment. Never paste the token into code or chat.
"""

from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from chilelatido.bde import BDEClient, BDEError, InvalidCredentials  # noqa: E402

OBSERVED_DOLLAR = "F073.TCO.PRE.Z.D"  # code given on the BCCh's API help page


def main() -> int:
    try:
        client = BDEClient()
    except InvalidCredentials as exc:
        print(exc)
        return 2
    end = date.today()
    start = end - timedelta(days=30)
    try:
        result = client.get_series(OBSERVED_DOLLAR, start, end, snapshot=False)
    except InvalidCredentials:
        print(
            "The BDE rejected the token. Check it at the BDE under Mi Cuenta > Apikey Token;"
            " tokens expire one year after the API is enabled (Renovar Token renews it)."
        )
        return 1
    except BDEError as exc:
        print(f"Request failed: {exc}")
        return 1
    values = result.data.dropna()
    print(f"OK  {result.code}  {result.title_en or result.title_es}")
    print(f"{len(values)} observations between {start} and {end}; the last five:")
    for when, value in values.tail(5).items():
        print(f"  {when:%Y-%m-%d}  {value:,.2f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
