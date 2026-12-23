"""Comercio internacional: goods exports and imports, the trade balance, weekly flows, copper and
the current account, from the Banco Central's foreign-trade statistics (and Cochilco's copper
figures as the BDE republishes them)."""

from __future__ import annotations

import pandas as pd

from chilelatido.site.charts import chart
from chilelatido.site.data import Data
from chilelatido.site.fmt import DASH, F, _ok, last
from chilelatido.site.home import Panel, Row, Table
from chilelatido.site.sections import Grid, Page, Section


def monthly(d: Data, key: str) -> pd.Series | None:
    s = d(key)
    if s is None:
        return None
    s = s.copy()
    s.index = s.index.to_period("M").to_timestamp()
    return s[~s.index.duplicated(keep="last")].asfreq("MS")


def rolling12(s: pd.Series | None) -> pd.Series | None:
    """Sum of the last 12 months (only where all 12 are there)."""
    return s.rolling(12, min_periods=12).sum().dropna() if s is not None else None


def yoy3(s: pd.Series | None) -> pd.Series | None:
    """The last three months against the same three months a year earlier, in percent."""
    if s is None:
        return None
    three = s.rolling(3, min_periods=3).sum()
    return ((three / three.shift(12) - 1) * 100).dropna()


def yoy1(s: pd.Series | None, when) -> float:
    if s is None or when is None:
        return float("nan")
    before = s.get(when - pd.DateOffset(months=12), float("nan"))
    return (s.get(when, float("nan")) / before - 1) * 100 if _ok(before) and before else float("nan")


def subtract(a: pd.Series | None, b: pd.Series | None) -> pd.Series | None:
    if a is None or b is None:
        return None
    both = pd.concat([a, b], axis=1, join="inner").dropna()
    return both.iloc[:, 0] - both.iloc[:, 1]


def money(f: F, value: float) -> str:
    """US$ millions with the language's separators."""
    return f.t(f"US$ {f.num(value, 0)} millones", f"US${f.num(value, 0)} million") if _ok(value) else DASH


def month_balance(f: F, exports: pd.Series | None, imports: pd.Series | None, when, lang: str) -> str:
    """", and by US$ X million in <month> alone" for the readings."""
    if exports is None or imports is None or when not in exports.index or when not in imports.index:
        return ""
    value = exports[when] - imports[when]
    if lang == "es":
        return f"; solo en {f.period(when, 'MONTHLY')}, el saldo fue de {money(f, value)}"
    return f"; in {f.period(when, 'MONTHLY')} alone, the balance was {money(f, value)}"


def billions(s: pd.Series | None) -> pd.Series | None:
    return s / 1000 if s is not None else None


def weekly_change(s: pd.Series | None, weeks: int = 4) -> tuple[pd.Timestamp | None, float, float]:
    """Latest period, the sum of the last ``weeks`` periods, and its change against the same periods a
    year earlier, in percent. The Banco Central's weekly figures split each month into periods that
    end on the 7th, 15th, 23rd and the month's last day (they add up to the monthly figure), so the
    same periods a year earlier end on the same calendar days."""
    if s is None or len(s) < 60:
        return None, float("nan"), float("nan")
    s = s.dropna().sort_index()
    recent = s.iloc[-weeks:]
    before = s.reindex(recent.index - pd.DateOffset(years=1))
    if before.isna().any():
        return recent.index[-1], float(recent.sum()), float("nan")
    return recent.index[-1], float(recent.sum()), (recent.sum() / before.sum() - 1) * 100


