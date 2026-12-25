"""The latest value of each house measure, as the site computes and shows it.

`scripts/check_measures.py` compares these numbers with independent rebuilds in
`measures/<name>/build.py`, following Econvitals' replication layout. Each entry is
{"date": "YYYY-MM-DD", "value": float}; a measure that cannot be computed is left out.
"""

from __future__ import annotations

import math

import pandas as pd

from chilelatido import metrics
from chilelatido.site.data import Data

SWAP_TENORS = {0.25: "spc_90d", 0.5: "spc_180d", 1.0: "spc_360d", 2.0: "spc_2y"}


def _entry(when, value) -> dict | None:
    if when is None or value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    return {"date": pd.Timestamp(when).strftime("%Y-%m-%d"), "value": float(value)}


def _last(series: pd.Series | None) -> dict | None:
    if series is None:
        return None
    series = series.dropna()
    return _entry(series.index[-1], series.iloc[-1]) if not series.empty else None


def site_measures(d: Data) -> dict[str, dict]:
    from chilelatido.site.home import breakeven_2y, cpi_surprise_table, formal_jobs, imacec_surprise_table, retail_yoy
    from chilelatido.site.sections import division_contributions, headline_from_divisions, labor_rates, real_wages

    out: dict[str, dict | None] = {}
    month, rows = division_contributions(d)
    out["cpi_contributions_total"] = _entry(month, sum(r[3] for r in rows)) if rows else None
    for n, _, _, contribution in rows:
        out[f"cpi_contribution_div{n:02d}"] = _entry(month, contribution)
    out["cpi_headline_from_divisions"] = _last(headline_from_divisions(d))
    from chilelatido.site.underlying import underlying_median

    median, _, _ = underlying_median(d)
    if median is not None and not median.empty:
        out["underlying_median"] = _last(median)
        ago = median.index[-1] - pd.DateOffset(months=12)
        if ago in median.index:
            out["underlying_median_year_ago"] = _entry(ago, median.loc[ago])
    from chilelatido.site.labor_costs import unit_labor_costs

    frame, trend = unit_labor_costs(d)
    if frame is not None and not frame.empty:
        out["ulc_trend"] = _last(frame["ulc"])
        out["ulc_wages"] = _last(frame["wages"])
        out["ulc_productivity_trend"] = _entry(frame.index[-1], trend)
    from chilelatido.site.momentum import paces

    for key, pace in paces(d).items():
        name = {"cpi_core_sv": "core_sv", "cpi_services_sv_index": "services_sv", "cpi_goods_sv_index": "goods_sv"}.get(key)
        if name:
            out[f"cpi_pace_3m_{name}"] = _last(pace)
    from chilelatido.site.composite import composite

    for theme, name in (("activity", "composite_activity"), ("inflation", "composite_inflation")):
        comp = composite(d, theme)
        if comp is not None and not comp.index.empty:
            when = comp.index.index[-1]
            out[name] = _entry(when, comp.index.iloc[-1])
            ago = when - pd.DateOffset(months=12)
            if ago in comp.index.index:
                out[f"{name}_year_ago"] = _entry(ago, comp.index.loc[ago])
    from chilelatido.site.cpi_parts import SHORT, contributions as component_contributions, fit_gap_at

    parts = component_contributions(d)
    if parts is not None and not parts.empty:
        when = parts.index[-1]
        for key, name in SHORT.items():
            out[f"cpi_component_contrib_{name}"] = _entry(when, parts.loc[when, key])
        out["cpi_component_contrib_total"] = _entry(when, parts.loc[when, "total"])
        out["cpi_component_fit_gap"] = _entry(when, fit_gap_at(d, when))

    employment, participation = labor_rates(d)
    out["employment_rate"] = _last(employment)
    out["participation_rate"] = _last(participation)
    out["real_wages_yoy"] = _last(real_wages(d)[1])

    when, _, change = formal_jobs(d)
    out["formal_jobs_yoy"] = _entry(when, change)
    out["retail_28d_yoy"] = _last(retail_yoy(d))
    from chilelatido.site.home import real_retail_yoy

    out["retail_28d_real_yoy"] = _last(real_retail_yoy(d))
    out["breakeven_2y"] = _last(breakeven_2y(d))

    swaps = {t: d(k) for t, k in SWAP_TENORS.items()}
    if all(s is not None for s in swaps.values()):
        common = pd.concat(swaps, axis=1, join="inner").dropna()
        if not common.empty:
            day = common.index[-1]
            forwards = metrics.swap_forwards({t: float(common.loc[day, t]) for t in SWAP_TENORS})
            for start, end, rate in forwards:
                out[f"swap_forward_{start:g}_{end:g}y"] = _entry(day, rate)

    from chilelatido.site.sections import cpi_trend

    trend = cpi_trend(d)
    if trend is not None:
        when = trend.index[-1]
        for column, key in (("median", "cpi_trend_median"), ("trimmed_mean", "cpi_trend_trimmed_mean"),
                            ("share_above_threshold", "cpi_trend_share_above_3"), ("dispersion", "cpi_trend_dispersion"),
                            ("skew", "cpi_trend_skew"), ("average", "cpi_trend_average")):
            out[key] = _entry(when, trend[column].iloc[-1])

    from chilelatido.site.fiscal import gdp_four_quarters, real_yoy, share_of_gdp
    from chilelatido.site.trackers import gdp_tracker, job_ads_per_unemployed
    from chilelatido.site.trade import monthly, rolling12, weekly_change

    track = gdp_tracker(d)
    if track:
        out["gdp_tracker_qoq"] = _entry(track["quarter"], track["qoq_annualized"])
        out["gdp_tracker_yoy"] = _entry(track["quarter"], track["yoy"])
    out["job_ads_per_unemployed"] = _last(job_ads_per_unemployed(d))
    revenue, spending = monthly(d, "fiscal_revenue"), monthly(d, "fiscal_spending")
    if revenue is not None and spending is not None:
        out["fiscal_balance_gdp"] = _last(share_of_gdp(rolling12((revenue - spending).dropna()), gdp_four_quarters(d)))
    from chilelatido.site.fiscal_parts import SPENDING_PARTS, TAX_PARTS, real_contributions

    names = {"tax": ["vat", "income", "specific", "other"],
             "spending": ["subsidies", "pensions", "personnel", "capital", "other"]}
    for prefix, parts in (("tax", TAX_PARTS), ("spending", SPENDING_PARTS)):
        table = real_contributions(d, parts)
        if table is None or table.empty:
            continue
        when, row = table.index[-1], table.iloc[-1]
        out[f"{prefix}_real_12m"] = _entry(when, row["total"])
        for name, (keys, slot, es, en) in zip(names[prefix], parts):
            out[f"{prefix}_contribution_{name}"] = _entry(when, row[es])
    exports, imports = monthly(d, "exports_total"), monthly(d, "imports_fob")
    if exports is not None and imports is not None:
        out["trade_balance_12m"] = _last((rolling12(exports) - rolling12(imports)).dropna())
    when, _, change = weekly_change(d("exports_weekly"))
    out["exports_4w_change"] = _entry(when, change)
    out["loans_real_yoy"] = _last(real_yoy(d("loans_total"), d("cpi_index")))
    from chilelatido.site.capital import twelve_months  # imports the trade page's helpers
    when, sums = twelve_months(d)
    if when is not None:
        out["fdi_12m"] = _entry(when, sums["fa_fdi_liabilities"].get(when, float("nan")))
    out["niip_gdp"] = _last(d("niip_gdp"))

    under, informal = d.ene("underutilization"), d.ene("informality")
    if under is not None:
        out["su3"] = _last(under["su3"])
        out["su4"] = _last(under["su4"])
    if informal is not None:
        out["informality_rate"] = _last(informal["informality_rate"])

    from chilelatido.site.labor_panels import age_adjusted_rates

    aged = age_adjusted_rates(d)
    if aged is not None and not aged.empty:
        out["participation_age_adjusted"] = _last(aged["participation_adjusted"])
        out["employment_age_adjusted"] = _last(aged["employment_adjusted"])
    from chilelatido.site.labor_panels import prime_age_rate, rise_from_low

    out["prime_age_employment_rate"] = _last(prime_age_rate(d))

    out["unemployment_rise_from_low"] = _last(rise_from_low(d("unemployment")))
    from chilelatido.site.productivity import productivity_value

    for key, (when, value) in productivity_value(d).items():
        out[key] = _entry(when, value)

    from chilelatido.site.sticky import sticky_flexible

    changes, _ = sticky_flexible(d)
    if changes is not None:
        for group, name in (("sticky", "cpi_sticky_yoy"), ("flexible", "cpi_flexible_yoy")):
            if group in changes:
                out[name] = _last(changes[group])
    from chilelatido.site.households import real_income_growth

    out["household_real_income_4q"] = _last(real_income_growth(d("hh_disposable_income"), d("consumption_deflator")))
    from chilelatido.site.tracker_panels import GDP_REGIONS, four_quarter_growth

    for code, _ in GDP_REGIONS:
        out[f"gdp_region_{code}_4q"] = _last(four_quarter_growth(d(f"gdp_r{code}")))
    out["gdp_regions_total_4q"] = _last(four_quarter_growth(d("gdp_regionalized")))

    daily = d.ipsa_daily()
    if daily is not None and len(daily) > 1:
        when, value = daily.index[-1], float(daily.iloc[-1])
        out["ipsa_close"] = _entry(when, value)
        out["ipsa_yoy"] = _entry(when, (value / metrics.value_days_ago(daily, 365) - 1) * 100)

    for name, table in (("cpi_surprise", cpi_surprise_table(d)), ("imacec_surprise", imacec_surprise_table(d))):
        if table is not None and not table.empty:
            out[name] = _entry(table.index[-1], table["surprise"].iloc[-1])
    from chilelatido.site.trade_credit import trade_credit_measures

    out.update(trade_credit_measures(d))
    from chilelatido.site.peso_drivers import peso_measures

    out.update(peso_measures(d))
    from chilelatido.site.long_rates import long_rates_measures

    out.update(long_rates_measures(d))
    out.update(new_measures(d))
    out.update(risk_and_tone_measures(d))
    return {k: v for k, v in out.items() if v is not None}


