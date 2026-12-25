"""When each figure was released.

First choice: the release calendars in ``registry/calendar.csv`` (the Banco Central's
statistical calendar and INE's agenda), matched by release name and reference period.
Second choice: the first pull that saw the observation (``last_seen`` in
``data/series/_meta.csv``), which is when the figure reached the BDE. Market series are
published every day, so they carry no release date.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime

import pandas as pd

from chilelatido.calendar import MONTHS, _fold

SANTIAGO = "America/Santiago"


@dataclass(frozen=True)
class Rule:
    """How to find a series' release in the calendar.

    pattern: folded text that the release name contains.
    match: "period" when the name carries the reference period ("IMACEC - octubre 2026");
        "month" for surveys published in the month they are dated by;
        "after" for releases that cover data up to a day before they appear.
    lag_days: for "after", how many days after the observation the search starts.
    """

    pattern: str
    match: str = "period"
    lag_days: int = 1


IMACEC = Rule("imacec")
NATIONAL_ACCOUNTS = Rule("cuentas nacionales trimestrales")
CPI = Rule("precios al consumidor")
JOBS = Rule("empleo nacional")
WAGES = Rule("remuneraciones")
EEE = Rule("encuesta de expectativas economicas", "month")
EOF = Rule("operadores financieros", "after", 0)
PPI = Rule("precios de productor")
TRADE = Rule("comercio exterior -")
TRADE_WEEKLY = Rule("comercio exterior semanal", "after", 1)
BALANCE_OF_PAYMENTS = Rule("balanza de pagos")
FINANCIAL_ACCOUNT = Rule("cuenta financiera y deuda externa")
MONEY_AND_CREDIT = Rule("estadisticas monetarias y financieras")
BANK_LENDING_SURVEY = Rule("encuesta de credito bancario")
REGIONAL_ACCOUNTS = Rule("pib regional trimestral")
SECTOR_ACCOUNTS = Rule("cuentas nacionales por sector institucional")
INVOICES = Rule("compraventas por actividad economica", "after", 1)
PERMITS = Rule("permisos de edificacion autorizada")
# INE's IAC ("Índice" or, some months, "Índices de Actividad del Comercio"); the supermarket sales index (ISUP) comes out
# with it.
COMMERCE = Rule("actividad del comercio")
INDUSTRY = Rule("produccion industrial")  # INE's IPI, with the mining, manufacturing and utilities indices
TOURISM = Rule("encuesta mensual de alojamiento turistico")

RULES: dict[str, Rule] = {
    "imacec": IMACEC,
    "imacec_nonmining": IMACEC,
    "imacec_sa": IMACEC,
    "imacec_nonmining_sa": IMACEC,
    "imacec_mining_sa": IMACEC,
    **{f"imacec_contrib_{k}": IMACEC for k in ("mining", "industry", "other_goods", "commerce", "services", "taxes", "total")},
    "gdp_q": NATIONAL_ACCOUNTS,
    "gdp_sa": NATIONAL_ACCOUNTS,
    "gdp_nonmining_sa": NATIONAL_ACCOUNTS,
    "intl_gdp_chl": NATIONAL_ACCOUNTS,
    # INE's CPI release; the Banco Central's splices of it follow the same release.
    "cpi_var": CPI,
    "cpi_index": CPI,
    "cpi_yoy": CPI,
    "cpi_sae": CPI,
    "cpi_var_hist": CPI,
    "cpi_core_sv": CPI,
    "cpi_core_sv_yoy": CPI,
    "cpi_index_bcch": CPI,
    "unemployment": JOBS,
    "unemployment_nsa": JOBS,
    "employed_sa": JOBS,
    "employed_nsa": JOBS,
    "labor_force_nsa": JOBS,
    "ppi_total": PPI,
    "wages_ir": WAGES,
    "eee_infl_11m": EEE,
    "eee_infl_23m": EEE,
    "eee_imacec": EEE,
    "eee_imacec_nonmining": EEE,
    "eof_cpi": EOF,
    "eof_tpm": EOF,
    "eof_tpm_12m": EOF,
    "eof_tpm_24m": EOF,
    # The terms of trade are part of the quarterly national accounts ("Indicadores
    # macroeconómicos trimestrales").
    "terms_of_trade": NATIONAL_ACCOUNTS,
    "gdp_nominal_q": NATIONAL_ACCOUNTS,
    "ivdcm": Rule("ventas diarias del comercio minorista", "after", 1),
    "iali": Rule("avisos laborales de internet", "after"),
    # The IPV appears about four months after its quarter (after the October 30, 2026
    # release the BDE ends in Q2 2026), so search from two months after the quarter.
    "ipv": Rule("indice de precios de vivienda", "after", 60),
}

# Series that come out with a release already listed: CPI components, divisions and
# weights; PPI sectors; the inactive population by sex and age (Empleo Nacional).
RULES.update({key: CPI for key in [
    "cpi_goods", "cpi_services", "cpi_services_ex_housing", "cpi_food", "cpi_energy",
    "cpi_goods_sv_yoy", "cpi_services_sv_yoy", "cpi_volatile_yoy",
    *(f"cpi_div{n:02d}" for n in range(1, 14)), *(f"cpi_w{n:02d}" for n in range(1, 14)),
]})
RULES.update({key: PPI for key in ["ppi_mining", "ppi_manufacturing", "ppi_utilities", "ppi_agriculture"]})
RULES.update({key: PERMITS for key in ["permits_dwellings", "permits_area_total", "permits_area_housing",
                                       "permits_area_industry", "permits_area_services"]})
RULES.update({key: CPI for key in ["cpi_tradables", "cpi_nontradables"]})
RULES.update({key: WAGES for key in ["labor_cost_icl"] + [f"wages_{s}" for s in (
    "accommodation", "real_estate", "public_administration", "education", "health", "arts", "mining", "manufacturing",
    "electricity", "water", "information", "professional", "administrative", "construction", "commerce", "transport",
    "finance")]})
RULES.update({f"inactive_{sex}{age}": JOBS for sex in "hm" for age in range(15, 75, 5)})
RULES.update({f"unemp_r{n:02d}": JOBS for n in range(1, 17)})
RULES.update({key: JOBS for key in ["employed_employers", "employed_own_account", "employed_wage_earners", "employed_domestic",
                                     "employed_family", "unemployment_men", "unemployment_women"]})
RULES.update({f"gdp_r{n:02d}": REGIONAL_ACCOUNTS for n in range(1, 17)})
RULES["gdp_regionalized"] = REGIONAL_ACCOUNTS
RULES.update({f"cons_r{n:02d}": REGIONAL_ACCOUNTS for n in range(1, 17)})  # regional consumption comes out with it
RULES["cons_regionalized"] = REGIONAL_ACCOUNTS
RULES.update({key: NATIONAL_ACCOUNTS for key in [
    "demand_domestic_sa", "consumption_private_sa", "consumption_durables_sa", "consumption_nondurables_sa",
    "consumption_services_sa", "consumption_government_sa", "investment_sa", "investment_construction_sa",
    "investment_machinery_sa", "exports_gs_sa", "imports_gs_sa", "demand_domestic", "consumption_private",
    "consumption_durables", "consumption_nondurables", "consumption_services", "consumption_government", "investment",
    "investment_construction", "investment_machinery", "exports_gs", "imports_gs"]})
RULES.update({f"eee_gdp_{year}": EEE for year in range(2020, 2036)})
RULES.update({key: SECTOR_ACCOUNTS for key in ["hh_disposable_income", "hh_saving_rate", "hh_debt_income",
                                                "hh_debt_mortgage_income", "hh_debt_consumer_income", "hh_debt_nonbank_income"]})
RULES["consumption_deflator"] = NATIONAL_ACCOUNTS
RULES.update({key: COMMERCE for key in ["supermarket_sales_real", "supermarket_sales_real_sa", "ine_commerce_activity"]})
RULES.update({key: INDUSTRY for key in ["ine_industrial_production", "ine_mining_production", "ine_manufacturing_production",
                                         "ine_utilities_production"]})
RULES.update({key: TOURISM for key in ["tourism_overnight_stays", "tourism_arrivals", "tourism_room_occupancy"]})
RULES.update({key: INVOICES for key in ["invoices_total", "invoices_commerce", "invoices_manufacturing",
                                         "invoices_business_services", "invoices_transport", "invoices_rest"]})
# Foreign trade (monthly report, weekly flows, quarterly balance of payments) and bank credit.
RULES.update({key: TRADE for key in ["exports_total", "exports_mining", "exports_copper", "exports_lithium", "exports_agro",
                                     "exports_industrial",
                                     "imports_total", "imports_fob", "imports_consumer", "imports_intermediate", "imports_energy",
                                     "imports_capital"]})
RULES.update({key: TRADE_WEEKLY for key in ["exports_weekly", "exports_copper_weekly", "imports_weekly"]})
RULES.update({key: BALANCE_OF_PAYMENTS for key in ["current_account", "current_account_gdp", "niip", "niip_gdp",
                                                    "iip_reserves", "iip_pension_assets", "fdi_liabilities_12m_q",
                                                    "fa_ex_reserves_12m_q", "external_debt", "external_debt_gdp"]})
RULES.update({key: FINANCIAL_ACCOUNT for key in ["fa_total", "fa_fdi_liabilities", "fa_fdi_assets",
                                                  "fa_portfolio_liabilities", "fa_portfolio_liab_equity",
                                                  "fa_portfolio_liab_debt", "fa_portfolio_assets", "fa_pension_portfolio",
                                                  "fa_reserves"]})
RULES.update({key: MONEY_AND_CREDIT for key in ["loans_total", "loans_business", "loans_consumer", "loans_housing",
                                                "rate_commercial", "rate_consumer", "rate_housing"]})
RULES.update({f"bls_{kind}_{group}": BANK_LENDING_SURVEY for kind in ("standards", "demand")
              for group in ("consumer", "mortgage", "large", "sme")})

# Published every business day: the observation date is the release.
DAILY = {
    "tpm", "usd_observed", "tcm", "copper_lme", "uf",
    "spc_90d", "spc_180d", "spc_360d", "spc_2y", "spc_2y_uf",
    "bcp_2y", "bcp_10y", "bcu_10y", "us_policy_rate", "ipsa_daily", "oil_wti", "lithium_price",
    "stress_local", "stress_fx", "stress_sovereign", "idie",
    *(f"intl_policy_{c}" for c in ("per", "col", "mex", "bra", "eur", "chn")),
}

# Policy events the site follows that release no series of their own: the RPM's decision moves the TPM and the
# Consejo's tone on Mercados. The calendar page marks them and links them to Mercados, but they date no figure.
POLICY_PATTERNS = ("reunion de politica monetaria",)

MAX_LAG_DAYS = 200


def period_end(when: pd.Timestamp, frequency: str) -> pd.Timestamp:
    if frequency == "MONTHLY":
        return when + pd.offsets.MonthEnd(0)
    if frequency == "QUARTERLY":
        return when + pd.offsets.QuarterEnd(0)
    if frequency == "ANNUAL":
        return when + pd.offsets.YearEnd(0)
    return when


def names_period(name: str, when: pd.Timestamp, frequency: str) -> bool:
    """Whether a folded release name names the observation's reference period."""
    if frequency == "QUARTERLY":
        q = (when.month - 1) // 3 + 1
        pattern = rf"\b{q}\s*(?:er|do|to|o|°)?\s*trim\w*\.?\s+(?:del?\s+)?{when.year}\b"
        return re.search(pattern, name) is not None
    if frequency == "MONTHLY":
        return re.search(rf"\b{MONTHS[when.month - 1]}\s+(?:de(?:l)?\s+)?{when.year}\b", name) is not None
    return False


