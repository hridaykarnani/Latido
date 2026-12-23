"""Capital flows and the international investment position, from the Banco Central's balance of payments: the
monthly financial account (direct and portfolio investment, pension funds' investment abroad, reserve assets) and the
quarterly international investment position. Flows follow the IMF's sixth manual: a positive flow of liabilities is
money coming into Chile, a positive flow of assets is money residents put abroad."""

from __future__ import annotations

import pandas as pd

from chilelatido.site.charts import chart
from chilelatido.site.data import Data
from chilelatido.site.fmt import F, _ok, last
from chilelatido.site.home import Panel, Row
from chilelatido.site.sections import Section
from chilelatido.site.trade import billions, money, monthly, rolling12

FLOWS = [  # key, Spanish, English, colour slot
    ("fa_fdi_liabilities", "Inversión extranjera directa en Chile", "Foreign direct investment in Chile", 1),
    ("fa_portfolio_liabilities", "Inversión de cartera de no residentes", "Non-residents' portfolio investment", 2),
    ("fa_pension_portfolio", "Fondos de pensiones en el exterior (cartera)", "Pension funds abroad (portfolio)", 3),
]


def twelve_months(d: Data) -> tuple[pd.Timestamp | None, dict[str, pd.Series]]:
    """12-month sums of the monthly flows, US$ millions, and the latest month all of them have."""
    sums = {key: rolling12(monthly(d, key)) for key in [k for k, *_ in FLOWS] + ["fa_reserves"]}
    sums = {k: s for k, s in sums.items() if s is not None and len(s)}
    ends = [s.index[-1] for k, s in sums.items() if k != "fa_reserves"]
    if len(ends) < len(FLOWS):
        return None, sums
    return min(ends), sums


def flows_panel(d: Data, f: F) -> Panel | None:
    t = f.t
    when, sums = twelve_months(d)
    if when is None:
        return None
    fdi, portfolio, pensions = (float(sums[k].get(when, float("nan"))) for k, *_ in FLOWS)
    month = f.period(when, "MONTHLY")
    buy_es, buy_en = ("compraron", "purchases") if portfolio >= 0 else ("vendieron", "sales")
    put_es, put_en = ("invirtieron", "purchases") if pensions >= 0 else ("vendieron", "sales")
    of_es = "en" if pensions >= 0 else "de sus"
    reading_es = (f"En los 12 meses a {month}, la inversión extranjera directa en Chile sumó {money(f, fdi)}. Los no "
                  f"residentes {buy_es} {money(f, abs(portfolio)).replace(' millones', ' millones netos')} "
                  f"de acciones y bonos chilenos, y los fondos de pensiones {put_es} "
                  f"{money(f, abs(pensions)).replace(' millones', ' millones netos')} {of_es} acciones y bonos del exterior.")
    reading_en = (f"In the 12 months to {month}, foreign direct investment in Chile came to {money(f, fdi)}. Non-residents "
                  f"made net {buy_en} of {money(f, abs(portfolio))} of Chilean shares and bonds, and pension funds made net "
                  f"{put_en} of {money(f, abs(pensions))} of foreign shares and bonds.")
    # The split of non-residents' portfolio flows into debt securities and shares (with fund shares), when pulled.
    debt, equity = (rolling12(monthly(d, k)) for k in ("fa_portfolio_liab_debt", "fa_portfolio_liab_equity"))
    if debt is not None and equity is not None and when in debt.index and when in equity.index:
        b, e = float(debt[when]), float(equity[when])
        if abs(b + e - portfolio) <= max(1.0, 0.01 * abs(portfolio)):  # the two parts add up to the total
            def part_es(value, what):
                return f"{'compras' if value >= 0 else 'ventas'} netas por {money(f, abs(value))} en {what}"

            def part_en(value, what):
                return f"net {'purchases' if value >= 0 else 'sales'} of {money(f, abs(value))} of {what}"

            reading_es = reading_es.replace(
                " de acciones y bonos chilenos,",
                f" de acciones y bonos chilenos ({part_es(b, 'bonos')} y {part_es(e, 'acciones y cuotas de fondos')}),", 1)
            reading_en = reading_en.replace(
                " of Chilean shares and bonds,",
                f" of Chilean shares and bonds ({part_en(b, 'bonds')} and {part_en(e, 'shares and fund units')}),", 1)
    reserves = sums.get("fa_reserves")
    if reserves is not None and when in reserves.index and _ok(reserves[when]):
        r = float(reserves[when])
        reading_es += (f" Las reservas internacionales del Banco Central {'aumentaron' if r >= 0 else 'bajaron'} en "
                       f"{money(f, abs(r))} por transacciones.")
        reading_en += (f" The Banco Central's reserves {'rose' if r >= 0 else 'fell'} by {money(f, abs(r))} through "
                       f"transactions.")
    lines = [(t(es, en), billions(sums[key]), slot) for key, es, en, slot in FLOWS]
    return Panel(
        t("Inversión extranjera y de cartera", "Foreign and portfolio investment"),
        t(reading_es, reading_en),
        [chart(f, "chart-capital-flows", t("Suma de 12 meses, US$ miles de millones", "12-month sum, US$ billions"),
               lines, since="2012-01-01", refs=[{"name": "", "value": 0}], unit="", decimals=1, rows=12)],
        t("Cuenta financiera de la balanza de pagos del Banco Central, mensual. Para los pasivos, un valor positivo es "
          "dinero que entra a Chile. Para los activos de los fondos de pensiones, dinero que sale. La inversión directa "
          "incluye las utilidades que las empresas extranjeras reinvierten en el país, que suben y bajan con sus ganancias "
          "(en la minería, con el precio del cobre).",
          "The Banco Central's monthly balance-of-payments financial account. For liabilities, a positive value is money "
          "coming into Chile. For pension funds' assets, money going out. Direct investment includes the profits foreign "
          "firms reinvest in the country, which rise and fall with their earnings (in mining, with the copper price)."),
    )


