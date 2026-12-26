"""Fiscal: the central government's revenue, spending and balance (Dipres figures as the Banco
Central's database republishes them) and its gross debt; and the bank-credit section of Mercados."""

from __future__ import annotations

import pandas as pd

from chilelatido.site.charts import chart, level_change, year_change
from chilelatido.site.data import Data
from chilelatido.site.fmt import DASH, F, _ok, last
from chilelatido.site.home import Panel, Row, Table
from chilelatido.site.sections import Page, Section
from chilelatido.site.trade import monthly, rolling12


def revenue_lede(t):
    """The Ingresos section's lede (the section has two variants)."""
    return t("De dónde vienen los ingresos del Gobierno Central: los impuestos y el cobre.",
             "Where the central government's revenue comes from: taxes and copper.")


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
        balance12, revenue12 = rolling12(balance), rolling12(revenue)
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
                                [(t("Balance", "Balance"), ratio, 1)], since="2012-01-01", fmt=lambda v: f.pct(v, signed=True)))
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
              "recientes disponibles. La variación real deflacta con el IPC promedio de cada período de 12 meses.",
              "Balance: total revenue minus total spending. Ratios use nominal GDP over the latest four quarters available. Real "
              "changes deflate by the average CPI of each 12-month period."),
        )]))

        copper = monthly(d, "fiscal_copper_revenue")
        copper_share = (rolling12(copper) / revenue12 * 100).dropna() if copper is not None else None
        c_when, c_share = last(copper_share)
        if c_when is not None:
            c_before = copper_share.get(c_when - pd.DateOffset(years=1))
            before_es = (f", frente a {f.pct(float(c_before), 1)} un año antes" if c_before is not None else "")
            before_en = (f", against {f.pct(float(c_before), 1)} a year earlier" if c_before is not None else "")
            sections.append(Section("ingresos", t("Ingresos", "Revenue"), revenue_lede(t), [Panel(
                t("El cobre de Codelco", "Codelco's copper"),
                t(f"En los 12 meses a {f.period(c_when, 'MONTHLY')}, los aportes de Codelco fueron el {f.pct(c_share, 1)} de los "
                  f"ingresos del Gobierno Central{before_es}.",
                  f"Over the 12 months to {f.period(c_when, 'MONTHLY')}, Codelco's contributions were {f.pct(c_share, 1)} of the "
                  f"central government's revenue{before_en}."),
                [chart(f, "chart-fiscal-copper", t("Aportes de Codelco, % de los ingresos totales, 12 meses",
                                                   "Codelco's contributions, % of total revenue, 12 months"),
                       [(t("Codelco", "Codelco"), copper_share, 2)], since="2010-01-01", start="2001-01-01", decimals=1)],
                t("Cobre bruto: lo que Codelco transfiere al fisco. Los impuestos de la minería privada están dentro de los "
                  "ingresos tributarios.",
                  "Gross copper revenue: what Codelco transfers to the treasury. Taxes on private mining are part of tax revenue."),
            )]))

    from chilelatido.site.fiscal_parts import (SPENDING_PARTS, TAX_PARTS, contributions_panel, debt_anchor_panel,
                                               funds_panel, rule_panel, transfers_share)

    # Revenue: what drives tax revenue, before the panel on taxes and copper.
    taxes = contributions_panel(d, f, TAX_PARTS, "chart-fiscal-tax-parts", "taxes")
    if taxes is not None:
        for sec in sections:
            if sec.id == "ingresos":
                sec.panels.insert(0, taxes)
                break
        else:
            sections.append(Section("ingresos", t("Ingresos", "Revenue"), revenue_lede(t), [taxes]))
    spending_panel = contributions_panel(d, f, SPENDING_PARTS, "chart-fiscal-spending-parts", "spending")
    if spending_panel is not None:
        when, share = transfers_share(d)
        intro = t(f"Los subsidios y las prestaciones previsionales fueron el {f.pct(share, 0)} del gasto del Gobierno "
                  f"Central en los 12 meses a {f.period(when, 'MONTHLY')}.",
                  f"Subsidies and pension benefits were {f.pct(share, 0)} of the central government's spending over the "
                  f"12 months to {f.period(when, 'MONTHLY')}.") if when is not None else ""
        sections.append(Section("gastos", t("Gastos", "Spending"), intro, [spending_panel]))

    # The fiscal rule opens the page: the structural balance against its target, and gross debt against its anchor.
    rule = [p for p in [rule_panel(d, f), debt_anchor_panel(d, f)] if p is not None]
    if rule:
        sections.insert(0, Section("regla", t("Regla fiscal", "Fiscal rule"), t(
            "Desde 2001 la política fiscal se guía por una meta de balance estructural, y desde 2021 la acompaña un nivel "
            "prudente de deuda bruta, hoy un ancla de 45% del PIB.",
            "Since 2001 fiscal policy has been guided by a structural balance target, and since 2021 by a prudent level of "
            "gross debt as well, now an anchor of 45% of GDP."), rule))

    from chilelatido.site.debt_simulator import debt_section

    simulator = debt_section(d, f)
    if simulator is not None:
        ids = [sec.id for sec in sections]
        sections.insert(ids.index("regla") + 1 if "regla" in ids else 0, simulator)

    debt_panels = [p for p in [interest_panel(d, f), funds_panel(d, f)] if p is not None]
    if debt_panels:
        sections.append(Section("deuda", t("Deuda y activos", "Debt and assets"), t(
            "Lo que paga el Fisco por su deuda y lo que ahorra en sus fondos soberanos.",
            "What the Treasury pays on its debt and what it saves in its sovereign funds."), debt_panels))

    from chilelatido.site.fiscal_parts import rule_rows

    rows = fiscal_rows(d, f) + rule_rows(d, f)
    if rows:
        sections.append(Section("datos", t("Últimos datos", "Latest readings"), tables=[Table(t("Fiscal", "Fiscal"), rows)]))
    return Page("fiscal", t("Fiscal", "Public finances"), t(
        "¿Cómo están las cuentas fiscales? La regla fiscal y la deuda, los ingresos, los gastos y los fondos soberanos del "
        "Gobierno Central.",
        "How are the public finances doing? The fiscal rule and the debt, the central government's revenue, spending and "
        "sovereign funds."), sections)


