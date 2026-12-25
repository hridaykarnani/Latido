"""Internacional, Mercados globales: the world prices that move Chile's markets. The VIX and the S&P 500, the US
10- and 2-year Treasury yields and the Federal Reserve's broad dollar index, gold, oil, copper and bitcoin.

Sources (chilelatido.globalmarkets): Cboe (VIX), FRED (S&P 500, Treasury yields, dollar index), the US Treasury's daily
par yield curve for the yields' newest days (chilelatido.treasury), the Banco Central's parities for the dollar index's
days after the Fed's weekly release (chilelatido.dollar), Coinbase (bitcoin), Cochilco (copper's LME cash price) and
the Banco Central de Chile (gold and oil). The VIX, the S&P 500 and bitcoin are licensed: shown, not offered for
download.
"""

from __future__ import annotations

import pandas as pd

from chilelatido import metrics
from chilelatido.globalmarkets import SOURCES
from chilelatido.site.charts import chart, level_change, year_change
from chilelatido.site.data import Data
from chilelatido.site.fmt import F, _ok, last
from chilelatido.site.home import Panel, Row, Table
from chilelatido.site.sections import Section


def year_ago(series: pd.Series) -> float:
    return metrics.value_days_ago(series, 365)


def pct_year(series: pd.Series) -> float:
    before = year_ago(series)
    return (float(series.iloc[-1]) / before - 1) * 100 if _ok(before) and before else float("nan")


def world_series(d: Data) -> dict:
    return {
        "vix": d.licensed(SOURCES["vix"].key, SOURCES["vix"].name),
        "sp500": d.licensed(SOURCES["sp500"].key, SOURCES["sp500"].name),
        "bitcoin": d.licensed(SOURCES["bitcoin"].key, SOURCES["bitcoin"].name),
        "us_10y": d.us_yield(SOURCES["us_10y"].key),
        "us_2y": d.us_yield(SOURCES["us_2y"].key),
        "usd_broad": d.broad_dollar(),
        "usd_broad_fed_end": d.broad_dollar_fed_end(),
        "gold": d("gold"),
        "oil": d("oil_wti"),
        "copper": d.copper(),
        "copper_from_cochilco": d.copper_from_cochilco(),
    }


def prices_switch(f: F, cid: str, title: str, change_title: str, name: str, series: pd.Series, when, *, decimals: int,
                  start: str | None = None, download: bool = True):
    """A daily price with Nivel and Variación en 12 meses views (the change matched to the same day a year earlier)."""
    since = f"{when.year - 4}-01-01"
    level = chart(f, cid, title, [(name, series, 1)], since=since, start=start, xfmt="day", frequency="DAILY", unit="",
                  decimals=decimals, download=download)
    change = chart(f, cid + "-change", change_title, [(name, year_change(series, "DAILY"), 1)], since=since, start=start,
                   xfmt="day", frequency="DAILY", refs=[{"name": "", "value": 0}], signed=True, download=download)
    return level_change(f, level, change)


