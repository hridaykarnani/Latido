"""Comercio, Crédito comercial: how firms finance their sales and their trade.

- Between firms in Chile: the Banco Central's indicators of trade credit from electronic invoices (ICCE, experimental,
  monthly since 2018): domestic sales between firms by credit tranche (days between the invoice's issue and its due
  date: 0, 1 to 30, 31 to 60, 61 to 90, 91 and more) and the average term of each tranche. The site shows 12-month
  sums, which take out the months' swings: the share of sales on the spot and at more than 30 days, and the average term
  of sales on credit (each tranche's average term weighted by its sales). House measure measures/trade_credit.
- Banks and foreign trade: banks' foreign trade loans (real stock) and the average dollar rate of new export and import
  credits.
- With foreign suppliers and customers: non-financial firms' short-term external debt in trade credits, and the trade
  credit flows of the balance of payments.
"""

from __future__ import annotations

import pandas as pd

from chilelatido.site.charts import chart
from chilelatido.site.data import Data
from chilelatido.site.fmt import F, _ok, last
from chilelatido.site.home import Panel
from chilelatido.site.sections import Section

TRANCHES = ["d000", "d030", "d060", "d090", "d091"]  # 0, 1-30, 31-60, 61-90, 91+ days
CREDIT = TRANCHES[1:]
OVER_30 = ["d060", "d090", "d091"]


def icce_amounts(d: Data) -> pd.DataFrame | None:
    """Monthly sales by tranche (CLP thousand millions), months with every tranche only."""
    parts = {k: d(f"icce_amount_{k}") for k in TRANCHES}
    if any(s is None for s in parts.values()):
        return None
    frame = pd.DataFrame(parts).dropna()
    return frame if len(frame) >= 24 else None


def icce_twelve_months(d: Data) -> tuple[pd.DataFrame, pd.Series] | None:
    """(shares of 12-month sales by tranche in %, the amount-weighted average term of sales on credit in days), by
    month."""
    amounts = icce_amounts(d)
    terms = {k: d(f"icce_term_{k}") for k in CREDIT}
    if amounts is None or any(s is None for s in terms.values()):
        return None
    sums = amounts.rolling(12).sum().dropna()
    shares = sums.div(sums.sum(axis=1), axis=0) * 100
    days = pd.DataFrame(terms).reindex(amounts.index)
    weighted = (amounts[CREDIT] * days[CREDIT]).rolling(12).sum().sum(axis=1, min_count=len(CREDIT))
    term = (weighted / amounts[CREDIT].sum(axis=1).rolling(12).sum()).dropna()
    return shares, term


def between_firms_panel(d: Data, f: F) -> Panel | None:
    t = f.t
    result = icce_twelve_months(d)
    if result is None:
        return None
    shares, term = result
    month = shares.index[-1]
    now = shares.loc[month]
    before = month - pd.DateOffset(months=12)
    over = shares[OVER_30].sum(axis=1)
    p = lambda v: f.pct(v, 1)  # noqa: E731
    reading = t(
        f"En los 12 meses a {f.period(month, 'MONTHLY')}, {p(now['d000'])} de las ventas entre empresas con factura "
        f"electrónica fue al contado, {p(now['d030'])} con un plazo de hasta 30 días y {p(over[month])} a más de 30 "
        f"días.",
        f"In the 12 months to {f.period(month, 'MONTHLY')}, {p(now['d000'])} of sales between firms with an electronic "
        f"invoice were paid on the spot, {p(now['d030'])} had up to 30 days to pay and {p(over[month])} more than 30 "
        f"days.")
    if before in over.index:
        change = over[month] - over[before]
        reading += t(f" Un año antes, la parte a más de 30 días era {p(over[before])}.",
                     f" A year earlier, the share at more than 30 days was {p(over[before])}.") if abs(change) >= 0.05 else ""
    if month in term.index:
        reading += t(f" El plazo promedio de las ventas a crédito fue de {f.num(term[month], 1)} días.",
                     f" Sales on credit gave buyers {f.num(term[month], 1)} days on average.")
    return Panel(
        t("Entre empresas en Chile", "Between firms in Chile"),
        reading,
        [chart(f, "chart-icce-shares", t("Ventas entre empresas al contado y a más de 30 días, % de las ventas de 12 meses",
                                         "Sales between firms on the spot and at more than 30 days, % of 12-month sales"),
               [(t("Al contado", "On the spot"), shares["d000"], 1), (t("A más de 30 días", "More than 30 days"), over, 2)],
               since="2019-01-01", start="2018-01-01"),
         chart(f, "chart-icce-term", t("Plazo promedio de las ventas a crédito, días, 12 meses",
                                       "Average term of sales on credit, days, 12 months"),
               [(t("Plazo promedio", "Average term"), term, 1)], since="2019-01-01", start="2018-01-01", unit="",
               decimals=1)],
        t("Banco Central de Chile, indicadores de crédito comercial entre empresas (estadística experimental, basada en "
          "las facturas electrónicas de ventas en Chile, sin exportaciones ni importaciones). El plazo es el número de "
          "días entre la emisión de la factura y su vencimiento, no la fecha en que se pagó. Sumas de 12 meses. El plazo "
          "promedio pondera el de cada tramo por sus ventas. Desde mayo de 2019 la ley de pago a 30 días (Ley 21.131) "
          "limita los plazos entre empresas, con excepciones pactadas.",
          "Banco Central de Chile, indicators of trade credit between firms (an experimental statistic, from the "
          "electronic invoices of sales within Chile, without exports or imports). The term is the number of days between "
          "the invoice's issue and its due date, not the day it was paid. 12-month sums. The average term weights each "
          "tranche's term by its sales. Since May 2019 the 30-day payment law (Ley 21.131) limits terms between firms, "
          "with agreed exceptions."),
    )