def new_measures(d: Data) -> dict[str, dict | None]:
    """National income, the gaps to the pre-2019 trend, the labor slack gauges and the recession comparison."""
    out: dict[str, dict | None] = {}
    from chilelatido.site.income import national_income, since_base

    frame = national_income(d)
    if frame is not None and not frame.empty:
        out["national_income_yoy"] = _last(frame["income"])
        out["national_income_gdp_yoy"] = _last(frame["gdp"])
        out["national_income_gap"] = _last(frame["gap"])
    when, income, gdp = since_base(d)
    if when is not None:
        out["national_income_since_2019"] = _entry(when, income)
        out["national_income_gdp_since_2019"] = _entry(when, gdp)
    from chilelatido.site.trend import gaps

    for g in gaps(d):
        out[f"trend_gap_{g.key}"] = _entry(g.when, g.gap)
    from chilelatido.site.slack import gauges

    for key, z in gauges(d).items():
        out[f"slack_{key}"] = _last(z)
    from chilelatido.site.recessions import paths

    found, data = paths(d)
    current = next((e for e in found if e.current), None)
    if current is not None:
        i_now = found.index(current)
        gdp_now = data["gdp"][i_now]
        k = max(gdp_now.index) if not gdp_now.empty else 0
        if k > 0:
            when = current.peak + pd.DateOffset(months=3 * k)
            out["recession_current_gdp"] = _entry(when, gdp_now[k] - 100)
            for i, e in enumerate(found):
                if not e.current and k in data["gdp"][i].index:
                    out[f"recession_{e.peak.year}_gdp"] = _entry(when, data["gdp"][i][k] - 100)
        u_now = data["unemployment"][i_now]
        k_u = max(u_now.index) if not u_now.empty else 0
        if k_u > 0:
            out["recession_current_unemployment"] = _entry(current.peak + pd.DateOffset(months=3 * k_u), u_now[k_u])
    return out


