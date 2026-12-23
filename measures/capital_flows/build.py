"""Capital flows: foreign direct investment in Chile over the last 12 months (the monthly financial account's direct
investment liabilities, fa_fdi_liabilities, summed over 12 months, US$ millions) at the latest month that FDI,
non-residents' portfolio investment and pension funds' portfolio investment all have, as the Comercio page shows it;
and the net international investment position as a share of GDP (niip_gdp), at its latest quarter.
Benchmarks: the monthly flows summed over the 12 months to the end of a quarter against the Banco Central's own
quarterly 12-month figures (direct investment liabilities, and the financial account excluding reserves)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

from _common import benchmark, entry, latest, series  # noqa: E402

FLOWS = ["fa_fdi_liabilities", "fa_portfolio_liabilities", "fa_pension_portfolio"]


def twelve_months(s: pd.Series) -> pd.Series:
    """Sums of 12 consecutive months (a missing month leaves the sums that would include it out)."""
    s = s.copy()
    s.index = s.index.to_period("M").to_timestamp()
    s = s.groupby(level=0).last().asfreq("MS")
    return s.rolling(12, min_periods=12).sum().dropna()


def build(root: Path) -> dict:
    out = {}
    flows = {key: series(root, key) for key in FLOWS}
    if all(len(s) >= 12 for s in flows.values()):
        sums = {key: twelve_months(s) for key, s in flows.items()}
        when = min(s.index[-1] for s in sums.values())
        fdi = sums["fa_fdi_liabilities"]
        out["fdi_12m"] = entry(when, fdi.get(when))
    out["niip_gdp"] = latest(series(root, "niip_gdp"))
    return {k: v for k, v in out.items() if v}


def benchmarks(root: Path) -> list:
    out = []
    pairs = [
        ("fa_fdi_liabilities", None, "fdi_liabilities_12m_q",
         "Inversión directa en Chile, suma de 12 meses de los datos mensuales frente a la cifra trimestral",
         "Direct investment in Chile, 12-month sum of the monthly data against the quarterly figure"),
        ("fa_total", "fa_reserves", "fa_ex_reserves_12m_q",
         "Cuenta financiera sin reservas, suma de 12 meses de los datos mensuales frente a la cifra trimestral",
         "Financial account excluding reserves, 12-month sum of the monthly data against the quarterly figure"),
    ]
    for key, minus, quarterly_key, label_es, label_en in pairs:
        monthly, quarterly = series(root, key), series(root, quarterly_key)
        if minus is not None:
            other = series(root, minus)
            monthly = (monthly - other).dropna() if len(other) else pd.Series(dtype=float)
        if len(monthly) < 12 or quarterly.empty:
            continue
        sums = twelve_months(monthly)
        quarter = quarterly.index[-1]  # dated by the quarter's first month
        end = quarter + pd.DateOffset(months=2)
        if end not in sums.index:
            continue
        official = float(quarterly.iloc[-1])
        # Both dated by the quarter's last month: the 12 months to the end of that quarter.
        out.append(benchmark(label_es, label_en, entry(end, sums[end]), entry(end, official),
                             max(1.0, 0.005 * abs(official))))
    return [b for b in out if b]


if __name__ == "__main__":
    import json

    root = Path(__file__).resolve().parents[2] / "data"
    print(json.dumps({"build": build(root), "benchmarks": benchmarks(root)}, indent=1, ensure_ascii=False))