def banks_panel(d: Data, f: F) -> Panel | None:
    t = f.t
    real, nominal = d("trade_loans_real"), d("trade_loans")
    exports, imports = d("export_credit_rate"), d("import_credit_rate")
    if real is None or nominal is None or len(real) < 13:
        return None
    yoy = (real / real.shift(12) * 100 - 100).dropna()
    when, value = last(yoy)
    _, stock = last(nominal)
    reading = t(
        f"Los créditos de comercio exterior de los bancos sumaban ${f.num(stock / 1000, 1)} billones en "
        f"{f.period(when, 'MONTHLY')}, {f.pct(abs(value), 1)} {'más' if value >= 0 else 'menos'} que un año antes en "
        f"términos reales.",
        f"Banks' foreign trade loans stood at CLP {f.num(stock / 1000, 1)} trillion in {f.period(when, 'MONTHLY')}, "
        f"{f.pct(abs(value), 1)} {'more' if value >= 0 else 'less'} than a year earlier in real terms.")
    charts = [chart(f, "chart-trade-loans", t("Créditos de comercio exterior de los bancos, variación real en 12 meses, %",
                                              "Banks' foreign trade loans, real change over 12 months, %"),
                    [(t("Créditos de comercio exterior", "Foreign trade loans"), yoy, 1)], since="2015-01-01",
                    start="1990-01-01", refs=[{"name": "", "value": 0}], signed=True)]
    x_flow, m_flow = d("export_credit_flow"), d("import_credit_flow")
    if x_flow is not None and m_flow is not None and len(x_flow) >= 24 and len(m_flow) >= 24:
        # Pesos lent in the month (the Banco Central's table: "miles de millones de pesos"), summed over 12 months.
        x12, m12 = x_flow.sort_index().rolling(12).sum().dropna(), m_flow.sort_index().rolling(12).sum().dropna()
        f_when, x_now = last(x12)
        m_now = float(m12.get(f_when, float("nan")))
        x_before, m_before = x12.get(f_when - pd.DateOffset(months=12)), m12.get(f_when - pd.DateOffset(months=12))
        if x_before and m_before and _ok(m_now):
            x_chg, m_chg = (x_now / x_before - 1) * 100, (m_now / m_before - 1) * 100
            reading += t(f" En los 12 meses a {f.period(f_when, 'MONTHLY')}, los bancos otorgaron ${f.num(x_now / 1000, 1)} billones en "
                         f"créditos de exportación ({f.pct(x_chg, 1, signed=True)} en un año) y ${f.num(m_now / 1000, 1)} "
                         f"billones en créditos de importación ({f.pct(m_chg, 1, signed=True)}).",
                         f" In the 12 months to {f.period(f_when, 'MONTHLY')}, banks lent CLP {f.num(x_now / 1000, 1)} trillion "
                         f"in export credits ({f.pct(x_chg, 1, signed=True)} over a year) and CLP {f.num(m_now / 1000, 1)} "
                         f"trillion in import credits ({f.pct(m_chg, 1, signed=True)}).")
        charts.append(chart(f, "chart-trade-credit-flows", t("Créditos nuevos de comercio exterior, suma de 12 meses, "
                                                             "billones de pesos",
                                                             "New foreign trade credits, 12-month sum, CLP trillion"),
                            [(t("Exportación", "Exports"), x12 / 1000, 1), (t("Importación", "Imports"), m12 / 1000, 2)],
                            since="2015-01-01", unit="", decimals=1))
    if exports is not None and imports is not None:
        r_when, x_rate = last(exports)
        _, m_rate = last(imports)
        reading += t(f" En {f.period(r_when, 'MONTHLY')}, los créditos nuevos en dólares para exportar se otorgaron a una "
                     f"tasa promedio de {f.pct(x_rate, 2)} y los para importar, a {f.pct(m_rate, 2)}.",
                     f" In {f.period(r_when, 'MONTHLY')}, new dollar credits for exports carried an average rate of "
                     f"{f.pct(x_rate, 2)} and those for imports {f.pct(m_rate, 2)}.")
        charts.append(chart(f, "chart-trade-loan-rates", t("Tasa promedio de los créditos nuevos de comercio exterior en "
                                                           "dólares, %", "Average rate on new dollar foreign trade "
                                                                         "credits, %"),
                            [(t("Exportación", "Exports"), exports, 1), (t("Importación", "Imports"), imports, 2)],
                            since="2015-01-01", decimals=2))
    return Panel(
        t("Bancos y comercio exterior", "Banks and foreign trade"),
        reading, charts,
        t("Banco Central de Chile: colocaciones de comercio exterior del sistema bancario (saldos, deflactados por el IPC "
          "para la variación real), tasas promedio de los créditos de exportación e importación otorgados en el mes, a nivel "
          "nacional, y sus montos en pesos, sumados en 12 meses. Buena parte son créditos en dólares contabilizados en pesos, así que su variación también refleja el "
          "tipo de cambio.",
          "Banco Central de Chile: the banking system's foreign trade loans (stocks, deflated by the CPI for the real change) "
          "the average rates of export and import credits granted in the month, nationwide, and their amounts in pesos, "
          "summed over 12 months. Many are dollar loans "
          "booked in pesos, so their change also reflects the exchange rate."),
    )


