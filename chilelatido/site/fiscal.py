"""Fiscal: the central government's revenue, spending and balance (Dipres figures as the Banco
Central's database republishes them) and its gross debt; and the bank-credit section of Mercados."""

from __future__ import annotations

import pandas as pd

from chilelatido.site.charts import chart
from chilelatido.site.data import Data
from chilelatido.site.fmt import DASH, F, _ok, last
from chilelatido.site.home import Panel, Row, Table
from chilelatido.site.sections import Page, Section
from chilelatido.site.trade import monthly, rolling12


def gdp_four_quarters(d: Data) -> pd.Series | None:
    """Nominal GDP over the last four quarters (CLP billions), dated by each quarter's months."""
    q = d("gdp_nominal_q")
    if q is None or len(q) < 4:
        return None
    four = q.rolling(4, min_periods=4).sum().dropna()
    # Spread to months: each month takes the four quarters ending with its own quarter.
    months = pd.date_range(four.index[0], four.index[-1] + pd.offsets.MonthBegin(2), freq="MS")
    return four.reindex(months, method="ffill")


def share_of_gdp(flow12: pd.Series | None, gdp4: pd.Series | None) -> pd.Series | None:
    """A 12-month flow in CLP millions as a percent of four quarters of GDP (CLP billions); months
    after the last published quarter use the latest four quarters."""
    if flow12 is None or gdp4 is None:
        return None
    denominator = gdp4.reindex(flow12.index.union(gdp4.index)).ffill().reindex(flow12.index)
    return (flow12 / (denominator * 1000) * 100).dropna()


def real_change12(flow: pd.Series | None, prices: pd.Series | None) -> pd.Series | None:
    """12-month sums deflated by the average CPI over the same 12 months: change against a year earlier, %."""
    if flow is None or prices is None:
        return None
    p = monthly_index(prices).rolling(12, min_periods=12).mean()
    real = (rolling12(flow) / p).dropna()
    return ((real / real.shift(12) - 1) * 100).dropna()


def monthly_index(s: pd.Series) -> pd.Series:
    s = s.copy()
    s.index = s.index.to_period("M").to_timestamp()
    return s[~s.index.duplicated(keep="last")].asfreq("MS")


def real_yoy(stock: pd.Series | None, prices: pd.Series | None) -> pd.Series | None:
    """12-month change of a stock deflated by the CPI's 12-month change, %."""
    if stock is None or prices is None:
        return None
    s, p = monthly_index(stock), monthly_index(prices)
    both = pd.concat([s.rename("s"), p.rename("p")], axis=1).dropna()
    return (((both["s"] / both["s"].shift(12)) / (both["p"] / both["p"].shift(12)) - 1) * 100).dropna()


def trillions(f: F, value_millions: float) -> str:
    """CLP millions shown as billones (Spanish) / trillion (English)."""
    if not _ok(value_millions):
        return DASH
    return f.t(f"${f.num(value_millions / 1e6, 1)} billones", f"CLP {f.num(value_millions / 1e6, 1)} trillion")


