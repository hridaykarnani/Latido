"""Fuel prices on Inflación (chilelatido.site.fuel). The prices here are synthetic."""

import re

import numpy as np
import pandas as pd

from chilelatido.cne import ORDER
from chilelatido.site.data import Data
from chilelatido.site.fmt import EN, ES, F
from chilelatido.site.fuel import fuel_section


def write_prices(root, months: int = 30):
    rows = []
    for k, month in enumerate(pd.date_range("2024-07-01", periods=months, freq="MS")):
        for fuel, base in (("gasoline_93", 1200.0), ("diesel", 1000.0), ("kerosene", 1050.0)):
            prices = {code: base * (1 + 0.01 * k) + 10 * j for j, code in enumerate(ORDER)}
            rows.append({"month": month.strftime("%Y-%m-%d"), "fuel": fuel, **prices})
    path = root / "cne" / "fuel_prices.csv"
    path.parent.mkdir(parents=True)
    pd.DataFrame(rows).to_csv(path, index=False)


def test_the_section_reads_santiago_and_ranks_the_regions(tmp_path):
    (tmp_path / "series").mkdir()
    write_prices(tmp_path)
    d = Data(tmp_path / "series")
    es = fuel_section(d, F(ES))
    assert es.id == "combustibles" and "dic 2026" in es.panels[0].reading
    assert "$1.548 en las estaciones de la Región Metropolitana" in re.sub(r"\s+", " ", es.panels[0].reading)
    assert ";" not in es.panels[0].reading
    rows = es.bars[0].rows
    assert rows[0].label == "Magallanes" and rows[-1].label == "Metropolitana" and rows[-1].highlight
    en = fuel_section(d, F(EN))
    assert "1,548 pesos" in en.panels[0].reading and "$" not in en.panels[0].reading


def test_the_section_stays_off_without_the_file(tmp_path):
    assert fuel_section(Data(tmp_path / "series"), F(ES)) is None
