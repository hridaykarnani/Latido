"""Internacional, Mercados globales: the world prices that move Chile's markets. The VIX and the S&P 500, the US
10-year Treasury yield and the Federal Reserve's broad dollar index, gold, oil, copper and bitcoin.

Sources (chilelatido.globalmarkets): Cboe (VIX), FRED (S&P 500, Treasury yield, dollar index), Coinbase (bitcoin) and
the Banco Central de Chile (gold, oil and copper). The VIX, the S&P 500 and bitcoin are licensed: shown, not offered
for download.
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
        "us_10y": d.fred(SOURCES["us_10y"].key),
        "usd_broad": d.fred(SOURCES["usd_broad"].key),
        "gold": d("gold"),
        "oil": d("oil_wti"),
        "copper": d("copper_lme"),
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


def us_rates_panel(f: F, yield10: pd.Series | None, dollar: pd.Series | None) -> Panel | None:
    t = f.t
    if yield10 is None and dollar is None:
        return None
    parts_es, parts_en, charts = [], [], []
    if yield10 is not None:
        when, value = last(yield10)
        change = (value - year_ago(yield10)) * 100
        parts_es.append(f"El bono del Tesoro de Estados Unidos a 10 años rendía {f.pct(value, 2)} el {f.day(when)}"
                        + (f", {f.bp(change)} frente a un año antes." if _ok(change) else "."))
        parts_en.append(f"The 10-year US Treasury yielded {f.pct(value, 2)} on {f.day(when)}"
                        + (f", {f.bp(change)} from a year earlier." if _ok(change) else "."))
        charts.append(chart(f, "chart-us-10y", t("Bono del Tesoro a 10 años, %", "10-year Treasury yield, %"),
                            [(t("Tesoro a 10 años", "10-year Treasury"), yield10, 1)], since=f"{when.year - 4}-01-01",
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
    return Panel(
        t("Tasas y dólar en Estados Unidos", "US rates and the dollar"),
        " ".join(parts_es) if f.es else " ".join(parts_en), charts,
        t("Reserva Federal (H.15 y H.10), por medio de FRED. El índice amplio del dólar pondera las monedas por su "
          "comercio con Estados Unidos. Una cifra más alta es un dólar más fuerte.",
          "Federal Reserve (H.15 and H.10), through FRED. The broad dollar index weights currencies by their trade with "
          "the United States. A higher number is a stronger dollar."),
    )


def gold_bitcoin_panel(f: F, gold: pd.Series | None, bitcoin: pd.Series | None) -> Panel | None:
    t = f.t
    if gold is None and bitcoin is None:
        return None
    parts_es, parts_en, charts = [], [], []
    if gold is not None:
        when, value = last(gold)
        change = pct_year(gold)
        parts_es.append(f"El oro se cotizaba en US$ {f.num(value, 0)} la onza el {f.day(when)}"
                        + (f" ({f.pct(change, 1, signed=True)} en un año)." if _ok(change) else "."))
        parts_en.append(f"Gold traded at US${f.num(value, 0)} an ounce on {f.day(when)}"
                        + (f" ({f.pct(change, 1, signed=True)} over a year)." if _ok(change) else "."))
        charts.append(prices_switch(f, "chart-gold", t("Oro, US$ por onza troy", "Gold, US$ per troy ounce"),
                                    t("Oro, variación en 12 meses, %", "Gold, 12-month change, %"), t("Oro", "Gold"), gold,
                                    when, decimals=0, start="2008-12-01"))
    if bitcoin is not None:
        when, value = last(bitcoin)
        change = pct_year(bitcoin)
        parts_es.append(f"Un bitcoin valía US$ {f.num(value, 0)} al cierre del {f.day(when)}"
                        + (f" ({f.pct(change, 1, signed=True)} en un año)." if _ok(change) else "."))
        parts_en.append(f"One bitcoin was worth US${f.num(value, 0)} at the close of {f.day(when)}"
                        + (f" ({f.pct(change, 1, signed=True)} over a year)." if _ok(change) else "."))
        charts.append(prices_switch(f, "chart-bitcoin", t("Bitcoin, US$, cierre diario", "Bitcoin, US$, daily close"),
                                    t("Bitcoin, variación en 12 meses, %", "Bitcoin, 12-month change, %"), "Bitcoin",
                                    bitcoin, when, decimals=0, start="2015-07-01", download=False))
    notes = ([t("Oro: precio que publica el Banco Central de Chile.", "Gold: the price the Banco Central de Chile "
                                                                     "publishes.")] if gold is not None else []) + (
        [t("Bitcoin: Coinbase, cierre a medianoche UTC. Es un dato de mercado con licencia: se muestra pero no se ofrece "
           "para descarga.", "Bitcoin: Coinbase, close at midnight UTC. Licensed market data: shown but not offered for "
                             "download.")] if bitcoin is not None else [])
    title = (t("Oro y bitcoin", "Gold and bitcoin") if gold is not None and bitcoin is not None
             else t("Oro", "Gold") if gold is not None else "Bitcoin")
    return Panel(title, " ".join(parts_es) if f.es else " ".join(parts_en), charts, " ".join(notes))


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
    add("usd_broad", t("Dólar amplio (Reserva Federal)", "Broad dollar (Federal Reserve)"), level(1), yearly,
        t("Reserva Federal", "Federal Reserve"))
    add("gold", t("Oro, US$ por onza", "Gold, US$ per ounce"), level(0), yearly, "BCCh")
    add("oil", t("Petróleo WTI, US$ por barril", "WTI oil, US$ per barrel"), level(2), yearly, "BCCh")
    add("copper", t("Cobre, US$ por libra", "Copper, US$ per pound"), level(2), yearly, "BCCh")
    add("bitcoin", t("Bitcoin, US$", "Bitcoin, US$"), level(0), yearly, "Coinbase")
    return rows


def world_markets_section(d: Data, f: F) -> Section | None:
    t = f.t
    s = world_series(d)
    panels = [p for p in (risk_panel(f, s["vix"], s["sp500"]), us_rates_panel(f, s["us_10y"], s["usd_broad"]),
                          gold_bitcoin_panel(f, s["gold"], s["bitcoin"])) if p is not None]
    rows = world_rows(f, s)
    if not panels and not rows:
        return None
    return Section("mercados-globales", t("Mercados globales", "World markets"), t(
        "Los precios del mundo que mueven a los mercados chilenos: el apetito por riesgo, las tasas y el dólar en Estados "
        "Unidos, y las materias primas.",
        "The world prices that move Chile's markets: risk appetite, US rates and the dollar, and commodities."),
        panels, tables=[Table(t("Mercados globales", "World markets"), rows)] if rows else [])