class Releases:
    """Release dates for the latest observation of each series."""

    def __init__(self, calendar: pd.DataFrame, meta: pd.DataFrame | None = None):
        cal = calendar.copy()
        cal["when"] = pd.to_datetime(cal.get("date"), errors="coerce")
        cal["name"] = cal.get("release", pd.Series(dtype=str)).fillna("").map(_fold)
        self.calendar = cal.dropna(subset=["when"]).sort_values("when")
        self.meta = meta if meta is not None else pd.DataFrame()

    def calendar_row(self, rule: Rule, when: pd.Timestamp, frequency: str) -> pd.Series | None:
        """The calendar entry that released this observation (date, time, release name), or None."""
        cal = self.calendar[self.calendar["name"].str.contains(rule.pattern, regex=False)]
        if cal.empty:
            return None
        end = period_end(when, frequency)
        latest = end + pd.Timedelta(days=MAX_LAG_DAYS)
        if rule.match == "period":
            hits = cal[(cal["when"] > end) & (cal["when"] <= latest)]
            hits = hits[hits["name"].map(lambda n: names_period(n, when, frequency))]
        elif rule.match == "month":
            hits = cal[(cal["when"] >= when) & (cal["when"] <= end)]
        else:
            start = (end if frequency != "DAILY" else when) + pd.Timedelta(days=rule.lag_days)
            hits = cal[(cal["when"] >= start) & (cal["when"] <= latest)]
        return hits.iloc[0] if not hits.empty else None

    def from_calendar(self, rule: Rule, when: pd.Timestamp, frequency: str) -> date | None:
        row = self.calendar_row(rule, when, frequency)
        return row["when"].date() if row is not None else None

    def first_seen(self, key: str, when: pd.Timestamp) -> date | None:
        """The Santiago date of the first pull that saw this observation, if it was the latest then."""
        if self.meta.empty or key not in self.meta.index or "last_seen" not in self.meta.columns:
            return None
        row = self.meta.loc[key]
        if not row.get("last_seen") or row.get("last_date") != when.strftime("%Y-%m-%d"):
            return None
        stamp = pd.Timestamp(datetime.fromisoformat(row["last_seen"]))
        if stamp.tzinfo is None:
            stamp = stamp.tz_localize("UTC")
        return stamp.tz_convert(SANTIAGO).date()

    def lookup(self, key: str, when: pd.Timestamp | None, frequency: str) -> tuple[date | None, str]:
        """(release date, how): how is "calendar", "seen", "daily" or ""."""
        if when is None:
            return None, ""
        if key in DAILY:
            return None, "daily"
        rule = RULES.get(key)
        if rule is not None:
            found = self.from_calendar(rule, when, frequency)
            if found is not None:
                return found, "calendar"
        seen = self.first_seen(key, when)
        if seen is not None:
            return seen, "seen"
        return None, ""


