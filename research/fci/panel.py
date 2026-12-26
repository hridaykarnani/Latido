"""Candidate indicators for a financial conditions index for Chile, monthly, each oriented so that a higher value means
tighter conditions. Exploration only: the indicators kept for the site move to chilelatido/site/fci.py.

Every function takes the site's Data and returns a monthly series (month-start dates) or None when a file is missing.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from chilelatido.site.data import Data  # noqa: E402

NOMINALIZED = pd.Timestamp("2001-08-01")  # the TPM was an indexed (real) rate before August 2001


def month_mean(s: pd.Series | None) -> pd.Series | None:
    """Average of each month's observations, dated by the month's first day."""
    if s is None:
        return None
    s = s.dropna().sort_index()
    if s.empty:
        return None
    out = s.groupby(s.index.to_period("M")).mean()
    out.index = out.index.to_timestamp()
    return out


def month_last(s: pd.Series | None) -> pd.Series | None:
    if s is None:
        return None
    s = s.dropna().sort_index()
    out = s.groupby(s.index.to_period("M")).last()
    out.index = out.index.to_timestamp()
    return out


def quarterly_to_months(s: pd.Series | None) -> pd.Series | None:
    """A quarterly series dated by its quarter's first day, repeated in the quarter's three months."""
    if s is None:
        return None
    s = s.dropna().sort_index()
    rows = {}
    for when, value in s.items():
        for k in range(3):
            rows[when + pd.DateOffset(months=k)] = value
    return pd.Series(rows).sort_index()


def realized_vol(s: pd.Series | None, min_days: int = 10) -> pd.Series | None:
    """Annualized standard deviation of daily log changes within each month, in percent (months with fewer than
    min_days changes are left out)."""
    if s is None:
        return None
    s = s.dropna().sort_index()
    r = np.log(s).diff().dropna()
    g = r.groupby(r.index.to_period("M"))
    vol = g.std() * np.sqrt(252) * 100
    vol = vol[g.count() >= min_days]
    vol.index = vol.index.to_timestamp()
    return vol


def cpi_index(d: Data) -> pd.Series:
    """The CPI as an index from its monthly changes since 1928 (cpi_var_hist), joined to the BCCh splice's level."""
    var = d("cpi_var_hist").dropna()
    idx = (1 + var / 100).cumprod()
    idx.index = idx.index.to_period("M").to_timestamp()
    return idx


def real_policy_rate(d: Data) -> pd.Series:
    """The ex-ante real policy rate: the BDE's TPM, an indexed (real) rate until July 2001, and from August 2001 the
    nominal TPM less the EEE's expected inflation eleven months ahead."""
    tpm = month_mean(d("tpm"))
    eee = month_last(d("eee_infl_11m"))
    real = tpm.copy()
    after = real.index >= NOMINALIZED
    real[after] = tpm[after] - eee.reindex(tpm.index).ffill()[after]
    return real.dropna()


def spread(a: pd.Series | None, b: pd.Series | None) -> pd.Series | None:
    if a is None or b is None:
        return None
    return (a - b.reindex(a.index)).dropna()


def growth12(s: pd.Series | None) -> pd.Series | None:
    if s is None:
        return None
    return (100 * (s / s.shift(12) - 1)).dropna()


def real_growth12(d: Data, s: pd.Series | None) -> pd.Series | None:
    if s is None:
        return None
    cpi = cpi_index(d).reindex(s.index)
    return growth12(s / cpi)


def dollar_index(d: Data) -> pd.Series | None:
    """The Fed's broad dollar index: DTWEXBGS since 2006, DTWEXB (goods) before, scaled to meet in January 2006."""
    new, old = month_mean(d.fred("dtwexbgs")), month_mean(d.fred("dtwexb"))
    if new is None:
        return old
    if old is None:
        return new
    first = new.index[0]
    ratio = new.loc[first] / old.loc[first]
    return pd.concat([old[old.index < first] * ratio, new]).sort_index()


def global_csv(d: Data, name: str, column: str) -> pd.Series | None:
    path = d.root.parent / "global" / f"{name}.csv"
    if not path.exists():
        return None
    frame = pd.read_csv(path, parse_dates=["date"]).set_index("date")
    return frame[column]


@dataclass(frozen=True)
class Candidate:
    key: str
    label: str
    group: str
    sign: int  # +1: a higher value is tighter
    build: Callable[[Data], pd.Series | None]


def _bls(d: Data) -> pd.Series | None:
    parts = [d(f"bls_standards_{g}") for g in ("consumer", "mortgage", "large", "sme")]
    parts = [p for p in parts if p is not None]
    if not parts:
        return None
    return quarterly_to_months(pd.concat(parts, axis=1).mean(axis=1, skipna=False).dropna())


