"""Search the BDE catalog by keywords. Matching ignores accents and case.

Every term must appear in the Spanish or English title. Examples:
  python scripts/find_series.py imacec "no minero"
  python scripts/find_series.py desocupacion --freq MONTHLY
  python scripts/find_series.py swap promedio camara --freq DAILY
Run scripts/build_catalog.py first.
"""

from __future__ import annotations

import argparse
import sys
import unicodedata
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "registry" / "bde_catalog.csv"
FREQUENCIES = ("DAILY", "MONTHLY", "QUARTERLY", "ANNUAL")


def fold(text: str) -> str:
    """Lower-case and strip accents, so 'desocupación' matches 'desocupacion'."""
    normalized = unicodedata.normalize("NFKD", str(text))
    return "".join(c for c in normalized if not unicodedata.combining(c)).lower()


def search(catalog: pd.DataFrame, terms: list[str], freq: str | None = None) -> pd.DataFrame:
    titles = (
        catalog["spanishTitle"].fillna("") + " | " + catalog["englishTitle"].fillna("")
    ).map(fold)
    mask = pd.Series(True, index=catalog.index)
    for term in terms:
        mask &= titles.str.contains(fold(term), regex=False)
    if freq:
        mask &= catalog["frequency"].fillna("").str.upper() == freq.upper()
    return catalog[mask]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("terms", nargs="+", help="words that must all appear in the title")
    parser.add_argument("--freq", choices=FREQUENCIES)
    parser.add_argument("--limit", type=int, default=40)
    args = parser.parse_args(argv)
    if not CATALOG.exists():
        print("No catalog yet. Run: python scripts/build_catalog.py")
        return 1
    catalog = pd.read_csv(CATALOG, dtype=str)
    hits = search(catalog, args.terms, args.freq)
    for _, row in hits.head(args.limit).iterrows():
        print(
            f"{row['seriesId']:<42} {row.get('frequency', ''):<9} "
            f"last {row.get('lastObservation', '')}  {row['spanishTitle']}"
        )
    shown = f", showing the first {args.limit}" if len(hits) > args.limit else ""
    print(f"{len(hits)} match(es){shown}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