def updates_site(release: str) -> bool:
    """Whether a calendar release updates numbers on this site: its name contains one of the patterns of the series
    the site uses (RULES), or it is a policy event the site follows (POLICY_PATTERNS), so the calendar's marks, the
    release-day pull and the lag log agree."""
    name = _fold(release)
    return any(rule.pattern in name for rule in RULES.values()) or any(pattern in name for pattern in POLICY_PATTERNS)


def releases_today(calendar: pd.DataFrame, now: datetime) -> pd.DataFrame:
    """The calendar's releases that update the site, dated today in Santiago and out by ``now``. A release with no time
    counts as out: since December 2026 the Banco Central's rows carry 8:30 (`calendar.with_bcch_times`) and INE's carry
    INE's own times, so only an older or hand-made row would lack one."""
    local = pd.Timestamp(now).tz_convert(SANTIAGO) if pd.Timestamp(now).tzinfo else pd.Timestamp(now).tz_localize(SANTIAGO)
    cal = calendar.fillna("")
    today = cal[(cal["date"] == local.strftime("%Y-%m-%d")) & cal["release"].map(updates_site)]
    out = today["time"].map(lambda t: not t or t <= local.strftime("%H:%M"))
    return today[out]


def release_time(row: pd.Series) -> pd.Timestamp:
    """When a calendar entry came out, in Santiago: its date and time (09:00 when the calendar gives none)."""
    clock = row.get("time") or "09:00"
    return pd.Timestamp(f"{row['date']} {clock}").tz_localize(SANTIAGO)