def interest_burden(d: Data) -> tuple[pd.Series | None, pd.Series | None]:
    """The central government's interest payments over the last 12 months as % of GDP and as % of its revenue."""
    interest, revenue = monthly(d, "fiscal_interest"), monthly(d, "fiscal_revenue")
    if interest is None:
        return None, None
    interest12 = rolling12(interest)
    of_gdp = share_of_gdp(interest12, gdp_four_quarters(d))
    of_revenue = (interest12 / rolling12(revenue) * 100).dropna() if revenue is not None else None
    return of_gdp, of_revenue


def interest_panel(d: Data, f: F) -> Panel | None:
    """Interest on the public debt, as Econvitals follows the cost of servicing the US debt."""
    t = f.t
    of_gdp, of_revenue = interest_burden(d)
    if of_gdp is None or len(of_gdp) < 13:
        return None
    when, value = last(of_gdp)
    before = of_gdp.get(when - pd.DateOffset(years=1))
    revenue_es = revenue_en = ""
    if of_revenue is not None and when in of_revenue.index:
        revenue_es = f" y {f.pct(float(of_revenue[when]), 1)} de sus ingresos"
        revenue_en = f" and {f.pct(float(of_revenue[when]), 1)} of its revenue"
    before_es = f", frente a {f.pct(float(before), 2)} del PIB un año antes" if before is not None else ""
    before_en = f", against {f.pct(float(before), 2)} of GDP a year earlier" if before is not None else ""
    lines = [(t("% del PIB", "% of GDP"), of_gdp, 1)]
    return Panel(
        t("Intereses de la deuda", "Interest on the debt"),
        t(f"En los 12 meses a {f.period(when, 'MONTHLY')}, los intereses que pagó el Gobierno Central equivalieron a "
          f"{f.pct(value, 2)} del PIB{revenue_es}{before_es}.",
          f"In the 12 months to {f.period(when, 'MONTHLY')}, the central government's interest payments came to "
          f"{f.pct(value, 2)} of GDP{revenue_en}{before_en}."),
        [chart(f, "chart-fiscal-interest", t("Intereses pagados en 12 meses, % del PIB", "Interest paid over 12 months, % of GDP"),
               lines, since="2010-01-01", decimals=2, fmt=lambda x: f.pct(x, 2))],
        t("Dirección de Presupuestos, publicada por el Banco Central: intereses del Gobierno Central total en los últimos 12 "
          "meses sobre el PIB nominal de los últimos cuatro trimestres.",
          "Budget office (Dipres), as published by the Banco Central: the total central government's interest over the last "
          "12 months over nominal GDP in the last four quarters."),
    )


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
    extra = [p for p in (lending_survey_panel(d, f), bank_delinquency_panel(d, f), delinquency_panel(d, f)) if p is not None]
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
              t("Promedios ponderados de las operaciones del mes, nivel nacional. La tasa de vivienda es real (UF). Las demás, "
                "nominales en pesos.",
                "Weighted averages of the month's operations, nationwide. The housing rate is real (UF). The others are nominal "
                "in pesos.")),
    ] + extra)


