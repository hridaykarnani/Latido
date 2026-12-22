"""Registry checks against the committed catalog (offline: both files are in the repository)."""

from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "registry" / "core_series.csv"
CATALOG = ROOT / "registry" / "bde_catalog.csv"


@pytest.fixture(scope="module")
def registry():
    return pd.read_csv(REGISTRY, dtype=str).fillna("")


def test_keys_are_unique(registry):
    assert registry["key"].is_unique


def test_every_bde_row_has_a_code(registry):
    missing = registry[(registry["source"] == "BDE") & (registry["bde_code"] == "")]
    assert missing.empty, f"BDE rows without a code: {list(missing['key'])}"


@pytest.mark.skipif(not CATALOG.exists(), reason="catalog not built yet")
def test_every_code_is_in_the_catalog(registry):
    catalog = set(pd.read_csv(CATALOG, dtype=str, usecols=["seriesId"])["seriesId"])
    codes = registry.loc[registry["bde_code"] != "", ["key", "bde_code"]]
    unknown = codes[~codes["bde_code"].isin(catalog)]
    assert unknown.empty, f"codes not in the catalog (never guess a code): {unknown.values.tolist()}"
