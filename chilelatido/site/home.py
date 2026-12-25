"""The home page: fourteen tiles, the four questions and the latest readings."""

from __future__ import annotations

import re

from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd
from markupsafe import Markup

from chilelatido import metrics
from chilelatido.calendar import _fold, read_calendar
from chilelatido.ene_flows import with_adjusted
from chilelatido.site.charts import Chart, chart, sparkline, spec, steps
from chilelatido.site.data import Data
from chilelatido.site.fmt import DASH, EN, F, _ok, last
from chilelatido.surprises import cpi_surprises, imacec_surprises


@dataclass
class Tile:
    label: str
    value: str
    period: str
    detail: str = ""
    note: str = ""
    spark: Markup = field(default_factory=lambda: Markup(""))
    basis: str = ""  # what a change is measured against, small beside the number: "a/a", "t/t", "m/m"
    basis_title: str = ""  # the same in words, shown on hover


@dataclass
class Panel:
    """A titled block: a reading, charts with data tables, and a footnote (the four questions use it too)."""

    title: str
    reading: str
    charts: list[Chart]
    footnote: str = ""
    link: tuple[str, str, str] | None = None  # (page slug, section id or "", label) for "more on this"


@dataclass
class Row:
    label: str
    value: str
    period: str
    change: str
    note: str = ""
    released: str = ""


@dataclass
class Table:
    title: str
    rows: list[Row]


def yoy_series(d: Data, key: str) -> pd.Series | None:
    s = d(key)
    return metrics.yoy(s, d.freq(key)).dropna() if s is not None else None


def month_change(d: Data, key: str) -> float:
    s = d(key)
    return float(metrics.pct_change(s, 1).iloc[-1]) if s is not None and len(s) > 1 else float("nan")


def cpi_surprise_table(d: Data) -> pd.DataFrame | None:
    if d("cpi_var") is None or d("eof_cpi") is None:
        return None
    return cpi_surprises(d("cpi_var"), d("eof_cpi"))


def imacec_surprise_table(d: Data) -> pd.DataFrame | None:
    if d("imacec") is None or d("eee_imacec") is None:
        return None
    return imacec_surprises(d("imacec"), d("eee_imacec"))


def price_setting(d: Data) -> pd.DataFrame | None:
    """INE microdata: monthly share of comparable quotes that rose and fell (data/ine/cpi_price_changes.csv)."""
    frame = d.ine("cpi_price_changes")
    if frame is None or frame.empty:
        return None
    frame = frame.copy()
    frame.index = pd.to_datetime(frame.pop("month"))
    return frame


def nominal_gdp_sums(d: Data) -> pd.Series | None:
    """GDP at current prices over the last four quarters (CLP thousand millions), by the last quarter."""
    q = d("gdp_nominal_q")
    return q.sort_index().rolling(4).sum().dropna() if q is not None and len(q) >= 4 else None


@dataclass
class NominalGDP:
    """The latest quarter of GDP at current prices against the same quarter a year earlier, split into volume (real
    GDP, chained) and prices (the implicit deflator), with the size of the economy over the last four quarters."""

    when: pd.Timestamp | None = None
    growth: float = float("nan")  # %, at current prices
    volume: float = float("nan")  # %, real GDP
    prices: float = float("nan")  # %, the implicit deflator: (1 + growth) / (1 + volume) - 1
    four_quarters: float = float("nan")  # CLP thousand millions
    dollars: float = float("nan")  # US$ thousand millions, at the average observed dollar of those four quarters
    yearly: pd.Series | None = None  # the change at current prices, by quarter, for the sparkline


def nominal_gdp(d: Data) -> NominalGDP:
    nominal, real = d("gdp_nominal_q"), d("gdp_q")
    if nominal is None or real is None or len(nominal.dropna()) < 5:
        return NominalGDP()
    nominal = nominal.dropna().sort_index()
    yearly = (nominal / nominal.shift(4) - 1).dropna() * 100
    when = yearly.index[-1]
    growth = float(yearly.iloc[-1])
    volume = float("nan")
    real = real.dropna()
    before = when - pd.DateOffset(months=12)
    if when in real.index and before in real.index:
        volume = (float(real[when]) / float(real[before]) - 1) * 100
    prices = ((1 + growth / 100) / (1 + volume / 100) - 1) * 100 if _ok(volume) else float("nan")
    out = NominalGDP(when, growth, volume, prices, yearly=yearly)
    sums = nominal_gdp_sums(d)
    if sums is not None and when in sums.index:
        out.four_quarters = float(sums[when])
        usd = d("usd_observed")
        if usd is not None:
            window = usd[(usd.index >= when - pd.DateOffset(months=9)) & (usd.index < when + pd.DateOffset(months=3))]
            if len(window) > 150:  # most trading days of the four quarters
                out.dollars = out.four_quarters / float(window.mean())
    return out


def yearly_basis(f: F, freq: str = "MONTHLY") -> dict:
    """The small mark after a change against a year earlier, and its explanation (Tile.basis, Tile.basis_title)."""
    quarter = freq == "QUARTERLY"
    return {"basis": f.t("a/a", "y/y"),
            "basis_title": f.t("frente al mismo trimestre del año anterior" if quarter else "frente al mismo mes del año anterior",
                               "against the same quarter a year earlier" if quarter else "against the same month a year earlier")}


# ---------------------------------------------------------------- tiles


