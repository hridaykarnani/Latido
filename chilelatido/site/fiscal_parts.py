"""Fiscal, in more detail: the fiscal rule (the structural balance and its targets, gross debt against its 45% anchor),
what drives tax revenue and spending, and the sovereign funds.

Sources: the central government's operations and debt as the Banco Central's database republishes Dipres's figures
(series F051); the sovereign funds and the Treasury's other assets at market value, monthly in US$ millions (F051,
Activos Consolidados del Tesoro Público); the structural balance from Dipres's yearly workbook on the cyclically
adjusted balance (``data/dipres/structural.csv``, ``scripts/pull_dipres.py``); and the targets set by each fiscal
policy decree (``registry/fiscal_targets.csv``, with the decree and its source).
"""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

from chilelatido.site.charts import chart
from chilelatido.site.data import ROOT, Data
from chilelatido.site.fmt import DASH, F, _ok, last
from chilelatido.site.home import Panel, Row
from chilelatido.site.trade import money as usd_millions
from chilelatido.site.trade import monthly, rolling12

DEBT_ANCHOR = 45.0  # % of GDP, gross debt of the central government: Decreto N°486 de 2026, as the decrees before it
TARGETS_FILE = ROOT / "registry" / "fiscal_targets.csv"

# Tax revenue (budgetary central government): three parts in color, the rest in gray.
TAX_PARTS = [
    (["fiscal_tax_vat"], 1, "IVA", "VAT"),
    (["fiscal_tax_income"], 2, "Impuestos a la renta", "Income taxes"),
    (["fiscal_tax_specific"], 3, "Impuestos específicos (combustibles y tabaco)", "Specific taxes (fuels and tobacco)"),
    (["fiscal_tax_trade", "fiscal_tax_acts", "fiscal_tax_other"], 0, "Comercio exterior, actos jurídicos y otros",
     "Foreign trade, legal acts and other"),
]
# Total spending of the central government: current spending by type plus investment and capital transfers.
SPENDING_PARTS = [
    (["fiscal_subsidies"], 1, "Subsidios y donaciones", "Subsidies and grants"),
    (["fiscal_pensions"], 2, "Prestaciones previsionales", "Pension benefits"),
    (["fiscal_personnel"], 3, "Personal", "Personnel"),
    (["fiscal_investment", "fiscal_capital_transfers"], 4, "Inversión y transferencias de capital",
     "Investment and capital transfers"),
    (["fiscal_goods_services", "fiscal_interest", "fiscal_other_spending"], 0, "Bienes y servicios, intereses y otros",
     "Goods and services, interest and other"),
]


def _cpi_average12(d: Data) -> pd.Series | None:
    cpi = monthly(d, "cpi_index")
    return cpi.rolling(12, min_periods=12).mean() if cpi is not None else None


def parts_sum(d: Data, keys: list[str]) -> pd.Series | None:
    """The monthly sum of several series (only months all of them have), or None if one is missing."""
    series = [monthly(d, k) for k in keys]
    if any(s is None for s in series):
        return None
    return pd.concat(series, axis=1, sort=True).sum(axis=1, min_count=len(series)).dropna()


def real_contributions(d: Data, parts: list) -> pd.DataFrame | None:
    """Each part's contribution, in percentage points, to the real change of the parts' total over the last 12 months
    against the 12 months before (each 12-month sum deflated by the average CPI of its months); column ``total`` is
    that change. The contributions add up to it."""
    prices = _cpi_average12(d)
    if prices is None:
        return None
    sums = {}
    for keys, slot, es, en in parts:
        flow = parts_sum(d, keys)
        if flow is None:
            return None
        sums[es] = rolling12(flow.asfreq("MS"))
    real = pd.DataFrame(sums).div(prices, axis=0).dropna()
    if real.empty:
        return None
    before = real.shift(12, freq="MS").reindex(real.index)
    base = before.sum(axis=1)
    out = real.sub(before).div(base, axis=0) * 100
    out["total"] = (real.sum(axis=1) / base - 1) * 100
    return out.dropna()