def position_panel(d: Data, f: F) -> Panel | None:
    t = f.t
    ratio = d("niip_gdp")
    when, value = last(ratio)
    if when is None:
        return None
    year_ago = ratio.get(when - pd.DateOffset(years=1), float("nan"))
    quarter = f.period(when, "QUARTERLY")
    if value < 0:
        lead_es = f"Al cierre del {quarter}, los pasivos de Chile con el exterior superaban a sus activos en {f.pct(-value, 1)} del PIB"
        lead_en = f"At the end of {quarter}, Chile's liabilities to the rest of the world exceeded its assets by {f.pct(-value, 1)} of GDP"
    else:
        lead_es = f"Al cierre del {quarter}, los activos de Chile en el exterior superaban a sus pasivos en {f.pct(value, 1)} del PIB"
        lead_en = f"At the end of {quarter}, Chile's assets abroad exceeded its liabilities by {f.pct(value, 1)} of GDP"
    before_es = before_en = ""
    if _ok(year_ago):
        before_es = f" (posición neta de {f.pct(value, 1, signed=True)}, frente a {f.pct(year_ago, 1, signed=True)} un año antes)"
        before_en = f" (a net position of {f.pct(value, 1, signed=True)}, against {f.pct(year_ago, 1, signed=True)} a year earlier)"
    extra_es = extra_en = ""
    debt = d("external_debt_gdp")
    if debt is not None and when in debt.index and _ok(debt[when]):
        debt_ago = debt.get(when - pd.DateOffset(years=1), float("nan"))
        change_es = f", frente a {f.pct(debt_ago, 1)} un año antes" if _ok(debt_ago) else ""
        change_en = f", against {f.pct(debt_ago, 1)} a year earlier" if _ok(debt_ago) else ""
        extra_es += f" La deuda externa bruta equivalía a {f.pct(debt[when], 1)} del PIB{change_es}."
        extra_en += f" Gross external debt was {f.pct(debt[when], 1)} of GDP{change_en}."
    reserves, pensions = d("iip_reserves"), d("iip_pension_assets")
    if reserves is not None and pensions is not None and when in reserves.index and when in pensions.index:
        extra_es += (f" Los fondos de pensiones tenían {money(f, pensions[when])} en el exterior y el Banco Central, "
                     f"{money(f, reserves[when])} en reservas internacionales.")
        extra_en += (f" Pension funds held {money(f, pensions[when])} abroad and the Banco Central "
                     f"{money(f, reserves[when])} in international reserves.")
    return Panel(
        t("Posición de inversión internacional", "International investment position"),
        t(lead_es + before_es + "." + extra_es, lead_en + before_en + "." + extra_en),
        [chart(f, "chart-niip", t("Posición de inversión internacional neta y deuda externa bruta, % del PIB",
                                  "Net international investment position and gross external debt, % of GDP"),
               [(t("Posición neta", "Net position"), ratio, 1)]
               + ([(t("Deuda externa bruta", "Gross external debt"), debt, 4)] if debt is not None else []),
               since="2008-01-01", xfmt="quarter", frequency="QUARTERLY", refs=[{"name": "", "value": 0}],
               fmt=lambda v: f.pct(v, 1, signed=True), rows=12)]
        + ([chart(f, "chart-iip-holders", t("Activos en el exterior, US$ miles de millones", "Assets abroad, US$ billions"),
                  [(t("Fondos de pensiones", "Pension funds"), pensions / 1000, 2),
                   (t("Reservas del Banco Central", "Banco Central reserves"), reserves / 1000, 3)],
                  since="2008-01-01", xfmt="quarter", frequency="QUARTERLY", unit="", decimals=1, rows=12)]
           if reserves is not None and pensions is not None else []),
        t("Banco Central de Chile: activos menos pasivos financieros de los residentes con el resto del mundo, al cierre de "
          "cada trimestre, como porcentaje del PIB de los últimos cuatro trimestres. Cambia con los flujos y también con "
          "los precios de los activos y el tipo de cambio. La deuda externa bruta suma los pasivos en forma de deuda "
          "(préstamos, bonos, créditos comerciales, depósitos), sin acciones ni inversión directa en capital.",
          "Banco Central de Chile: residents' financial assets minus liabilities with the rest of the world at the end of "
          "each quarter, as a share of GDP over the last four quarters. It moves with flows and also with asset prices and "
          "the exchange rate. Gross external debt adds up the liabilities that take the form of debt (loans, bonds, trade "
          "credit, deposits), leaving out shares and equity in direct investment."),
    )