RISK_KEYS = ["hh_debt", "firm_debt", "epu", "standards", "stress", "embig", "curve", "current_account",
             "external_debt", "niip", "public_debt", "delinquency_total", "delinquency_consumer",
             "delinquency_commercial"]


def risk_and_tone_measures(d: Data) -> dict[str, dict | None]:
    """The risk monitor's percentiles (the indicators read straight from a source file), the signals' latest readings,
    and the tone of the latest monetary policy statement with how the tone lines up with the decisions."""
    out: dict[str, dict | None] = {}
    from chilelatido.site.risk import indicators, score_of, signals

    for ind in indicators(d):
        if ind.key in RISK_KEYS:
            s = ind.series
            out[f"risk_pct_{ind.key}"] = _entry(s.index[-1], score_of(s, float(s.iloc[-1]), ind.riskier))
    for sig in signals(d):
        if sig.key in ("curve", "copper", "imce", "ipec", "embig"):
            out[f"signal_{sig.key}"] = _last(sig.value)
    from chilelatido.site.tone import checked, lean_record, record, with_lean

    frame = checked(d)
    if frame is not None and not frame.empty:
        when = frame.index[-1]
        out["rpm_tone_latest"] = _entry(when, frame["tone"].iloc[-1])
        statements = record(frame, "tone")
        if statements is not None:
            out["rpm_tone_corr_next"] = _entry(when, statements.next)
            out["rpm_tone_matched"] = _entry(when, statements.share)
        if "minutes_tone" in frame:
            out["rpm_minutes_tone_latest"] = _last(pd.to_numeric(frame["minutes_tone"], errors="coerce"))
            minutes = record(frame, "minutes_tone")
            if minutes is not None:
                out["rpm_minutes_corr_next"] = _entry(when, minutes.next)
        options = lean_record(with_lean(frame))
        if options is not None:
            out["rpm_options_corr_next"] = _entry(when, options.next)
            out["rpm_options_matched"] = _entry(when, options.share)
    return out