def _plural(name_es: str) -> bool:
    """Whether a part's Spanish name takes a plural verb: 'Impuestos a la renta', 'Inversión y transferencias'."""
    return name_es.split()[0].endswith("s") or " y " in name_es


def _top_two(f: F, row: pd.Series, parts: list) -> tuple[str, str]:
    """'X added a pp and Y b pp' for the two parts that added (or took away) the most."""
    named = [(float(row[es]), es, en) for keys, slot, es, en in parts if slot != 0]
    named.sort(key=lambda x: abs(x[0]), reverse=True)
    (a, a_es, a_en), (b, b_es, b_en) = named[0], named[1]
    lower = lambda s: s[0].lower() + s[1:] if s and not s[:3].isupper() else s  # noqa: E731
    verb = "aportaron" if _plural(a_es) else "aportó"
    return (f"{lower(a_es)} {verb} {f.pp(a)} y {lower(b_es)}, {f.pp(b)}",
            f"{lower(a_en)} added {f.pp(a)} and {lower(b_en)}, {f.pp(b)}")


def contributions_panel(d: Data, f: F, parts: list, cid: str, which: str) -> Panel | None:
    t = f.t
    table = real_contributions(d, parts)
    if table is None or len(table) < 13:
        return None
    when, row = table.index[-1], table.iloc[-1]
    es_top, en_top = _top_two(f, row, parts)
    month = f.period(when, "MONTHLY")
    if which == "taxes":
        title = t("Qué mueve la recaudación", "What drives tax revenue")
        reading = t(f"La recaudación tributaria de los 12 meses a {month} varió {f.pct(row['total'], 1, signed=True)} en "
                    f"términos reales frente a los 12 meses anteriores: {es_top}.",
                    f"Tax revenue over the 12 months to {month} changed {f.pct(row['total'], 1, signed=True)} in real "
                    f"terms from the 12 months before: {en_top}.")
        total_name = t("Recaudación tributaria", "Tax revenue")
        note = t("Ingresos tributarios netos del Gobierno Central presupuestario (Dipres, publicados por el Banco Central): "
                 "sumas de 12 meses deflactadas por el IPC promedio de esos meses. Las barras suman la variación real "
                 "(la línea). La renta incluye la declaración anual de abril, neta de devoluciones.",
                 "Net tax revenue of the budgetary central government (Dipres, as published by the Banco Central): "
                 "12-month sums deflated by the average CPI of those months. The bars add up to the real change (the "
                 "line). Income taxes include April's annual return, net of refunds.")
    else:
        title = t("Qué mueve el gasto", "What drives spending")
        reading = t(f"El gasto total del Gobierno Central de los 12 meses a {month} varió "
                    f"{f.pct(row['total'], 1, signed=True)} en términos reales frente a los 12 meses anteriores: {es_top}.",
                    f"The central government's total spending over the 12 months to {month} changed "
                    f"{f.pct(row['total'], 1, signed=True)} in real terms from the 12 months before: {en_top}.")
        total_name = t("Gasto total", "Total spending")
        note = t("Gasto total del Gobierno Central (Dipres, publicado por el Banco Central): el gasto corriente por tipo más "
                 "la inversión y las transferencias de capital, sumas de 12 meses deflactadas por el IPC promedio de esos "
                 "meses. Las barras suman la variación real (la línea). Los subsidios y donaciones son las transferencias "
                 "corrientes a personas, empresas e instituciones. Las prestaciones previsionales incluyen la Pensión "
                 "Garantizada Universal.",
                 "The central government's total spending (Dipres, as published by the Banco Central): current spending by "
                 "type plus investment and capital transfers, 12-month sums deflated by the average CPI of those months. "
                 "The bars add up to the real change (the line). Subsidies and grants are current transfers to people, "
                 "firms and institutions. Pension benefits include the Pensión Garantizada Universal.")
    lines = [(t(es, en), table[es], slot, "stack") for keys, slot, es, en in parts]
    lines.append((total_name, table["total"], 0, "total"))
    return Panel(title, reading, [chart(
        f, cid, t("Variación real de 12 meses frente a los 12 anteriores y aporte de cada parte, puntos porcentuales",
                  "Real change of 12 months against the 12 before and each part's contribution, percentage points"),
        lines, since=(table.index[-1] - pd.DateOffset(years=2)).strftime("%Y-%m-01"), start="2006-01-01", unit=" pp",
        decimals=1, signed=True, rows=12,
        fmt=lambda v: f.pp(v), refs=[{"name": "", "value": 0}])], note)


