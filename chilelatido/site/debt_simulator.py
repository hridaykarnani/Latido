"""Fiscal, Simulador de deuda: central government gross debt over the next ten years under the reader's assumptions,
against the 45% anchor (a Tool, as the calculators in tools.py: the form runs in site/static/tools.js, which redraws
the chart through charts.js's LatidoCharts.update).

Debt at the end of each year, % of GDP: d_t = d_{t-1} / ((1 + g)(1 + pi)) + deficit_t + flows, where g is real GDP
growth, pi the GDP deflator's inflation, deficit_t minus the balance path plus the reader's additional deficit, and flows
what moves debt besides the deficit (the UF indexation of debt, the exchange rate, recognition bonds, contributions to
the sovereign funds).

- Start: the newest public finance report's (IFP) gross debt for the current year.
- Balance path: that report's actual balance for next year, then the fiscal policy decree's structural balance targets
  (registry/fiscal_targets.csv), the last one held after the decree ends.
- Defaults: growth, the EEE's long-run median; inflation, 3% (the Banco Central's target); additional deficit, 0; other
  flows, the average the report's own debt path implies for its years with those defaults, so that the default path
  ends the report's years close to it.
"""

from __future__ import annotations

import re

import pandas as pd

from chilelatido.site.charts import chart
from chilelatido.site.data import Data
from chilelatido.site.fiscal_parts import DEBT_ANCHOR, projected, projections, read_targets, report_title
from chilelatido.site.fmt import F
from chilelatido.site.home import Panel
from chilelatido.site.sections import Section
from chilelatido.site.tools import Tool, html, num, round_half_up

HORIZON = 10  # years simulated after the start
INFLATION = 3.0  # % a year, the Banco Central's target, the default for the GDP deflator
CHART_ID = "chart-debt-sim"
KEY = "debt"
FLOWS_FROM = 2010  # the first year of the past flows quoted in the note


def history(d: Data) -> pd.Series | None:
    """Gross debt at the end of each year (the fourth quarter), % of GDP, by year."""
    gross = d("fiscal_debt_gdp")
    if gross is None:
        return None
    q4 = gross[gross.index.month == 10].dropna()
    return pd.Series(q4.to_numpy(dtype=float), index=q4.index.year) if len(q4) else None


def debt_data(d: Data) -> dict | None:
    """The numbers the simulator needs: the start, the balance path, Dipres's path, the anchor and the defaults."""
    report, rows = projections(d)
    path = projected(rows, "gross_debt")
    if report is None or len(path) < 2:
        return None
    start_year = int(path.index[0])
    actual = projected(rows, "actual", after=start_year)
    targets = read_targets()
    balance = {}
    for year in range(start_year + 1, start_year + HORIZON + 1):
        if year in actual.index:
            balance[year] = float(actual[year])
        elif year in targets.index:
            balance[year] = float(targets.loc[year, "target"])
        elif balance:
            balance[year] = balance[max(balance)]
    if len(balance) < HORIZON:
        return None
    lr = d("eee_gdp_lr")
    growth = float(lr.dropna().iloc[-1]) if lr is not None and len(lr.dropna()) else 2.5
    survey = lr.dropna().index[-1] if lr is not None and len(lr.dropna()) else None
    gamma = (1 + growth / 100) * (1 + INFLATION / 100)
    implied = [float(path[y]) - float(path[y - 1]) / gamma + balance[y] for y in path.index[1:]]
    flows = round_half_up(sum(implied) / len(implied), 1)
    return {"start_year": start_year, "start": float(path.iloc[0]), "years": HORIZON,
            "balance": [balance[y] for y in range(start_year + 1, start_year + HORIZON + 1)],
            "anchor": DEBT_ANCHOR, "dipres": [[int(y), float(v)] for y, v in path.items()],
            "report": report, "survey": survey.strftime("%Y-%m") if survey is not None else "",
            "defaults": {"growth": round_half_up(growth, 1), "inflation": INFLATION, "extra": 0.0, "flows": flows}}