def tiles(d: Data, f: F) -> list[Tile]:
    out: list[Tile] = []

    im_yoy = yoy_series(d, "imacec")
    when, value = last(im_yoy)
    mom = f.pct(month_change(d, "imacec_sa"), signed=True)
    out.append(Tile(f.t("Imacec", "IMACEC"), f.pct(value, signed=True), f.period(when, "MONTHLY"),
                    f.t(f"desest. {mom} m/m", f"s.a. {mom} m/m"), "BCCh", sparkline(im_yoy), **yearly_basis(f)))

    nm_yoy = yoy_series(d, "imacec_nonmining")
    when, value = last(nm_yoy)
    mom = f.pct(month_change(d, "imacec_nonmining_sa"), signed=True)
    out.append(Tile(f.t("Imacec no minero", "Non-mining IMACEC"), f.pct(value, signed=True), f.period(when, "MONTHLY"),
                    f.t(f"desest. {mom} m/m", f"s.a. {mom} m/m"), "BCCh", sparkline(nm_yoy), **yearly_basis(f)))

    gdp_yoy = yoy_series(d, "gdp_q")
    when, value = last(gdp_yoy)
    nm_q = f.pct(month_change(d, "gdp_nonmining_sa"), signed=True)
    out.append(Tile(f.t("PIB real", "Real GDP"), f.pct(value, signed=True), f.period(when, "QUARTERLY"),
                    f.t(f"no minero desest. {nm_q} t/t", f"non-mining s.a. {nm_q} q/q"),
                    "BCCh", sparkline(gdp_yoy, 12), **yearly_basis(f, "QUARTERLY")))

    # Nominal GDP on the same basis as real GDP, split into prices and volume: in 2026 export prices pushed it up
    # while output fell, so the split says why the two tiles differ.
    g = nominal_gdp(d)
    out.append(Tile(f.t("PIB nominal", "Nominal GDP"), f.pct(g.growth, signed=True), f.period(g.when, "QUARTERLY"),
                    f.t(f"precios {f.pct(g.prices, signed=True)}, volumen {f.pct(g.volume, signed=True)} · "
                        f"${f.num(g.four_quarters / 1000, 1)} billones en cuatro trimestres · "
                        f"US$ {f.num(g.dollars, 0)} mil millones",
                        f"prices {f.pct(g.prices, signed=True)}, volume {f.pct(g.volume, signed=True)} · "
                        f"CLP {f.num(g.four_quarters / 1000, 1)} trillion over four quarters · US${f.num(g.dollars, 0)} billion"),
                    "BCCh", sparkline(g.yearly, 12), **yearly_basis(f, "QUARTERLY")))

    u = d("unemployment")
    when, value = last(u)
    _, nsa = last(d("unemployment_nsa"))
    change = value - u.iloc[-4] if u is not None and len(u) > 3 else float("nan")
    out.append(Tile(f.t("Tasa de desocupación", "Unemployment rate"), f.pct(value), f.rolling_quarter(when),
                    f.t(f"desest. · {f.pp(change)} en 3 meses · sin desest. {f.pct(nsa)}",
                        f"s.a. · {f.pp(change)} in 3 months · unadjusted {f.pct(nsa)}"),
                    "INE", sparkline(u)))

    cpi = d("cpi_yoy")
    when, value = last(cpi)
    _, mom = last(d("cpi_var"))
    out.append(Tile(f.t("Inflación (IPC)", "CPI inflation"), f.pct(value), f.period(when, "MONTHLY"),
                    f"{f.pct(mom, signed=True)} m/m", "INE", sparkline(cpi), **yearly_basis(f)))

    core = d("cpi_core_sv_yoy")
    when, value = last(core)
    prev, prev_when = (core.iloc[-2], core.index[-2]) if core is not None and len(core) > 1 else (float("nan"), None)
    since = f.since(f.short_period(prev_when, "MONTHLY"))
    out.append(Tile(f.t("IPC sin volátiles", "CPI excluding volatile items"), f.pct(value), f.period(when, "MONTHLY"),
                    f"{f.pp(value - prev)} {since}", f.t("empalme BCCh", "BCCh splice"), sparkline(core),
                    **yearly_basis(f)))

    from chilelatido.site.sections import real_wages

    nominal, real = real_wages(d)
    when, value = last(real)
    _, nominal_now = last(nominal)
    out.append(Tile(f.t("Remuneraciones reales", "Real wages"), f.pct(value, signed=True), f.period(when, "MONTHLY"),
                    f.t(f"nominal {f.pct(nominal_now, signed=True)} a/a", f"nominal {f.pct(nominal_now, signed=True)} y/y"),
                    "INE", sparkline(real), **yearly_basis(f)))

    tpm = d("tpm")
    when, value = last(tpm)
    step = metrics.last_step(tpm) if tpm is not None else None
    detail = ""
    if step:
        detail = f.t(f"{f.bp(step.change * 100)}, vigente desde el {f.day(step.date)}",
                     f"{f.bp(step.change * 100)}, effective {f.day(step.date)}")
    out.append(Tile(f.t("Tasa de política monetaria", "Policy rate (TPM)"), f.pct(value, 2), f.day(when), detail, "BCCh",
                    sparkline(tpm.iloc[-750:] if tpm is not None else None, 750)))

    b10 = d("bcp_10y")
    when, value = last(b10)
    change = (value - metrics.value_days_ago(b10, 30)) * 100 if b10 is not None else float("nan")
    out.append(Tile(f.t("Tasa a 10 años", "10-year yield"), f.pct(value, 2), f.day(when),
                    f.t(f"BCP/BTP en pesos · {f.bp(change)} en un mes", f"BCP/BTP in pesos · {f.bp(change)} in a month"),
                    "BCCh", sparkline(b10, 250)))

    spread = None
    if b10 is not None and d("bcp_2y") is not None:
        both = pd.concat([b10, d("bcp_2y")], axis=1, join="inner").dropna()
        spread = (both.iloc[:, 0] - both.iloc[:, 1]) * 100
    when, value = last(spread)
    change = value - metrics.value_days_ago(spread, 30) if spread is not None else float("nan")
    out.append(Tile(f.t("10 años menos 2 años", "10-year minus 2-year"),
                    f.num(value, 0) + f.t(" pb", " bp") if _ok(value) else DASH, f.day(when),
                    f.t(f"BCP/BTP · {f.bp(change)} en un mes", f"BCP/BTP · {f.bp(change)} in a month"),
                    "BCCh", sparkline(spread, 250)))

    daily = d.ipsa_daily()
    if daily is not None:
        when, value = last(daily)
        ipsa_yoy = (value / metrics.value_days_ago(daily, 365) - 1) * 100
        estimated = d.ipsa_source() == "cmf"
        out.append(Tile(f.t("IPSA", "IPSA stocks"), f.num(value, 0), f.day(when),
                        f.t(f"{'estimado' if estimated else 'cierre'} · {f.pct(ipsa_yoy, signed=True)} en un año",
                            f"{'estimate' if estimated else 'close'} · {f.pct(ipsa_yoy, signed=True)} in a year"),
                        f.t("CMF y BCCh" if estimated else "Bolsa de Santiago", "CMF and BCCh" if estimated else "Santiago exchange"),
                        sparkline(daily, 250)))
    else:
        ipsa = d("ipsa")
        when, value = last(ipsa)
        ipsa_yoy = metrics.yoy(ipsa, "MONTHLY").iloc[-1] if ipsa is not None else float("nan")
        out.append(Tile(f.t("IPSA", "IPSA stocks"), f.num(value, 0), f.period(when, "MONTHLY"),
                        f.t(f"promedio mensual · {f.pct(ipsa_yoy, signed=True)} en un año",
                            f"monthly average · {f.pct(ipsa_yoy, signed=True)} in a year"),
                        "BCCh", sparkline(ipsa)))

    cu = d.copper()
    when, value = last(cu)
    change = (value / metrics.value_days_ago(cu, 30) - 1) * 100 if cu is not None else float("nan")
    out.append(Tile(f.t("Cobre", "Copper"), f"US${f.num(value, 2)}/lb" if _ok(value) else DASH, f.day(when),
                    f.t(f"Bolsa de Metales de Londres, contado · {f.pct(change, signed=True)} en un mes",
                        f"London Metal Exchange, cash · {f.pct(change, signed=True)} in a month"),
                    "Cochilco" if d.copper_from_cochilco() is not None else "BCCh", sparkline(cu, 250)))

    usd = d("usd_observed")
    when, value = last(usd)
    change = (value / metrics.value_days_ago(usd, 30) - 1) * 100 if usd is not None else float("nan")
    out.append(Tile(f.t("Dólar", "Dollar"), f"${f.num(value, 2)}" if _ok(value) else DASH, f.day(when),
                    f.t(f"dólar observado, pesos por US$ · {f.pct(change, signed=True)} en un mes",
                        f"observed rate, pesos per US$ · {f.pct(change, signed=True)} in a month"),
                    "BCCh", sparkline(usd, 250)))

    out.append(uf_tile(d, f))
    return out


def uf_tile(d: Data, f: F) -> Tile:
    """Today's UF and its change over a year."""
    uf = uf_until_today(d, f)
    when, value = last(uf)
    change = (value / metrics.value_days_ago(uf, 365) - 1) * 100 if uf is not None and _ok(value) else float("nan")
    return Tile("UF", f"${f.num(value, 2)}" if _ok(value) else DASH, f.day(when),
                f.t(f"unidad de fomento, se reajusta con el IPC · {f.pct(change, signed=True)} en un año",
                    f"unidad de fomento, indexed to the CPI · {f.pct(change, signed=True)} in a year"),
                "BCCh", sparkline(uf, 365))


def uf_until_today(d: Data, f: F) -> pd.Series | None:
    """The UF up to today in Santiago. The Banco Central publishes it up to the 9th of the next month, so the last
    value is dated ahead and the tile takes today's."""
    uf = d("uf")
    today = d.today or f.today
    if uf is None or today is None:
        return uf
    uf = uf[uf.index <= pd.Timestamp(today)]
    return uf if len(uf) else None


# ---------------------------------------------------------------- shared charts and sentences


def cpi_surprise_sentence(d: Data, f: F) -> str:
    table_ = cpi_surprise_table(d)
    if table_ is None or table_.empty:
        return ""
    row = table_.iloc[-1]
    month = f.period(table_.index[-1], "MONTHLY")
    return f.t(
        f" En {month} el IPC varió {f.pct(row['actual'], signed=True)}, frente al {f.pct(row['expected'], signed=True)} que "
        f"esperaban los operadores (EOF del {f.day(row['survey'])}): una sorpresa de {f.pp(row['surprise'])}.",
        f" In {month} the CPI moved {f.pct(row['actual'], signed=True)}, against the {f.pct(row['expected'], signed=True)} "
        f"traders expected (EOF of {f.day(row['survey'])}): a {f.pp(row['surprise'])} surprise.",
    )


def imacec_surprise_sentence(d: Data, f: F) -> str:
    table_ = imacec_surprise_table(d)
    if table_ is None or table_.empty:
        return ""
    row = table_.iloc[-1]
    month = f.period(table_.index[-1], "MONTHLY")
    gap = abs(row["surprise"])
    if f.num(gap).strip("0.,") == "":
        return f.t(f" El Imacec de {month} coincidió con la mediana de la EEE.", f" The IMACEC for {month} matched the EEE median.")
    side_es, side_en = ("sobre", "above") if row["surprise"] > 0 else ("bajo", "below")
    return f.t(
        f" El Imacec de {month} ({f.pct(row['actual'], signed=True)} en 12 meses) quedó {f.num(gap)} pp {side_es} la mediana "
        f"de la encuesta de economistas (EEE, {f.pct(row['expected'], signed=True)}).",
        f" The IMACEC for {month} ({f.pct(row['actual'], signed=True)} on a year) came in {f.num(gap)} pp {side_en} the "
        f"economists' survey median (EEE, {f.pct(row['expected'], signed=True)}).",
    )