def transfers_share(d: Data) -> tuple[pd.Timestamp | None, float]:
    """Subsidies and pension benefits as a share of total spending over the latest 12 months, %."""
    parts, total = parts_sum(d, ["fiscal_subsidies", "fiscal_pensions"]), monthly(d, "fiscal_spending")
    if parts is None or total is None:
        return None, float("nan")
    share = (rolling12(parts.asfreq("MS")) / rolling12(total.asfreq("MS")) * 100).dropna()
    return (share.index[-1], float(share.iloc[-1])) if len(share) else (None, float("nan"))


# ---------------------------------------------------------------- the fiscal rule


def read_targets(path: Path = TARGETS_FILE) -> pd.DataFrame:
    """The structural-balance targets by year (% of GDP, negative for a deficit), with the decree that set each."""
    if not Path(path).exists():
        return pd.DataFrame(columns=["target", "decree", "source"])
    return pd.read_csv(path).set_index("year").sort_index()


def structural(d: Data) -> pd.DataFrame | None:
    """Dipres's structural (cyclically adjusted) and actual balances by year, % of GDP (data/dipres/structural.csv)."""
    path = d.root.parent / "dipres" / "structural.csv"
    if not path.exists():
        return None
    frame = pd.read_csv(path).set_index("year").sort_index()
    return frame if not frame.empty else None


QUARTERS = {"es": ["primer", "segundo", "tercer", "cuarto"], "en": ["first", "second", "third", "fourth"]}


def projections(d: Data) -> tuple[str | None, pd.DataFrame | None]:
    """The newest public finance report's projections (data/dipres/projections.csv): its name ("IFP 3T26") and rows
    (year, measure, value, kind)."""
    from chilelatido.dipres import latest_projections

    path = d.root.parent / "dipres" / "projections.csv"
    if not path.exists():
        return None, None
    return latest_projections(pd.read_csv(path))


def report_title(f: F, report: str) -> str:
    """'IFP 3T26' -> 'el Informe de Finanzas Públicas del tercer trimestre de 2026' / 'the public finance report for the
    third quarter of 2026'."""
    quarter, year = int(report[-4]), 2000 + int(report[-2:])
    return f.t(f"el Informe de Finanzas Públicas del {QUARTERS['es'][quarter - 1]} trimestre de {year}",
               f"the public finance report for the {QUARTERS['en'][quarter - 1]} quarter of {year}")


def projected(rows: pd.DataFrame | None, measure: str, after: int | None = None) -> pd.Series:
    """One measure of the projections by year (only years after ``after``)."""
    if rows is None:
        return pd.Series(dtype=float)
    out = rows[rows["measure"] == measure].set_index("year")["value"].astype(float).sort_index()
    return out[out.index > after] if after is not None else out


