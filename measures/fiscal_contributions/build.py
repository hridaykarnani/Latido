"""What drives real tax revenue and spending: the real change of 12-month sums against the 12 months before (each sum
deflated by the average CPI of its months) and each part's contribution in percentage points, which add up to it.
Tax revenue is the budgetary central government's (IVA, income taxes, specific taxes, and foreign trade, legal acts and
other taxes together); spending is the total central government's (subsidies and grants, pension benefits, personnel,
investment and capital transfers, and goods and services, interest and other together).
Checked by hand on December 23, 2026: the same method for the calendar year 2023 gives tax revenue -16.6% real, as
Dipres's table of the budgetary central government's operations (Cuadro 7, 2023/2022) reports; that table is not in the
committed data, so there is no automatic benchmark."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

from _common import entry, series  # noqa: E402

TAXES = {
    "vat": ["fiscal_tax_vat"],
    "income": ["fiscal_tax_income"],
    "specific": ["fiscal_tax_specific"],
    "other": ["fiscal_tax_trade", "fiscal_tax_acts", "fiscal_tax_other"],
}
SPENDING = {
    "subsidies": ["fiscal_subsidies"],
    "pensions": ["fiscal_pensions"],
    "personnel": ["fiscal_personnel"],
    "capital": ["fiscal_investment", "fiscal_capital_transfers"],
    "other": ["fiscal_goods_services", "fiscal_interest", "fiscal_other_spending"],
}


def monthly(root: Path, key: str) -> pd.Series:
    s = series(root, key)
    if s.empty:
        return s
    s.index = s.index.to_period("M")
    return s.groupby(level=0).last()


def contributions(root: Path, parts: dict[str, list[str]]) -> tuple[pd.Period, dict[str, float]] | None:
    cpi = monthly(root, "cpi_index")
    real = {}
    for name, keys in parts.items():
        flows = [monthly(root, k) for k in keys]
        if any(f.empty for f in flows):
            return None
        joined = pd.concat(flows, axis=1, join="inner").sum(axis=1)
        joined = joined.reindex(pd.period_range(joined.index[0], joined.index[-1], freq="M"))
        sums = joined.rolling(12, min_periods=12).sum()
        prices = cpi.reindex(sums.index).rolling(12, min_periods=12).mean()
        real[name] = sums / prices
    frame = pd.DataFrame(real).dropna()
    if len(frame) < 13:
        return None
    month = frame.index[-1]
    now, before = frame.loc[month], frame.loc[month - 12]
    base = before.sum()
    out = {name: (now[name] - before[name]) / base * 100 for name in parts}
    out["total"] = (now.sum() / base - 1) * 100
    return month, out


def build(root: Path) -> dict:
    out = {}
    for prefix, parts in (("tax", TAXES), ("spending", SPENDING)):
        result = contributions(root, parts)
        if result is None:
            continue
        month, values = result
        when = month.to_timestamp()
        out[f"{prefix}_real_12m"] = entry(when, values["total"])
        for name, value in values.items():
            if name != "total":
                out[f"{prefix}_contribution_{name}"] = entry(when, value)
    return {k: v for k, v in out.items() if v}


if __name__ == "__main__":
    import json

    print(json.dumps(build(Path(__file__).resolve().parents[2] / "data"), indent=1))