def price_setting_chart(d: Data, f: F, cid: str = "chart-price-setting") -> Chart | None:
    frame = price_setting(d)
    if frame is None:
        return None
    changed, up, down = f.t("Cambiaron", "Changed"), f.t("Subieron", "Rose"), f.t("Bajaron", "Fell")
    return chart(f, cid, f.t("Precios que cambiaron, subieron y bajaron cada mes, % de las cotizaciones comparables "
                             "(microdatos INE)",
                             "Prices that changed, rose and fell each month, % of comparable quotes (INE microdata)"),
                 [(changed, frame["share_changed"], 3), (up, frame["share_up"], 1), (down, frame["share_down"], 2)],
                 since="2024-01-01", rows=36)


PRICE_SETTING_NOTE = (
    "Microdatos del IPC del INE: cotizaciones del mismo producto en el mismo local, levantadas en ambos meses, sin "
    "reemplazos no comparables. Sin ponderar. No incluyen arriendo, servicios básicos, educación ni otros productos que "
    "el INE reserva por secreto estadístico.",
    "INE's CPI microdata: quotes for the same product in the same outlet, collected in both months, without "
    "non-comparable replacements. Unweighted. They leave out rent, utilities, education and other products INE "
    "withholds for statistical secrecy.",
)


def policy_chart(d: Data, f: F, cid: str = "chart-policy", since: str = "2024-01-01") -> tuple[Chart, dict]:
    """TPM, the traders' median path and the swap-implied path; also returns facts for the reading."""
    tpm = d("tpm")
    eof12, eof24 = d("eof_tpm_12m"), d("eof_tpm_24m")
    t12, v12 = last(eof12)
    _, v24 = last(eof24)
    series = [{"name": f.t("TPM", "Policy rate (TPM)"), "slot": 1, "kind": "step", "points": steps(tpm, since)}]
    if t12 is not None:
        eof_points = [[(t12 + pd.DateOffset(months=12)).strftime("%Y-%m-%d"), v12]]
        if _ok(v24):
            eof_points.append([(t12 + pd.DateOffset(months=24)).strftime("%Y-%m-%d"), v24])
        series.append({"name": f.t(f"Mediana EOF ({f.day(t12)})", f"Traders' median (EOF, {f.day(t12)})"),
                       "slot": 2, "kind": "dots", "points": eof_points})
    # The economists' survey (EEE): the median policy rate 11 and 23 months after the survey month.
    eee11, eee23 = d("eee_tpm_11m"), d("eee_tpm_23m")
    e_when, e11 = last(eee11)
    _, e23 = last(eee23)
    if e_when is not None and _ok(e11):
        eee_points = [[(e_when + pd.DateOffset(months=11)).strftime("%Y-%m-%d"), e11]]
        if _ok(e23):
            eee_points.append([(e_when + pd.DateOffset(months=23)).strftime("%Y-%m-%d"), e23])
        series.append({"name": f.t(f"Mediana EEE ({f.period(e_when, 'MONTHLY')})",
                                   f"Economists' median (EEE, {f.period(e_when, 'MONTHLY')})"),
                       "slot": 4, "kind": "dots", "points": eee_points})
    tenors = {0.25: "spc_90d", 0.5: "spc_180d", 1.0: "spc_360d", 2.0: "spc_2y"}
    swaps = {t: d(k) for t, k in tenors.items()}
    avg_next_year = float("nan")
    swap_rows = []
    if all(s is not None for s in swaps.values()):
        common = pd.concat(swaps, axis=1, join="inner").dropna()
        if not common.empty:
            day = common.index[-1]
            rates = {t: float(common.loc[day, t]) for t in tenors}
            avg_next_year = rates[1.0]
            pts = []
            for start, end, rate in metrics.swap_forwards(rates):
                pts.append([(day + pd.Timedelta(days=round(start * 365))).strftime("%Y-%m-%d"),
                            (day + pd.Timedelta(days=round(end * 365))).strftime("%Y-%m-%d"), round(rate, 3)])
                span = f"{f.num(start, 2 if start % 1 else 0)}–{f.num(end, 2 if end % 1 else 0)}"
                swap_rows.append([f.t(f"Implícita en swaps, {span} años", f"Swap-implied, {span} years"), f.pct(rate, 2)])
            series.append({"name": f.t(f"Promedio implícito en swaps ({f.day(day)})", f"Swap-implied average ({f.day(day)})"),
                           "slot": 3, "kind": "segments", "points": pts})
    _, v_now = last(tpm)
    rows = [[f.t("TPM actual", "Policy rate now"), f.pct(v_now, 2)]]
    if t12 is not None:
        rows += [[f.t("Mediana EOF, 12 meses", "Traders' median, 12 months"), f.pct(v12, 2)],
                 [f.t("Mediana EOF, 24 meses", "Traders' median, 24 months"), f.pct(v24, 2)]]
    if e_when is not None and _ok(e11):
        rows += [[f.t("Mediana EEE, 11 meses", "Economists' median, 11 months"), f.pct(e11, 2)],
                 [f.t("Mediana EEE, 23 meses", "Economists' median, 23 months"), f.pct(e23, 2)]]
    rows += swap_rows
    c = Chart(f"{f.lang.code}-{cid}", f.t("TPM y trayectoria esperada, %", "Policy rate and the priced path, %"),
              spec(f, y={"unit": "%", "decimals": 2}, xfmt="day", series=series),
              [f.t("Medida", "Measure"), f.t("Tasa", "Rate")], rows)
    return c, {"t12": t12, "v12": v12, "v24": v24, "avg_next_year": avg_next_year}


def policy_reading(d: Data, f: F, facts: dict) -> str:
    tpm, eof_next = d("tpm"), d("eof_tpm")
    _, v_now = last(tpm)
    step = metrics.last_step(tpm) if tpm is not None else None
    t12, v12, v24 = facts["t12"], facts["v12"], facts["v24"]
    expected, surprise_day = None, None
    if step is not None and eof_next is not None:
        before = eof_next[eof_next.index < step.date]
        if not before.empty:
            expected, surprise_day = float(before.iloc[-1]), before.index[-1]
    move = ""
    if step is not None:
        size = f.num(abs(step.change) * 100, 0)
        move = f.t(f" tras {'un alza' if step.change > 0 else 'un recorte'} de {size} pb vigente desde el {f.day(step.date)}",
                   f" after a {size} bp {'increase' if step.change > 0 else 'cut'} effective {f.day(step.date)}")
    path = f.t(f"{f.pct(v12, 2)} en 12 meses y {f.pct(v24, 2)} en 24", f"{f.pct(v12, 2)} in 12 months and {f.pct(v24, 2)} in 24")
    if expected is not None:
        matched = abs(expected - step.level) < 1e-9
        what = f.t("anticipaban el movimiento" if matched else f"esperaban {f.pct(expected, 2)} para esa reunión",
                   "had expected the move" if matched else f"had expected {f.pct(expected, 2)} at that meeting")
        if surprise_day == t12:
            survey = f.t(f"Los operadores encuestados el {f.day(t12)} {what}. Preveían {path}.",
                         f"Traders surveyed on {f.day(t12)} {what}. They saw {path}.")
        else:
            survey = f.t(f"Los operadores encuestados el {f.day(surprise_day)} {what}. La última encuesta ({f.day(t12)}) prevé {path}.",
                         f"Traders surveyed on {f.day(surprise_day)} {what}. The latest survey ({f.day(t12)}) puts the rate at {path}.")
    else:
        survey = f.t(f"La encuesta de operadores del {f.day(t12)} prevé {path}.", f"The traders' survey of {f.day(t12)} puts the rate at {path}.")
    return f.t(
        f"La tasa de política monetaria es {f.pct(v_now, 2)}{move}. {survey} Las tasas swap incorporan un promedio de "
        f"{f.pct(facts['avg_next_year'], 2)} para el próximo año.",
        f"The policy rate is {f.pct(v_now, 2)}{move}. {survey} Swap rates price an average of "
        f"{f.pct(facts['avg_next_year'], 2)} over the next year.",
    )