def rule_panel(d: Data, f: F) -> Panel | None:
    t = f.t
    history, targets = structural(d), read_targets()
    if history is None or targets.empty:
        return None
    last_year = int(history.index[-1])
    value = float(history.loc[last_year, "structural"])
    actual = float(history.loc[last_year, "actual"]) if "actual" in history else float("nan")
    target = float(targets.loc[last_year, "target"]) if last_year in targets.index else float("nan")
    ahead = targets[targets.index > last_year]
    reading = t(f"En {last_year} el balance estructural del Gobierno Central fue {f.pct(value, 1, signed=True)} del PIB",
                f"In {last_year} the central government's structural balance was {f.pct(value, 1, signed=True)} of GDP")
    if _ok(target):
        gap = value - target
        reading += t(f", frente a una meta de {f.pct(target, 1, signed=True)}", f", against a target of "
                     f"{f.pct(target, 1, signed=True)}")
        if abs(gap) >= 0.05:
            reading += t(f" ({f.num(abs(gap), 1)} puntos {'por debajo' if gap < 0 else 'por encima'})",
                         f" ({f.num(abs(gap), 1)} points {'below' if gap < 0 else 'above'})")
    if _ok(actual):
        reading += t(f". El balance efectivo, {f.pct(actual, 1, signed=True)}.", f". The actual balance, "
                     f"{f.pct(actual, 1, signed=True)}.")
    else:
        reading += "."
    decree = re.match(r"Decreto N°([\d.]+) de (\d{4})", str(ahead.iloc[-1]["decree"])) if len(ahead) else None
    if decree is not None:
        number, year = decree.groups()
        first, end = ahead.iloc[0], ahead.iloc[-1]
        reading += t(f" El Decreto N°{number} de {year} del Ministerio de Hacienda fija metas de "
                     f"{f.pct(float(first['target']), 1, signed=True)} en {ahead.index[0]} a "
                     f"{f.pct(float(end['target']), 1, signed=True)} en {ahead.index[-1]}.",
                     f" The Finance Ministry's Decree No. {number.replace('.', ',')} of {year} sets targets from "
                     f"{f.pct(float(first['target']), 1, signed=True)} in {ahead.index[0]} to "
                     f"{f.pct(float(end['target']), 1, signed=True)} in {ahead.index[-1]}.")
    report, rows = projections(d)
    ahead_structural = projected(rows, "structural", after=last_year)
    if len(ahead_structural):
        parts = [(int(y), float(v)) for y, v in ahead_structural.items()]
        es = " y ".join(f"{f.pct(v, 1, signed=True)} para {y}" for y, v in parts)
        en = " and ".join(f"{f.pct(v, 1, signed=True)} for {y}" for y, v in parts)
        title = report_title(f, report)
        reading += t(f" En {title}, la Dirección de Presupuestos proyecta un balance estructural de {es}.",
                     f" In {title}, the budget office projects a structural balance of {en}.")
    years = lambda s: pd.Series(s.to_numpy(dtype=float), index=pd.to_datetime([f"{y}-01-01" for y in s.index]))  # noqa: E731
    lines = [(t("Balance estructural", "Structural balance"), years(history["structural"]), 1, "bars")]
    if len(ahead_structural):
        lines.append((t(f"Proyección de la Dipres ({report})", f"Dipres's projection ({report})"), years(ahead_structural),
                      3, "bars"))
    if "actual" in history:
        lines.append((t("Balance efectivo", "Actual balance"), years(history["actual"]), 2, "points"))
    lines.append((t("Meta", "Target"), years(targets["target"]), 4, "points"))
    return Panel(
        t("Balance estructural y su meta", "The structural balance and its target"), reading,
        [chart(f, "chart-structural-balance", t("Balance del Gobierno Central, % del PIB", "Central government balance, % of GDP"),
               lines, since=f"{int(history.index[0])}-01-01", start=f"{int(history.index[0])}-01-01", decimals=1, signed=True,
               xfmt="year", frequency="ANNUAL", rows=30, fmt=lambda v: f.pct(v, 1, signed=True),
               refs=[{"name": "", "value": 0}])],
        t("El balance estructural (o cíclicamente ajustado) es el que tendría el fisco con el PIB en su tendencia y el "
          "cobre y el litio a sus precios de referencia. Desde 2001 la política fiscal se fija una meta para él. Cifras de "
          "cierre del informe anual de la Dirección de Presupuestos sobre el balance cíclicamente ajustado. Metas: las de "
          "los decretos de política fiscal vigentes en cada año (N°1.387 de 2024 para 2024, N°542 de 2025 para 2025, "
          "N°486 de 2026 desde 2026). Proyecciones: las del último Informe de Finanzas Públicas (IFP) trimestral para los "
          "años sin cifra de cierre.",
          "The structural (cyclically adjusted) balance is the one the treasury would have with GDP at its trend and copper "
          "and lithium at their reference prices. Since 2001 fiscal policy sets a target for it. Closing figures from the "
          "budget office's (Dipres) yearly report on the cyclically adjusted balance. Targets: those of the fiscal policy "
          "decrees in force each year (No. 1,387 of 2024 for 2024, No. 542 of 2025 for 2025, No. 486 of 2026 from 2026). "
          "Projections: those of the latest quarterly public finance report (IFP) for the years without a closing figure."),
    )