def past_flows(d: Data) -> tuple[int, int, float] | None:
    """The other flows of past years, % of GDP: debt at the end of each year less last year's debt over nominal GDP
    growth and less the year's deficit (Dipres's actual balance), averaged from FLOWS_FROM to the last full year."""
    past = history(d)
    report = d.root.parent / "dipres" / "structural.csv"
    nominal = d("gdp_nominal_q")
    if past is None or nominal is None or not report.exists():
        return None
    balance = pd.read_csv(report).set_index("year")["actual"]
    counts = nominal.groupby(nominal.index.year).count()
    annual = nominal.groupby(nominal.index.year).sum()[counts == 4]
    growth = annual.pct_change()
    flows = [float(past[y]) - float(past[y - 1]) / (1 + float(growth[y])) + float(balance[y])
             for y in past.index if y >= FLOWS_FROM and y - 1 in past.index and y in balance.index and y in growth.index
             and pd.notna(growth[y])]
    years = [y for y in past.index if y >= FLOWS_FROM and y - 1 in past.index and y in balance.index
             and y in growth.index and pd.notna(growth[y])]
    if len(flows) < 5:
        return None
    return int(years[0]), int(years[-1]), sum(flows) / len(flows)


# ---------------------------------------------------------------- arithmetic (tools.js does the same)


def parse_rate(text) -> float | None:
    """A rate as typed: "2,5", "2.5", "-1", "−0,5", "3 %". None when it is not a number. Rates have no thousands, so
    a comma is a decimal mark in either language."""
    s = re.sub(r"[\s\u00a0%]", "", "" if text is None else str(text)).replace("\u2212", "-").replace(",", ".")
    if not re.fullmatch(r"[-+]?\d+(\.\d+)?", s):
        return None
    return float(s)


def simulate(data: dict, growth: float, inflation: float, extra: float, flows: float) -> list[float]:
    gamma = (1 + growth / 100) * (1 + inflation / 100)
    out, debt = [], data["start"]
    for balance in data["balance"]:
        debt = debt / gamma - balance + extra + flows
        out.append(debt)
    return out


def compute_debt(data: dict, text: dict, inputs: dict) -> dict:
    """{"result": parts, "detail": parts, "path": [[year, debt], ...]} for the reader's assumptions."""
    from chilelatido.site.tools import fill

    lang = text["lang"]
    values = {k: parse_rate(inputs.get(k)) for k in ("growth", "inflation", "extra", "flows")}
    if any(v is None for v in values.values()) or not -10 <= values["growth"] <= 15 \
            or not -5 <= values["inflation"] <= 50 or not -10 <= values["extra"] <= 10 or not -10 <= values["flows"] <= 10:
        return {"result": [(text["bad"], False)], "detail": [], "path": []}
    path = simulate(data, values["growth"], values["inflation"], values["extra"], values["flows"])
    first = data["start_year"] + 1
    years = list(range(first, first + len(path)))
    anchor = data["anchor"]
    shown = [round_half_up(v, 1) for v in path]  # the comparisons go by the figures the reader sees
    reach = next((i for i, v in enumerate(shown) if v >= anchor), None)
    peak = max(range(len(path)), key=lambda i: path[i])
    pct = lambda v: num(v, 1, lang) + "%"  # noqa: E731
    vals = {"end": pct(path[-1]), "last": years[-1], "year": years[reach] if reach is not None else "",
            "max": pct(path[peak]), "max_year": years[peak], "anchor": num(anchor, 0, lang) + "%",
            "start": pct(data["start"]), "start_year": data["start_year"]}
    last, start = len(path) - 1, round_half_up(data["start"], 1)
    if start >= anchor:
        template = text["start_above"]
    elif reach is None:
        template = text["below_fall"] if shown[peak] <= start else text["below_end"] if peak == last else text["below_peak"]
    elif reach == last:
        template = text["reach_last_at"] if shown[last] == anchor else text["reach_last_above"]
    else:
        template = text["above_end"] if peak == last else text["above_peak"]
    detail = []
    dipres = {int(y): v for y, v in data["dipres"]}
    compare = max((y for y in years if y in dipres), default=None)
    if compare is not None:
        detail = fill(text["compare"], {"year": compare, "sim": pct(path[years.index(compare)]),
                                        "dipres": pct(dipres[compare]), "report": data["report"]})
    return {"result": fill(template, vals, "end"), "detail": detail,
            "path": [[y, v] for y, v in zip(years, path)]}


# ---------------------------------------------------------------- the section