def _embig(d: Data, column: str) -> pd.Series | None:
    e = d.embig()
    return None if e is None or column not in e else month_mean(e[column])


CANDIDATES = [
    # Policy and money market
    Candidate("real_policy_rate", "Real policy rate (ex ante)", "policy", +1, real_policy_rate),
    Candidate("interbank_real", "Interbank rate less expected inflation", "policy", +1,
              lambda d: spread(month_mean(d("interbank_rate_m")), month_last(d("eee_infl_11m")))),
    # Long rates
    Candidate("real_10y", "10-year real rate (BCU)", "rates", +1, lambda d: month_mean(d("bcu_10y"))),
    Candidate("nominal_10y", "10-year nominal rate (BCP)", "rates", +1, lambda d: month_mean(d("bcp_10y"))),
    Candidate("slope_10y_policy", "10-year nominal less TPM", "rates", -1,
              lambda d: spread(month_mean(d("bcp_10y")), month_mean(d("tpm")))),
    # Bank funding and credit
    Candidate("funding_spread", "Deposit rate (30-89 days) less interbank", "credit", +1,
              lambda d: spread(month_mean(d("deposit_rate_30_89")), month_mean(d("interbank_rate_m")))),
    Candidate("deposit_market_spread", "Bank deposit rate (market, 90 days) less 90-day swap", "credit", +1,
              lambda d: spread(month_mean(d("deposit_rate_market_90d")), month_mean(d("spc_90d")))),
    Candidate("gross_spread", "Gross bank spread (90 days to 1 year)", "credit", +1,
              lambda d: month_mean(d("lending_spread_90_365"))),
    Candidate("commercial_spread", "Commercial lending rate less interbank", "credit", +1,
              lambda d: spread(month_mean(d("rate_commercial_rm")), month_mean(d("interbank_rate_m")))),
    Candidate("consumer_spread", "Consumer lending rate less interbank", "credit", +1,
              lambda d: spread(month_mean(d("rate_consumer_rm")), month_mean(d("interbank_rate_m")))),
    Candidate("mortgage_spread", "Mortgage rate (UF) less 10-year BCU", "credit", +1,
              lambda d: spread(month_mean(d("rate_housing_rm")), month_mean(d("bcu_10y")))),
    Candidate("lending_standards", "Lending standards (net share tightening)", "credit", -1, _bls),
    Candidate("credit_growth", "Real bank credit, 12-month change", "credit", -1,
              lambda d: real_growth12(d, month_last(d("loans_total")))),
    # Local markets and risk
    Candidate("embig_chile", "EMBIG Chile spread", "markets", +1, lambda d: _embig(d, "chile")),
    Candidate("fx_vol", "Peso volatility (realized, monthly)", "markets", +1, lambda d: realized_vol(d("usd_observed"))),
    Candidate("fx_depreciation", "Multilateral exchange rate, 12-month change", "markets", +1,
              lambda d: growth12(month_mean(d("tcm")))),
    Candidate("ipsa_real", "IPSA, real 12-month change", "markets", -1,
              lambda d: real_growth12(d, month_mean(d("ipsa")))),
    Candidate("house_prices_real", "House prices, real 12-month change", "markets", -1,
              lambda d: quarterly_to_months(growth12_q(d))),
    # External
    Candidate("ebp", "US excess bond premium", "external", +1, lambda d: global_csv(d, "ebp", "ebp")),
    Candidate("ofr_fsi", "OFR financial stress index", "external", +1, lambda d: month_mean(global_csv(d, "ofr_fsi", "fsi"))),
    Candidate("ofr_volatility", "OFR stress: volatility", "external", +1,
              lambda d: month_mean(global_csv(d, "ofr_fsi", "volatility"))),
    Candidate("embig_em", "EMBIG emerging markets spread", "external", +1, lambda d: _embig(d, "emerging")),
    Candidate("us_10y_change", "US 10-year yield, 12-month change", "external", +1,
              lambda d: (lambda s: (s - s.shift(12)).dropna() if s is not None else None)(month_mean(d.fred("dgs10")))),
    Candidate("us_real_10y", "US 10-year TIPS yield", "external", +1, lambda d: month_mean(d.fred("dfii10"))),
    Candidate("dollar_change", "Broad dollar, 12-month change", "external", +1, lambda d: growth12(dollar_index(d))),
]


def growth12_q(d: Data) -> pd.Series | None:
    """Real 12-month change of the BCCh's house price index (quarterly)."""
    ipv = d("ipv")
    if ipv is None:
        return None
    ipv = ipv.dropna()
    cpi = cpi_index(d)
    cpi_q = cpi.groupby(cpi.index.to_period("Q")).mean()
    cpi_q.index = cpi_q.index.to_timestamp()
    real = ipv / cpi_q.reindex(ipv.index)
    return (100 * (real / real.shift(4) - 1)).dropna()