def debt_anchor_panel(d: Data, f: F) -> Panel | None:
    t = f.t
    gross, net = d("fiscal_debt_gdp"), d("fiscal_net_debt_gdp")
    if gross is None:
        return None
    when, value = last(gross)
    n_when, n_value = last(net)
    year_ago = gross.get(when - pd.DateOffset(years=1))
    reading = t(f"Al {f.period(when, 'QUARTERLY')}, la deuda bruta del Gobierno Central equivalía al {f.pct(value)} del PIB",
                f"At {f.period(when, 'QUARTERLY')}, the central government's gross debt stood at {f.pct(value)} of GDP")
    if year_ago is not None:
        reading += t(f" ({f.pp(value - float(year_ago))} en un año)", f" ({f.pp(value - float(year_ago))} over a year)")
    room = DEBT_ANCHOR - value
    reading += t(f", {f.num(abs(room), 1)} puntos {'bajo' if room >= 0 else 'sobre'} el ancla de {f.pct(DEBT_ANCHOR, 0)} "
                 f"del PIB que fija el Decreto de Política Fiscal.",
                 f", {f.num(abs(room), 1)} points {'below' if room >= 0 else 'above'} the {f.pct(DEBT_ANCHOR, 0)} of GDP "
                 f"anchor set by the fiscal policy decree.")
    if n_when is not None:
        reading += t(f" La deuda neta, que descuenta los activos financieros del Tesoro, era {f.pct(n_value)} del PIB al "
                     f"{f.period(n_when, 'QUARTERLY')}.",
                     f" Net debt, which subtracts the Treasury's financial assets, was {f.pct(n_value)} of GDP at "
                     f"{f.period(n_when, 'QUARTERLY')}.")
    report, rows = projections(d)
    path = projected(rows, "gross_debt")
    if len(path) >= 2:
        first, last_year = int(path.index[0]), int(path.index[-1])
        peak_year = int(path.round(1).idxmax())
        title = report_title(f, report)
        side_es, side_en = ("bajo", "below") if path.max() < DEBT_ANCHOR else ("sobre", "above")
        anchor = f.pct(DEBT_ANCHOR, 0)
        if peak_year == first:
            reading += t(f" En {title}, la Dirección de Presupuestos proyecta una deuda bruta de {f.pct(path.iloc[0])} del "
                         f"PIB al cierre de {first}, su nivel más alto hasta {last_year}, {side_es} el ancla de {anchor}.",
                         f" In {title}, the budget office projects gross debt at {f.pct(path.iloc[0])} of GDP at the end of "
                         f"{first}, its highest level through {last_year}, {side_en} the {anchor} anchor.")
        else:
            reading += t(f" En {title}, la Dirección de Presupuestos proyecta una deuda bruta de {f.pct(path.iloc[0])} del "
                         f"PIB al cierre de {first}, con un máximo de {f.pct(path.max())} en {peak_year}, {side_es} el ancla "
                         f"de {anchor}.",
                         f" In {title}, the budget office projects gross debt at {f.pct(path.iloc[0])} of GDP at the end of "
                         f"{first}, peaking at {f.pct(path.max())} in {peak_year}, {side_en} the {anchor} anchor.")
    lines = [(t("Deuda bruta", "Gross debt"), gross, 1)]
    if net is not None:
        lines.append((t("Deuda neta", "Net debt"), net, 2))
    return Panel(
        t("La deuda frente a su ancla", "Debt against its anchor"), reading,
        [chart(f, "chart-debt-anchor", t("Deuda del Gobierno Central, % del PIB", "Central government debt, % of GDP"),
               lines, since="2006-01-01", start="2006-01-01", xfmt="quarter", frequency="QUARTERLY",
               refs=[{"name": t("Ancla de deuda bruta (45%)", "Gross debt anchor (45%)"), "value": DEBT_ANCHOR,
                      "label": t("Ancla, 45%", "Anchor, 45%")}])],
        t("Dirección de Presupuestos, publicada por el Banco Central. El Decreto de Política Fiscal N°486 de 2026 fija como "
          "ancla de mediano plazo una deuda bruta del Gobierno Central de 45% del PIB, el mismo nivel prudente de los "
          "decretos anteriores. Deuda neta: deuda bruta menos los activos financieros del Tesoro Público (entre ellos, los "
          "fondos soberanos).",
          "Budget office (Dipres), as published by the Banco Central. Fiscal policy decree No. 486 of 2026 sets a "
          "medium-term anchor of central government gross debt at 45% of GDP, the same prudent level as the decrees "
          "before it. Net debt: gross debt minus the Treasury's financial assets (the sovereign funds among them)."),
    )