def arrival_lags(arrivals: pd.DataFrame, calendar: pd.DataFrame, frequencies: dict[str, str]) -> pd.DataFrame:
    """How long each release took to reach the BDE: for every arrival logged by the pulls (a series' new latest
    observation, with the pull that first saw it and the last full check before it), the calendar entry that released it
    and the lag in hours, at least ``hours_min`` (the last check without it) and at most ``hours_max`` (the pull with
    it). One row per release and period, from its first series to arrive."""
    columns = ["release", "period", "released", "not_seen_at", "seen_at", "hours_min", "hours_max", "key"]
    if arrivals.empty:
        return pd.DataFrame(columns=columns)
    book = Releases(calendar)
    rows = []
    for item in arrivals.itertuples(index=False):
        rule = RULES.get(item.key)
        if rule is None or item.key in DAILY:
            continue
        found = book.calendar_row(rule, pd.Timestamp(item.period), frequencies.get(item.key, "MONTHLY"))
        if found is None:
            continue
        released = release_time(found)
        seen = pd.Timestamp(item.seen_at).tz_convert(SANTIAGO)
        before = pd.Timestamp(item.not_seen_at).tz_convert(SANTIAGO) if item.not_seen_at else None
        low = max(0.0, (before - released).total_seconds() / 3600) if before is not None else 0.0
        rows.append([found["release"], item.period, released, before, seen, round(low, 1),
                     round(max(0.0, (seen - released).total_seconds() / 3600), 1), item.key])
    table = pd.DataFrame(rows, columns=columns)
    if table.empty:
        return table
    return (table.sort_values("seen_at").drop_duplicates(["release", "period"], keep="first")
            .sort_values("released").reset_index(drop=True))
