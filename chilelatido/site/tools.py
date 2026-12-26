"""Interactive tools: the CPI, UF and UTM calculators (Inflación, section `calculadora`).

A Tool sits in a panel's charts as a country picker does: the macro "tool" draws its form in each language version,
its numbers go once per page into #tool-data, and site/static/tools.js does the arithmetic in the browser as the
reader types. `compute` here is the same arithmetic and wording: it writes the result for the default inputs into the
page, which is what readers without scripts see, and tests/test_tools.py runs tools.js with node to check that both
give the same text for the same inputs.

- CPI: over one month and over 12 months, the change INE published (`cpi_var_hist`, `cpi_yoy`). Over other spans, the
  ratio of INE's index in the two months rounded to one decimal: the 2023-base spliced series from December 2009 and
  INE's index from 1928 (December 2008 = 100) before it, joined in December 2009. The spliced index has two decimals,
  so its ratios miss INE's published 12-month change by 0.1 in 9 of 191 months since 2011: hence the published
  figures where there are some. The amount is updated by the change (divided by it going back). From October 1975: the
  peso replaced the escudo at the end of September 1975.
- UF: the Banco Central's daily value since August 1977, up to the 9th of next month (published ahead).
- UTM: the monthly value since 1990 (Servicio de Impuestos Internos, through the Banco Central).

Rounding: halves round up, as JavaScript's Math.round does, so both sides give the same digits.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field

import pandas as pd
from markupsafe import Markup, escape

from chilelatido.site.data import Data
from chilelatido.site.fmt import MONTHS_FULL, F
from chilelatido.site.home import Panel
from chilelatido.site.sections import Section

CPI_FROM = pd.Timestamp("1975-10-01")  # the peso replaced the escudo at the end of September 1975
SPLICE = pd.Timestamp("2009-12-01")  # where INE's 2023-base spliced index starts and its index from 1928 ends
KEY = "converter"
MINUS = "\u2212"


@dataclass
class Tool:
    """A form the reader fills in: a calculator's numbers, this language's words and its result for the defaults."""

    kind: str  # "cpi", "uf" or "utm"
    key: str  # where its numbers sit in the page's #tool-data
    data: dict  # the numbers, stored once per page for both languages
    text: dict  # this language's words, for the template and the script
    result: Markup  # the result for the default inputs, which readers without scripts see
    detail: Markup  # a second line under it
    defaults: dict  # the default inputs
    choices: dict = field(default_factory=dict)  # lists for the form's selects: years
    heading: str = ""  # a small head over the form, when a panel holds two tools
    is_tool = True
    is_picker = False
    is_switch = False
    id: str = ""

    @property
    def text_json(self) -> str:
        return json.dumps(self.text, ensure_ascii=False, separators=(",", ":"))


# ---------------------------------------------------------------- data


def cpi_index(d: Data) -> pd.Series | None:
    """INE's CPI index by month from October 1975, on the 2023 base: the spliced index from December 2009 and the
    older index scaled to meet it there."""
    new, old = d("cpi_index"), d("cpi_index_hist")
    if new is None or old is None or SPLICE not in new.index or SPLICE not in old.index:
        return None
    scale = float(new[SPLICE]) / float(old[SPLICE])
    joined = pd.concat([old[old.index < SPLICE] * scale, new[new.index >= SPLICE]]).sort_index()
    joined = joined[joined.index >= CPI_FROM].dropna()
    months = pd.date_range(joined.index[0], joined.index[-1], freq="MS")
    if len(months) != len(joined):  # a missing month would shift every later one in the script's list
        return None
    return joined


def significant(value: float, digits: int = 9) -> float:
    return float(f"{value:.{digits}g}")


def converter_data(d: Data) -> dict | None:
    """The numbers the three calculators use: the CPI by month, the UF by day (in cents, as differences from the day
    before) and the UTM by month."""
    cpi, uf, utm = cpi_index(d), d("uf"), d("utm")
    if cpi is None or uf is None or utm is None:
        return None
    official = {}
    for name, key in (("m", "cpi_var_hist"), ("y", "cpi_yoy")):
        series = d(key)
        aligned = series.reindex(cpi.index) if series is not None else pd.Series(index=cpi.index, dtype=float)
        official[name] = [None if pd.isna(v) else round(float(v), 1) for v in aligned]
    uf = uf.dropna().sort_index()
    if len(pd.date_range(uf.index[0], uf.index[-1], freq="D")) != len(uf):
        return None
    cents = [int(round(v * 100)) for v in uf]
    utm = utm.dropna().sort_index()
    if len(pd.date_range(utm.index[0], utm.index[-1], freq="MS")) != len(utm):
        return None
    return {
        "cpi": {"start": cpi.index[0].strftime("%Y-%m"), "v": [significant(v) for v in cpi], **official},
        "uf": {"start": uf.index[0].strftime("%Y-%m-%d"),
               "c": [cents[0]] + [b - a for a, b in zip(cents, cents[1:])]},
        "utm": {"start": utm.index[0].strftime("%Y-%m"), "v": [round(float(v), 2) for v in utm]},
    }


# ---------------------------------------------------------------- arithmetic and wording (tools.js does the same)


def round_half_up(value: float, decimals: int) -> float:
    scale = 10 ** decimals
    out = math.floor(abs(value) * scale + 0.5) / scale
    return -out if value < 0 else out


def num(value: float, decimals: int, lang: str) -> str:
    rounded = round_half_up(value, decimals)
    whole, _, frac = f"{abs(rounded):.{decimals}f}".partition(".")
    whole = re.sub(r"\B(?=(\d{3})+(?!\d))", "." if lang == "es" else ",", whole)
    out = whole + ((("," if lang == "es" else ".") + frac) if frac else "")
    if re.fullmatch(r"[0.,]+", out):
        return out
    return (MINUS if rounded < 0 else "") + out


def money(value: float, decimals: int, lang: str) -> str:
    return "$" + num(value, decimals, lang)


def decimals_of(value: float) -> int:
    return 0 if abs(value - round(value)) < 1e-9 else 2


def units(value: float, lang: str) -> str:
    """An amount of UF or UTM: whole, or with up to two decimals and no trailing zeros ("2,5")."""
    text = num(value, decimals_of(value), lang)
    if decimals_of(value):
        text = re.sub(r"[.,]$", "", text.rstrip("0"))
    return text


def parse_amount(text, lang: str) -> float:
    s = re.sub(r"[\s\u00a0$]", "", "" if text is None else str(text))
    s = re.sub(r"(UF|UTM)$", "", s, flags=re.I)
    if not s:
        return math.nan
    dec, grp = (",", ".") if lang == "es" else (".", ",")
    if dec in s:
        s = s.replace(grp, "")
        if s.count(dec) > 1:
            return math.nan
        s = s.replace(dec, ".")
    elif grp in s:
        if re.fullmatch(r"\d{1,3}(" + re.escape(grp) + r"\d{3})+", s):
            s = s.replace(grp, "")
        elif s.count(grp) == 1:
            s = s.replace(grp, ".")
        else:
            return math.nan
    if not re.fullmatch(r"\d+(\.\d+)?", s):
        return math.nan
    return float(s)


def month_index(series: dict, year: int, month: int) -> int | None:
    start_year, start_month = (int(x) for x in series["start"].split("-"))
    i = (year - start_year) * 12 + (month - start_month)
    return i if 0 <= i < len(series["v"]) else None


def month_value(series: dict, year: int, month: int) -> float | None:
    i = month_index(series, year, month)
    return None if i is None else series["v"][i]


def cpi_change(cpi: dict, early: tuple[int, int], late: tuple[int, int]) -> float | None:
    """The CPI's change from an earlier month to a later one, %: INE's published figure over one month or 12 months,
    else the ratio of the indices, rounded to one decimal."""
    i, j = month_index(cpi, *early), month_index(cpi, *late)
    if i is None or j is None:
        return None
    official = {1: cpi.get("m"), 12: cpi.get("y")}.get(j - i)
    if official is not None and official[j] is not None:
        return round_half_up(official[j], 1)
    return round_half_up((cpi["v"][j] / cpi["v"][i] - 1) * 100, 1)


def uf_on(data: dict, iso: str) -> float | None:
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", iso or ""):
        return None
    try:
        i = (pd.Timestamp(iso) - pd.Timestamp(data["uf"]["start"])).days
    except ValueError:
        return None
    if not 0 <= i < len(data["uf"]["c"]):
        return None
    return sum(data["uf"]["c"][: i + 1]) / 100


def month_text(text: dict, year: int, month: int) -> str:
    name = text["months"][month - 1]
    return f"{name} de {year}" if text["lang"] == "es" else f"{name} {year}"


def day_text(text: dict, iso: str) -> str:
    year, month, day = (int(x) for x in iso.split("-"))
    name = text["months"][month - 1]
    return f"{day} de {name} de {year}" if text["lang"] == "es" else f"{name} {day}, {year}"


def fill(template: str, values: dict, strong: str = "") -> list[tuple[str, bool]]:
    """The template's {names} filled in, as (text, bold) parts."""
    parts, last = [], 0
    for m in re.finditer(r"\{(\w+)\}", template):
        if m.start() > last:
            parts.append((template[last:m.start()], False))
        value = values.get(m.group(1))
        parts.append((m.group(0) if value is None else str(value), m.group(1) == strong))
        last = m.end()
    if last < len(template):
        parts.append((template[last:], False))
    return parts


