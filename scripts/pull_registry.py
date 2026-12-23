"""Pull every BDE series in registry/core_series.csv into the vintage store and data/series/.

Usage:  python scripts/pull_registry.py [--full] [--keys uf,tpm]
Needs:  BCCHAPI_TOKEN in the environment (in practice this runs in the bde GitHub workflow).

Raw responses are archived under data/vintages/bde/<code>/ before anything is transformed;
unchanged responses are not archived again, but every run is logged under
data/vintages/_runs/. Exit codes: 0 all pulled, 1 some series failed, 2 token missing or
rejected.
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402

from chilelatido.bde import BDEClient, InvalidCredentials  # noqa: E402
from chilelatido.pull import pull_registry, write_run_log  # noqa: E402
from chilelatido.vintage import VintageStore  # noqa: E402

REGISTRY = ROOT / "registry" / "core_series.csv"
CATALOG = ROOT / "registry" / "bde_catalog.csv"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--full", action="store_true", help="pull daily series in full, not just the recent window")
    parser.add_argument("--keys", help="comma-separated registry keys (default: every BDE row)")
    parser.add_argument("--series-dir", default=str(ROOT / "data" / "series"))
    parser.add_argument("--vintages", default=str(ROOT / "data" / "vintages"))
    args = parser.parse_args(argv)

    registry = pd.read_csv(REGISTRY, dtype=str).fillna("")
    frequency = {}
    if CATALOG.exists():
        catalog = pd.read_csv(CATALOG, dtype=str, usecols=["seriesId", "frequency"])
        frequency = dict(zip(catalog["seriesId"], catalog["frequency"]))
    store = VintageStore(args.vintages)
    try:
        client = BDEClient()
    except InvalidCredentials as exc:
        print(exc)
        return 2

    started = datetime.now(timezone.utc)
    keys = [k.strip() for k in args.keys.split(",")] if args.keys else None
    try:
        outcomes = pull_registry(
            client,
            store,
            registry,
            series_root=args.series_dir,
            catalog_frequency=frequency,
            full=args.full,
            keys=keys,
        )
    except InvalidCredentials as exc:
        print(exc)
        return 2
    except ValueError as exc:
        print(exc)
        return 1
    write_run_log(outcomes, store, started)

    counts = Counter(o.status for o in outcomes)
    print(f"{len(outcomes)} series: {counts['saved']} changed, {counts['unchanged']} unchanged, {counts['error']} failed")
    for outcome in outcomes:
        if outcome.status == "error" or outcome.message:
            print(f"  {outcome.key} ({outcome.code}): {outcome.status}: {outcome.message}")
    return 1 if counts["error"] else 0


if __name__ == "__main__":
    sys.exit(main())