def trade_page(d: Data, f: F) -> Page:
    t = f.t
    sections: list[Section] = []
    x = {k: monthly(d, f"exports_{k}") for k in ("total", "mining", "copper", "agro", "industrial")}
    m = {k: monthly(d, f"imports_{k}") for k in ("total", "consumer", "intermediate", "energy", "capital")}
    months_label = t("suma de 12 meses, US$ miles de millones", "12-month sum, US$ billions")

    if x["total"] is not None:
        when, value = last(x["total"])
        copper_share = x["copper"].get(when, float("nan")) / value * 100 if x["copper"] is not None else float("nan")
        other_mining = subtract(x["mining"], x["copper"])
        lines = [(t("Cobre", "Copper"), billions(rolling12(x["copper"])), 1),
                 (t("Industriales", "Manufactured"), billions(rolling12(x["industrial"])), 2),
                 (t("Agropecuarias, silvícolas y pesqueras", "Farming, forestry and fishing"), billions(rolling12(x["agro"])), 3),
                 (t("Otra minería", "Other mining"), billions(rolling12(other_mining)), 4)]
        growth = [(t("Total", "Total"), yoy3(x["total"]), 1), (t("Cobre", "Copper"), yoy3(x["copper"]), 2),
                  (t("Sin cobre", "Excluding copper"), yoy3(subtract(x["total"], x["copper"])), 3)]
        sections.append(Section("exportaciones", t("Exportaciones", "Exports"), t(
            "Bienes exportados, valor FOB en dólares, según el Banco Central.",
            "Goods exports, FOB value in dollars, from the Banco Central."), [Panel(
            t("Qué vende Chile", "What Chile sells"),
            t(f"En {f.period(when, 'MONTHLY')}, Chile exportó bienes por {money(f, value)}, "
              f"{f.pct(yoy1(x['total'], when), 1, signed=True)} frente al mismo mes de un año antes. El cobre fue el "
              f"{f.pct(copper_share, 0)} del total.",
              f"In {f.period(when, 'MONTHLY')}, Chile exported {money(f, value)} of goods, "
              f"{f.pct(yoy1(x['total'], when), 1, signed=True)} from the same month a year earlier. Copper was "
              f"{f.pct(copper_share, 0)} of the total."),
            [chart(f, "chart-exports-sector", t(f"Exportaciones por sector, {months_label}", f"Exports by sector, {months_label}"),
                   lines, since="2015-01-01", unit="", decimals=1),
             chart(f, "chart-exports-growth", t("Variación de los últimos 3 meses frente a un año antes, %",
                                                 "Last 3 months against a year earlier, %"),
                   growth, since="2019-01-01", fmt=lambda v: f.pct(v, signed=True))],
            t("Sumas de 12 meses para quitar la estacionalidad; la variación compara tres meses con los mismos tres de un año "
              "antes. Valores en dólares corrientes: mezclan precios (sobre todo el del cobre) y volúmenes.",
              "12-month sums remove seasonality; the change compares three months with the same three a year earlier. "
              "Current dollars: they mix prices (above all copper's) and volumes."),
        )]))

    if m["total"] is not None:
        when, value = last(m["total"])
        intermediate_ex_fuel = subtract(m["intermediate"], m["energy"])
        lines = [(t("Bienes intermedios sin combustibles", "Intermediate goods excl. fuel"), billions(rolling12(intermediate_ex_fuel)), 1),
                 (t("Bienes de consumo", "Consumer goods"), billions(rolling12(m["consumer"])), 2),
                 (t("Bienes de capital", "Capital goods"), billions(rolling12(m["capital"])), 3),
                 (t("Combustibles", "Fuel"), billions(rolling12(m["energy"])), 4)]
        growth = [(t("Total", "Total"), yoy3(m["total"]), 1), (t("Bienes de capital", "Capital goods"), yoy3(m["capital"]), 2),
                  (t("Bienes de consumo", "Consumer goods"), yoy3(m["consumer"]), 3)]
        sections.append(Section("importaciones", t("Importaciones", "Imports"), t(
            "Bienes importados, valor CIF (incluye fletes y seguros) en dólares, según el Banco Central.",
            "Goods imports, CIF value (freight and insurance included) in dollars, from the Banco Central."), [Panel(
            t("Qué compra Chile", "What Chile buys"),
            t(f"En {f.period(when, 'MONTHLY')}, las importaciones sumaron {money(f, value)}, "
              f"{f.pct(yoy1(m['total'], when), 1, signed=True)} en 12 meses. Las de bienes de capital, que suelen moverse con "
              f"la inversión, variaron {f.pct(yoy1(m['capital'], when), 1, signed=True)}, y las de consumo "
              f"{f.pct(yoy1(m['consumer'], when), 1, signed=True)}.",
              f"In {f.period(when, 'MONTHLY')}, imports totaled {money(f, value)}, {f.pct(yoy1(m['total'], when), 1, signed=True)} "
              f"over 12 months. Capital goods imports, which tend to move with investment, changed "
              f"{f.pct(yoy1(m['capital'], when), 1, signed=True)}, and consumer goods {f.pct(yoy1(m['consumer'], when), 1, signed=True)}."),
            [chart(f, "chart-imports-type", t(f"Importaciones por tipo, {months_label}", f"Imports by type, {months_label}"),
                   lines, since="2015-01-01", unit="", decimals=1),
             chart(f, "chart-imports-growth", t("Variación de los últimos 3 meses frente a un año antes, %",
                                                 "Last 3 months against a year earlier, %"),
                   growth, since="2019-01-01", fmt=lambda v: f.pct(v, signed=True))],
            t("Combustibles incluye petróleo, diésel, gas y otros energéticos; forman parte de los bienes intermedios.",
              "Fuel includes oil, diesel, gas and other energy products; they are part of intermediate goods."),
        )]))

    fob = monthly(d, "imports_fob")
    balance = subtract(rolling12(x["total"]), rolling12(fob if fob is not None else m["total"]))
    if balance is not None and not balance.empty:
        when, value = last(balance)
        sections.append(Section("balanza", t("Balanza comercial", "Trade balance"), "", [Panel(
            t("Exportaciones menos importaciones", "Exports minus imports"),
            t(f"En los 12 meses a {f.period(when, 'MONTHLY')}, las exportaciones superaron a las importaciones en {money(f, value)}"
              f"{month_balance(f, x['total'], fob, when, 'es')}."
              if value >= 0 else
              f"En los 12 meses a {f.period(when, 'MONTHLY')}, las importaciones superaron a las exportaciones en {money(f, -value)}.",
              f"In the 12 months to {f.period(when, 'MONTHLY')}, exports exceeded imports by {money(f, value)}"
              f"{month_balance(f, x['total'], fob, when, 'en')}."
              if value >= 0 else
              f"In the 12 months to {f.period(when, 'MONTHLY')}, imports exceeded exports by {money(f, -value)}."),
            [chart(f, "chart-trade-balance", t(f"Exportaciones menos importaciones, ambas FOB, {months_label}",
                                               f"Exports minus imports, both FOB, {months_label}"),
                   [(t("Saldo", "Balance"), billions(balance), 1)], since="2010-01-01", unit="", decimals=1)],
            t("Las importaciones se miden aquí FOB, sin fletes ni seguros, como en la balanza comercial del Banco Central; "
              "en las secciones de arriba van CIF.",
              "Imports are measured FOB here, without freight and insurance, as in the Banco Central's trade balance; the "
              "sections above show them CIF."),
        )]))

    weekly_rows = []
    for key, es, en in (("exports_weekly", "Exportaciones", "Exports"), ("exports_copper_weekly", "Exportaciones de cobre", "Copper exports"),
                        ("imports_weekly", "Importaciones", "Imports")):
        when, total, change = weekly_change(d(key))
        if when is not None:
            weekly_rows.append((key, es, en, when, total, change))
    if weekly_rows:
        _, _, _, when, total, change = weekly_rows[0]
        grid = Grid(t("Últimas cuatro semanas", "Last four weeks"),
                    [t("Flujo", "Flow"), t("US$ millones", "US$ million"), t("Frente a un año antes", "Against a year earlier")],
                    [[t(es, en), f.num(tot, 0), f.pct(ch, 1, signed=True)] for _, es, en, _, tot, ch in weekly_rows],
                    t(f"Cuatro períodos semanales hasta el {f.day(when)} (el Banco Central divide cada mes en períodos que "
                      f"terminan los días 7, 15, 23 y el último del mes), frente a los mismos períodos de un año antes.",
                      f"Four weekly periods to {f.day(when)} (the Banco Central splits each month into periods ending on the 7th, "
                      f"15th, 23rd and the last day), against the same periods a year earlier."))
        four = {key: d(key).rolling(4, min_periods=4).sum() for key, *_ in weekly_rows}
        sections.append(Section("semanal", t("Semana a semana", "Week by week"), t(
            "El Banco Central publica cifras semanales de comercio exterior, antes del dato mensual.",
            "The Banco Central publishes weekly trade figures ahead of the monthly data."), [Panel(
            t("Comercio de las últimas semanas", "Trade in recent weeks"),
            t(f"En los cuatro períodos semanales hasta el {f.day(when)}, las exportaciones sumaron {money(f, total)}, "
              f"{f.pct(change, 1, signed=True)} frente a los mismos períodos de un año antes.",
              f"In the four weekly periods to {f.day(when)}, exports totaled {money(f, total)}, {f.pct(change, 1, signed=True)} "
              f"from the same periods a year earlier."),
            [chart(f, "chart-trade-weekly", t("Suma de 4 períodos semanales, US$ millones", "Sum of 4 weekly periods, US$ million"),
                   [(t(es, en), four[key], i + 1) for i, (key, es, en, *_) in enumerate(weekly_rows)],
                   since="2024-01-01", xfmt="day", frequency="DAILY", unit="", decimals=0)],
            t("Las cifras semanales se revisan cuando sale el dato mensual.", "Weekly figures are revised when the monthly data come out."),
        )], [grid]))

    production, volume, price = d("copper_production"), d("copper_exports_volume"), d("copper_lme")
    if production is not None:
        when, value = last(production)
        p12 = rolling12(monthly(d, "copper_production"))
        e12 = rolling12(monthly(d, "copper_exports_volume"))
        sections.append(Section("cobre", t("Cobre", "Copper"), "", [Panel(
            t("Producción y exportaciones de cobre", "Copper output and exports"),
            t(f"Según Cochilco, la producción de cobre de {f.period(when, 'MONTHLY')} varió "
              f"{f.pct(yoy1(monthly(d, 'copper_production'), when), 1, signed=True)} en 12 meses.",
              f"According to Cochilco, copper output in {f.period(when, 'MONTHLY')} changed "
              f"{f.pct(yoy1(monthly(d, 'copper_production'), when), 1, signed=True)} over 12 months."),
            [chart(f, "chart-copper-volume", t("Suma de 12 meses, miles de toneladas", "12-month sum, thousand tonnes"),
                   [(t("Producción", "Output"), p12, 1), (t("Exportaciones", "Exports"), e12, 2)], since="2015-01-01", unit="", decimals=0)]
            + ([chart(f, "chart-copper-price-trade", t("Precio del cobre, US$ por libra", "Copper price, US$ per pound"),
                      [(t("Cobre", "Copper"), price, 3)], since="2020-01-01", xfmt="day", frequency="DAILY", unit="", decimals=2)]
               if price is not None else []),
            t("Cochilco, republicado por el Banco Central. Producción y exportaciones en toneladas de cobre fino.",
              "Cochilco, republished by the Banco Central. Output and exports in tonnes of fine copper."),
        )]))

    ca, ca_gdp, tot = d("current_account"), d("current_account_gdp"), d("terms_of_trade")
    if ca_gdp is not None:
        when, value = last(ca_gdp)
        panels = [Panel(
            t("Cuenta corriente", "Current account"),
            t(f"En los cuatro trimestres hasta el {f.period(when, 'QUARTERLY')}, la cuenta corriente registró un "
              f"{'déficit' if value < 0 else 'superávit'} de {f.pct(abs(value))} del PIB.",
              f"In the four quarters to {f.period(when, 'QUARTERLY')}, the current account showed a "
              f"{'deficit' if value < 0 else 'surplus'} of {f.pct(abs(value))} of GDP."),
            [chart(f, "chart-current-account", t("Cuenta corriente, % del PIB, últimos 12 meses", "Current account, % of GDP, last 12 months"),
                   [(t("Cuenta corriente", "Current account"), ca_gdp, 1)], since="2008-01-01", xfmt="quarter",
                   frequency="QUARTERLY", refs=[{"name": "0", "value": 0}], fmt=lambda v: f.pct(v, signed=True))],
            t("Balanza de pagos del Banco Central. Un déficit significa que el país gasta e invierte más de lo que ahorra y lo "
              "financia con el exterior.",
              "The Banco Central's balance of payments. A deficit means the country spends and invests more than it saves and "
              "finances the gap abroad."),
        )]
        if tot is not None:
            panels.append(Panel(
                t("Términos de intercambio", "Terms of trade"),
                t(f"Los precios de lo que Chile exporta en relación con los de lo que importa variaron "
                  f"{f.pct((tot.iloc[-1] / tot.iloc[-5] - 1) * 100 if len(tot) > 4 else float('nan'), 1, signed=True)} en un año "
                  f"hasta el {f.period(tot.index[-1], 'QUARTERLY')}.",
                  f"The prices of what Chile sells relative to what it buys changed "
                  f"{f.pct((tot.iloc[-1] / tot.iloc[-5] - 1) * 100 if len(tot) > 4 else float('nan'), 1, signed=True)} over the year "
                  f"to {f.period(tot.index[-1], 'QUARTERLY')}."),
                [chart(f, "chart-tot-trade", t("Términos de intercambio, índice 2018 = 100", "Terms of trade, index 2018 = 100"),
                       [(t("Términos de intercambio", "Terms of trade"), tot, 2)], since="2008-01-01", xfmt="quarter",
                       frequency="QUARTERLY", unit="", decimals=1)],
                t("Cuentas nacionales del Banco Central.", "The Banco Central's national accounts."),
            ))
        sections.append(Section("cuenta-corriente", t("Cuenta corriente", "Current account"), "", panels))

    rows = trade_rows(d, f)
    if rows:
        sections.append(Section("datos", t("Últimos datos", "Latest readings"), tables=[Table(t("Comercio internacional", "Trade"), rows)]))
    return Page("comercio", t("Comercio internacional", "Trade"), t(
        "¿Cómo le va a Chile con el resto del mundo? Lo que exporta e importa, semana a semana y mes a mes, el cobre y la "
        "cuenta corriente.",
        "How is Chile doing with the rest of the world? What it exports and imports, week by week and month by month, copper and "
        "the current account."), sections)