def html(parts: list[tuple[str, bool]]) -> Markup:
    return Markup("").join(Markup("<strong>{}</strong>").format(t) if bold else escape(t) for t, bold in parts)


def compute(kind: str, data: dict, text: dict, inputs: dict) -> dict:
    """The result of a calculator for its inputs: {"result": parts, "detail": parts}, as tools.js gives it."""
    lang = text["lang"]
    amount = parse_amount(inputs.get("amount"), lang)
    if not amount > 0:
        return {"result": [(text["amount_error"], False)], "detail": []}
    if kind == "cpi":
        a, b = (inputs["fromYear"], inputs["fromMonth"]), (inputs["toYear"], inputs["toMonth"])
        ia, ib = month_value(data["cpi"], *a), month_value(data["cpi"], *b)
        if ia is None or ib is None:
            return {"result": fill(text["range"], {"first": text["first"], "last": text["last"]}), "detail": []}
        if a == b:
            return {"result": [(text["same"], False)], "detail": []}
        forward = a[0] * 12 + a[1] < b[0] * 12 + b[1]
        early, late = (a, b) if forward else (b, a)
        change = cpi_change(data["cpi"], early, late)
        factor = 1 + change / 100
        result = amount * factor if forward else amount / factor
        values = {"amount": money(amount, decimals_of(amount), lang), "from": month_text(text, *a),
                  "result": money(result, 0, lang), "to": month_text(text, *b)}
        word = "up" if change > 0 else "down" if change < 0 else "flat"
        return {"result": fill(text["result"], values, "result"),
                "detail": fill(text[word], {"earlier": month_text(text, *early), "later": month_text(text, *late),
                                            "change": num(abs(change), 1, lang) + "%"})}
    if kind == "uf":
        day = inputs.get("day") or ""
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
            return {"result": [(text["bad_day"], False)], "detail": []}
        value, slot = uf_on(data, day), "day"
        when = day_text(text, day) if value is not None else None
    else:
        value, slot = month_value(data["utm"], inputs["whenYear"], inputs["whenMonth"]), "when"
        when = month_text(text, inputs["whenYear"], inputs["whenMonth"]) if value is not None else None
    if value is None:
        return {"result": fill(text["range"], {"first": text["first"], "last": text["last"]}), "detail": []}
    values = {slot: when}
    if inputs.get("direction") == "unit":
        values |= {"amount": money(amount, decimals_of(amount), lang), "result": num(amount / value, 2, lang)}
        template = text["result_unit"]
    else:
        values |= {"amount": units(amount, lang), "result": money(amount * value, 0, lang)}
        template = text["result_pesos_one"] if amount == 1 else text["result_pesos"]
    return {"result": fill(template, values, "result"),
            "detail": fill(text["value"], {"value": money(value, 2 if kind == "uf" else 0, lang)})}