def fiscal_page(d: Data, f: F) -> Page:
    t = f.t
    sections: list[Section] = []
    revenue, spending = monthly(d, "fiscal_revenue"), monthly(d, "fiscal_spending")
    cpi = d("cpi_index")
    gdp4 = gdp_four_quarters(d)
    if revenue is not None and spending is not None:
        balance = (revenue - spending).dropna()
        balance12, revenue12, spending12 = rolling12(balance), rolling12(revenue), rolling12(spending)
        when, value = last(balance12)
        ratio = share_of_gdp(balance12, gdp4)
        r_when, r_value = last(ratio)
        rev_real, spend_real = real_change12(revenue, cpi), real_change12(spending, cpi)
        _, rv = last(rev_real)
        _, sv = last(spend_real)
        reading = t(
            f"En los 12 meses a {f.period(when, 'MONTHLY')}, el Gobierno Central registró un "
            f"{'déficit' if value < 0 else 'superávit'} de {trillions(f, abs(value))}"
            + (f", {f.pct(abs(r_value))} del PIB" if _ok(r_value) else "") +
            f". En términos reales, los ingresos de esos 12 meses variaron {f.pct(rv, 1, signed=True)} y los gastos "
            f"{f.pct(sv, 1, signed=True)} frente a los 12 meses anteriores.",
            f"In the 12 months to {f.period(when, 'MONTHLY')}, the central government ran a "
            f"{'deficit' if value < 0 else 'surplus'} of {trillions(f, abs(value))}"
            + (f", {f.pct(abs(r_value))} of GDP" if _ok(r_value) else "") +
            f". In real terms, revenue over those 12 months changed {f.pct(rv, 1, signed=True)} and spending "
            f"{f.pct(sv, 1, signed=True)} from the previous 12 months.")
        charts = []
        if ratio is not None:
            charts.append(chart(f, "chart-fiscal-balance", t("Balance del Gobierno Central, suma de 12 meses, % del PIB",
                                                             "Central government balance, 12-month sum, % of GDP"),
                                [(t("Balance", "Balance"), ratio, 1)], since="2010-01-01", fmt=lambda v: f.pct(v, signed=True)))
        charts.append(chart(f, "chart-fiscal-real", t("Ingresos y gastos, suma de 12 meses, variación real en un año, %",
                                                      "Revenue and spending, 12-month sums, real change over a year, %"),
                            [(t("Ingresos", "Revenue"), rev_real, 1), (t("Gastos", "Spending"), spend_real, 2)],
                            since="2015-01-01", fmt=lambda v: f.pct(v, signed=True)))
        sections.append(Section("balance", t("Balance", "Balance"), t(
            "Operaciones del Gobierno Central total (presupuestario y extrapresupuestario), base devengada, según la Dirección "
            "de Presupuestos, tal como las publica el Banco Central.",
            "The total central government's operations (budgetary and extra-budgetary), accrual basis, from the budget office "
            "(Dipres) as the Banco Central publishes them."), [Panel(
            t("Ingresos, gastos y balance", "Revenue, spending and balance"), reading, charts,
            t("Balance: ingresos totales menos gastos totales. Las razones usan el PIB nominal de los cuatro trimestres más "
              "recientes disponibles; la variación real deflacta con el IPC promedio de cada período de 12 meses.",
              "Balance: total revenue minus total spending. Ratios use nominal GDP over the latest four quarters available; real "
              "changes deflate by the average CPI of each 12-month period."),
        )]))

        tax, copper = monthly(d, "fiscal_tax_revenue"), monthly(d, "fiscal_copper_revenue")
        if tax is not None:
            tax_real = real_change12(tax, cpi)
            copper_share = (rolling12(copper) / revenue12 * 100).dropna() if copper is not None else None
            t_when, t_v = last(tax_real)
            _, c_share = last(copper_share)
            sections.append(Section("ingresos", t("Ingresos", "Revenue"), "", [Panel(
                t("Impuestos y cobre", "Taxes and copper"),
                t(f"La recaudación tributaria neta de los 12 meses a {f.period(t_when, 'MONTHLY')} varió {f.pct(t_v, 1, signed=True)} "
                  f"en términos reales. Los aportes de Codelco (cobre bruto) fueron el {f.pct(c_share, 1)} de los ingresos.",
                  f"Net tax revenue over the 12 months to {f.period(t_when, 'MONTHLY')} changed {f.pct(t_v, 1, signed=True)} in real "
                  f"terms. Codelco's contributions (gross copper revenue) were {f.pct(c_share, 1)} of revenue."),
                [chart(f, "chart-fiscal-tax", t("Ingresos tributarios netos, suma de 12 meses, variación real en un año, %",
                                                 "Net tax revenue, 12-month sum, real change over a year, %"),
                       [(t("Tributarios", "Taxes"), tax_real, 1)], since="2015-01-01", fmt=lambda v: f.pct(v, signed=True))]
                + ([chart(f, "chart-fiscal-copper", t("Aportes de Codelco, % de los ingresos totales, 12 meses",
                                                       "Codelco's contributions, % of total revenue, 12 months"),
                          [(t("Codelco", "Codelco"), copper_share, 2)], since="2010-01-01", decimals=1)] if copper_share is not None else []),
                t("Cobre bruto: lo que Codelco transfiere al fisco. Los impuestos de la minería privada están dentro de los "
                  "ingresos tributarios.",
                  "Gross copper revenue: what Codelco transfers to the treasury. Taxes on private mining are part of tax revenue."),
            )]))

    debt = d("fiscal_debt_gdp")
    if debt is not None:
        when, value = last(debt)
        prev = debt.iloc[-5] if len(debt) > 4 else float("nan")
        sections.append(Section("deuda", t("Deuda", "Debt"), "", [Panel(
            t("Deuda bruta del Gobierno Central", "Central government gross debt"),
            t(f"Al {f.period(when, 'QUARTERLY')}, la deuda bruta del Gobierno Central equivalía al {f.pct(value)} del PIB, "
              f"{f.pp(value - prev)} en un año.",
              f"At {f.period(when, 'QUARTERLY')}, central government gross debt stood at {f.pct(value)} of GDP, "
              f"{f.pp(value - prev)} over a year."),
            [chart(f, "chart-fiscal-debt", t("Deuda bruta, % del PIB", "Gross debt, % of GDP"), [(t("Deuda bruta", "Gross debt"), debt, 1)],
                   since="2008-01-01", xfmt="quarter", frequency="QUARTERLY")],
            t("Dirección de Presupuestos, publicada por el Banco Central.", "Budget office (Dipres), as published by the Banco Central."),
        )]))

    rows = fiscal_rows(d, f)
    if rows:
        sections.append(Section("datos", t("Últimos datos", "Latest readings"), tables=[Table(t("Fiscal", "Fiscal"), rows)]))
    return Page("fiscal", t("Fiscal", "Public finances"), t(
        "¿Cómo están las cuentas fiscales? Ingresos, gastos, balance y deuda del Gobierno Central.",
        "How are the public finances doing? The central government's revenue, spending, balance and debt."), sections)


