import importlib.util
from pathlib import Path

import pandas as pd

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "find_series.py"
spec = importlib.util.spec_from_file_location("find_series", SCRIPT)
find_series = importlib.util.module_from_spec(spec)
spec.loader.exec_module(find_series)

CATALOG = pd.DataFrame(
    {
        "seriesId": ["A", "B"],
        "frequency": ["MONTHLY", "DAILY"],
        "spanishTitle": ["Imacec no minero, desestacionalizado", "Tipo de cambio observado"],
        "englishTitle": ["Non-mining Imacec, seasonally adjusted", "Observed exchange rate"],
    }
)


def test_all_terms_must_match_ignoring_case():
    assert list(find_series.search(CATALOG, ["IMACEC", "no minero"])["seriesId"]) == ["A"]


def test_accents_are_ignored_in_queries():
    assert list(find_series.search(CATALOG, ["desestacionalizádo"])["seriesId"]) == ["A"]


def test_frequency_filter():
    assert find_series.search(CATALOG, ["imacec"], "DAILY").empty
    assert list(find_series.search(CATALOG, ["cambio"], "daily")["seriesId"]) == ["B"]


def test_english_titles_are_searched():
    assert list(find_series.search(CATALOG, ["exchange rate"])["seriesId"]) == ["B"]
