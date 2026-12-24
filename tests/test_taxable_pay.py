"""Taxable pay on Empleo, Salarios (chilelatido.site.taxable_pay). The figures here are synthetic."""

import re

import numpy as np
import pandas as pd

from chilelatido.site.data import Data
from chilelatido.site.fmt import EN, ES, F
from chilelatido.site.taxable_pay import taxable_pay_panels
from chilelatido.tidy import write_series


def write_pay(root, months: int = 41):
    index = pd.date_range("2023-01-01", periods=months, freq="MS")  # to May 2026
    growth = 1.05 ** (np.arange(months) / 12)
    frame = pd.DataFrame({"month": index.strftime("%Y-%m-%d"), "avg_total": 1_200_000 * growth,
                          "med_total": 850_000 * growth, "med_men": 930_000 * growth, "med_women": 760_000 * growth})
    path = root / "sp" / "pay.csv"
    path.parent.mkdir(parents=True)
    frame.to_csv(path, index=False)


def test_pay_against_ines_index_and_the_gap_between_women_and_men(tmp_path):
    write_pay(tmp_path)
    ir = pd.Series(100 * 1.07 ** (np.arange(48) / 12), index=pd.date_range("2023-01-01", periods=48, freq="MS"))
    write_series("wages_ir", ir, tmp_path / "series")  # runs to December 2026, past the pay data
    d = Data(tmp_path / "series")
    pay, gap = taxable_pay_panels(d, F(ES))
    text = re.sub(r"\s+", " ", pay.reading)
    assert "En may 2026" in text and "5,0% más que un año antes" in text and "subió 7,0% en 12 meses" in text
    assert ";" not in text + gap.reading
    ir_line = pay.charts[0].csv.splitlines()
    assert ir_line[-1].startswith("2026-05-01")  # INE's line stops at the same month
    assert "81,7%" in gap.reading
    english = taxable_pay_panels(d, F(EN))
    assert "pesos a month" in english[0].reading and "$" not in english[0].reading


def test_no_panels_without_the_file(tmp_path):
    assert taxable_pay_panels(Data(tmp_path / "series"), F(ES)) == []