def fiscal_rows(d: Data, f: F) -> list[Row]:
    t = f.t
    rows = []
    revenue, spending = monthly(d, "fiscal_revenue"), monthly(d, "fiscal_spending")
    if revenue is not None and spending is not None:
        balance12 = rolling12((revenue - spending).dropna())
        ratio = share_of_gdp(balance12, gdp_four_quarters(d))
        when, value = last(ratio)
        if when is not None:
            prev = ratio.get(when - pd.DateOffset(months=12), float("nan"))
            rows.append(Row(t("Balance del Gobierno Central, % del PIB (12 meses)", "Central government balance, % of GDP (12 months)"),
                            f.pct(value, 1, signed=True), f.period(when, "MONTHLY"),
                            f"{f.pp(value - prev)} {t('en un año', 'in a year')}" if _ok(prev) else "",
                            "Dipres", d.released(f, "fiscal_revenue", when)))
    debt = d("fiscal_debt_gdp")
    when, value = last(debt)
    if when is not None:
        prev = debt.iloc[-5] if len(debt) > 4 else float("nan")
        rows.append(Row(t("Deuda bruta del Gobierno Central, % del PIB", "Central government gross debt, % of GDP"), f.pct(value),
                        f.period(when, "QUARTERLY"), f"{f.pp(value - prev)} {t('en un año', 'in a year')}", "Dipres",
                        d.released(f, "fiscal_debt_gdp", when)))
    return rows


def credit_section(d: Data, f: F) -> Section | None:
    """Bank loans (real growth by type) and the rates on new loans, for the Mercados page."""
    t = f.t
    cpi = d("cpi_index")
    loans = {k: d(f"loans_{k}") for k in ("total", "business", "consumer", "housing")}
    if loans["total"] is None:
        return None
    growth = {k: real_yoy(v, cpi) for k, v in loans.items()}
    when, total = last(growth["total"])
    _, business = last(growth["business"])
    _, consumer = last(growth["consumer"])
    _, housing = last(growth["housing"])
    rates = [(t("Consumo", "Consumer"), d("rate_consumer"), 1), (t("Comerciales en pesos", "Commercial, pesos"), d("rate_commercial"), 2),
             (t("Vivienda en UF (real)", "Housing in UF (real)"), d("rate_housing"), 3),
             ("TPM", d("tpm").resample("MS").mean() if d("tpm") is not None else None, 4)]
    _, consumer_rate = last(d("rate_consumer"))
    _, housing_rate = last(d("rate_housing"))
    return Section("credito", t("Crédito bancario", "Bank credit"), t(
        "Colocaciones de los bancos y tasas de los créditos nuevos, según el Banco Central.",
        "Bank loans and the rates on new loans, from the Banco Central."), [
        Panel(t("Cuánto prestan los bancos", "How much banks lend"),
              t(f"En {f.period(when, 'MONTHLY')}, las colocaciones totales variaron {f.pct(total, 1, signed=True)} en 12 meses, "
                f"descontada la inflación: comerciales {f.pct(business, 1, signed=True)}, consumo {f.pct(consumer, 1, signed=True)} "
                f"y vivienda {f.pct(housing, 1, signed=True)}.",
                f"In {f.period(when, 'MONTHLY')}, total loans changed {f.pct(total, 1, signed=True)} over 12 months after inflation: "
                f"commercial {f.pct(business, 1, signed=True)}, consumer {f.pct(consumer, 1, signed=True)} and housing "
                f"{f.pct(housing, 1, signed=True)}."),
              [chart(f, "chart-loans", t("Colocaciones, variación real en 12 meses, %", "Loans, real 12-month change, %"),
                     [(t("Total", "Total"), growth["total"], 1), (t("Comerciales", "Commercial"), growth["business"], 2),
                      (t("Consumo", "Consumer"), growth["consumer"], 3), (t("Vivienda", "Housing"), growth["housing"], 4)],
                     since="2015-01-01", fmt=lambda v: f.pct(v, signed=True))],
              t("Saldos de colocaciones de los bancos (balances individuales) deflactados por el IPC.",
                "Banks' loan stocks (individual balance sheets) deflated by the CPI.")),
        Panel(t("Tasas de los créditos nuevos", "Rates on new loans"),
              t(f"La tasa promedio de los créditos de consumo nuevos fue {f.pct(consumer_rate)} anual y la de vivienda, en UF, "
                f"{f.pct(housing_rate, 2)} real.",
                f"The average rate on new consumer loans was {f.pct(consumer_rate)} a year, and on housing loans, in UF, "
                f"{f.pct(housing_rate, 2)} real."),
              [chart(f, "chart-loan-rates", t("Tasas de colocación promedio, %", "Average lending rates, %"),
                     [r for r in rates if r[1] is not None], since="2018-01-01", decimals=1)],
              t("Promedios ponderados de las operaciones del mes, nivel nacional. La tasa de vivienda es real (UF); las demás, "
                "nominales en pesos.",
                "Weighted averages of the month's operations, nationwide. The housing rate is real (UF); the others are nominal "
                "in pesos.")),
    ])