def debt_text(f: F, data: dict) -> dict:
    t = f.t
    from chilelatido.site.tools import common_text

    return common_text(f) | {
        "growth": t("Crecimiento real del PIB, % al año", "Real GDP growth, % a year"),
        "inflation": t("Inflación del PIB (deflactor), % al año", "GDP inflation (deflator), % a year"),
        "extra": t("Déficit sobre las metas, % del PIB", "Deficit beyond the targets, % of GDP"),
        "flows": t("Otros flujos que crean deuda, % del PIB al año", "Other debt-creating flows, % of GDP a year"),
        "below_end": t("Con estos supuestos, la deuda bruta llega a {end} del PIB en {last}, sin superar el ancla de "
                       "{anchor}.",
                       "With these assumptions, gross debt reaches {end} of GDP in {last}, without going above the "
                       "{anchor} anchor."),
        "below_peak": t("Con estos supuestos, la deuda bruta llega a un máximo de {max} del PIB en {max_year}, sin "
                        "superar el ancla de {anchor}, y a {end} en {last}.",
                        "With these assumptions, gross debt peaks at {max} of GDP in {max_year}, without going above the "
                        "{anchor} anchor, and is {end} in {last}."),
        "below_fall": t("Con estos supuestos, la deuda bruta baja de {start} del PIB a fines de {start_year} a {end} en "
                        "{last}.",
                        "With these assumptions, gross debt falls from {start} of GDP at the end of {start_year} to {end} "
                        "in {last}."),
        "start_above": t("Con estos supuestos, la deuda bruta, que parte de {start} del PIB, sobre el ancla de {anchor}, "
                         "llega a {end} en {last}.",
                         "With these assumptions, gross debt, which starts at {start} of GDP, above the {anchor} anchor, "
                         "is {end} in {last}."),
        "reach_last_at": t("Con estos supuestos, la deuda bruta llega a {end} del PIB en {last}, justo en el ancla.",
                           "With these assumptions, gross debt reaches {end} of GDP in {last}, right at the anchor."),
        "reach_last_above": t("Con estos supuestos, la deuda bruta llega a {end} del PIB en {last}, sobre el ancla de "
                              "{anchor}.",
                              "With these assumptions, gross debt reaches {end} of GDP in {last}, above the {anchor} "
                              "anchor."),
        "above_end": t("Con estos supuestos, la deuda bruta alcanza el ancla de {anchor} del PIB en {year} y llega a {end} "
                       "en {last}.",
                       "With these assumptions, gross debt reaches the {anchor} of GDP anchor in {year} and is {end} in "
                       "{last}."),
        "above_peak": t("Con estos supuestos, la deuda bruta alcanza el ancla de {anchor} del PIB en {year}, llega a un "
                        "máximo de {max} en {max_year} y a {end} en {last}.",
                        "With these assumptions, gross debt reaches the {anchor} of GDP anchor in {year}, peaks at {max} "
                        "in {max_year} and is {end} in {last}."),
        "compare": t("En {year}, la simulación da {sim} y Dipres proyecta {dipres} ({report}).",
                     "In {year}, the simulation gives {sim} and Dipres projects {dipres} ({report})."),
        "bad": t("Revise los supuestos: crecimiento entre −10 y 15, inflación entre −5 y 50, déficit adicional y otros "
                 "flujos entre −10 y 10.",
                 "Check the assumptions: growth between −10 and 15, inflation between −5 and 50, additional deficit and "
                 "other flows between −10 and 10."),
        "sim_name": t("Simulación", "Simulation"),
        "less": t("Bajar 0,1", "Down 0.1"),
        "more": t("Subir 0,1", "Up 0.1"),
        "chart": CHART_ID,
    }