# ---------------------------------------------------------------- the three calculators


def common_text(f: F) -> dict:
    t = f.t
    return {
        "lang": "es" if f.es else "en",
        "months": list(MONTHS_FULL["es" if f.es else "en"]),
        "amount_error": t("Escriba un monto mayor que cero.", "Type an amount above zero."),
        "unit_label": t("Convertir", "Convert"),
    }


def made(kind: str, data: dict, text: dict, inputs: dict, defaults: dict, choices: dict | None = None,
         heading: str = "") -> Tool:
    out = compute(kind, data, text, inputs)
    return Tool(kind, KEY, data, text, html(out["result"]), html(out["detail"]), defaults, choices or {}, heading)


def cpi_tool(f: F, data: dict) -> Tool:
    t = f.t
    series = data["cpi"]
    first = pd.Timestamp(series["start"] + "-01")
    last = first + pd.DateOffset(months=len(series["v"]) - 1)
    start = last - pd.DateOffset(months=12)
    text = common_text(f)
    text |= {
        "amount": t("Monto en pesos", "Amount in pesos"),
        "from": t("Desde", "From"),
        "to": t("Hasta", "To"),
        "month": t("mes", "month"),
        "year": t("año", "year"),
        "result": t("{amount} de {from} equivalen a {result} de {to}.", "{amount} in {from} is worth {result} in {to}."),
        "up": t("Entre {earlier} y {later}, el IPC subió {change}.", "From {earlier} to {later}, the CPI rose {change}."),
        "down": t("Entre {earlier} y {later}, el IPC bajó {change}.", "From {earlier} to {later}, the CPI fell {change}."),
        "flat": t("Entre {earlier} y {later}, el IPC no varió.", "From {earlier} to {later}, the CPI was unchanged."),
        "same": t("Elija dos meses distintos.", "Choose two different months."),
        "range": t("El IPC está disponible de {first} a {last}.", "The CPI is available from {first} to {last}."),
    }
    text |= {"first": month_text(text, first.year, first.month), "last": month_text(text, last.year, last.month)}
    inputs = {"amount": num(100_000, 0, text["lang"]), "fromYear": start.year, "fromMonth": start.month,
              "toYear": last.year, "toMonth": last.month}
    return made("cpi", data, text, inputs,
                {"amount": inputs["amount"], "from": (start.year, start.month), "to": (last.year, last.month)},
                {"years": list(range(last.year, first.year - 1, -1))})