SURVEY_GROUPS = [("consumer", "consumo", "consumer loans"), ("mortgage", "vivienda", "mortgages"),
                 ("sme", "pymes", "small and medium firms"), ("large", "grandes empresas", "large firms")]


def lending_survey_panel(d: Data, f: F) -> Panel | None:
    """The Banco Central's bank lending survey: approval standards and demand, net percentages of banks."""
    t = f.t
    standards = {g: d(f"bls_standards_{g}") for g, _, _ in SURVEY_GROUPS}
    demand = {g: d(f"bls_demand_{g}") for g, _, _ in SURVEY_GROUPS}
    if any(s is None for s in standards.values()):
        return None
    when = max(s.index[-1] for s in standards.values())

    def word(value, kind, lang):
        if not _ok(value) or abs(value) < 0.5:
            return "sin cambios" if lang == "es" else "unchanged"
        if kind == "standards":
            return ("más flexibles" if value > 0 else "más restrictivos") if lang == "es" else ("easier" if value > 0 else "tighter")
        return ("más fuerte" if value > 0 else "más débil") if lang == "es" else ("stronger" if value > 0 else "weaker")

    def part(group, es, en, lang):
        s = standards[group].get(when, float("nan"))
        name = es if lang == "es" else en
        return f"{name} {word(s, 'standards', lang)} ({f.num(s, 0, signed=True)})"

    std_es = ", ".join(part(g, es, en, "es") for g, es, en in SURVEY_GROUPS)
    std_en = ", ".join(part(g, es, en, "en") for g, es, en in SURVEY_GROUPS)
    dem = demand.get("consumer")
    d_v = dem.get(when, float("nan")) if dem is not None else float("nan")
    m = demand.get("mortgage")
    m_v = m.get(when, float("nan")) if m is not None else float("nan")
    quarter = f.period(when, "QUARTERLY")
    return Panel(
        t("Encuesta de crédito bancario", "Bank lending survey"),
        t(f"En la encuesta del {quarter}, los bancos reportaron estándares de aprobación de créditos así: {std_es}. Percibieron "
          f"una demanda {word(d_v, 'demand', 'es')} por créditos de consumo ({f.num(d_v, 0, signed=True)}) y "
          f"{word(m_v, 'demand', 'es')} por créditos de vivienda ({f.num(m_v, 0, signed=True)}).",
          f"In the {quarter} survey, banks reported approval standards as follows: {std_en}. They saw {word(d_v, 'demand', 'en')} "
          f"demand for consumer loans ({f.num(d_v, 0, signed=True)}) and {word(m_v, 'demand', 'en')} demand for mortgages "
          f"({f.num(m_v, 0, signed=True)})."),
        [chart(f, "chart-lending-standards", t("Estándares de aprobación, % neto de bancos (positivo: más flexibles)",
                                               "Approval standards, net % of banks (positive: easier)"),
               [(t(es.capitalize(), en.capitalize()), standards[g], i + 1) for i, (g, es, en) in enumerate(SURVEY_GROUPS)],
               since="2015-01-01", xfmt="quarter", frequency="QUARTERLY", unit="", decimals=0, rows=12, signed=True,
               refs=[{"name": "", "value": 0}])],
        t("Encuesta de Crédito Bancario del Banco Central, trimestral: el porcentaje de bancos que reporta estándares más "
          "flexibles menos el que los reporta más restrictivos frente al trimestre anterior (en la demanda, más fuerte menos "
          "más débil).",
          "The Banco Central's quarterly bank lending survey: the share of banks reporting easier standards minus the share "
          "reporting tighter ones than in the previous quarter (for demand, stronger minus weaker)."),
    )


def bank_delinquency(d: Data) -> pd.DataFrame | None:
    """The banking system's loans 90 days or more overdue, % of each portfolio (data/cmf/delinquency.csv, from the CMF's
    monthly workbooks: chilelatido.banks)."""
    path = d.root.parent / "cmf" / "delinquency.csv"
    if not path.exists():
        return None
    frame = pd.read_csv(path, parse_dates=["month"]).set_index("month").sort_index()
    return frame if len(frame) else None