FLOAT = pd.Timestamp("1999-09-01")  # the peso floated freely from September 1999 (a crawling band before)


def change12(s: pd.Series | None) -> pd.Series | None:
    return None if s is None else (s - s.shift(12)).dropna()


def drawdown(s: pd.Series | None) -> pd.Series | None:
    """How far below its 12-month high a monthly series sits, in percent (zero at a new high)."""
    if s is None:
        return None
    high = s.rolling(12, min_periods=12).max()
    return (100 * (1 - s / high)).dropna()


EXTRA = [
    Candidate("real_slope", "Real policy rate less 10-year real rate", "policy", +1,
              lambda d: spread(real_policy_rate(d), month_mean(d("bcu_10y")))),
    Candidate("real_10y_change", "10-year real rate, 12-month change", "rates", +1,
              lambda d: change12(month_mean(d("bcu_10y")))),
    Candidate("fx_vol_float", "Peso volatility since the float (log)", "markets", +1,
              lambda d: (lambda v: np.log(v[v.index >= FLOAT]) if v is not None else None)(realized_vol(d("usd_observed")))),
    Candidate("ipsa_drawdown", "IPSA below its 12-month high", "markets", +1,
              lambda d: drawdown(month_mean(d("ipsa")))),
    Candidate("bank_spread_30_89", "Lending less deposit rate, 30-89 days", "credit", +1,
              lambda d: spread(month_mean(d("lending_rate_30_89")), month_mean(d("deposit_rate_30_89")))),
    Candidate("commercial_spread_tpm", "Commercial lending rate less TPM", "credit", +1,
              lambda d: spread(month_mean(d("rate_commercial_rm")), month_mean(d("tpm")))),
    Candidate("log_embig_chile", "EMBIG Chile spread (log)", "markets", +1,
              lambda d: (lambda e: np.log(e) if e is not None else None)(_embig(d, "chile"))),
    Candidate("ebp_gz", "US GZ credit spread", "external", +1, lambda d: global_csv(d, "ebp", "gz_spread")),
]
CANDIDATES = CANDIDATES + EXTRA


def real_10y(d: Data) -> pd.Series | None:
    """The long real rate: the Banco Central's 8-year PRC auction rate (UF) until August 2002, then the 10-year
    BCU/BTU secondary-market rate (monthly average). The two meet without a jump: 3.40 in August 2002, 3.55 in
    September."""
    bcu = month_mean(d("bcu_10y"))
    prc = d("prc_8y")
    if prc is None:
        return bcu
    prc = prc.dropna()
    prc.index = prc.index.to_period("M").to_timestamp()
    return pd.concat([prc[prc.index < bcu.index[0]], bcu]).sort_index()


LONG = [
    Candidate("real_slope_long", "Real policy rate less long real rate (PRC, then BCU)", "policy", +1,
              lambda d: spread(real_policy_rate(d), real_10y(d))),
    Candidate("long_rate_change", "Long real rate, 12-month change (PRC, then BCU)", "rates", +1,
              lambda d: change12(real_10y(d))),
    Candidate("nominal_10y_change", "10-year nominal rate, 12-month change", "rates", +1,
              lambda d: change12(month_mean(d("bcp_10y")))),
    Candidate("policy_gap", "TPM less the EEE's expected TPM in 23 months", "policy", +1,
              lambda d: spread(month_mean(d("tpm")), month_last(d("eee_tpm_23m")))),
]
CANDIDATES = CANDIDATES + LONG


def _bls_segment(segment: str) -> Callable[[Data], pd.Series | None]:
    return lambda d: quarterly_to_months(d(f"bls_standards_{segment}"))


def _log(s: pd.Series | None) -> pd.Series | None:
    return None if s is None else np.log(s)


def _since(s: pd.Series | None, start: str) -> pd.Series | None:
    return None if s is None else s[s.index >= pd.Timestamp(start)]