def abroad_panel(d: Data, f: F) -> Panel | None:
    t = f.t
    debt = d("ext_debt_trade_short")
    liabilities, assets = d("fa_trade_credit_liab"), d("fa_trade_credit_assets")
    if debt is None or len(debt) < 13:
        return None
    when, value = last(debt)
    before = debt.get(when - pd.DateOffset(months=12))
    reading = t(
        f"Las empresas no financieras debían US$ {f.num(value / 1000, 1)} mil millones en créditos comerciales de corto "
        f"plazo a proveedores del exterior en {f.period(when, 'MONTHLY')}"
        + (f", frente a US$ {f.num(before / 1000, 1)} mil millones un año antes." if before is not None else "."),
        f"Non-financial firms owed US${f.num(value / 1000, 1)} billion in short-term trade credit to foreign suppliers "
        f"in {f.period(when, 'MONTHLY')}"
        + (f", against US${f.num(before / 1000, 1)} billion a year earlier." if before is not None else "."))
    if liabilities is not None and assets is not None and len(liabilities) >= 12 and len(assets) >= 12:
        l12, a12 = float(liabilities.tail(12).sum()), float(assets.tail(12).sum())
        month = f.period(liabilities.index[-1], "MONTHLY")
        reading += t(f" En la balanza de pagos de los 12 meses a {month}, el crédito que el exterior dio a empresas "
                     f"chilenas {'aumentó' if l12 >= 0 else 'bajó'} en US$ {f.num(abs(l12), 0)} millones y el que ellas "
                     f"dieron a clientes del exterior {'aumentó' if a12 >= 0 else 'bajó'} en US$ {f.num(abs(a12), 0)} "
                     f"millones.",
                     f" In the balance of payments for the 12 months to {month}, credit from abroad to Chilean firms "
                     f"{'rose' if l12 >= 0 else 'fell'} by US${f.num(abs(l12), 0)} million and the credit they gave "
                     f"customers abroad {'rose' if a12 >= 0 else 'fell'} by US${f.num(abs(a12), 0)} million.")
    return Panel(
        t("Con proveedores y clientes del exterior", "With suppliers and customers abroad"),
        reading,
        [chart(f, "chart-trade-credit-debt", t("Deuda externa de corto plazo en créditos comerciales, empresas no "
                                               "financieras, US$ miles de millones",
                                               "Short-term external debt in trade credit, non-financial firms, US$ "
                                               "billions"),
               [(t("Créditos comerciales de corto plazo", "Short-term trade credit"), debt / 1000, 1)],
               since="2010-01-01", start="2003-01-01", unit="", decimals=1)],
        t("Banco Central de Chile: deuda externa por sector e instrumento (saldos a fin de mes) y cuenta financiera de la "
          "balanza de pagos, otra inversión, créditos comerciales (flujos mensuales, sumas de 12 meses).",
          "Banco Central de Chile: external debt by sector and instrument (end-of-month stocks) and the balance of "
          "payments' financial account, other investment, trade credit (monthly flows, 12-month sums)."),
    )


def trade_credit_section(d: Data, f: F) -> Section | None:
    t = f.t
    panels = [p for p in (between_firms_panel(d, f), banks_panel(d, f), abroad_panel(d, f)) if p is not None]
    if not panels:
        return None
    return Section("credito-comercial", t("Crédito comercial", "Trade credit"), t(
        "Cuánto se financian las empresas con sus proveedores y con los bancos para vender y comerciar con el exterior.",
        "How much firms finance themselves through their suppliers and banks to sell and to trade with the world."),
        panels)


def trade_credit_measures(d: Data) -> dict:
    """The house measure's latest values, for the replication check (measures/trade_credit)."""
    result = icce_twelve_months(d)
    if result is None:
        return {}
    shares, term = result
    month = shares.index[-1]
    entry = lambda v: {"date": month.strftime("%Y-%m-%d"), "value": float(v)}  # noqa: E731
    out = {"icce_spot_share_12m": entry(shares.loc[month, "d000"]),
           "icce_over30_share_12m": entry(shares.loc[month, OVER_30].sum())}
    if month in term.index and _ok(term[month]):
        out["icce_credit_term_12m"] = entry(term[month])
    return out