def risk_panel(f: F, vix: pd.Series | None, sp: pd.Series | None) -> Panel | None:
    t = f.t
    if vix is None and sp is None:
        return None
    parts_es, parts_en, charts = [], [], []
    if vix is not None:
        when, value = last(vix)
        average = float(vix[vix.index >= "1990-01-01"].mean())
        parts_es.append(f"El VIX, que mide la volatilidad que las opciones anticipan para el S&P 500 en los próximos 30 "
                        f"días, cerró en {f.num(value, 1)} el {f.day(when)}. Su promedio desde 1990 es {f.num(average, 1)}.")
        parts_en.append(f"The VIX, which measures the volatility options price in for the S&P 500 over the next 30 days, "
                        f"closed at {f.num(value, 1)} on {f.day(when)}. Its average since 1990 is {f.num(average, 1)}.")
        charts.append(chart(f, "chart-vix", t("VIX, puntos, cierre diario", "VIX, points, daily close"),
                            [("VIX", vix, 1)], since=f"{when.year - 4}-01-01", xfmt="day", frequency="DAILY", unit="",
                            decimals=1, refs=[{"name": t("Promedio desde 1990", "Average since 1990"),
                                               "value": round(average, 1)}], download=False))
    if sp is not None:
        when, value = last(sp)
        change = pct_year(sp)
        parts_es.append(f"El S&P 500 cerró en {f.num(value, 0)} puntos el {f.day(when)}"
                        + (f", {f.pct(change, 1, signed=True)} en un año." if _ok(change) else "."))
        parts_en.append(f"The S&P 500 closed at {f.num(value, 0)} points on {f.day(when)}"
                        + (f", {f.pct(change, 1, signed=True)} over a year." if _ok(change) else "."))
        charts.append(prices_switch(f, "chart-sp500", t("S&P 500, puntos, cierre diario", "S&P 500, points, daily close"),
                                    t("S&P 500, variación en 12 meses, %", "S&P 500, 12-month change, %"), "S&P 500", sp,
                                    when, decimals=0, download=False))
    notes = ([t("VIX: Cboe.", "VIX: Cboe.")] if vix is not None else []) + (
        [t("S&P 500: S&P Dow Jones Indices, por medio de FRED, del Banco de la Reserva Federal de St. Louis, que publica "
           "los últimos diez años.", "S&P 500: S&P Dow Jones Indices, through the St. Louis Fed's FRED, which publishes "
                                     "the last ten years.")] if sp is not None else [])
    notes.append(t("Son datos con licencia: se muestran pero no se ofrecen para descarga.",
                   "Licensed data: shown but not offered for download."))
    return Panel(
        t("Volatilidad y acciones en Estados Unidos", "Volatility and stocks in the United States"),
        " ".join(parts_es) if f.es else " ".join(parts_en), charts, " ".join(notes))