POLICY_NOTE = (
    "Las tasas implícitas en swaps promedian la tasa interbancaria de cada tramo e incluyen premios por plazo: una guía "
    "aproximada, no un pronóstico. Reuniones de política monetaria: 8 al año.",
    "Swap-implied rates average the overnight rate over each span and include term premia: a rough guide, not a "
    "forecast. Policy meetings: 8 a year.",
)


# ---------------------------------------------------------------- the four questions


def q_inflation(d: Data, f: F) -> Panel:
    from chilelatido.site.cpi_parts import contribution_chart, contributions, volatile_sentence
    from chilelatido.site.momentum import pace_sentence

    cpi, core = d("cpi_yoy"), d("cpi_core_sv_yoy")
    t_cpi, v_cpi = last(cpi)
    _, v_core = last(core)
    t_e, v_e = last(d("eee_infl_23m"))
    parts = contributions(d)
    reading = f.t(
        f"Los precios al consumidor subieron {f.pct(v_cpi)} en los 12 meses a {f.period(t_cpi, 'MONTHLY')}. La inflación "
        f"subyacente, que excluye los precios volátiles, fue {f.pct(v_core)}.",
        f"Consumer prices rose {f.pct(v_cpi)} in the 12 months to {f.period(t_cpi, 'MONTHLY')}. Core inflation, which "
        f"leaves out volatile prices, was {f.pct(v_core)}.",
    ) + volatile_sentence(f, parts, t_cpi) + f.t(
        f" Los economistas de la encuesta del Banco Central ({f.period(t_e, 'MONTHLY')}) esperan {f.pct(v_e)} a dos años. "
        "La meta es 3%.",
        f" Economists in the Banco Central's survey ({f.period(t_e, 'MONTHLY')}) expect {f.pct(v_e)} two years out. "
        "The target is 3%.",
    ) + pace_sentence(d, f) + cpi_surprise_sentence(d, f)
    charts = [chart(f, "chart-inflation", f.t("Variación en 12 meses, %", "12-month change, %"),
                    [(f.t("IPC", "CPI"), cpi, 1), (f.t("IPC sin volátiles", "CPI excluding volatile items"), core, 2)],
                    since="2018-01-01", refs=[{"name": f.t("Meta", "Target"), "value": 3}])]
    if parts is not None and not parts.empty:
        charts.append(contribution_chart(f, parts, "chart-home-cpi-parts"))
    return Panel(
        f.t("¿Vuelve la inflación al 3%?", "Is inflation returning to 3%?"),
        reading,
        charts,
        f.t("IPC: serie empalmada base 2023 del INE. Sin volátiles y aportes de cada componente: empalme de la canasta "
            "2023 del Banco Central, que no coincide mes a mes con la serie del INE. Las barras apiladas suman la "
            "inflación (la línea). Métodos explica cómo se deducen los pesos de cada canasta.",
            "CPI: INE's spliced 2023-base series. Core and each component's contribution: the Banco Central's 2023-basket "
            "splice, which does not match INE's series month by month. The stacked bars add up to inflation (the line). "
            "Methods explains how each basket's weights are worked out."),
        ("inflacion", "", f.t("Más sobre inflación", "More on inflation")),
    )


def q_labor(d: Data, f: F) -> Panel:
    from chilelatido.site.labor_panels import age_chart, age_unemployment

    u, women, men = d("unemployment"), d("unemployment_women"), d("unemployment_men")
    t_u, v_u = last(u)
    year_ago = u.iloc[-13] if u is not None and len(u) > 12 else float("nan")
    reading = f.t(
        f"La tasa de desocupación fue {f.pct(v_u)} en {f.rolling_quarter(t_u)} (desestacionalizada), "
        f"{f.updown(v_u - year_ago)} respecto de un año antes.",
        f"The unemployment rate was {f.pct(v_u)} in {f.rolling_quarter(t_u)} (seasonally adjusted), "
        f"{f.updown(v_u - year_ago)} from a year earlier.",
    )
    if women is not None and men is not None and t_u in women.index and t_u in men.index:
        reading = reading[:-1] + f.t(f": {f.pct(float(women[t_u]))} entre las mujeres y {f.pct(float(men[t_u]))} entre los hombres.",
                                     f": {f.pct(float(women[t_u]))} for women and {f.pct(float(men[t_u]))} for men.")
    ages = age_unemployment(d)
    if ages is not None and "15-24" in ages and "25-54" in ages:
        a_when = ages.index[-1]
        when_es = when_en = ""
        if a_when != t_u:  # the age table can lag the headline rate by a release
            when_es, when_en = f" en {f.rolling_quarter(a_when)}", f" in {f.rolling_quarter(a_when)}"
        reading += f.t(
            f" Entre los jóvenes de 15 a 24 años llegó a {f.pct(float(ages.loc[a_when, '15-24']))}{when_es}, frente a "
            f"{f.pct(float(ages.loc[a_when, '25-54']))} entre las personas de 25 a 54 (sin desestacionalizar).",
            f" Among young people aged 15 to 24 it reached {f.pct(float(ages.loc[a_when, '15-24']))}{when_en}, against "
            f"{f.pct(float(ages.loc[a_when, '25-54']))} among people aged 25 to 54 (unadjusted).",
        )
    j_when, j_level, j_change = formal_jobs(d)
    if j_when is not None and _ok(j_change):
        reading += f.t(
            f" En {f.period(j_when, 'MONTHLY')} cotizaron en el seguro de cesantía {f.num(j_level / 1e6, 2)} millones de "
            f"asalariados, {f.pct(abs(j_change))} {'más' if j_change >= 0 else 'menos'} que un año antes.",
            f" In {f.period(j_when, 'MONTHLY')}, {f.num(j_level / 1e6, 2)} million employees paid into the unemployment "
            f"insurance, {f.pct(abs(j_change))} {'more' if j_change >= 0 else 'fewer'} than a year earlier.",
        )
    from chilelatido.site.labor_panels import latest_quarter, year_ago as ene_year_ago

    under = d.ene("underutilization")
    s_when, s_row = latest_quarter(under, "su4")
    if s_when is not None:
        reading += f.t(
            f" Sumando a quienes trabajan menos horas de las que quieren y a la fuerza de trabajo potencial, la subutilización "
            f"llegó a {f.pct(s_row['su4'])} en {f.rolling_quarter(s_when)} ({f.pp(s_row['su4'] - ene_year_ago(under, 'su4', s_when))} "
            f"en un año).",
            f" Adding people who work fewer hours than they want and the potential labor force, underutilization reached "
            f"{f.pct(s_row['su4'])} in {f.rolling_quarter(s_when)} ({f.pp(s_row['su4'] - ene_year_ago(under, 'su4', s_when))} "
            f"over the year).",
        )
    flows = d.ine("ene_flows")
    if flows is not None and not flows.empty:
        latest = with_adjusted(flows)[0].sort_values("month").iloc[-1]
        q0, q1 = f.rolling_quarter(pd.Timestamp(latest["from_month"])), f.rolling_quarter(pd.Timestamp(latest["month"]))
        reading += f.t(
            f" Siguiendo a las mismas personas, {f.pct(latest['u_to_e'], 0)} de los desocupados de {q0} tenía empleo en {q1}.",
            f" Following the same people, {f.pct(latest['u_to_e'], 0)} of those unemployed in {q0} had a job in {q1}.",
        )
    lines = [(f.t("Total", "Total"), u, 1)]
    if women is not None and men is not None:
        lines += [(f.t("Mujeres", "Women"), women, 2), (f.t("Hombres", "Men"), men, 3)]
    charts = [chart(f, "chart-unemployment", f.t("Tasa de desocupación, %, desestacionalizada", "Unemployment rate, %, seasonally adjusted"),
                    lines, since="2018-01-01")]
    if ages is not None and "15-24" in ages:
        charts.append(age_chart(f, ages, "chart-home-unemployment-age"))
    return Panel(
        f.t("¿Qué tan profundo es el deterioro del empleo?", "How deep is the labor slump?"),
        reading,
        charts,
        f.t("Las tasas de la ENE son promedios móviles de tres meses fechados por su último mes, desestacionalizadas por el "
            "INE salvo por edad, que Latido calcula con el cuadro por tramo etario. Empleo formal: cotizantes del seguro de "
            "cesantía (Superintendencia de Pensiones), asalariados privados con contrato.",
            "ENE rates are three-month averages dated by their last month, seasonally adjusted by INE except by age, which "
            "Latido works out from the age-group table. Formal jobs: contributors to the unemployment insurance "
            "(Superintendencia de Pensiones), private employees with a contract."),
        ("empleo", "", f.t("Más sobre empleo", "More on jobs")),
    )


