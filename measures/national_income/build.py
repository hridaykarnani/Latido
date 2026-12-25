"""Real gross national disposable income beside real GDP: each quarter against the same quarter a year earlier (both
unadjusted, chained volumes, 2018 reference), the gap between the two, and their growth since 2019 as sums of four
quarters. Keys: gndi_real (Banco Central, F033.INR.FLU.R.CLP.EP18.0.T) and gdp_q."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

from _common import benchmark, entry, latest, series  # noqa: E402


def yearly(s: pd.Series) -> pd.Series:
    if len(s) < 5:
        return pd.Series(dtype=float)
    s = s.asfreq("QS")
    return ((s / s.shift(4) - 1) * 100).dropna()


def since_2019(s: pd.Series) -> pd.Series:
    s = s.asfreq("QS")
    total = s.rolling(4).sum()
    base = s[s.index.year == 2019]
    return (total / base.sum() * 100 - 100).dropna() if len(base) == 4 else pd.Series(dtype=float)


def build(root: Path) -> dict:
    income, gdp = yearly(series(root, "gndi_real")), yearly(series(root, "gdp_q"))
    both = pd.concat({"income": income, "gdp": gdp}, axis=1).dropna()
    if both.empty:
        return {}
    out = {"national_income_yoy": latest(both["income"]), "national_income_gdp_yoy": latest(both["gdp"]),
           "national_income_gap": latest(both["income"] - both["gdp"])}
    growth = pd.concat({"income": since_2019(series(root, "gndi_real")), "gdp": since_2019(series(root, "gdp_q"))},
                       axis=1).dropna()
    if not growth.empty:
        out["national_income_since_2019"] = latest(growth["income"])
        out["national_income_gdp_since_2019"] = latest(growth["gdp"])
    return out


def benchmarks(root: Path) -> list:
    income = yearly(series(root, "gndi_real"))
    q3 = pd.Timestamp("2026-07-01")
    if q3 not in income.index:
        return []
    # The Banco Central's national accounts report for the third quarter of 2026 (November 18, 2026): real gross
    # national disposable income fell 0.3% on a year earlier.
    return [benchmark("Ingreso nacional bruto disponible real, 3er trim. 2026 frente a un año antes (informe de Cuentas "
                      "Nacionales del Banco Central)",
                      "Real gross national disposable income, Q3 2026 on a year earlier (Banco Central national accounts "
                      "report)", entry(q3, income[q3]), entry(q3, -0.3), 0.05)]


if __name__ == "__main__":
    import json

    root = Path(__file__).resolve().parents[2] / "data"
    print(json.dumps({"build": build(root), "benchmarks": benchmarks(root)}, indent=1, ensure_ascii=False))