def bank_delinquency_panel(d: Data, f: F) -> Panel | None:
    t = f.t
    frame = bank_delinquency(d)
    if frame is None:
        return None
    frame = frame.reindex(pd.date_range(frame.index.min(), frame.index.max(), freq="MS"))
    when = frame["total"].dropna().index[-1]
    row = frame.loc[when]
    year_ago = frame["total"].get(when - pd.DateOffset(months=12), float("nan"))
    reading = t(
        f"En {f.period(when, 'MONTHLY')}, el {f.pct(row['total'], 2)} de las colocaciones de la banca tenía cuotas impagas "
        f"por 90 días o más"
        + (f", frente a {f.pct(year_ago, 2)} un año antes" if _ok(year_ago) else "")
        + f". En consumo, {f.pct(row['consumer'], 2)}. En vivienda, {f.pct(row['housing'], 2)}. En los créditos "
        f"comerciales, {f.pct(row['commercial'], 2)}.",
        f"In {f.period(when, 'MONTHLY')}, {f.pct(row['total'], 2)} of banks' loans were 90 days or more overdue"
        + (f", against {f.pct(year_ago, 2)} a year earlier" if _ok(year_ago) else "")
        + f". Consumer loans: {f.pct(row['consumer'], 2)}. Housing: {f.pct(row['housing'], 2)}. Commercial: "
        f"{f.pct(row['commercial'], 2)}.")
    return Panel(
        t("Morosidad de la banca", "Bank loans overdue"), reading,
        [chart(f, "chart-bank-delinquency", t("Colocaciones con morosidad de 90 días o más, % de cada cartera",
                                              "Loans 90 days or more overdue, % of each portfolio"),
               [(t("Total", "Total"), frame["total"], 1), (t("Consumo", "Consumer"), frame["consumer"], 2),
                (t("Vivienda", "Housing"), frame["housing"], 3), (t("Comerciales", "Commercial"), frame["commercial"], 4)],
               since=f"{frame.index[0].year}-01-01", decimals=2)],
        t("Comisión para el Mercado Financiero, indicador de morosidad de 90 días o más del sistema bancario (balances "
          "individuales, operaciones en Chile): el monto total de los créditos con alguna cuota impaga por 90 días o más, "
          "como porcentaje de cada cartera. El informe mensual de desempeño de la CMF destaca una cifra algo menor, "
          "calculada sobre otra base.",
          "Comisión para el Mercado Financiero, the banking system's 90-day delinquency indicator (individual balance "
          "sheets, operations in Chile): the whole amount of loans with an installment 90 days or more overdue, as a "
          "share of each portfolio. The CMF's monthly performance report headlines a somewhat lower figure, computed on "
          "another basis."),
    )


def delinquency_panel(d: Data, f: F) -> Panel | None:
    """People with debts 90 days or more overdue (CMF, via the BDE), men and women added."""
    t = f.t
    men, women = d("delinquent_debtors_men"), d("delinquent_debtors_women")
    if men is None or women is None:
        return None
    people = (men + women).dropna()
    amount = (d("delinquent_amount_men") + d("delinquent_amount_women")).dropna() if d("delinquent_amount_men") is not None else None
    if len(people) < 13:
        return None
    when, value = people.index[-1], float(people.iloc[-1])
    before = people.get(when - pd.DateOffset(months=12), float("nan"))
    a_now = float(amount.get(when, float("nan"))) if amount is not None else float("nan")
    a_before = float(amount.get(when - pd.DateOffset(months=12), float("nan"))) if amount is not None else float("nan")
    change = (value / before - 1) * 100 if _ok(before) else float("nan")
    a_change = (a_now / a_before - 1) * 100 if _ok(a_before) else float("nan")
    return Panel(
        t("Deudas impagas", "Unpaid debts"),
        t(f"En {f.period(when, 'MONTHLY')}, {f.num(value / 1000, 0)} mil personas tenían créditos impagos por 90 días o más "
          f"({f.pct(change, 1, signed=True)} en 12 meses), por un total de {f.num(a_now / 1000, 0)} mil millones de pesos "
          f"({f.pct(a_change, 1, signed=True)} nominal).",
          f"In {f.period(when, 'MONTHLY')}, {f.num(value / 1000, 0)} thousand people had loans 90 days or more overdue "
          f"({f.pct(change, 1, signed=True)} over 12 months), for a total of CLP {f.num(a_now / 1000, 0)} billion "
          f"({f.pct(a_change, 1, signed=True)} nominal)."),
        [level_change(
            f,
            chart(f, "chart-delinquent-people", t("Personas con créditos impagos por 90 días o más, miles",
                                                  "People with loans 90 days or more overdue, thousands"),
                  [(t("Personas", "People"), people / 1000, 1)], since="2016-01-01", unit="", decimals=0),
            chart(f, "chart-delinquent-people-change", t("Personas con créditos impagos por 90 días o más, variación en 12 "
                                                         "meses, %", "People with loans 90 days or more overdue, 12-month "
                                                         "change, %"),
                  [(t("Personas", "People"), year_change(people, "MONTHLY"), 1)], since="2016-01-01", signed=True))],
        t("Comisión para el Mercado Financiero, en la base de datos del Banco Central. Personas naturales, hombres y mujeres "
          "sumados.",
          "Comisión para el Mercado Financiero, in the Banco Central's database. Individuals, men and women added."),
    )