def tracker_sentence(d: Data, f: F) -> str:
    """One sentence on the quarter's GDP as the IMACEC carries it, when the quarter is not yet published."""
    from chilelatido.site.trackers import gdp_tracker

    track = gdp_tracker(d)
    if not track or track.get("published") or not _ok(track.get("qoq_annualized", float("nan"))):
        return ""
    quarter = f.period(track["quarter"], "QUARTERLY")
    months = track["months"]
    return f.t(f" Con {months} de 3 meses publicados, el Imacec lleva al PIB del {quarter} a "
               f"{f.pct(track['qoq_annualized'], 1, signed=True)} anualizado frente al trimestre anterior (un arrastre, no un pronóstico).",
               f" With {months} of 3 months out, the IMACEC puts GDP in {quarter} at "
               f"{f.pct(track['qoq_annualized'], 1, signed=True)} at an annual rate from the previous quarter (a carry-over, not a forecast).")


# The IMACEC's sectors in a sentence: Spanish with the article after "de" (de la minería, del comercio), English plain.
SECTOR_WORDS = {
    "imacec_contrib_mining": ("de la minería", "mining"),
    "imacec_contrib_industry": ("de la industria manufacturera", "manufacturing"),
    "imacec_contrib_other_goods": ("del resto de bienes", "other goods"),
    "imacec_contrib_commerce": ("del comercio", "commerce"),
    "imacec_contrib_services": ("de los servicios", "services"),
    "imacec_contrib_taxes": ("de los impuestos sobre los productos", "taxes on products"),
}


def sector_sentence(d: Data, f: F) -> str:
    """The largest drag on and lift to the IMACEC's 12-month change, from the Banco Central's sector contributions."""
    from chilelatido.site.trackers import imacec_contributions

    when, rows, _ = imacec_contributions(d)
    if when is None:
        return ""
    rows = [r for r in rows if r[0] in SECTOR_WORDS and _ok(r[3])]
    drag = min((r for r in rows if r[3] < 0), key=lambda r: r[3], default=None)
    lift = max((r for r in rows if r[3] > 0), key=lambda r: r[3], default=None)
    month = f.period(when, "MONTHLY")
    w = SECTOR_WORDS
    if drag and lift:
        return f.t(f" Por sectores, en {month} el mayor aporte negativo a la variación en 12 meses del Imacec vino "
                   f"{w[drag[0]][0]} ({f.pp(drag[3])}) y el mayor aporte positivo, {w[lift[0]][0]} ({f.pp(lift[3])}).",
                   f" By sector, the largest drag on the IMACEC's 12-month change in {month} came from {w[drag[0]][1]} "
                   f"({f.pp(drag[3])}) and the largest lift from {w[lift[0]][1]} ({f.pp(lift[3])}).")
    one = drag or lift
    if one is None:
        return ""
    sign_es, sign_en = ("negativo", "drag on") if one is drag else ("positivo", "lift to")
    return f.t(f" Por sectores, en {month} el mayor aporte {sign_es} a la variación en 12 meses del Imacec vino "
               f"{w[one[0]][0]} ({f.pp(one[3])}).",
               f" By sector, the largest {sign_en} the IMACEC's 12-month change in {month} came from {w[one[0]][1]} "
               f"({f.pp(one[3])}).")


def q_activity(d: Data, f: F) -> Panel:
    from chilelatido.site.tracker_panels import imacec_stack

    nm_sa = d("imacec_nonmining_sa")
    nm_yoys, total_yoys = yoy_series(d, "imacec_nonmining"), yoy_series(d, "imacec")
    nm3 = metrics.annualized(nm_sa, 3, "MONTHLY") if nm_sa is not None else None
    t, nm_yoy = last(nm_yoys)
    _, total_yoy = last(total_yoys)
    _, v = last(nm3)
    grew = _ok(v) and v >= 0
    pace = f.pct(abs(v)) if _ok(v) else DASH
    reading = f.t(
        f"En los 12 meses a {f.period(t, 'MONTHLY')}, el Imacec no minero varió {f.pct(nm_yoy, signed=True)} y el total "
        f"{f.pct(total_yoy, signed=True)}. Desestacionalizada, la actividad no minera {'creció' if grew else 'cayó'} a un "
        f"ritmo anualizado de {pace} en los últimos tres meses.",
        f"In the 12 months to {f.period(t, 'MONTHLY')}, the non-mining IMACEC changed {f.pct(nm_yoy, signed=True)} and the "
        f"total {f.pct(total_yoy, signed=True)}. Seasonally adjusted, non-mining activity {'grew' if grew else 'shrank'} at "
        f"a {pace} annualized pace over the last three months.",
    ) + sector_sentence(d, f) + imacec_surprise_sentence(d, f) + tracker_sentence(d, f)
    from chilelatido.site.demand import expectations_sentence

    reading += expectations_sentence(d, f)
    return Panel(
        f.t("¿Cómo va la actividad?", "How is activity doing?"),
        reading,
        [chart(f, "chart-activity", f.t("Variación del Imacec en 12 meses, %", "IMACEC, 12-month change, %"),
               [(f.t("Imacec no minero", "Non-mining IMACEC"), nm_yoys, 1), (f.t("Imacec total", "Total IMACEC"), total_yoys, 2)],
               since="2023-01-01", view_years=3, signed=True, fmt=lambda x: f.pct(x, signed=True),
               refs=[{"name": "", "value": 0}]),
         chart(f, "chart-home-sectors", f.t("Variación del Imacec en 12 meses y aporte de cada sector, puntos porcentuales",
                                            "IMACEC's 12-month change and each sector's contribution, percentage points"),
               imacec_stack(d, f), since="2023-01-01", start="2014-01-01", unit=" pp", decimals=1, signed=True,
               fmt=lambda v: f.pp(v), refs=[{"name": "", "value": 0}])],
        f.t("Variaciones en 12 meses de las series originales, como las informa el Banco Central. Aportes por sector: los "
            "que publica el Banco Central. Las barras apiladas suman la variación del Imacec (la línea del primer gráfico), "
            "con el resto de bienes y los impuestos sobre los productos juntos en gris. El Imacec se revisa a medida que "
            "llegan las cuentas nacionales trimestrales. Latido guarda cada descarga para evaluar las primeras cifras.",
            "12-month changes of the original series, as the Banco Central reports them. Contributions by sector: those the "
            "Banco Central publishes. The stacked bars add up to the IMACEC's change (the line in the first chart), with "
            "other goods and taxes on products together in gray. The IMACEC is revised as quarterly GDP arrives. Latido "
            "keeps every pull to score first prints."),
        ("actividad", "", f.t("Más sobre actividad", "More on activity")),
    )


def q_policy(d: Data, f: F) -> Panel:
    c, facts = policy_chart(d, f)
    return Panel(f.t("¿Qué está haciendo el Banco Central?", "What is the Banco Central doing?"),
                 policy_reading(d, f, facts), [c], f.t(*POLICY_NOTE),
                 ("mercados", "tpm", f.t("Más sobre tasas y mercados", "More on rates and markets")))


# ---------------------------------------------------------------- latest readings


def _row_level(d, f, key, name, decimals=1, unit="%", change="year", note="", signed=False) -> Row:
    s = d(key)
    when, value = last(s)
    freq = d.freq(key) or "MONTHLY"
    fmt = (lambda v: f.pct(v, decimals, signed)) if unit == "%" else (lambda v: f.num(v, decimals, signed))
    if s is None:
        return Row(name, DASH, DASH, DASH, note, DASH)
    rate = unit == "%" and decimals >= 2
    in_month, in_year = f.t("en un mes", "in a month"), f.t("en un año", "in a year")
    if change == "survey":
        prev, prev_when = (s.iloc[-2], s.index[-2]) if len(s) > 1 else (float("nan"), None)
        moved = f.bp((value - prev) * 100) if rate else f.pp(value - prev)
        delta = f.t(f"{moved} vs. encuesta del {f.day(prev_when)}", f"{moved} from the {f.day(prev_when)} survey") if prev_when is not None else ""
    elif change == "points":
        prev, prev_when = (s.iloc[-2], s.index[-2]) if len(s) > 1 else (float("nan"), None)
        moved = f.num(value - prev, decimals, signed=True)
        same = moved.strip("+0.,") == ""
        delta = (f.t("sin cambio", "unchanged") if same else f"{moved} {f.t('puntos', 'points')}") + " " + f.since(f.short_period(prev_when, freq))
    elif change == "year":
        if freq == "DAILY":
            prev = metrics.value_days_ago(s, 365)
        else:
            n = metrics.PERIODS_PER_YEAR.get(freq, 12)
            prev = s.iloc[-1 - n] if len(s) > n else float("nan")
        if rate:
            delta = f"{f.bp((value - prev) * 100)} {in_year}"
        else:
            delta = f"{f.pp(value - prev) if unit == '%' else f.pct((value / prev - 1) * 100, 1, signed=True)} {in_year}"
    elif change == "month":
        if freq == "DAILY":
            prev = metrics.value_days_ago(s, 30)
            moved = f.bp((value - prev) * 100) if unit == "%" else f.pct((value / prev - 1) * 100, 1, signed=True)
            delta = f"{moved} {in_month}"
        else:
            prev = s.iloc[-2] if len(s) > 1 else float("nan")
            moved = f.bp((value - prev) * 100) if rate else (f.pp(value - prev) if unit == "%" else f.pct((value / prev - 1) * 100, 1, signed=True))
            delta = f"{moved} {f.since(f.short_period(s.index[-2], freq) if len(s) > 1 else DASH)}"
    else:
        delta = ""
    period = f.rolling_quarter(when) if key.startswith("unemployment") else f.period(when, freq)
    return Row(name, fmt(value), period, delta, note, d.released(f, key, when))


