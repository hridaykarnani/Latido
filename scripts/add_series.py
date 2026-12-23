"""Add a BDE series to registry/core_series.csv, taking its title from the catalog.

Usage:
  python scripts/add_series.py KEY CODE --indicator "Short English name" --block prices \
      [--after OTHER_KEY] [--notes "extra note"] [--search-terms "a;b"]

Refuses codes that are not in registry/bde_catalog.csv (never guess a code) and keys that
already exist. The catalog's Spanish title goes into notes, as CLAUDE.md rule 4 asks.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "registry" / "core_series.csv"
CATALOG = ROOT / "registry" / "bde_catalog.csv"


def add_row(
    registry: pd.DataFrame,
    catalog: pd.DataFrame,
    *,
    key: str,
    code: str,
    indicator: str,
    block: str,
    notes: str = "",
    search_terms: str = "",
    after: str | None = None,
) -> pd.DataFrame:
    """Return the registry with one new BDE row. Raises ValueError on a bad key or code."""
    if key in set(registry["key"]):
        raise ValueError(f"key {key!r} is already in the registry")
    titles = catalog.set_index("seriesId")["spanishTitle"]
    if code not in titles.index:
        raise ValueError(f"{code} is not in the catalog; find codes with scripts/find_series.py")
    row = {column: "" for column in registry.columns}
    row.update(
        key=key,
        indicator=indicator,
        block=block,
        source="BDE",
        bde_code=code,
        search_terms=search_terms,
        notes="; ".join(p for p in (f"catalog: {titles[code]}", notes) if p),
    )
    position = len(registry)
    if after is not None:
        matches = registry.index[registry["key"] == after]
        if len(matches) == 0:
            raise ValueError(f"--after key {after!r} is not in the registry")
        position = registry.index.get_loc(matches[0]) + 1
    top, bottom = registry.iloc[:position], registry.iloc[position:]
    return pd.concat([top, pd.DataFrame([row]), bottom], ignore_index=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("key")
    parser.add_argument("code")
    parser.add_argument("--indicator", required=True)
    parser.add_argument("--block", required=True)
    parser.add_argument("--notes", default="")
    parser.add_argument("--search-terms", default="")
    parser.add_argument("--after")
    args = parser.parse_args(argv)
    registry = pd.read_csv(REGISTRY, dtype=str).fillna("")
    catalog = pd.read_csv(CATALOG, dtype=str, usecols=["seriesId", "spanishTitle"])
    try:
        updated = add_row(
            registry,
            catalog,
            key=args.key,
            code=args.code,
            indicator=args.indicator,
            block=args.block,
            notes=args.notes,
            search_terms=args.search_terms,
            after=args.after,
        )
    except ValueError as exc:
        print(exc)
        return 1
    updated.to_csv(REGISTRY, index=False)
    print(f"Added {args.key} = {args.code}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
