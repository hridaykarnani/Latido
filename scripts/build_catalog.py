"""Download the full BDE series catalog into registry/bde_catalog.csv.

One SearchSeries call per frequency (four calls). Run it again whenever you want to pick
up new series; the raw responses are archived under data/vintages/bde-catalog.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402

from chilelatido.bde import FREQUENCIES, BDEClient, BDEError, InvalidCredentials  # noqa: E402
from chilelatido.vintage import VintageStore  # noqa: E402

COLUMNS = [
    "seriesId",
    "frequency",
    "frequencyCode",
    "spanishTitle",
    "englishTitle",
    "firstObservation",
    "lastObservation",
    "updatedAt",
    "createdAt",
]


def main() -> int:
    try:
        client = BDEClient(store=VintageStore(ROOT / "data" / "vintages"))
    except InvalidCredentials as exc:
        print(exc)
        return 2
    frames = []
    for freq in FREQUENCIES:
        try:
            frame = client.search(freq)
        except BDEError as exc:
            print(f"{freq}: failed ({exc})")
            return 1
        print(f"{freq:<10} {len(frame):>7,} series")
        frames.append(frame)
    catalog = pd.concat(frames, ignore_index=True)
    catalog = catalog[[c for c in COLUMNS if c in catalog.columns]].sort_values("seriesId")
    out = ROOT / "registry" / "bde_catalog.csv"
    out.parent.mkdir(exist_ok=True)
    catalog.to_csv(out, index=False, date_format="%Y-%m-%d")
    print(f"Wrote {len(catalog):,} series to {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