def _row_growth(d, f, key, name, note="", sa_mom_key=None, signed=True, sa_label=("", "")) -> Row:
    s = d(key)
    if s is None:
        return Row(name, DASH, DASH, DASH, note, DASH)
    freq = d.freq(key) or "MONTHLY"
    when, value = last(metrics.yoy(s, freq))
    change = ""
    if sa_mom_key and d(sa_mom_key) is not None:
        quarterly = d.freq(sa_mom_key) == "QUARTERLY"
        moved = f.pct(metrics.pct_change(d(sa_mom_key), 1).iloc[-1], signed=True)
        change = f.t(f"{sa_label[0]}{'trim.' if quarterly else 'mes'} desest. {moved}",
                     f"{sa_label[1]}s.a. {'quarter' if quarterly else 'month'} {moved}")
    return Row(name, f.pct(value, signed=signed), f.period(when, freq), change, note, d.released(f, key, when))


def activity_rows(d: Data, f: F) -> list[Row]:
    t = f.t
    rows = [
        _row_growth(d, f, "imacec_nonmining", t("Imacec no minero, variación en 12 meses", "Non-mining IMACEC, 12-month change"),
                    sa_mom_key="imacec_nonmining_sa"),
        _row_growth(d, f, "imacec", t("Imacec, variación en 12 meses", "IMACEC, 12-month change"), sa_mom_key="imacec_sa"),
        _row_growth(d, f, "imacec_mining_sa", t("Imacec minero (desest.), variación en 12 meses", "Mining IMACEC (s.a.), 12-month change")),
        _row_growth(d, f, "gdp_q", t("PIB real, variación en 12 meses", "Real GDP, 12-month change"), sa_mom_key="gdp_nonmining_sa",
                    sa_label=("no minero, ", "non-mining, ")),
        _row_level(d, f, "ipec", t("Percepción de la economía (IPEC)", "Consumer perceptions (IPEC)"), 1, unit="",
                   change="points", note="GfK Adimark"),
        _row_level(d, f, "imce", t("Confianza empresarial (IMCE)", "Business confidence (IMCE)"), 1, unit="",
                   change="points", note="ICARE-UAI"),
        _row_growth(d, f, "ipv", t("Precios de vivienda (IPV), variación en 12 meses", "House prices (IPV), 12-month change")),
    ]
    retail = retail_yoy(d)
    if retail is not None:
        when, value = last(retail)
        rows.insert(4, Row(t("Ventas diarias del comercio minorista (IVDCM), promedio 28 días",
                             "Daily retail sales (IVDCM), 28-day average"),
                           f.pct(value, signed=True), f.day(when),
                           t("vs. los mismos 28 días de un año antes", "vs the same 28 days a year earlier"),
                           t("experimental y nominal. Puede revisarse significativamente",
                             "experimental and nominal. It may be revised significantly"),
                           d.released(f, "ivdcm", when)))
    return rows


def retail_yoy(d: Data) -> pd.Series | None:
    """IVDCM: 28-day average against the same 28 days 52 weeks earlier, %."""
    retail = d("ivdcm")
    if retail is None or len(retail) < 400:
        return None
    avg = retail.rolling(28).mean().dropna()
    earlier = avg.reindex(avg.index - pd.Timedelta(days=364))
    out = pd.Series((avg.to_numpy() / earlier.to_numpy() - 1) * 100, index=avg.index)
    return out.dropna()


def real_retail_yoy(d: Data) -> pd.Series | None:
    """retail_yoy deflated by INE's CPI goods index: each day's 12-month change over the 12-month goods
    inflation of its month (the latest month carried forward until the next CPI), in percent."""
    nominal, goods = retail_yoy(d), d("cpi_goods")
    if nominal is None or goods is None or len(goods) < 13:
        return None
    inflation = (goods / goods.shift(12) - 1).dropna()
    month = nominal.index.to_period("M").to_timestamp()
    deflator = inflation.reindex(inflation.index.union(month.unique())).ffill().reindex(month).to_numpy()
    out = pd.Series(((1 + nominal.to_numpy() / 100) / (1 + deflator) - 1) * 100, index=nominal.index)
    return out.dropna()


def formal_jobs(d: Data) -> tuple[pd.Timestamp | None, float, float]:
    """(latest month, contributors, 12-month change %) from the SP's unemployment-insurance series."""
    frame = d.sp()
    if frame is None or "total" not in frame:
        return None, float("nan"), float("nan")
    total = frame["total"].dropna()
    if total.empty:
        return None, float("nan"), float("nan")
    when = total.index[-1]
    year_ago = total.get(when - pd.DateOffset(months=12), float("nan"))
    return when, float(total.iloc[-1]), (float(total.iloc[-1]) / year_ago - 1) * 100 if _ok(year_ago) else float("nan")


def labor_rows(d: Data, f: F) -> list[Row]:
    t = f.t
    rows = [
        _row_level(d, f, "unemployment", t("Tasa de desocupación, desest.", "Unemployment rate, s.a.")),
        _row_level(d, f, "unemployment_nsa", t("Tasa de desocupación, sin desest.", "Unemployment rate, unadjusted")),
        _row_growth(d, f, "iali", t("Avisos laborales en internet (IALI), variación en 12 meses", "Internet job ads (IALI), 12-month change")),
        _row_growth(d, f, "wages_ir", t("Remuneraciones nominales (IR), variación en 12 meses", "Nominal wages (IR), 12-month change"), note="INE"),
    ]
    from chilelatido.site.sections import labor_rates

    employment, _ = labor_rates(d)
    if employment is not None:
        e_when, e_v = last(employment)
        e_ago = employment.get(e_when - pd.DateOffset(months=12), float("nan"))
        rows.insert(2, Row(t("Tasa de ocupación, sin desest.", "Employment rate, unadjusted"), f.pct(e_v), f.rolling_quarter(e_when),
                           f"{f.pp(e_v - e_ago)} {t('en un año', 'in a year')}",
                           t("ocupados sobre la población de 15 años y más", "employed over the population aged 15 and over"),
                           d.released(f, "employed_nsa", e_when)))
    when, level, change = formal_jobs(d)
    if when is not None:
        rows.insert(3 if employment is not None else 2, Row(
            t("Empleo formal: cotizantes del seguro de cesantía, variación en 12 meses",
              "Formal jobs: unemployment-insurance contributors, 12-month change"),
            f.pct(change, signed=True), f.period(when, "MONTHLY"),
            t(f"{f.num(level / 1e6, 2)} millones de personas", f"{f.num(level / 1e6, 2)} million people"),
            t("Superintendencia de Pensiones. Asalariados privados con contrato",
              "Superintendencia de Pensiones. Private employees with a contract"),
            d.sp_seen(f, when)))
    from chilelatido.site.labor_panels import informality_row

    informal = informality_row(d, f)
    if informal is not None:
        at = next((i + 1 for i, r in enumerate(rows) if r.label.startswith(t("Empleo formal", "Formal jobs"))), len(rows))
        rows.insert(at, informal)
    return rows