def capital_section(d: Data, f: F) -> Section | None:
    t = f.t
    panels = [p for p in (flows_panel(d, f), position_panel(d, f)) if p is not None]
    if not panels:
        return None
    return Section("capitales", t("Flujos de capital", "Capital flows"), t(
        "Cuánto invierten los extranjeros en Chile y los chilenos afuera, y cuánto le debe Chile al resto del mundo.",
        "How much foreigners invest in Chile and Chileans abroad, and what Chile owes the rest of the world."), panels)


def capital_rows(d: Data, f: F) -> list[Row]:
    """Rows for the trade page's latest-readings table."""
    t = f.t
    rows = []
    when, sums = twelve_months(d)
    if when is not None:
        fdi = sums["fa_fdi_liabilities"]
        before = fdi.get(when - pd.DateOffset(years=1), float("nan"))
        diff = fdi[when] - before if _ok(before) else float("nan")
        change = (f"{'+' if diff >= 0 else '−'}{money(f, abs(diff))} {t('frente a un año antes', 'against a year earlier')}"
                  if _ok(diff) else "")
        rows.append(Row(t("Inversión extranjera directa en Chile (12 meses)", "Foreign direct investment in Chile (12 months)"),
                        money(f, fdi[when]), f.period(when, "MONTHLY"), change, t("balanza de pagos", "balance of payments"),
                        d.released(f, "fa_fdi_liabilities", when)))
    ratio = d("niip_gdp")
    when, value = last(ratio)
    if when is not None:
        year_ago = ratio.get(when - pd.DateOffset(years=1), float("nan"))
        rows.append(Row(t("Posición de inversión internacional neta, % del PIB", "Net international investment position, % of GDP"),
                        f.pct(value, 1, signed=True), f.period(when, "QUARTERLY"),
                        f"{f.pp(value - year_ago)} {t('en un año', 'over a year')}" if _ok(year_ago) else "",
                        t("balanza de pagos", "balance of payments"), d.released(f, "niip_gdp", when)))
    debt = d("external_debt_gdp")
    when, value = last(debt)
    if when is not None:
        year_ago = debt.get(when - pd.DateOffset(years=1), float("nan"))
        rows.append(Row(t("Deuda externa bruta, % del PIB", "Gross external debt, % of GDP"), f.pct(value, 1),
                        f.period(when, "QUARTERLY"),
                        f"{f.pp(value - year_ago)} {t('en un año', 'over a year')}" if _ok(year_ago) else "",
                        t("balanza de pagos", "balance of payments"), d.released(f, "external_debt_gdp", when)))
    return rows