def us_rates_panel(f: F, yield10: pd.Series | None, dollar: pd.Series | None,
                   yield2: pd.Series | None = None, fed_end=None) -> Panel | None:
    """The 10- and 2-year Treasury yields on one chart (its id stays chart-us-10y, which links point to), then the
    broad dollar. The 2-year has a chart because every figure in Latido's emails links to the chart it comes from.
    ``fed_end`` is the last day of the Fed's own dollar index: the days after it are carried by the site."""
    t = f.t
    if yield10 is None and dollar is None and yield2 is None:
        return None
    parts_es, parts_en, charts = [], [], []
    lines = []
    if yield10 is not None:
        when, value = last(yield10)
        change = (value - year_ago(yield10)) * 100
        parts_es.append(f"El bono del Tesoro de Estados Unidos a 10 años rendía {f.pct(value, 2)} el {f.day(when)}"
                        + (f", {f.bp(change)} frente a un año antes." if _ok(change) else "."))
        parts_en.append(f"The 10-year US Treasury yielded {f.pct(value, 2)} on {f.day(when)}"
                        + (f", {f.bp(change)} from a year earlier." if _ok(change) else "."))
        lines.append((t("Tesoro a 10 años", "10-year Treasury"), yield10, 1))
    if yield2 is not None:
        when2, value2 = last(yield2)
        change2 = (value2 - year_ago(yield2)) * 100
        parts_es.append(f"El de 2 años rendía {f.pct(value2, 2)}"
                        + (f", {f.bp(change2)} frente a un año antes." if _ok(change2) else "."))
        parts_en.append(f"The 2-year yielded {f.pct(value2, 2)}"
                        + (f", {f.bp(change2)} from a year earlier." if _ok(change2) else "."))
        lines.append((t("Tesoro a 2 años", "2-year Treasury"), yield2, 2))
    if lines:
        newest = max(last(series)[0] for _, series, _ in lines)
        title = (t("Bonos del Tesoro a 2 y 10 años, %", "2- and 10-year Treasury yields, %") if len(lines) == 2
                 else t("Bono del Tesoro a 10 años, %", "10-year Treasury yield, %") if yield10 is not None
                 else t("Bono del Tesoro a 2 años, %", "2-year Treasury yield, %"))
        charts.append(chart(f, "chart-us-10y", title, lines, since=f"{newest.year - 4}-01-01",
                            xfmt="day", frequency="DAILY", decimals=2))
    if dollar is not None:
        when, value = last(dollar)
        change = pct_year(dollar)
        if _ok(change):
            parts_es.append(f"El índice amplio del dólar de la Reserva Federal, frente a las monedas de sus socios "
                            f"comerciales, {'subió' if change >= 0 else 'bajó'} {f.pct(abs(change), 1)} en el año al "
                            f"{f.day(when)}.")
            parts_en.append(f"The Federal Reserve's broad dollar index, against its trading partners' currencies, "
                            f"{'rose' if change >= 0 else 'fell'} {f.pct(abs(change), 1)} in the year to {f.day(when)}.")
        charts.append(chart(f, "chart-usd-broad", t("Índice amplio del dólar, enero de 2006 = 100",
                                                    "Broad dollar index, January 2006 = 100"),
                            [(t("Dólar amplio", "Broad dollar"), dollar, 1)], since=f"{when.year - 4}-01-01",
                            xfmt="day", frequency="DAILY", unit="", decimals=1))
    carried_es = carried_en = ""
    if dollar is not None and fed_end is not None and last(dollar)[0] > fed_end:
        carried_es = (f" La Reserva Federal publica el índice los lunes. Después del {f.day(fed_end)}, Latido lo lleva día a "
                      "día con su fórmula y sus ponderaciones, aplicadas a las paridades del Banco Central, hasta que "
                      "llegan sus cifras.")
        carried_en = (f" The Federal Reserve publishes the index on Mondays. After {f.day(fed_end)}, Latido carries it day "
                      "by day with the Fed's formula and weights, applied to the Banco Central's parities, until its "
                      "figures arrive.")
    return Panel(
        t("Tasas y dólar en Estados Unidos", "US rates and the dollar"),
        " ".join(parts_es) if f.es else " ".join(parts_en), charts,
        t("Reserva Federal (H.15 y H.10), por medio de FRED, y la curva diaria de rendimientos del Tesoro de Estados "
          "Unidos para los días que FRED aún no publica. El índice amplio del dólar pondera las monedas por su comercio "
          "con Estados Unidos. Una cifra más alta es un dólar más fuerte." + carried_es,
          "Federal Reserve (H.15 and H.10), through FRED, and the US Treasury's daily yield curve for the days FRED has "
          "not posted yet. The broad dollar index weights currencies by their trade with the United States. A higher "
          "number is a stronger dollar." + carried_en),
    )


def gold_panel(f: F, gold: pd.Series | None) -> Panel | None:
    t = f.t
    if gold is None:
        return None
    when, value = last(gold)
    change = pct_year(gold)
    reading = t(f"El oro se cotizaba en US$ {f.num(value, 0)} la onza el {f.day(when)}"
                + (f" ({f.pct(change, 1, signed=True)} en un año)." if _ok(change) else "."),
                f"Gold traded at US${f.num(value, 0)} an ounce on {f.day(when)}"
                + (f" ({f.pct(change, 1, signed=True)} over a year)." if _ok(change) else "."))
    return Panel(t("Oro", "Gold"), reading, [
        prices_switch(f, "chart-gold", t("Oro, US$ por onza troy", "Gold, US$ per troy ounce"),
                      t("Oro, variación en 12 meses, %", "Gold, 12-month change, %"), t("Oro", "Gold"), gold, when,
                      decimals=0, start="2008-12-01")],
        t("Precio que publica el Banco Central de Chile.", "The price the Banco Central de Chile publishes."))