def price_rows(d: Data, f: F) -> list[Row]:
    t = f.t
    inei = t("serie empalmada del INE", "INE spliced series")
    rows = [
        _row_level(d, f, "cpi_yoy", t("IPC, variación en 12 meses", "CPI, 12-month change"), change="month", note=inei),
        _row_level(d, f, "cpi_var", t("IPC, variación mensual", "CPI, monthly change"), change="", note="INE", signed=True),
        _row_level(d, f, "cpi_core_sv_yoy", t("IPC sin volátiles, variación en 12 meses", "CPI excluding volatile items, 12-month change"),
                   change="month", note=t("empalme BCCh", "BCCh splice")),
        _row_growth(d, f, "cpi_sae", t("IPC sin alimentos ni energía (SAE), variación en 12 meses",
                                       "CPI excluding food and energy (SAE), 12-month change"), note=inei, signed=False),
        _row_level(d, f, "eee_infl_11m", t("Inflación esperada a 11 meses (EEE)", "Expected inflation, 11 months ahead (EEE)"), change="month"),
        _row_level(d, f, "eee_infl_23m", t("Inflación esperada a 23 meses (EEE)", "Expected inflation, 23 months ahead (EEE)"), change="month"),
        _row_level(d, f, "eof_cpi", t("IPC esperado por operadores para el mes de la encuesta (EOF)",
                                      "Traders' expected CPI change for the survey month (EOF)"),
                   change="", signed=True, note=t("cada encuesta pregunta por su propio mes", "each survey asks about its own month")),
    ]
    from chilelatido.site.sections import cpi_trend

    trend = cpi_trend(d)
    if trend is not None and len(trend) > 1:
        when, now, before = trend.index[-1], trend["trimmed_mean"].iloc[-1], trend["trimmed_mean"].iloc[-2]
        rows.insert(2, Row(t("Tendencia del IPC: media recortada, 12 meses", "CPI trend: trimmed mean, 12 months"),
                           f.pct(now), f.period(when, "MONTHLY"),
                           f"{f.pp(now - before)} {f.since(f.short_period(trend.index[-2], 'MONTHLY'))}",
                           t("Latido, con los productos del IPC", "Latido, from the CPI's products"),
                           d.released(f, "cpi_yoy", when)))
    rows.append(_row_growth(d, f, "ppi_total", t("Precios de productor, IPP de Industrias, variación en 12 meses",
                                                 "Producer prices, industries PPI, 12-month change"), note="INE"))
    comp = breakeven_2y(d)
    if comp is not None:
        when, value = last(comp)
        rows.append(Row(t("Compensación inflacionaria a 2 años (swaps)", "2-year inflation compensation (swaps)"),
                        f.pct(value, 2), f.day(when),
                        f"{f.bp((value - metrics.value_days_ago(comp, 30)) * 100)} {t('en un mes', 'in a month')}",
                        t("swap en pesos menos swap en UF. Incluye premios y el rezago de la UF",
                          "peso minus UF swap. It includes premia and the UF lag"),
                        t("a diario", "daily")))
    return rows


def breakeven_2y(d: Data) -> pd.Series | None:
    if d("spc_2y") is None or d("spc_2y_uf") is None:
        return None
    both = pd.concat([d("spc_2y"), d("spc_2y_uf")], axis=1, join="inner").dropna()
    return (both.iloc[:, 0] - both.iloc[:, 1]) if not both.empty else None


def market_rows(d: Data, f: F) -> list[Row]:
    t = f.t
    return [
        _row_level(d, f, "tpm", t("Tasa de política monetaria (TPM)", "Policy rate (TPM)"), 2, change="year"),
        _row_level(d, f, "eof_tpm_12m", t("TPM esperada en 12 meses (EOF)", "Traders' expected TPM in 12 months (EOF)"), 2, change="survey"),
        _row_level(d, f, "spc_360d", t("Tasa swap a 360 días (SPC)", "Swap rate, 360 days (SPC)"), 2, change="month"),
        _row_level(d, f, "spc_2y", t("Tasa swap a 2 años (SPC)", "Swap rate, 2 years (SPC)"), 2, change="month"),
        _row_level(d, f, "bcp_2y", t("Tasa a 2 años (BCP/BTP)", "2-year yield (BCP/BTP)"), 2, change="month"),
        _row_level(d, f, "bcp_10y", t("Tasa a 10 años (BCP/BTP)", "10-year yield (BCP/BTP)"), 2, change="month"),
        _row_level(d, f, "bcu_10y", t("Tasa real a 10 años en UF (BCU/BTU)", "10-year real yield in UF (BCU/BTU)"), 2, change="month", note="real"),
        _row_level(d, f, "usd_observed", t("Dólar, pesos por US$", "Dollar, pesos per US$"), 2, unit="", change="month"),
        _row_level(d, f, "tcm", t("Tipo de cambio multilateral (TCM)", "Multilateral exchange rate (TCM)"), 2, unit="", change="month"),
        copper_row(d, f),
        ipsa_row(d, f),
    ]


def copper_row(d: Data, f: F) -> Row:
    """Copper's latest LME cash price (Cochilco, or the Banco Central's reference price before Cochilco's history) and
    its change over 30 days."""
    t = f.t
    name = t("Cobre, US$ por libra", "Copper, US$ per pound")
    cu = d.copper()
    if cu is None:
        return Row(name, DASH, DASH, DASH, "", DASH)
    when, value = last(cu)
    moved = f.pct((value / metrics.value_days_ago(cu, 30) - 1) * 100, 1, signed=True)
    note = t("BML, contado (Cochilco)", "LME, cash (Cochilco)") if d.copper_from_cochilco() is not None else ""
    return Row(name, f.num(value, 3), f.day(when), f"{moved} {t('en un mes', 'in a month')}", note,
               t("a diario", "daily"))


def ipsa_row(d: Data, f: F) -> Row:
    """The IPSA's latest daily close (the Santiago exchange's bulletin), the CMF estimate, or, without either, the Banco
    Central's monthly average."""
    t = f.t
    daily = d.ipsa_daily()
    if daily is None:
        return _row_level(d, f, "ipsa", t("Índice IPSA, promedio mensual", "IPSA stock index, monthly average"), 0, unit="",
                          change="year", note=t("Banco Central", "Banco Central"))
    when, value = last(daily)
    change = (value / metrics.value_days_ago(daily, 365) - 1) * 100
    if d.ipsa_source() == "cmf":
        name = t("Índice IPSA, estimación diaria", "IPSA stock index, daily estimate")
        note = t("fondo indexado (CMF) ajustado al promedio mensual del Banco Central",
                 "index fund (CMF) scaled to the Banco Central's monthly average")
    else:
        name = t("Índice IPSA, cierre", "IPSA stock index, close")
        note = t("cierre oficial del boletín diario de la Bolsa de Santiago",
                 "official close in the Santiago exchange's daily bulletin")
    return Row(name, f.num(value, 0), f.day(when), f"{f.pct(change, 1, signed=True)} {t('en un año', 'in a year')}",
               note, d.released(f, "ipsa_daily", when))


def tables(d: Data, f: F) -> list[Table]:
    return [
        Table(f.t("Actividad", "Activity"), activity_rows(d, f)),
        Table(f.t("Mercado laboral", "Labor"), labor_rows(d, f)),
        Table(f.t("Precios y expectativas", "Prices and expectations"), price_rows(d, f)),
        Table(f.t("Política monetaria y mercados", "Policy and markets"), market_rows(d, f)),
    ] + external_and_fiscal_table(d, f)


def external_and_fiscal_table(d: Data, f: F) -> list[Table]:
    """A short table with the headline rows of the Comercio and Fiscal pages."""
    from chilelatido.site.fiscal import fiscal_rows
    from chilelatido.site.trade import trade_rows

    trade = [r for r in trade_rows(d, f) if r.label.startswith(("Exportaciones de bienes", "Goods exports",
                                                                "Exportaciones de cobre", "Copper exports",
                                                                "Cuenta corriente", "Current account"))]
    rows = trade + fiscal_rows(d, f)[:1]
    return [Table(f.t("Comercio y cuentas fiscales", "Trade and public finances"), rows)] if rows else []


# ---------------------------------------------------------------- calendar

@dataclass
class Upcoming:
    day: str
    time: str
    release: str
    source: str
    url: str
    category: str = ""
    key: bool = True
    date: str = ""
    page: str = ""  # the page of this site whose numbers the release updates
    expect: str = ""  # the Banco Central's survey median for it, when a survey asks (survey_expectation)