def uf_tool(f: F, data: dict, today: pd.Timestamp) -> Tool:
    t = f.t
    first = pd.Timestamp(data["uf"]["start"])
    last = first + pd.Timedelta(days=len(data["uf"]["c"]) - 1)
    day = min(max(pd.Timestamp(today), first), last).strftime("%Y-%m-%d")
    text = common_text(f)
    text |= {
        "amount": t("Monto", "Amount"),
        "day": t("Fecha", "Date"),
        "to_pesos": t("UF a pesos", "UF to pesos"),
        "to_unit": t("Pesos a UF", "Pesos to UF"),
        "result_pesos": t("{amount} UF equivalen a {result} el {day}.", "{amount} UF equal {result} on {day}."),
        "result_pesos_one": t("{amount} UF equivale a {result} el {day}.", "{amount} UF equals {result} on {day}."),
        "result_unit": t("{amount} equivalen a {result} UF el {day}.", "{amount} equal {result} UF on {day}."),
        "value": t("Valor de la UF ese día: {value}.", "The UF's value that day: {value}."),
        "range": t("La UF está disponible del {first} al {last}.", "The UF is available from {first} to {last}."),
        "bad_day": t("Escriba una fecha válida.", "Type a valid date."),
    }
    text |= {"first": day_text(text, first.strftime("%Y-%m-%d")), "last": day_text(text, last.strftime("%Y-%m-%d"))}
    inputs = {"amount": num(10, 0, text["lang"]), "direction": "pesos", "day": day}
    return made("uf", data, text, inputs,
                {"amount": inputs["amount"], "day": day, "direction": "pesos", "min": first.strftime("%Y-%m-%d"),
                 "max": last.strftime("%Y-%m-%d")}, heading=t("Unidad de fomento (UF)", "Unidad de fomento (UF)"))