def debt_section(d: Data, f: F) -> Section | None:
    t = f.t
    data = debt_data(d)
    past = history(d)
    if data is None or past is None:
        return None
    text = debt_text(f, data)
    defaults = data["defaults"]
    lang = text["lang"]
    inputs = {k: num(v, 1, lang) for k, v in defaults.items()}
    out = compute_debt(data, text, inputs)
    tool = Tool("debt", KEY, data, text, html(out["result"]), html(out["detail"]), inputs)
    years = lambda pairs: pd.Series([v for _, v in pairs], index=pd.to_datetime([f"{y}-01-01" for y, _ in pairs]))  # noqa: E731
    start = [[data["start_year"], data["start"]]]
    lines = [
        (t("Deuda bruta, cierre de año", "Gross debt, end of year"), pd.Series(past.to_numpy(), index=pd.to_datetime(
            [f"{y}-01-01" for y in past.index])), 1),
        (text["sim_name"], years(start + out["path"]), 2),
        (t(f"Proyección de Dipres ({data['report']})", f"Dipres's projection ({data['report']})"), years(data["dipres"]),
         3, "points"),
    ]
    # Ten years of history beside the ten simulated, so the path's slope shows.
    opens = f"{max(int(past.index[0]), data['start_year'] - HORIZON)}-01-01"
    figure = chart(f, CHART_ID, t("Deuda bruta del Gobierno Central, % del PIB", "Central government gross debt, % of GDP"),
                   lines, since=opens, start=opens, decimals=1,
                   xfmt="year", frequency="ANNUAL", rows=40, fmt=lambda v: f.pct(v, 1),
                   refs=[{"name": t("Ancla (45%)", "Anchor (45%)"), "value": DEBT_ANCHOR,
                          "label": t("Ancla, 45%", "Anchor, 45%")}])
    survey = pd.Timestamp(data["survey"] + "-01") if data["survey"] else None
    title = report_title(f, data["report"])
    past_es = past_en = ""
    flows_past = past_flows(d)
    if flows_past is not None:
        first_past, last_past, mean = flows_past
        past_es = (f" Entre {first_past} y {last_past} promediaron {f.pct(mean, 1)} del PIB al año, con años negativos "
                   f"cuando el fisco usó sus fondos en vez de deuda.")
        past_en = (f" From {first_past} to {last_past} they averaged {f.pct(mean, 1)} of GDP a year, with negative years "
                   f"when the treasury drew on its funds instead of debt.")
    balance = data["balance"]
    first = data["start_year"] + 1
    reading = t(
        f"La deuda bruta del Gobierno Central de los próximos diez años según cuatro supuestos que usted puede cambiar. "
        f"Parte de lo que proyecta {title} para el cierre de {data['start_year']} ({f.pct(data['start'], 1)} del PIB) y "
        f"supone que el fisco cumple sus metas de balance ({f.pct(balance[0], 1, signed=True)} en {first} a "
        f"{f.pct(balance[3], 1, signed=True)} en {first + 3} y desde entonces).",
        f"Central government gross debt over the next ten years under four assumptions you can change. It starts from "
        f"what {title} projects for the end of {data['start_year']} ({f.pct(data['start'], 1)} of GDP) and assumes the "
        f"treasury meets its balance targets ({f.pct(balance[0], 1, signed=True)} in {first} to "
        f"{f.pct(balance[3], 1, signed=True)} in {first + 3} and after).")
    note = t(
        f"Cada año, la deuda del año anterior se divide por el crecimiento del PIB nominal y se le suman el déficit y los "
        f"otros flujos. Balance: el efectivo que proyecta Dipres para {first} y las metas de balance estructural del "
        f"Decreto de Política Fiscal para los años siguientes, como si el ciclo se cerrara, la última meta mantenida "
        f"después. Crecimiento: la mediana de largo plazo de la Encuesta de Expectativas Económicas"
        + (f" ({f.period(survey, 'MONTHLY')})" if survey is not None else "") + ". Inflación: la meta del Banco Central. "
        f"Otros flujos: lo que mueve la deuda además del déficit, como el reajuste de la deuda en UF, el tipo de cambio, "
        f"los bonos de reconocimiento y los aportes a los fondos soberanos. Por defecto, el promedio que implica la "
        f"proyección de Dipres hasta {int(data['dipres'][-1][0])} con estos supuestos." + past_es + " Déficit sobre las "
        f"metas: puntos del PIB de déficit adicional cada año (negativo si el balance es mejor que las metas). Los niveles "
        f"son de "
        f"cierre de año: la deuda trimestral suele bajar en el cuarto trimestre.",
        f"Each year, the previous year's debt is divided by nominal GDP growth and the deficit and other flows are added. "
        f"Balance: the actual balance Dipres projects for {first} and the fiscal policy decree's structural balance "
        f"targets for the years after, as if the cycle closed, the last target held after. Growth: the long-run median of "
        f"the economists' survey (EEE"
        + (f", {f.period(survey, 'MONTHLY')}" if survey is not None else "") + "). Inflation: the Banco Central's target. "
        f"Other flows: what moves debt besides the deficit, such as the UF indexation of debt, the exchange rate, "
        f"recognition bonds and contributions to the sovereign funds. By default, the average Dipres's projection through "
        f"{int(data['dipres'][-1][0])} implies with these assumptions." + past_en + " Deficit beyond the targets: points "
        f"of GDP of additional deficit each year (negative if the balance beats the targets). Levels are at the end of "
        f"each year: "
        f"quarterly debt tends to fall in the fourth quarter.")
    return Section("simulador", t("Simulador de deuda", "Debt simulator"), t(
        "Hacia dónde va la deuda pública con distintos supuestos de crecimiento, inflación y déficit, frente al ancla de "
        "45% del PIB.",
        "Where public debt goes under different assumptions for growth, inflation and deficits, against the 45% of GDP "
        "anchor."), [Panel(t("La deuda en diez años", "Debt in ten years"), reading, [tool, figure], note)])