def trade_rows(d: Data, f: F) -> list[Row]:
    t = f.t
    rows = []
    for key, es, en in (("exports_total", "Exportaciones de bienes (FOB)", "Goods exports (FOB)"),
                        ("exports_copper", "Exportaciones de cobre", "Copper exports"),
                        ("imports_total", "Importaciones de bienes (CIF)", "Goods imports (CIF)"),
                        ("imports_capital", "Importaciones de bienes de capital", "Capital goods imports")):
        s = monthly(d, key)
        when, value = last(s)
        if when is None:
            continue
        rows.append(Row(t(es, en), money(f, value), f.period(when, "MONTHLY"),
                        f"{f.pct(yoy1(s, when), 1, signed=True)} {t('en 12 meses', 'over 12 months')}",
                        t("Banco Central", "Banco Central"), d.released(f, key, when)))
    ca = d("current_account_gdp")
    when, value = last(ca)
    if when is not None:
        prev = ca.iloc[-2] if len(ca) > 1 else float("nan")
        rows.append(Row(t("Cuenta corriente, % del PIB (12 meses)", "Current account, % of GDP (12 months)"),
                        f.pct(value, 1, signed=True), f.period(when, "QUARTERLY"),
                        f"{f.pp(value - prev)} {f.since(f.short_period(ca.index[-2], 'QUARTERLY'))}" if len(ca) > 1 else "",
                        t("balanza de pagos", "balance of payments"), d.released(f, "current_account_gdp", when)))
    production = monthly(d, "copper_production")
    when, value = last(production)
    if when is not None:
        rows.append(Row(t("Producción de cobre (Cochilco)", "Copper output (Cochilco)"),
                        f.t(f"{f.num(value, 0)} mil t", f"{f.num(value, 0)} thousand t"), f.period(when, "MONTHLY"),
                        f"{f.pct(yoy1(production, when), 1, signed=True)} {t('en 12 meses', 'over 12 months')}",
                        "Cochilco", d.released(f, "copper_production", when)))
    return rows