# ---------------------------------------------------------------- the sovereign funds


FUNDS = [("fiscal_frp_usd", 1, "Fondo de Reserva de Pensiones (FRP)", "Pension Reserve Fund (FRP)"),
         ("fiscal_fees_usd", 2, "Fondo de Estabilización Económica y Social (FEES)",
          "Economic and Social Stabilization Fund (FEES)")]


def funds_panel(d: Data, f: F) -> Panel | None:
    t = f.t
    fees, frp, other = d("fiscal_fees_usd"), d("fiscal_frp_usd"), d("fiscal_treasury_other_usd")
    if fees is None or frp is None or len(fees.dropna()) < 13:
        return None
    when, now_fees = last(fees)
    now_frp = frp.get(when)
    if now_frp is None:
        return None
    year_ago = when - pd.DateOffset(years=1)
    money = lambda v: usd_millions(f, v)  # noqa: E731
    month = f.period(when, "MONTHLY")
    reading = t(f"A fines de {month}, el Fondo de Estabilización Económica y Social (FEES) valía {money(now_fees)} y el "
                f"Fondo de Reserva de Pensiones (FRP), {money(float(now_frp))}",
                f"At the end of {month}, the Economic and Social Stabilization Fund (FEES) was worth {money(now_fees)} "
                f"and the Pension Reserve Fund (FRP) {money(float(now_frp))}")
    fees_before, frp_before = fees.get(year_ago), frp.get(year_ago)
    if fees_before is not None and frp_before is not None:
        reading += t(f". Un año antes, {money(float(fees_before))} y {money(float(frp_before))}.",
                     f". A year earlier, {money(float(fees_before))} and {money(float(frp_before))}.")
    else:
        reading += "."
    other_now = other.get(when) if other is not None else None
    if other_now is not None:
        reading += t(f" Los demás activos financieros del Tesoro sumaban {money(float(other_now))}.",
                     f" The Treasury's other financial assets came to {money(float(other_now))}.")
    # The Treasury's other assets swing with its cash management from month to month: the reading gives their level,
    # the chart only the two funds.
    series = {"fiscal_fees_usd": fees, "fiscal_frp_usd": frp}
    lines = [(t(es, en), series[key], slot) for key, slot, es, en in FUNDS if key in series]
    return Panel(
        t("Fondos soberanos y activos del Tesoro", "Sovereign funds and Treasury assets"), reading,
        [chart(f, "chart-sovereign-funds", t("Fondos soberanos, valor de mercado a fin de mes, millones de dólares",
                                             "Sovereign funds, market value at each month's end, US$ millions"),
               lines, since="2007-03-01", start="2007-03-01", unit="", decimals=0, fmt=lambda v: money(v))],
        t("Activos consolidados del Tesoro Público (Dirección de Presupuestos), publicados por el "
          "Banco Central. El FEES financia déficits y puede usarse para pagar deuda. El FRP respalda obligaciones "
          "previsionales del Estado. Los otros activos del Tesoro son sus demás inversiones financieras, en pesos y en "
          "dólares. No incluyen los fondos para fines específicos (como el de apoyo regional o el de tratamientos de alto "
          "costo).",
          "The Treasury's consolidated assets (budget office, Dipres), as published by the Banco Central. The "
          "FEES funds deficits and can be used to pay down debt. The FRP backs the State's pension obligations. The "
          "Treasury's other assets are its remaining financial investments, in pesos and dollars. They exclude the funds "
          "earmarked for specific purposes (such as the regional support fund or the fund for high-cost treatments)."),
    )