MORE = [
    Candidate("bls_consumer", "Lending standards: consumer credit", "credit", -1, _bls_segment("consumer")),
    Candidate("bls_mortgage", "Lending standards: mortgages", "credit", -1, _bls_segment("mortgage")),
    Candidate("bls_large", "Lending standards: large firms", "credit", -1, _bls_segment("large")),
    Candidate("bls_sme", "Lending standards: small and medium firms", "credit", -1, _bls_segment("sme")),
    Candidate("stress_local", "Banco Central's local stress index (a composite)", "markets", +1,
              lambda d: month_mean(d("stress_local"))),
    Candidate("ofr_em", "OFR stress index: emerging markets (a part of the index)", "external", +1,
              lambda d: month_mean(global_csv(d, "ofr_fsi", "emerging"))),
    Candidate("log_embig_em", "EMBIG emerging markets spread (log)", "external", +1, lambda d: _log(_embig(d, "emerging"))),
    Candidate("tpm_vs_pdbc", "TPM less the 90-day PDBC rate (nominal TPM, since August 2001)", "policy", +1,
              lambda d: _since(spread(month_mean(d("tpm")), month_mean(d("pdbc_90d"))), "2001-08-01")),
    Candidate("swap_gap", "TPM less the 2-year swap rate", "policy", +1,
              lambda d: spread(month_mean(d("tpm")), month_mean(d("spc_2y")))),
    Candidate("interbank_gap", "Interbank rate less TPM (since August 2001)", "credit", +1,
              lambda d: _since(spread(month_mean(d("interbank_rate_m")), month_mean(d("tpm"))), "2001-08-01")),
    Candidate("onshore_spread", "Onshore dollar spread, 3 months", "credit", +1,
              lambda d: month_mean(_since(d("onshore_spread_90d"), "2000-01-01"))),
]
CANDIDATES = CANDIDATES + MORE

def yield_vol(s: pd.Series | None, min_days: int = 10, gap_days: int = 5) -> pd.Series | None:
    """Annualized standard deviation of a yield's daily changes within each month, in basis points (months with at
    least min_days changes, a change across more than gap_days calendar days between quotes left out)."""
    if s is None:
        return None
    s = s.dropna().sort_index()
    days = s.index.to_series().diff().dt.days
    moves = (s.diff() * 100)[days <= gap_days].dropna()
    g = moves.groupby(moves.index.to_period("M"))
    vol = (g.std() * np.sqrt(252))[g.count() >= min_days]
    vol.index = vol.index.to_timestamp()
    return vol


def _survey_spreads(d: Data) -> pd.Series | None:
    """The lending survey's spread over the cost of funds, the average of its four segments (the Banco Central's
    indicator, read like the standards: its sign is flipped so that higher is tighter)."""
    parts = [d(f"bls_spread_{g}") for g in ("consumer", "mortgage", "large", "sme")]
    if any(p is None for p in parts):
        return None
    return quarterly_to_months(pd.concat(parts, axis=1).mean(axis=1, skipna=False).dropna())


# December 26, 2026: the variables of the Federal Reserve's indices (Chicago's NFCI, Kansas City's and St. Louis's
# stress indices, the Board's FCI-G) and of the IMF's that have a public Chilean counterpart (README, "What the
# Federal Reserve's and the IMF's indices use").
FED_IMF = [
    Candidate("sov_local_5y", "5-year BCP less the 5-year Treasury (IMF: sovereign local-currency spread)", "markets", +1,
              lambda d: spread(month_mean(d("bcp_5y")), month_mean(d.fred("dgs5")))),
    Candidate("sov_local_2y", "2-year BCP less the 2-year Treasury", "markets", +1,
              lambda d: spread(month_mean(d("bcp_2y")), month_mean(d.fred("dgs2")))),
    Candidate("sov_local_10y", "10-year BCP less the 10-year Treasury", "markets", +1,
              lambda d: spread(month_mean(d("bcp_10y")), month_mean(d.fred("dgs10")))),
    Candidate("rates_vol_bcu10", "10-year BCU realized volatility, log (MOVE's counterpart)", "markets", +1,
              lambda d: _log(yield_vol(d("bcu_10y")))),
    Candidate("rates_vol_bcp5", "5-year BCP realized volatility, log", "markets", +1, lambda d: _log(yield_vol(d("bcp_5y")))),
    Candidate("rates_vol_bcp2", "2-year BCP realized volatility, log", "markets", +1, lambda d: _log(yield_vol(d("bcp_2y")))),
    Candidate("term_spread_nominal", "10-year BCP less the TPM (flatter is tighter)", "policy", -1,
              lambda d: spread(month_mean(d("bcp_10y")), month_mean(d("tpm")))),
    Candidate("npl_ratio", "Nonperforming loans to total loans (quarterly)", "credit", +1,
              lambda d: quarterly_to_months(d("npl_ratio"))),
    Candidate("bls_spreads", "Lending survey: spread over the cost of funds, four segments", "credit", -1, _survey_spreads),
]
CANDIDATES = CANDIDATES + FED_IMF


def load(d: Data | None = None) -> pd.DataFrame:
    """Every candidate, signed so that higher is tighter, by month."""
    d = d or Data(ROOT / "data" / "series")
    cols = {}
    for c in CANDIDATES:
        s = c.build(d)
        if s is not None and len(s):
            cols[c.key] = c.sign * s
    return pd.DataFrame(cols).sort_index()
