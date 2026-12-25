"""The risk monitor's percentiles and the recession signals' readings, rebuilt with plain pandas.

Percentile: the share of an indicator's own history (months or quarters) with a value as risky as the latest or less,
so 100 is the riskiest on record. Higher is riskier for debt, delinquency, uncertainty, stress and spreads. Lower is
riskier for the yield curve (10 minus 2 years), lending standards (net % of banks easing), the current account and the
net international investment position. Rebuilt here: the indicators read straight from a source file (the BDE series,
the CMF's delinquency workbook, JP Morgan's EMBIG through Peru's central bank). Signals: the monthly 10-minus-2 spread,
copper's 12-month change, the IMCE, the IPEC's change over 12 months and the EMBIG's change over 12 months."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

from _common import entry, latest, series  # noqa: E402


def months(s: pd.Series, how: str = "mean") -> pd.Series:
    if s.empty:
        return s
    g = s.groupby(s.index.to_period("M"))
    out = g.mean() if how == "mean" else g.last()
    out.index = out.index.to_timestamp()
    return out


def quarters(s: pd.Series) -> pd.Series:
    if s.empty:
        return s
    s = s.copy()
    s.index = s.index.to_period("Q").to_timestamp()
    return s[~s.index.duplicated(keep="last")]


def percentile(s: pd.Series, higher_is_riskier: bool) -> dict | None:
    s = s.dropna()
    if len(s) < 12:
        return None
    v = s.iloc[-1]
    share = (s <= v).mean() if higher_is_riskier else (s >= v).mean()
    return entry(s.index[-1], share * 100)


def table(root: Path, name: str, column: str, date: str) -> pd.Series:
    path = Path(root) / name
    if not path.exists():
        return pd.Series(dtype=float)
    frame = pd.read_csv(path, parse_dates=[date]).set_index(date).sort_index()
    return pd.to_numeric(frame[column], errors="coerce").dropna() if column in frame else pd.Series(dtype=float)


def spread_10_2(root: Path) -> pd.Series:
    both = pd.concat([series(root, "bcp_10y"), series(root, "bcp_2y")], axis=1, join="inner").dropna()
    return months(both.iloc[:, 0] - both.iloc[:, 1]) if not both.empty else pd.Series(dtype=float)


def build(root: Path) -> dict:
    out = {}
    standards = pd.concat([series(root, f"bls_standards_{g}") for g in ("consumer", "mortgage", "sme", "large")],
                          axis=1, join="inner").mean(axis=1)
    embig = months(table(root, "bcrp/embig.csv", "chile", "date"))
    pieces = {
        "hh_debt": (quarters(series(root, "hh_debt_income")), True),
        "firm_debt": (quarters(series(root, "firm_debt_gdp")), True),
        "epu": (months(series(root, "epu_chile")), True),
        "standards": (quarters(standards), False),
        "stress": (months(series(root, "stress_local")), True),
        "embig": (embig, True),
        "curve": (spread_10_2(root), False),
        "current_account": (quarters(series(root, "current_account_gdp")), False),
        "external_debt": (quarters(series(root, "external_debt_gdp")), True),
        "niip": (quarters(series(root, "niip_gdp")), False),
        "public_debt": (quarters(series(root, "fiscal_debt_gdp")), True),
    }
    for column, key in (("total", "delinquency_total"), ("consumer", "delinquency_consumer"),
                        ("commercial", "delinquency_commercial")):
        pieces[key] = (months(table(root, "cmf/delinquency.csv", column, "month"), "last"), True)
    for key, (s, higher) in pieces.items():
        value = percentile(s, higher)
        if value is not None:
            out[f"risk_pct_{key}"] = value
    out["signal_curve"] = latest(spread_10_2(root))
    copper = months(series(root, "copper_lme_monthly"))
    out["signal_copper"] = latest((copper / copper.shift(12) - 1) * 100)
    out["signal_imce"] = latest(months(series(root, "imce")))
    ipec = months(series(root, "ipec"))
    out["signal_ipec"] = latest(ipec - ipec.shift(12))
    out["signal_embig"] = latest(embig - embig.shift(12))
    return {k: v for k, v in out.items() if v is not None}


if __name__ == "__main__":
    import json

    root = Path(__file__).resolve().parents[2] / "data"
    print(json.dumps({"build": build(root)}, indent=1, ensure_ascii=False))