def rule_rows(d: Data, f: F) -> list[Row]:
    """Rows for the Fiscal table: net debt, the sovereign funds and the structural balance."""
    t = f.t
    rows = []
    net = d("fiscal_net_debt_gdp")
    when, value = last(net)
    if when is not None:
        year_ago = net.get(when - pd.DateOffset(years=1))
        rows.append(Row(t("Deuda neta del Gobierno Central, % del PIB", "Central government net debt, % of GDP"),
                        f.pct(value), f.period(when, "QUARTERLY"),
                        f"{f.pp(value - float(year_ago))} {t('en un año', 'in a year')}" if year_ago is not None else "",
                        "Dipres", d.released(f, "fiscal_net_debt_gdp", when)))
    fees, frp = d("fiscal_fees_usd"), d("fiscal_frp_usd")
    if fees is not None and frp is not None:
        funds = (fees + frp).dropna()
        when, value = last(funds)
        if when is not None:
            before = funds.get(when - pd.DateOffset(years=1))
            change = (f"{f.pct((value / float(before) - 1) * 100, 1, signed=True)} {t('en un año', 'in a year')}"
                      if before is not None else "")
            rows.append(Row(t("Fondos soberanos (FEES y FRP), millones de US$", "Sovereign funds (FEES and FRP), US$ millions"),
                            f.num(value, 0), f.period(when, "MONTHLY"), change, "Dipres",
                            d.released(f, "fiscal_fees_usd", when)))
    history, targets = structural(d), read_targets()
    if history is not None:
        year = int(history.index[-1])
        value = float(history.loc[year, "structural"])
        target = float(targets.loc[year, "target"]) if year in targets.index else float("nan")
        rows.append(Row(t("Balance estructural, % del PIB", "Structural balance, % of GDP"), f.pct(value, 1, signed=True),
                        str(year), t(f"meta {f.pct(target, 1, signed=True)}", f"target {f.pct(target, 1, signed=True)}")
                        if _ok(target) else "", "Dipres", d.dipres_seen(f, year)))
        report, projection_rows = projections(d)
        ahead = projected(projection_rows, "structural", after=year)
        if len(ahead):
            p_year, p_value = int(ahead.index[0]), float(ahead.iloc[0])
            p_target = float(targets.loc[p_year, "target"]) if p_year in targets.index else float("nan")
            rows.append(Row(t("Balance estructural proyectado, % del PIB", "Projected structural balance, % of GDP"),
                            f.pct(p_value, 1, signed=True), str(p_year),
                            t(f"meta {f.pct(p_target, 1, signed=True)}", f"target {f.pct(p_target, 1, signed=True)}")
                            if _ok(p_target) else "", f"Dipres, {report}", DASH))
    return rows


__all__ = ["TAX_PARTS", "SPENDING_PARTS", "DEBT_ANCHOR", "real_contributions", "contributions_panel", "rule_panel",
           "transfers_share",
           "debt_anchor_panel", "funds_panel", "FUNDS", "read_targets", "structural", "rule_rows"]
