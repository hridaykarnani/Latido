"""Trade credit between firms (the Banco Central's ICCE, from electronic invoices): over the last 12 months, the share
of domestic sales between firms paid on the spot and at more than 30 days, and the average term of sales on credit
(each tranche's average term weighted by its sales), rebuilt from the committed monthly series.

Benchmark: the Banco Central's technical note on the ICCE (November 2023) reports for 2022 that sales with up to 30
days of credit were 60% of the total (tolerance one percentage point) and that 77% of sales had some credit (one and
a half: the data have been revised since)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

from _common import benchmark, entry, series  # noqa: E402

SPOT, UP_TO_30, OVER_30 = "d000", "d030", ("d060", "d090", "d091")
CREDIT = (UP_TO_30,) + OVER_30


def amounts(root: Path) -> pd.DataFrame:
    frame = pd.DataFrame({k: series(root, f"icce_amount_{k}") for k in (SPOT,) + CREDIT})
    return frame.dropna()


def build(root: Path) -> dict:
    sales = amounts(root)
    if sales.empty or len(sales) < 12:
        return {}
    last12 = sales.tail(12)
    month = last12.index[-1]
    total = last12.to_numpy().sum()
    out = {"icce_spot_share_12m": entry(month, last12[SPOT].sum() / total * 100),
           "icce_over30_share_12m": entry(month, last12[list(OVER_30)].to_numpy().sum() / total * 100)}
    terms = pd.DataFrame({k: series(root, f"icce_term_{k}") for k in CREDIT}).reindex(last12.index)
    if not terms.isna().any().any():
        weighted = sum((last12[k] * terms[k]).sum() for k in CREDIT)
        out["icce_credit_term_12m"] = entry(month, weighted / last12[list(CREDIT)].to_numpy().sum())
    return {k: v for k, v in out.items() if v}


def benchmarks(root: Path) -> list:
    sales = amounts(root)
    if sales.empty:
        return []
    year = sales[sales.index.year == 2022]
    if len(year) != 12:
        return []
    total = year.to_numpy().sum()
    day = "2022-12-01"
    up_to_30 = year[UP_TO_30].sum() / total * 100
    with_credit = year[list(CREDIT)].to_numpy().sum() / total * 100
    return [b for b in (
        benchmark("Ventas a crédito de hasta 30 días, % de las ventas de 2022 (nota técnica del Banco Central: 60%)",
                  "Sales on credit of up to 30 days, % of 2022 sales (Banco Central technical note: 60%)",
                  entry(day, up_to_30), entry(day, 60.0), 1.0),
        benchmark("Ventas con algún plazo de crédito, % de las ventas de 2022 (nota técnica del Banco Central: 77%)",
                  "Sales with some credit, % of 2022 sales (Banco Central technical note: 77%)",
                  entry(day, with_credit), entry(day, 77.0), 1.5),
    ) if b]