def bitcoin_panel(f: F, bitcoin: pd.Series | None) -> Panel | None:
    t = f.t
    if bitcoin is None:
        return None
    when, value = last(bitcoin)
    change = pct_year(bitcoin)
    reading = t(f"Un bitcoin valía US$ {f.num(value, 0)} al cierre del {f.day(when)}"
                + (f" ({f.pct(change, 1, signed=True)} en un año)." if _ok(change) else "."),
                f"One bitcoin was worth US${f.num(value, 0)} at the close of {f.day(when)}"
                + (f" ({f.pct(change, 1, signed=True)} over a year)." if _ok(change) else "."))
    return Panel("Bitcoin", reading, [
        prices_switch(f, "chart-bitcoin", t("Bitcoin, US$, cierre diario", "Bitcoin, US$, daily close"),
                      t("Bitcoin, variación en 12 meses, %", "Bitcoin, 12-month change, %"), "Bitcoin", bitcoin, when,
                      decimals=0, start="2015-07-01", download=False)],
        t("Coinbase, cierre a medianoche UTC. Es un dato de mercado con licencia: se muestra pero no se ofrece para "
          "descarga.", "Coinbase, close at midnight UTC. Licensed market data: shown but not offered for download."))


def world_rows(f: F, s: dict) -> list[Row]:
    t = f.t
    rows = []

    def add(key, label, value_text, change_text, note):
        series = s.get(key)
        if series is None:
            return
        when, _ = last(series)
        rows.append(Row(label, value_text(series), f.day(when), change_text(series), note, t("a diario", "daily")))

    level = lambda decimals, prefix="": (lambda x: prefix + f.num(float(x.iloc[-1]), decimals))  # noqa: E731
    yearly = lambda x: f.pct(pct_year(x), 1, signed=True) + t(" en un año", " over a year")  # noqa: E731
    add("vix", "VIX", level(1), lambda x: f.num(float(x.iloc[-1]) - year_ago(x), 1, signed=True)
        + t(" puntos en un año", " points over a year"), "Cboe")
    add("sp500", "S&P 500", level(0), yearly, "S&P Dow Jones Indices")
    add("us_10y", t("Tesoro de EE.UU. a 10 años, %", "10-year US Treasury, %"), level(2),
        lambda x: f.bp((float(x.iloc[-1]) - year_ago(x)) * 100) + t(" en un año", " over a year"), t("Reserva Federal", "Federal Reserve"))
    add("us_2y", t("Tesoro de EE.UU. a 2 años, %", "2-year US Treasury, %"), level(2),
        lambda x: f.bp((float(x.iloc[-1]) - year_ago(x)) * 100) + t(" en un año", " over a year"), t("Reserva Federal", "Federal Reserve"))
    add("usd_broad", t("Dólar amplio (Reserva Federal)", "Broad dollar (Federal Reserve)"), level(1), yearly,
        t("Reserva Federal", "Federal Reserve"))
    add("gold", t("Oro, US$ por onza", "Gold, US$ per ounce"), level(0), yearly, "BCCh")
    add("oil", t("Petróleo WTI, US$ por barril", "WTI oil, US$ per barrel"), level(2), yearly, "BCCh")
    add("copper", t("Cobre, US$ por libra", "Copper, US$ per pound"), level(2), yearly,
        "Cochilco" if s.get("copper_from_cochilco") is not None else "BCCh")
    add("bitcoin", t("Bitcoin, US$", "Bitcoin, US$"), level(0), yearly, "Coinbase")
    return rows


def world_markets_section(d: Data, f: F) -> Section | None:
    t = f.t
    s = world_series(d)
    # Two by two on wide screens: risk and US rates on the first row, gold and bitcoin side by side on the second.
    panels = [p for p in (risk_panel(f, s["vix"], s["sp500"]), us_rates_panel(f, s["us_10y"], s["usd_broad"], s["us_2y"],
                                                                         s["usd_broad_fed_end"]),
                          gold_panel(f, s["gold"]), bitcoin_panel(f, s["bitcoin"])) if p is not None]
    rows = world_rows(f, s)
    if not panels and not rows:
        return None
    return Section("mercados-globales", t("Mercados globales", "World markets"), t(
        "Los precios del mundo que mueven a los mercados chilenos: el apetito por riesgo, las tasas y el dólar en Estados "
        "Unidos, y las materias primas.",
        "The world prices that move Chile's markets: risk appetite, US rates and the dollar, and commodities."),
        panels, tables=[Table(t("Mercados globales", "World markets"), rows)] if rows else [])