# Which page each release pattern (chilelatido.releases.RULES) updates, so calendar entries can link to it.
RELEASE_PAGES = {
    "imacec": "actividad", "cuentas nacionales trimestrales": "actividad", "ventas diarias del comercio minorista": "actividad",
    "indice de precios de vivienda": "actividad", "precios al consumidor": "inflacion", "precios de productor": "inflacion",
    "encuesta de expectativas economicas": "inflacion", "empleo nacional": "empleo", "remuneraciones": "empleo",
    "avisos laborales de internet": "empleo", "operadores financieros": "mercados",
    "estadisticas monetarias y financieras": "mercados", "encuesta de credito bancario": "mercados",
    "comercio exterior semanal": "comercio", "comercio exterior -": "comercio", "balanza de pagos": "comercio",
    "cuenta financiera y deuda externa": "comercio",
    "pib regional trimestral": "actividad", "cuentas nacionales por sector institucional": "actividad",
    "compraventas por actividad economica": "actividad", "permisos de edificacion autorizada": "actividad",
    "actividad del comercio": "actividad", "encuesta mensual de alojamiento turistico": "actividad",
    "produccion industrial": "actividad", "reunion de politica monetaria": "mercados",
}


def release_page(release: str) -> str:
    """The page a release updates, or ""."""
    name = _fold(release)
    return next((page for pattern, page in RELEASE_PAGES.items() if pattern in name), "")


@dataclass
class Recent:
    day: str
    label: str
    value: str
    period: str
    page: str
    date: str = ""
    expect: str = ""  # the survey median for the same figure, when a Banco Central survey asked (recent_expectation)


def recent_expectation(d: Data, f: F, label: str) -> str:
    """For the IMACEC's 12-month change and the CPI's monthly change, what the survey that asked about the latest
    figure expected (chilelatido.surprises), or "" when that survey is missing."""
    t = f.t
    if label == t("Imacec, variación en 12 meses", "IMACEC, 12-month change"):
        table, series, survey = imacec_surprise_table(d), d("imacec"), "EEE"
    elif label == t("IPC, variación mensual", "CPI, monthly change"):
        table, series, survey = cpi_surprise_table(d), d("cpi_var"), "EOF"
    else:
        return ""
    if table is None or table.empty or series is None or series.dropna().empty:
        return ""
    latest = series.dropna().index[-1]
    if table.index[-1].to_period("M") != latest.to_period("M"):
        return ""  # the survey for the latest figure is missing
    expected = f.pct(float(table["expected"].iloc[-1]), 1, signed=True)
    return t(f"esperado {expected} ({survey})", f"expected {expected} ({survey})")


def recent_releases(d: Data, f: F, today, days: int = 21, limit: int = 8) -> list[Recent]:
    """Figures released in the last ``days`` days, newest first, from the rows of the latest-readings tables
    (their "Publicado" dates). Daily market series are left out."""
    from chilelatido.site.fiscal import fiscal_rows
    from chilelatido.site.labor_panels import underutilization_row
    from chilelatido.site.trade import trade_rows

    groups = [("actividad", activity_rows(d, f)), ("empleo", labor_rows(d, f) + [underutilization_row(d, f)]),
              ("inflacion", price_rows(d, f)), ("comercio", trade_rows(d, f)), ("fiscal", fiscal_rows(d, f))]
    start, end = pd.Timestamp(today) - pd.Timedelta(days=days), pd.Timestamp(today)
    seen, picked = set(), []
    for page, rows in groups:
        for row in rows:
            day = getattr(row.released, "date", None) if row is not None else None
            if day is None or row.label in seen or not (start <= pd.Timestamp(day) <= end):
                continue
            seen.add(row.label)
            picked.append((pd.Timestamp(day), page, row))
    picked.sort(key=lambda x: x[0], reverse=True)  # stable: within a day, pages and table order stay
    per_group: dict = {}
    kept = []
    for when, page, row in picked:
        n = per_group.get((when, page), 0)
        if n < 2:  # at most two figures per page and day, so one release does not fill the list
            per_group[(when, page)] = n + 1
            kept.append((when, page, row))
    out = []
    for when, page, row in kept[:limit]:
        weekday, month = f.lang.days[when.weekday()], f.lang.months[when.month - 1]
        label = f"{weekday} {when.day} {month}" if f.es else f"{weekday} {month} {when.day}"
        out.append(Recent(label, row.label, row.value, row.period, page, when.strftime("%Y-%m-%d"),
                          recent_expectation(d, f, row.label)))
    return out


# The releases that update numbers on this site: the calendar patterns of the series it uses
# (chilelatido.releases.RULES), so the home page's list and the calendar's marks agree.
def site_release_patterns() -> set[str]:
    from chilelatido.releases import RULES

    return {rule.pattern for rule in RULES.values()}


def is_key(release: str) -> bool:
    """Whether a release updates numbers on this site (the same test as the release-day pull's)."""
    from chilelatido.releases import updates_site

    return updates_site(release)


def survey_expectation(d: Data | None, release: str, f: F) -> str:
    """What the Banco Central's surveys expect for a release, or "": the IMACEC's 12-month change from the economists'
    survey (EEE) of the month after the reference month, which asks about it, and the CPI's monthly change from the
    last financial traders' survey (EOF) taken in the reference month, which asks about the month it is taken in (as in
    chilelatido.surprises)."""
    from chilelatido.calendar import MONTHS

    if d is None:
        return ""
    name = _fold(release)
    found = re.search(r"(" + "|".join(MONTHS) + r")\s+(\d{4})", name)
    if not found:
        return ""
    month = pd.Timestamp(int(found.group(2)), MONTHS.index(found.group(1)) + 1, 1)
    t = f.t
    if name.startswith("imacec"):
        eee, nonmining = d("eee_imacec"), d("eee_imacec_nonmining")
        survey = month + pd.DateOffset(months=1)
        value = eee.get(survey, float("nan")) if eee is not None else float("nan")
        if not _ok(value):
            return ""
        other = nonmining.get(survey, float("nan")) if nonmining is not None else float("nan")
        extra_es = f", no minero {f.pct(other, 1, signed=True)}" if _ok(other) else ""
        extra_en = f", non-mining {f.pct(other, 1, signed=True)}" if _ok(other) else ""
        survey_es, survey_en = f.lang.months[survey.month - 1], f.lang.months[survey.month - 1]
        return t(f"EEE de {survey_es}: {f.pct(value, 1, signed=True)} en 12 meses{extra_es}",
                 f"{survey_en} EEE: {f.pct(value, 1, signed=True)} over 12 months{extra_en}")
    if "precios al consumidor" in name:
        eof = d("eof_cpi")
        if eof is None:
            return ""
        rounds = eof.dropna()
        rounds = rounds[(rounds.index >= month) & (rounds.index < month + pd.DateOffset(months=1))]
        if rounds.empty:
            return ""
        day = rounds.index[-1]
        when = f"{day.day} {f.lang.months[day.month - 1]}" if f.es else f"{f.lang.months[day.month - 1]} {day.day}"
        return t(f"EOF del {when}: {f.pct(float(rounds.iloc[-1]), 1, signed=True)} en el mes",
                 f"{when} EOF: {f.pct(float(rounds.iloc[-1]), 1, signed=True)} in the month")
    return ""


def upcoming(calendar_path: str | Path, today, f: F | None = None, days: int = 14, limit: int | None = 10,
             key_only: bool = True, d: Data | None = None) -> list[Upcoming]:
    """Releases in the next ``days`` days from the release calendar. Release names stay in Spanish. With the data,
    releases the Banco Central's surveys ask about carry the survey median (survey_expectation)."""
    f = f or F(EN)
    cal = read_calendar(calendar_path)
    if cal.empty:
        return []
    start, end = pd.Timestamp(today), pd.Timestamp(today) + pd.Timedelta(days=days)
    when = pd.to_datetime(cal["date"], errors="coerce")
    picked = cal[(when >= start) & (when <= end)]
    if key_only:
        picked = picked[picked["release"].map(is_key)]
    if limit is not None:
        picked = picked.head(limit)
    out = []
    data = d
    for _, row in picked.iterrows():
        when = pd.Timestamp(row["date"])
        weekday, month = f.lang.days[when.weekday()], f.lang.months[when.month - 1]
        label = f"{weekday} {when.day} {month}" if f.es else f"{weekday} {month} {when.day}"
        key = is_key(row["release"])
        out.append(Upcoming(label, row["time"], row["release"], row["source"], row["url"], row.get("category", ""),
                            key, when.strftime("%Y-%m-%d"), release_page(row["release"]) if key else "",
                            survey_expectation(data, row["release"], f)))
    return out