def utm_tool(f: F, data: dict, today: pd.Timestamp) -> Tool:
    t = f.t
    series = data["utm"]
    first = pd.Timestamp(series["start"] + "-01")
    last = first + pd.DateOffset(months=len(series["v"]) - 1)
    when = min(max(pd.Timestamp(today).replace(day=1), first), last)
    text = common_text(f)
    text |= {
        "amount": t("Monto", "Amount"),
        "month": t("mes", "month"),
        "year": t("año", "year"),
        "when": t("Mes", "Month"),
        "to_pesos": t("UTM a pesos", "UTM to pesos"),
        "to_unit": t("Pesos a UTM", "Pesos to UTM"),
        "result_pesos": t("{amount} UTM equivalen a {result} en {when}.", "{amount} UTM equal {result} in {when}."),
        "result_pesos_one": t("{amount} UTM equivale a {result} en {when}.", "{amount} UTM equals {result} in {when}."),
        "result_unit": t("{amount} equivalen a {result} UTM en {when}.", "{amount} equal {result} UTM in {when}."),
        "value": t("Valor de la UTM ese mes: {value}.", "The UTM's value that month: {value}."),
        "range": t("La UTM está disponible de {first} a {last}.", "The UTM is available from {first} to {last}."),
    }
    text |= {"first": month_text(text, first.year, first.month), "last": month_text(text, last.year, last.month)}
    inputs = {"amount": num(1, 0, text["lang"]), "direction": "pesos", "whenYear": when.year, "whenMonth": when.month}
    return made("utm", data, text, inputs,
                {"amount": inputs["amount"], "when": (when.year, when.month), "direction": "pesos"},
                {"years": list(range(last.year, first.year - 1, -1))},
                heading=t("Unidad tributaria mensual (UTM)", "Unidad tributaria mensual (UTM)"))


def calculator_section(d: Data, f: F) -> Section | None:
    t = f.t
    data = converter_data(d)
    if data is None:
        return None
    today = pd.Timestamp(d.today or f.today or pd.Timestamp.today().date())
    panels = [
        Panel(t("Reajustar por IPC", "Update for inflation"), t(
            "Cuánto vale hoy un monto de otro mes, o cuánto valía antes, según el índice de precios al consumidor del INE. "
            "Con el mismo mes de dos años seguidos, la variación es la inflación en 12 meses que publica el INE.",
            "What an amount from another month is worth today, or was worth then, by INE's consumer price index. With the "
            "same month of two years in a row, the change is the 12-month inflation INE publishes."), [cpi_tool(f, data)],
            t("Para un mes y para 12 meses, la variación es la que publicó el INE. Para otros períodos, es la razón entre los "
              "índices de los dos meses, redondeada a un decimal: la serie empalmada base 2023 desde diciembre de 2009 y el "
              "índice base diciembre 2008 antes, unidos en diciembre de 2009. El monto se reajusta por esa variación. Desde "
              "octubre de 1975, cuando el peso reemplazó al escudo.",
              "Over one month and over 12 months, the change is the one INE published. Over other spans, it is the ratio of "
              "the two months' indices, rounded to one decimal: the 2023-base spliced series from December 2009 and the "
              "December 2008-base index before it, joined in December 2009. The amount is updated by that change. From "
              "October 1975, when the peso replaced the escudo.")),
        Panel(t("UF y UTM", "UF and UTM"), t(
            "La UF de cualquier día desde agosto de 1977 y la UTM de cada mes desde 1990. La UF se reajusta cada día con "
            "la inflación del mes anterior, y el Banco Central publica sus valores hasta el día 9 del mes siguiente. La "
            "UTM, con la que se fijan multas, tramos de impuestos y otros montos legales, cambia cada mes.",
            "The UF on any day since August 1977 and the UTM in any month since 1990. The UF moves each day with the "
            "previous month's inflation, and the Banco Central publishes its values up to the 9th of the following "
            "month. The UTM, used to set fines, tax brackets and other legal amounts, changes each month."),
            [uf_tool(f, data, today), utm_tool(f, data, today)],
            t("Valores diarios de la UF y mensuales de la UTM, del Banco Central (la UTM la fija el Servicio de Impuestos "
              "Internos). Los pesos se redondean al peso y las UF y UTM a dos decimales.",
              "Daily UF and monthly UTM values from the Banco Central (the Servicio de Impuestos Internos sets the UTM). "
              "Pesos are rounded to the peso, UF and UTM to two decimals.")),
    ]
    return Section("calculadora", t("Calculadora de IPC, UF y UTM", "CPI, UF and UTM calculator"), t(
        "Reajuste un monto por inflación entre dos meses y convierta UF y UTM a pesos, con los valores oficiales del INE y "
        "del Banco Central.",
        "Update an amount for inflation between two months and convert UF and UTM to pesos, with the official values of "
        "INE and the Banco Central."), panels)
