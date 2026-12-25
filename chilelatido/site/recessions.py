"""Actividad, Recesiones anteriores: the latest fall in GDP beside the three deepest recessions since 1996.

Chile has no official dating of its business cycles, so the episodes follow a stated rule on the Banco
Central's seasonally adjusted real GDP: a recession is two or more quarters in a row of falling GDP, and its peak is the
quarter before the first fall. Since 1996 the rule finds 1998, 2008-2009, 2016-2017, 2019 and 2022. The comparison
keeps the three whose fall from the peak reached 2% (1998-1999, 2008-2009 and 2019-2020, when the second quarter of
2020 fell 12.5% after a small rise in the first); 2016-2017 and 2022 fell less than 1%. The latest episode starts at the
highest GDP of the last two years, when today's GDP is below it, whether or not it meets the rule.

Each series is measured from its value at the peak quarter: national accounts, real stock prices and real bank credit
as an index (peak = 100), the unemployment rate as the change in points, employment and real wages as their 12-month
changes. Monthly series are averaged by quarter. INE's historical unemployment series is seasonally adjusted here by
the house STL (chilelatido.seasonal.adjust_rate); its historical employment and wage series are 12-month changes.
The comparison describes paths; it does not forecast the current one.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from chilelatido.site.charts import Switch, event_chart
from chilelatido.site.data import Data
from chilelatido.site.fmt import DASH, F
from chilelatido.site.home import Panel
from chilelatido.site.sections import Grid, Section

DEEP = 2.0  # %: the fall from peak to trough that makes a past episode a recession worth comparing
BEFORE, AFTER = 4, 12  # quarters shown before and after each peak
RECENT = 8  # the current episode starts at the highest GDP of the last RECENT quarters


@dataclass
class Episode:
    peak: pd.Timestamp  # the quarter (its first month)
    trough: pd.Timestamp
    depth: float  # %, trough against peak
    current: bool = False


def falls(gdp: pd.Series) -> list[Episode]:
    """Every run of two or more quarterly falls in GDP: its peak (the quarter before), trough and depth."""
    g = gdp.dropna().sort_index()
    down = (g.diff() < 0).to_list()
    out, i = [], 1
    while i < len(g):
        if down[i]:
            j = i
            while j + 1 < len(g) and down[j + 1]:
                j += 1
            if j > i:
                peak, run = g.index[i - 1], g.iloc[i:j + 1]
                trough = run.idxmin()
                out.append(Episode(peak, trough, (float(g[trough]) / float(g[peak]) - 1) * 100))
            i = j + 1
        else:
            i += 1
    return out


def episodes(d: Data) -> list[Episode]:
    """The deep past recessions and, when GDP is below its recent high, the current episode."""
    gdp = d("gdp_sa")
    if gdp is None or len(gdp.dropna()) < 3 * RECENT:
        return []
    g = gdp.dropna().sort_index()
    found = [e for e in falls(g) if e.depth <= -DEEP]
    recent = g.iloc[-RECENT:]
    peak = recent.idxmax()
    if peak != g.index[-1] and all(abs((peak - e.peak).days) > 366 for e in found):
        found.append(Episode(peak, g.index[-1], (float(g.iloc[-1]) / float(g[peak]) - 1) * 100, current=True))
    # A deep episode whose GDP fell again after a brief rise (2019, then 2020) is one recession: its trough is the
    # lowest GDP within AFTER quarters.
    for e in found:
        if not e.current:
            window = g[(g.index > e.peak) & (g.index <= e.peak + pd.DateOffset(months=3 * AFTER))]
            e.trough = window.idxmin()
            e.depth = (float(g[e.trough]) / float(g[e.peak]) - 1) * 100
    return found


def label(f: F, e: Episode) -> str:
    if e.current:
        return f.t(f"Actual (máximo en {f.period(e.peak, 'QUARTERLY')})", f"Current (peak in {f.period(e.peak, 'QUARTERLY')})")
    return f"{e.peak.year}–{e.peak.year + 1}"  # 1998–1999, 2008–2009, 2019–2020: the peak's year and the next


def quarterly(s: pd.Series | None) -> pd.Series | None:
    """Monthly values averaged by calendar quarter (dated by its first month); quarterly series pass through."""
    if s is None or s.dropna().empty:
        return None
    s = s.dropna().sort_index()
    if len(s) > 1 and (s.index[1] - s.index[0]).days < 80:
        q = s.groupby(s.index.to_period("Q")).agg(["mean", "count"])
        q = q[q["count"] == 3]["mean"]
        q.index = q.index.to_timestamp()
        return q
    return s


def cpi_level(d: Data) -> pd.Series | None:
    """The CPI as a level, chained from its monthly changes since 1928 (cpi_var_hist)."""
    v = d("cpi_var_hist")
    if v is None:
        return None
    v = v.dropna().sort_index()
    return (1 + v / 100).cumprod()


def real(d: Data, key: str) -> pd.Series | None:
    s, p = d(key), cpi_level(d)
    if s is None or p is None:
        return None
    both = pd.concat([s, p], axis=1, join="inner", sort=True).dropna()
    return both.iloc[:, 0] / both.iloc[:, 1]


def real_wage_change(d: Data) -> pd.Series | None:
    w, p = d("wages_hist"), cpi_level(d)
    if w is None or p is None:
        return None
    inflation = (p / p.shift(12) - 1) * 100
    both = pd.concat([w, inflation], axis=1, join="inner", sort=True).dropna()
    return ((1 + both.iloc[:, 0] / 100) / (1 + both.iloc[:, 1] / 100) - 1) * 100


def unemployment_sa(d: Data) -> pd.Series | None:
    from chilelatido.seasonal import adjust_rate

    return adjust_rate(d("unemployment_hist"))


# What is compared: (id, Spanish, English, how measured from the peak, unit). "index": peak = 100, "points": change
# in percentage points, "level": the series itself (12-month changes).
MEASURES = [
    ("gdp", "PIB", "GDP", "index"),
    ("gdp_nonmining", "PIB no minero", "Non-mining GDP", "index"),
    ("demand", "Demanda interna", "Domestic demand", "index"),
    ("consumption", "Consumo privado", "Private consumption", "index"),
    ("investment", "Inversión", "Investment", "index"),
    ("exports", "Exportaciones", "Exports", "index"),
    ("imports", "Importaciones", "Imports", "index"),
    ("unemployment", "Desocupación", "Unemployment", "points"),
    ("employment", "Empleo", "Employment", "level"),
    ("real_wages", "Salarios reales", "Real wages", "level"),
    ("ipsa", "IPSA real", "Real IPSA", "index"),
    ("credit", "Crédito real", "Real credit", "index"),
]

TITLES = {
    "gdp": ("PIB real desestacionalizado, máximo = 100", "Real GDP, seasonally adjusted, peak = 100"),
    "gdp_nonmining": ("PIB no minero desestacionalizado, máximo = 100", "Non-mining GDP, seasonally adjusted, peak = 100"),
    "demand": ("Demanda interna desestacionalizada, máximo = 100", "Domestic demand, seasonally adjusted, peak = 100"),
    "consumption": ("Consumo privado desestacionalizado, máximo = 100", "Private consumption, seasonally adjusted, peak = 100"),
    "investment": ("Formación bruta de capital fijo desestacionalizada, máximo = 100",
                   "Gross fixed capital formation, seasonally adjusted, peak = 100"),
    "exports": ("Exportaciones de bienes y servicios desestacionalizadas, máximo = 100",
                "Exports of goods and services, seasonally adjusted, peak = 100"),
    "imports": ("Importaciones de bienes y servicios desestacionalizadas, máximo = 100",
                "Imports of goods and services, seasonally adjusted, peak = 100"),
    "unemployment": ("Tasa de desocupación desestacionalizada, cambio desde el máximo del PIB, puntos",
                     "Unemployment rate, seasonally adjusted, change since the GDP peak, points"),
    "employment": ("Ocupados, variación en 12 meses, %", "Employment, 12-month change, %"),
    "real_wages": ("Remuneraciones reales, variación en 12 meses, %", "Real wages, 12-month change, %"),
    "ipsa": ("IPSA real (descontada la inflación), máximo del PIB = 100", "Real IPSA (inflation removed), GDP peak = 100"),
    "credit": ("Colocaciones bancarias reales, máximo del PIB = 100", "Real bank loans, GDP peak = 100"),
}


def sources(d: Data) -> dict[str, pd.Series | None]:
    return {
        "gdp": d("gdp_sa"), "gdp_nonmining": d("gdp_nonmining_sa"), "demand": d("demand_domestic_sa"),
        "consumption": d("consumption_private_sa"), "investment": d("investment_sa"), "exports": d("exports_gs_sa"),
        "imports": d("imports_gs_sa"), "unemployment": quarterly(unemployment_sa(d)),
        "employment": quarterly(d("employed_hist")), "real_wages": quarterly(real_wage_change(d)),
        "ipsa": quarterly(real(d, "ipsa")), "credit": quarterly(real(d, "loans_total")),
    }


def path(s: pd.Series | None, e: Episode, how: str) -> pd.Series:
    """The series from BEFORE quarters before the peak to AFTER after it, by quarter k from the peak."""
    if s is None:
        return pd.Series(dtype=float)
    s = s.dropna().sort_index()
    if e.peak not in s.index:
        return pd.Series(dtype=float)
    out = {}
    for k in range(-BEFORE, AFTER + 1):
        when = e.peak + pd.DateOffset(months=3 * k)
        if when in s.index:
            value = float(s[when])
            if how == "index":
                value = value / float(s[e.peak]) * 100
            elif how == "points":
                value = value - float(s[e.peak])
            out[k] = value
    return pd.Series(out, dtype=float)


def paths(d: Data) -> tuple[list[Episode], dict[str, dict[int, pd.Series]]]:
    """The episodes and, for each measure, each episode's path (by the episode's position in the list)."""
    found = episodes(d)
    data = sources(d)
    out = {}
    for key, _, _, how in MEASURES:
        out[key] = {i: path(data.get(key), e, how) for i, e in enumerate(found)}
    return found, out


SLOT_PAST = [2, 3, 4]  # 1998, 2008, 2019 in copper, teal and ochre; the current episode in lapis


def recession_section(d: Data, f: F) -> Section | None:
    t = f.t
    found, data = paths(d)
    past = [e for e in found if not e.current]
    current = next((e for e in found if e.current), None)
    if len(past) < 2:
        return None
    slots = {}
    for i, e in enumerate(found):
        slots[i] = 1 if e.current else SLOT_PAST[min(len(SLOT_PAST) - 1, [x for x in found if not x.current].index(e))]
    views, labels = [], []
    for key, es, en, how in MEASURES:
        lines = [(label(f, e), data[key][i], slots[i]) for i, e in enumerate(found) if not data[key][i].empty]
        if len(lines) < 2:
            continue
        unit = " pp" if how == "points" else "%" if how == "level" else ""
        views.append(event_chart(
            f, f"chart-recession-{key.replace('_', '-')}", t(*TITLES[key]), lines,
            xname=t("trimestres desde el máximo del PIB", "quarters from the GDP peak"), unit=unit, decimals=1,
            signed=how != "index",
            refs=[{"name": "", "value": 100 if how == "index" else 0}]))
        labels.append(t(es, en))
    if not views:
        return None
    reading = ""
    if current is not None:
        k = len(pd.date_range(current.peak, current.trough, freq="QS")) - 1
        gdp_now = data["gdp"][found.index(current)]
        if k > 0 and k in gdp_now.index:
            fall = gdp_now[k] - 100
            compare_es, compare_en = [], []
            for e in past:
                p = data["gdp"][found.index(e)]
                if k in p.index:
                    v = p[k] - 100
                    compare_es.append(f"{f.pct(v, signed=True)} en {label(f, e)}")
                    compare_en.append(f"{f.pct(v, signed=True)} in {label(f, e)}")
            reading = t(
                f"Desde su último máximo, en el {f.period(current.peak, 'QUARTERLY')}, el PIB desestacionalizado varió "
                f"{f.pct(fall, signed=True)} en {k} {'trimestre' if k == 1 else 'trimestres'}. A la misma distancia de su "
                f"máximo, había variado {', '.join(compare_es[:-1]) + ' y ' if len(compare_es) > 1 else ''}"
                f"{compare_es[-1] if compare_es else DASH}.",
                f"Since its last peak, in {f.period(current.peak, 'QUARTERLY')}, seasonally adjusted GDP has changed "
                f"{f.pct(fall, signed=True)} in {k} {'quarter' if k == 1 else 'quarters'}. The same distance from its peak, "
                f"it had changed {', '.join(compare_en[:-1]) + ' and ' if len(compare_en) > 1 else ''}"
                f"{compare_en[-1] if compare_en else DASH}.")
            u_now = data["unemployment"][found.index(current)]
            last_k = max(u_now.index) if not u_now.empty else None
            if last_k is not None and last_k > 0:
                bits_es, bits_en = [], []
                for e in past:
                    p = data["unemployment"][found.index(e)]
                    if last_k in p.index:
                        bits_es.append(f"{f.pp(p[last_k])} en {label(f, e)}")
                        bits_en.append(f"{f.pp(p[last_k])} in {label(f, e)}")
                reading += t(
                    f" La tasa de desocupación desestacionalizada cambió {f.pp(u_now[last_k])} desde el trimestre del máximo, "
                    f"frente a {', '.join(bits_es[:-1]) + ' y ' if len(bits_es) > 1 else ''}{bits_es[-1] if bits_es else DASH} "
                    f"a la misma distancia.",
                    f" The seasonally adjusted unemployment rate has changed {f.pp(u_now[last_k])} since the peak quarter, "
                    f"against {', '.join(bits_en[:-1]) + ' and ' if len(bits_en) > 1 else ''}{bits_en[-1] if bits_en else DASH} "
                    f"the same distance out.")
    grid = summary_grid(f, found, data, current)
    return Section("recesiones", t("Recesiones anteriores", "Past recessions"), t(
        "La caída más reciente del PIB junto a las recesiones más profundas desde 1996, cada serie medida desde el máximo "
        "del PIB.",
        "The latest fall in GDP beside the deepest recessions since 1996, each series measured from the GDP peak."), [Panel(
        t("Comparación desde el máximo del PIB", "Compared from the GDP peak"), reading,
        [Switch(views, labels, 0)],
        t("A falta de un fechado oficial de los ciclos en Chile, aquí una recesión son dos o más trimestres seguidos de "
          "caída del PIB desestacionalizado, y su máximo es el trimestre anterior a la primera caída. Desde 1996 la regla "
          "encuentra 1998, 2008-2009, 2016-2017, 2019 y 2022. Se comparan las tres que cayeron al menos 2% desde el máximo "
          "(en 2016-2017 y 2022 la caída fue menor a 1%). El episodio actual parte en el mayor PIB de los últimos dos "
          "años. Desocupación: serie histórica del INE desestacionalizada por Latido. Empleo y salarios: series históricas "
          "del INE en variación en 12 meses. IPSA y colocaciones: descontado el IPC. Trimestres calendario, promedio de "
          "los meses. Compara trayectorias, no pronostica la actual.",
          "Chile has no official dating of its cycles, so here a recession is two or more quarters in a row of "
          "falling seasonally adjusted GDP, and its peak is the quarter before the first fall. Since 1996 the rule finds "
          "1998, 2008-2009, 2016-2017, 2019 and 2022. The three that fell at least 2% from the peak are compared (in "
          "2016-2017 and 2022 the fall was under 1%). The current episode starts at the highest GDP of the last two years. "
          "Unemployment: INE's historical series, seasonally adjusted by Latido. Employment and wages: INE's historical "
          "series as 12-month changes. IPSA and loans: CPI removed. Calendar quarters, the average of the months. It "
          "compares paths and does not forecast the current one."),
    )], grids=[grid] if grid is not None else [])


def summary_grid(f: F, found: list[Episode], data: dict, current: Episode | None) -> Grid | None:
    """Each measure at the current episode's latest quarter from its peak, beside the past episodes at the same point."""
    t = f.t
    if current is None:
        return None
    i_now = found.index(current)
    k = max((max(data["gdp"][i_now].index) if not data["gdp"][i_now].empty else 0), 0)
    if k <= 0:
        return None
    order = [i_now] + [i for i, e in enumerate(found) if not e.current]
    head = [t("Serie", "Series")] + [label(f, found[i]) if not found[i].current else t("Actual", "Current") for i in order]
    rows = []
    for key, es, en, how in MEASURES:
        row = [t(es, en)]
        for i in order:
            p = data[key][i]
            if k not in p.index:
                row.append(DASH)
            elif how == "index":
                row.append(f.pct(p[k] - 100, signed=True))
            elif how == "points":
                row.append(f.pp(p[k]))
            else:
                row.append(f.pct(p[k], signed=True))
        if any(cell != DASH for cell in row[1:]):
            rows.append(row)
    return Grid(t(f"A {k} {'trimestre' if k == 1 else 'trimestres'} del máximo del PIB",
                  f"{k} {'quarter' if k == 1 else 'quarters'} from the GDP peak"),
                head, rows,
                t("Cambio desde el trimestre del máximo, %, salvo la desocupación (puntos) y el empleo y los salarios reales "
                  "(variación en 12 meses en ese trimestre).",
                  "Change since the peak quarter, %, except unemployment (points) and employment and real wages (12-month "
                  "change in that quarter)."))
