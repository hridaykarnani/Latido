"""Section pages: Actividad, Empleo, Inflación, Mercados and Internacional.

Each page is a list of sections (the menu's sub-items), and each section holds panels
(a reading, charts and a footnote), small grids, bar tables and readings tables.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from chilelatido import metrics
from chilelatido.site.charts import chart, level_change, year_change
from chilelatido.site.data import Data
from chilelatido.site.fmt import DASH, F, _ok, last
from chilelatido.site.home import (
    POLICY_NOTE,
    formal_jobs,
    PRICE_SETTING_NOTE,
    Panel,
    Table,
    breakeven_2y,
    cpi_surprise_sentence,
    cpi_surprise_table,
    imacec_surprise_sentence,
    imacec_surprise_table,
    activity_rows,
    labor_rows,
    market_rows,
    policy_chart,
    policy_reading,
    price_rows,
    price_setting,
    price_setting_chart,
    retail_yoy,
)


@dataclass
class Grid:
    """A small table: first column is a label, the rest are numbers."""

    title: str
    head: list[str]
    rows: list[list[str]]
    note: str = ""
    wide: bool = False  # spans the whole width of the table grid (a table with many columns)


@dataclass
class BarRow:
    label: str
    value: str
    period: str
    left: float  # percent of the track
    width: float
    negative: bool
    highlight: bool
    second: str = ""  # a second measure's value, drawn as a dot on the same scale (regional consumption beside GDP)
    mark: float | None = None  # where that dot sits, percent of the track


@dataclass
class BarTable:
    title: str
    head: list[str]
    rows: list[BarRow]
    zero: float  # where the zero line sits, percent of the track
    note: str = ""
    second_head: str = ""  # the second measure's column, when there is one
    legend: tuple[str, str] | None = None  # what the bar and the dot are
    wide: bool = False  # spans the whole width of the table grid


@dataclass
class Section:
    id: str
    title: str
    intro: str = ""
    panels: list[Panel] = field(default_factory=list)
    grids: list[Grid] = field(default_factory=list)
    bars: list[BarTable] = field(default_factory=list)
    tables: list[Table] = field(default_factory=list)
    side: bool = False  # the panel and its "Último dato" table side by side, each half the page (Internacional)


@dataclass
class Page:
    slug: str
    title: str
    intro: str
    sections: list[Section]


# ---------------------------------------------------------------- helpers


def moved(f: F, value: float, decimals: int = 1, plural: bool = False) -> str:
    """'subió 0,4%' / 'rose 0.4%', 'cayó 1,2%' / 'fell 1.2%', or 'no varió' / 'was unchanged'."""
    if not _ok(value):
        return DASH
    size = f.pct(abs(value), decimals)
    if size.strip("0.,%") == "":
        return f.t("no variaron" if plural else "no varió", "were unchanged" if plural else "was unchanged")
    up, down = ("subieron", "cayeron") if plural else ("subió", "cayó")
    return f.t(f"{up if value > 0 else down} {size}", f"{'rose' if value > 0 else 'fell'} {size}")


def bigger_smaller(f: F, value: float) -> str:
    """'1,0% mayor' / '1.0% higher'."""
    if not _ok(value):
        return DASH
    size = f.pct(abs(value))
    return f.t(f"{size} {'mayor' if value >= 0 else 'menor'}", f"{size} {'higher' if value >= 0 else 'lower'}")


def bar_table(f: F, title: str, items: list[tuple], *, signed: bool = True, note: str = "",
              head: list[str] | None = None, fmt=None, second_head: str = "",
              legend: tuple[str, str] | None = None, limits: tuple[float, float] | None = None,
              wide: bool = False) -> BarTable:
    """Horizontal bars from zero for a cross-section, largest first; the third column is free text. An item may carry a
    fifth element, a second measure: it gets its own column (`second_head`) and a dot on the same scale as the bars.
    ``limits`` fixes the scale (percentiles from 0 to 100), so tables side by side can be compared."""
    fmt = fmt or (lambda v: f.pct(v, 1, signed))
    present = [i for i in items if _ok(i[1])]
    present.sort(key=lambda i: i[1], reverse=True)
    seconds = [i[4] for i in items if len(i) > 4 and _ok(i[4])]
    values = [i[1] for i in present] + seconds or [0.0]
    lo, hi = min(0.0, min(values)), max(0.0, max(values))
    if limits is not None:
        lo, hi = min(lo, limits[0]), max(hi, limits[1])
    span = (hi - lo) or 1.0
    zero = (0 - lo) / span * 100
    rows = []
    for item in present + [i for i in items if not _ok(i[1])]:
        label, value, period, highlight = item[:4]
        other = item[4] if len(item) > 4 else float("nan")
        second = fmt(other) if _ok(other) else (DASH if second_head else "")
        mark = round((other - lo) / span * 100, 2) if _ok(other) else None
        if not _ok(value):
            rows.append(BarRow(label, DASH, period, zero, 0.0, False, highlight, second, mark))
            continue
        left = (min(value, 0.0) - lo) / span * 100
        rows.append(BarRow(label, fmt(value), period, round(left, 2), round(abs(value) / span * 100, 2),
                           value < 0, highlight, second, mark))
    head = head or [f.t("Economía", "Economy"), f.t("Último", "Latest"), f.t("Período", "Period")]
    return BarTable(title, head, rows, round(zero, 2), note, second_head, legend, wide)


def surprise_grid(f: F, table: pd.DataFrame, title: str, *, with_survey: bool, months: int = 6) -> Grid:
    head = [f.t("Mes", "Month"), f.t("Efectivo", "Actual"), f.t("Esperado", "Expected"), f.t("Sorpresa", "Surprise")]
    if with_survey:
        head.insert(3, f.t("Encuesta", "Survey"))
    rows = []
    for when, row in table.tail(months).iloc[::-1].iterrows():
        cells = [f.period(when, "MONTHLY"), f.pct(row["actual"], signed=True), f.pct(row["expected"], signed=True)]
        if with_survey:
            cells.append(f.short_day(row["survey"]))
        cells.append(f.pp(row["surprise"]))
        rows.append(cells)
    return Grid(title, head, rows)


# ---------------------------------------------------------------- Actividad


ACTIVITY_ORDER = ["imacec", "sectores", "seguimiento", "pib", "demanda", "ingreso", "hogares", "consumo", "confianza",
                  "vivienda", "turismo", "regiones", "productividad", "tendencia", "recesiones", "compuesto", "datos"]


def activity_page(d: Data, f: F) -> Page:
    t = f.t
    nm_sa, tot_sa, mining_sa = d("imacec_nonmining_sa"), d("imacec_sa"), d("imacec_mining_sa")
    sections = []

    # IMACEC
    m1 = metrics.pct_change(nm_sa, 1) if nm_sa is not None else None
    m3 = metrics.annualized(nm_sa, 3, "MONTHLY") if nm_sa is not None else None
    when, v1 = last(m1)
    _, v3 = last(m3)
    _, nm_yoy = last(metrics.yoy(d("imacec_nonmining"), "MONTHLY") if d("imacec_nonmining") is not None else None)
    reading = t(
        f"En {f.period(when, 'MONTHLY')}, el Imacec no minero desestacionalizado {moved(f, v1)} respecto del mes anterior. "
        f"En los últimos tres meses creció a un ritmo anualizado de {f.pct(v3, signed=True)}. Frente a un año antes, la serie "
        f"original no minera fue {bigger_smaller(f, nm_yoy)}.",
        f"In {f.period(when, 'MONTHLY')}, seasonally adjusted non-mining IMACEC {moved(f, v1)} from the month before. Over "
        f"the last three months it grew at a {f.pct(v3, signed=True)} annualized pace. Against a year earlier, the original "
        f"non-mining series was {bigger_smaller(f, nm_yoy)}.",
    )
    levels = chart(f, "chart-imacec-levels", t("Imacec desestacionalizado, índice 2018 = 100", "IMACEC, seasonally adjusted, index 2018 = 100"),
                   [(t("No minero", "Non-mining"), nm_sa, 1), (t("Total", "Total"), tot_sa, 2), (t("Minero", "Mining"), mining_sa, 3)],
                   since="2019-01-01", unit="")
    # The 12-month change uses the original series, as the Banco Central reports it; mining only has an adjusted one here.
    changes = chart(f, "chart-imacec-changes", t("Imacec, variación en 12 meses, % (minero: serie desestacionalizada)",
                                                 "IMACEC, 12-month change, % (mining: seasonally adjusted series)"),
                    [(t("No minero", "Non-mining"), year_change(d("imacec_nonmining"), "MONTHLY"), 1),
                     (t("Total", "Total"), year_change(d("imacec"), "MONTHLY"), 2),
                     (t("Minero", "Mining"), year_change(mining_sa, "MONTHLY"), 3)],
                    since="2019-01-01", signed=True)
    levels = level_change(f, levels, changes)

    def growth_row(name, sa, original):
        if sa is None:
            return [name, DASH, DASH, DASH]
        one = last(metrics.pct_change(sa, 1))[1]
        three = last(metrics.annualized(sa, 3, "MONTHLY"))[1]
        year = last(metrics.yoy(original if original is not None else sa, "MONTHLY"))[1]
        return [name, f.pct(one, signed=True), f.pct(three, signed=True), f.pct(year, signed=True)]

    growth = Grid(
        t(f"Ritmo de crecimiento a {f.period(when, 'MONTHLY')}, %", f"Pace of growth to {f.period(when, 'MONTHLY')}, %"),
        [t("Serie", "Series"), t("1 mes, desest.", "1 month, s.a."), t("3 meses anualizado, desest.", "3 months annualized, s.a."),
         t("12 meses", "12 months")],
        [growth_row(t("Imacec no minero", "Non-mining IMACEC"), nm_sa, d("imacec_nonmining")),
         growth_row(t("Imacec total", "Total IMACEC"), tot_sa, d("imacec")),
         growth_row(t("Imacec minero", "Mining IMACEC"), mining_sa, None)],
        t("12 meses: series originales, salvo la minera (desestacionalizada).",
          "12 months: original series, except mining (seasonally adjusted)."),
    )
    imacec_panels = [Panel(t("Imacec", "IMACEC"), reading, [levels],
                           t("El Imacec se revisa cuando llegan las cuentas nacionales trimestrales.",
                             "IMACEC is revised when quarterly national accounts arrive."))]
    surprises = imacec_surprise_table(d)
    grids = [growth]
    if surprises is not None and not surprises.empty:
        bars = chart(f, "chart-imacec-surprise", t("Imacec: efectivo menos lo esperado por la EEE, pp", "IMACEC: actual minus the EEE median, pp"),
                     [(t("Sorpresa", "Surprise"), surprises["surprise"], 1, "bars")], since="2023-01-01",
                     unit=" pp", decimals=1, signed=True, fmt=lambda x: f.pp(x), rows=24)
        imacec_panels.append(Panel(
            t("Sorpresas del Imacec", "IMACEC surprises"),
            t("Variación en 12 meses del Imacec frente a la mediana de la Encuesta de Expectativas Económicas, que "
              "pregunta por el mes anterior.", "The IMACEC's 12-month change against the median of the economists' "
              "survey (EEE), which asks about the month before.") + imacec_surprise_sentence(d, f),
            [bars],
            t("Positivo: la actividad superó lo esperado.", "Positive: activity beat expectations."),
        ))
        grids.append(surprise_grid(f, surprises, t("Últimos meses", "Recent months"), with_survey=False))
    sections.append(Section("imacec", "Imacec", t(
        "El indicador mensual de actividad del Banco Central. La minería se muestra aparte porque oscila con el clima, "
        "las mantenciones y las leyes del mineral.",
        "The Banco Central's monthly activity indicator. Mining is shown apart because it swings with weather, "
        "maintenance and ore grades."), imacec_panels, grids))

    # GDP
    gdp_sa, gdp_q, nm_gdp = d("gdp_sa"), d("gdp_q"), d("gdp_nonmining_sa")
    q_ann = metrics.annualized(gdp_sa, 1, "QUARTERLY") if gdp_sa is not None else None
    gdp_yoy = metrics.yoy(gdp_q, "QUARTERLY") if gdp_q is not None else None
    nm_ann = metrics.annualized(nm_gdp, 1, "QUARTERLY") if nm_gdp is not None else None
    q_when, q_v = last(q_ann)
    _, y_v = last(gdp_yoy)
    _, nm_v = last(nm_ann)
    gdp_chart = chart(f, "chart-gdp", t("PIB, %", "GDP, %"),
                      [(t("Trimestre anualizado, desest.", "Quarter annualized, s.a."), q_ann, 1, "bars"),
                       (t("Variación en 12 meses", "12-month change"), gdp_yoy, 2)],
                      since="2022-01-01", xfmt="quarter", frequency="QUARTERLY", rows=12, fmt=lambda x: f.pct(x, signed=True))
    sections.append(Section("pib", t("PIB", "GDP"), t(
        "Las cuentas nacionales trimestrales. El Imacec las anticipa mes a mes.",
        "Quarterly national accounts. The IMACEC previews them month by month."), [Panel(
        t("PIB trimestral", "Quarterly GDP"),
        t(f"En el {f.period(q_when, 'QUARTERLY')}, el PIB desestacionalizado varió {f.pct(q_v, signed=True)} a tasa anualizada "
          f"(no minero: {f.pct(nm_v, signed=True)}) y {f.pct(y_v, signed=True)} en 12 meses.",
          f"In {f.period(q_when, 'QUARTERLY')}, seasonally adjusted GDP changed {f.pct(q_v, signed=True)} at an annualized rate "
          f"(non-mining: {f.pct(nm_v, signed=True)}) and {f.pct(y_v, signed=True)} over 12 months."),
        [gdp_chart],
        t("Barras: variación trimestral desestacionalizada, anualizada. Línea: serie original frente al mismo trimestre del año anterior.",
          "Bars: seasonally adjusted quarterly change, annualized. Line: original series against the same quarter a year earlier."),
    )]))

    # Consumption and retail
    retail = retail_yoy(d)
    panels = []
    if retail is not None:
        from chilelatido.site.home import real_retail_yoy

        r_when, r_v = last(retail)
        real = real_retail_yoy(d)
        _, real_v = last(real)
        lines = [(t("Nominal", "Nominal"), retail, 1)] + ([(t("Real (descontado el IPC de bienes)", "Real (deflated by CPI goods)"), real, 2)]
                                                          if real is not None else [])
        real_text = t(f" Descontada la inflación de bienes, la variación fue {f.pct(real_v, signed=True)}.",
                      f" After goods inflation, the change was {f.pct(real_v, signed=True)}.") if real is not None else ""
        panels.append(Panel(
            t("Ventas diarias del comercio minorista", "Daily retail sales"),
            t(f"Las ventas minoristas de los 28 días al {f.day(r_when)} fueron {f.pct(r_v, signed=True)} respecto de los mismos "
              f"28 días de un año antes, en pesos corrientes.",
              f"Retail sales in the 28 days to {f.day(r_when)} were {f.pct(r_v, signed=True)} against the same 28 days a year "
              f"earlier, in current pesos.") + real_text,
            [chart(f, "chart-retail", t("IVDCM, promedio de 28 días, variación en 12 meses, %", "IVDCM, 28-day average, 12-month change, %"),
                   lines, since="2024-01-01", xfmt="day", frequency="DAILY", fmt=lambda x: f.pct(x, signed=True))],
            t("Estadística experimental del Banco Central basada en boletas electrónicas. Puede revisarse significativamente. La "
              "serie real divide por la inflación en 12 meses del IPC de bienes del INE del mes de cada fecha (el último mes "
              "publicado mientras no sale el siguiente): una aproximación, porque las ventas incluyen servicios y sus precios "
              "no son los del IPC.",
              "An experimental Banco Central statistic from electronic receipts. It may be revised significantly. The real "
              "series divides by the 12-month change in INE's CPI goods index for each date's month (the latest published month "
              "until the next one): an approximation, since sales include services and their prices are not the CPI's."),
        ))
    from chilelatido.site.consumption import consumption_rows, supermarket_panel, tourism_section
    from chilelatido.site.production import production_rows

    supermarkets = supermarket_panel(d, f)
    if supermarkets is not None:
        panels.append(supermarkets)
    if panels:
        sections.append(Section("consumo", t("Consumo", "Consumption"), t(
            "Señales de alta frecuencia del gasto de los hogares: las ventas diarias del comercio y las de supermercados.",
            "High-frequency signals of household spending: daily retail sales and supermarket sales."), panels))
    tourism = tourism_section(d, f)
    if tourism is not None:
        sections.append(tourism)
    from chilelatido.site.sentiment import confidence_section

    confidence = confidence_section(d, f)
    if confidence is not None:
        sections.append(confidence)

    # Housing
    ipv = d("ipv")
    if ipv is not None:
        ipv_yoy = metrics.yoy(ipv, "QUARTERLY")
        h_when, h_v = last(ipv_yoy)
        sections.append(Section("vivienda", t("Vivienda", "Housing"), t(
            "Precios, ventas y permisos: el ciclo de la vivienda, que mueve la construcción y el crédito.",
            "Prices, sales and permits: the housing cycle, which drives construction and credit."), [Panel(
            t("Precios de vivienda", "House prices"),
            t(f"El índice de precios de vivienda del Banco Central varió {f.pct(h_v, signed=True)} en 12 meses en el "
              f"{f.period(h_when, 'QUARTERLY')}.",
              f"The Banco Central's house price index changed {f.pct(h_v, signed=True)} over 12 months in "
              f"{f.period(h_when, 'QUARTERLY')}."),
            [level_change(
                f,
                chart(f, "chart-ipv-level", t("IPV, índice 2008 = 100", "IPV, index 2008 = 100"),
                      [(t("Precios de vivienda (IPV)", "House prices (IPV)"), ipv, 1)], since="2012-01-01", xfmt="quarter",
                      frequency="QUARTERLY", unit="", decimals=1, rows=12),
                chart(f, "chart-ipv", t("IPV, variación en 12 meses, %", "IPV, 12-month change, %"),
                      [(t("Precios de vivienda (IPV)", "House prices (IPV)"), ipv_yoy, 1)], since="2012-01-01",
                      xfmt="quarter", frequency="QUARTERLY", rows=12, fmt=lambda x: f.pct(x, signed=True)),
                default="change")],
            t("Casas y departamentos, nacional. Nominal. Se publica unos cuatro meses después de cada trimestre.",
              "Houses and apartments, nationwide. Nominal. Published about four months after each quarter."),
        )]))

    from chilelatido.site.demand import extra_activity_rows
    from chilelatido.site.tracker_panels import permits_row

    permits = permits_row(d, f)
    sections.append(Section("datos", t("Últimos datos", "Latest readings"), tables=[
        Table(t("Actividad", "Activity"), activity_rows(d, f) + extra_activity_rows(d, f) + production_rows(d, f)
              + consumption_rows(d, f) + ([permits] if permits else []))]))
    from chilelatido.site.tracker_panels import (home_sales_panel, house_price_panel, permits_panel, sectors_section,
                                                 tracker_section)

    for extra in (house_price_panel(d, f), home_sales_panel(d, f), permits_panel(d, f)):
        if extra is None:
            continue
        for sec in sections:
            if sec.id == "vivienda":
                sec.panels.append(extra)
                break

    ids = [sec.id for sec in sections]
    tracker = tracker_section(d, f)
    if tracker is not None:
        sections.insert(ids.index("pib") + 1 if "pib" in ids else len(sections), tracker)
    sectors = sectors_section(d, f)
    if sectors is not None:
        from chilelatido.site.tracker_panels import power_construction_panel

        from chilelatido.site.production import ine_production_panel

        ine = ine_production_panel(d, f)
        if ine is not None:
            sectors.panels.insert(1, ine)
        extra = power_construction_panel(d, f)
        if extra is not None:
            sectors.panels.append(extra)
        from chilelatido.site.tracker_panels import invoices_panel

        invoices, invoice_table = invoices_panel(d, f)
        if invoices is not None:
            sectors.panels.append(invoices)
        if invoice_table is not None:
            sectors.bars.append(invoice_table)
        sections.insert([sec.id for sec in sections].index("imacec") + 1 if "imacec" in ids else 0, sectors)
    from chilelatido.site.productivity import productivity_section

    productive = productivity_section(d, f)
    if productive is not None:
        ids = [sec.id for sec in sections]
        at = ids.index("sectores") + 1 if "sectores" in ids else (ids.index("datos") if "datos" in ids else len(sections))
        sections.insert(at, productive)
    from chilelatido.site.demand import demand_section, growth_expectations_panel

    expected = growth_expectations_panel(d, f)
    if expected is not None:
        for sec in sections:
            if sec.id == "pib":
                sec.panels.append(expected)
                break
    demand = demand_section(d, f)
    if demand is not None:
        ids = [sec.id for sec in sections]
        anchor = "seguimiento" if "seguimiento" in ids else "pib"
        sections.insert(ids.index(anchor) + 1 if anchor in ids else len(sections), demand)
    from chilelatido.site.households import households_section

    homes = households_section(d, f)
    if homes is not None:
        ids = [sec.id for sec in sections]
        sections.insert(ids.index("demanda") + 1 if "demanda" in ids else len(sections), homes)
    from chilelatido.site.tracker_panels import regional_gdp_section

    regional = regional_gdp_section(d, f)
    if regional is not None:
        ids = [sec.id for sec in sections]
        sections.insert(ids.index("datos") if "datos" in ids else len(sections), regional)
    from chilelatido.site.composite import composite_section

    composite = composite_section(d, f, "activity")
    if composite is not None:
        ids = [sec.id for sec in sections]
        sections.insert(ids.index("datos") if "datos" in ids else len(sections), composite)
    # National income beside GDP, the gap to the pre-2019 trend and the comparison with past recessions; the sort
    # below puts each in its place.
    from chilelatido.site.income import income_section
    from chilelatido.site.recessions import recession_section
    from chilelatido.site.trend import trend_section

    sections += [s for s in (income_section(d, f), trend_section(d, f), recession_section(d, f)) if s is not None]
    # The page's story: the month (Imacec, what drove it, the quarter it points to), the quarter (GDP and who spends), then
    # households, housing and regions, and the slow-moving measures last.
    sections.sort(key=lambda sec: ACTIVITY_ORDER.index(sec.id) if sec.id in ACTIVITY_ORDER else ACTIVITY_ORDER.index("datos"))
    return Page("actividad", t("Actividad", "Activity"), t(
        "¿Cuánto crece la economía? El Imacec mes a mes, el PIB trimestral, el consumo, la vivienda y el turismo.",
        "How fast is the economy growing? The IMACEC month by month, quarterly GDP, consumption, housing and tourism."),
        sections)


# ---------------------------------------------------------------- Empleo


WAGE_SECTORS = ["accommodation", "real_estate", "public_administration", "education", "health", "arts", "mining",
                "manufacturing", "electricity", "water", "information", "professional", "administrative", "construction",
                "commerce", "transport", "finance"]


def wages_by_sector(d: Data, f: F):
    """Bar table: 12-month change of INE's nominal wage index by sector, latest month."""
    from chilelatido.ine import SECTORS

    t = f.t
    names = {key: (es, en) for _, key, es, en in SECTORS}
    items, when = [], None
    for key in WAGE_SECTORS:
        s = d(f"wages_{key}")
        if s is None:
            continue
        yearly = metrics.yoy(s, "MONTHLY").dropna()
        if yearly.empty:
            continue
        when = yearly.index[-1] if when is None or yearly.index[-1] > when else when
        before = yearly.get(yearly.index[-1] - pd.DateOffset(months=12), float("nan"))
        items.append((t(*names[key]), float(yearly.iloc[-1]),
                      f"{f.pct(before, 1, signed=True)} {t('un año antes', 'a year earlier')}", False))
    if len(items) < 10:
        return None
    return bar_table(f, t(f"Remuneraciones nominales por sector, variación en 12 meses, {f.period(when, 'MONTHLY')}",
                          f"Nominal wages by sector, 12-month change, {f.period(when, 'MONTHLY')}"),
                     items, signed=False, fmt=lambda v: f.pct(v, 1, signed=True),
                     head=[t("Sector", "Sector"), t("12 meses", "12 months"), t("Antes", "Before")],
                     note=t("Índice de remuneraciones del INE por actividad económica, series empalmadas. No incluye la "
                            "agricultura ni los hogares como empleadores.",
                            "INE's wage index by economic activity, spliced series. Agriculture and households as employers "
                            "are not covered."))


def real_wages(d: Data) -> tuple[pd.Series | None, pd.Series | None]:
    """Nominal and real 12-month wage growth (IR deflated by INE's CPI index), %."""
    wages, cpi = d("wages_ir"), d("cpi_index")
    if wages is None or cpi is None:
        return None, None
    both = pd.concat([wages, cpi], axis=1, join="inner").dropna()
    w, p = both.iloc[:, 0], both.iloc[:, 1]
    nominal = (w / w.shift(12) - 1) * 100
    real = ((w / w.shift(12)) / (p / p.shift(12)) - 1) * 100
    return nominal.dropna(), real.dropna()


AGES = (15, 20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70)


def labor_rates(d: Data) -> tuple[pd.Series | None, pd.Series | None]:
    """Employment and participation rates, % of the working-age population (15 and over).

    The working-age population is the labor force plus everyone outside it (INE's ENE,
    unadjusted, summed over sex and age groups), as in INE's definitions.
    """
    employed, force = d("employed_nsa"), d("labor_force_nsa")
    inactive = [d(f"inactive_{sex}{age}") for sex in "hm" for age in AGES]
    if employed is None or force is None or any(s is None for s in inactive):
        return None, None
    outside = pd.concat(inactive, axis=1, join="inner").sum(axis=1)
    frame = pd.concat([employed, force, outside], axis=1, join="inner").dropna()
    population = frame.iloc[:, 1] + frame.iloc[:, 2]
    return frame.iloc[:, 0] / population * 100, frame.iloc[:, 1] / population * 100


def jobs_page(d: Data, f: F) -> Page:
    t = f.t
    u, u_nsa, ads = d("unemployment"), d("unemployment_nsa"), d("iali")
    sections = []
    u_when, u_v = last(u)
    _, nsa_v = last(u_nsa)
    year_ago = u.iloc[-13] if u is not None and len(u) > 12 else float("nan")
    employment, participation = labor_rates(d)
    rate_panel = []
    if employment is not None:
        e_when, e_v = last(employment)
        _, p_v = last(participation)
        e_ago = employment.get(e_when - pd.DateOffset(months=12), float("nan"))
        p_ago = participation.get(e_when - pd.DateOffset(months=12), float("nan"))
        rate_panel = [Panel(
            t("Tasas de ocupación y participación", "Employment and participation rates"),
            t(f"En {f.rolling_quarter(e_when)}, el {f.pct(e_v)} de las personas de 15 años y más tenía empleo "
              f"({f.pp(e_v - e_ago)} en un año) y el {f.pct(p_v)} estaba en la fuerza de trabajo ({f.pp(p_v - p_ago)}).",
              f"In {f.rolling_quarter(e_when)}, {f.pct(e_v)} of people aged 15 and over had a job ({f.pp(e_v - e_ago)} on a "
              f"year) and {f.pct(p_v)} were in the labor force ({f.pp(p_v - p_ago)})."),
            [chart(f, "chart-employment-rate", t("% de la población de 15 años y más, sin desestacionalizar", "% of the population aged 15 and over, unadjusted"),
                   [(t("Tasa de participación", "Participation rate"), participation, 1), (t("Tasa de ocupación", "Employment rate"), employment, 2)],
                   since="2018-01-01")],
            t("Ocupados y fuerza de trabajo sobre la población en edad de trabajar (fuerza de trabajo más personas fuera de ella), "
              "con las cifras sin desestacionalizar de la ENE que publica la BDE. Compárense meses iguales de años distintos.",
              "Employed and labor force over the working-age population (the labor force plus those outside it), from the "
              "unadjusted ENE figures the BDE carries. Compare the same months of different years."),
        )]
    sections.append(Section("desocupacion", t("Ocupación y desocupación", "Employment and unemployment"), t(
        "La Encuesta Nacional de Empleo (ENE) del INE: trimestres móviles fechados por su último mes.",
        "INE's National Employment Survey (ENE): rolling quarters dated by their last month."), rate_panel + [Panel(
        t("Tasa de desocupación", "Unemployment rate"),
        t(f"La tasa de desocupación desestacionalizada fue {f.pct(u_v)} en {f.rolling_quarter(u_when)}, {f.updown(u_v - year_ago)} "
          f"respecto de un año antes. La tasa sin desestacionalizar, la que destaca el INE, fue {f.pct(nsa_v)}.",
          f"The seasonally adjusted unemployment rate was {f.pct(u_v)} in {f.rolling_quarter(u_when)}, {f.updown(u_v - year_ago)} "
          f"from a year earlier. The unadjusted rate, the one INE headlines, was {f.pct(nsa_v)}."),
        [chart(f, "chart-unemployment-both", t("Tasa de desocupación, %", "Unemployment rate, %"),
               [(t("Desestacionalizada", "Seasonally adjusted"), u, 1), (t("Sin desestacionalizar", "Unadjusted"), u_nsa, 2)],
               since="2018-01-01")],
        t("Desestacionalización del INE.", "INE's own seasonal adjustment."),
    )]))

    jobs = d.sp()
    if jobs is not None:
        contracts = [(name, col) for name, col in
                     ((t("Total", "Total"), "total"), (t("Contrato indefinido", "Permanent contract"), "indefinido"),
                      (t("Plazo fijo, obra o faena", "Fixed-term contract"), "plazo_fijo")) if col in jobs]
        yearly = {name: year_change(jobs[col].where(jobs[col] > 0), "MONTHLY") for name, col in contracts}
        when, level, change = formal_jobs(d)
        ind = yearly.get(t("Contrato indefinido", "Permanent contract"))
        pf = yearly.get(t("Plazo fijo, obra o faena", "Fixed-term contract"))
        i_when, i_v = last(ind.dropna() if ind is not None else None)
        _, p_v = last(pf.dropna() if pf is not None else None)
        detail = t(f" Por tipo de contrato ({f.period(i_when, 'MONTHLY')}): indefinidos {f.pct(i_v, signed=True)}, plazo fijo "
                   f"{f.pct(p_v, signed=True)}.",
                   f" By contract ({f.period(i_when, 'MONTHLY')}): permanent {f.pct(i_v, signed=True)}, fixed-term "
                   f"{f.pct(p_v, signed=True)}.") if i_when is not None else ""
        from chilelatido.site.dismissals import dismissals_panel
        from chilelatido.site.labor_panels import claims_panel  # labor_panels imports this module
        sections.append(Section("formal", t("Empleo formal", "Formal jobs"), t(
            "Registros administrativos: los asalariados privados con contrato que cotizan en el seguro de cesantía, "
            "los que piden sus beneficios y los que reciben una carta de despido. No incluyen al sector público ni a "
            "los independientes.",
            "Administrative records: private employees with a contract who pay into the unemployment insurance, those "
            "who claim its benefits and those who receive a dismissal notice. The public sector and the self-employed "
            "are not included."), [Panel(
            t("Cotizantes del seguro de cesantía", "Unemployment-insurance contributors"),
            t(f"En {f.period(when, 'MONTHLY')} cotizaron {f.num(level / 1e6, 2)} millones de personas, "
              f"{f.pct(change, signed=True)} respecto de un año antes.",
              f"In {f.period(when, 'MONTHLY')}, {f.num(level / 1e6, 2)} million people paid in, "
              f"{f.pct(change, signed=True)} from a year earlier.") + detail,
            [level_change(
                f,
                chart(f, "chart-formal-jobs-level", t("Cotizantes, millones de personas", "Contributors, millions of people"),
                      [(name, jobs[col] / 1e6, i + 1) for i, (name, col) in enumerate(contracts)], since="2019-01-01",
                      unit="", decimals=2),
                chart(f, "chart-formal-jobs", t("Cotizantes, variación en 12 meses, %", "Contributors, 12-month change, %"),
                      [(name, series, i + 1) for i, (name, series) in enumerate(yearly.items())], since="2019-01-01",
                      fmt=lambda x: f.pct(x, signed=True)),
                default="change")],
            t("Superintendencia de Pensiones, por mes de devengamiento. Los meses recientes pueden revisarse cuando se "
              "acreditan cotizaciones atrasadas. Desde octubre de 2020 (Ley 21.269) cambió la composición por tipo de "
              "contrato, no el total.",
              "Superintendencia de Pensiones, by month of accrual. Recent months can be revised as late contributions are "
              "credited. From October 2020 (Law 21,269) the split by contract type changed, not the total."),
        )] + [p for p in [claims_panel(d, f), dismissals_panel(d, f)] if p is not None]))

    if ads is not None:
        ads_yoy = metrics.yoy(ads, "MONTHLY")
        a_when, a_v = last(ads_yoy)
        sections.append(Section("avisos", t("Avisos laborales", "Job ads"), t(
            "La demanda de trabajo: cuántos avisos publican las empresas en internet, frente a cuántas personas buscan "
            "empleo.", "Labor demand: how many ads firms post online, against how many people are looking for work."), [Panel(
            t("Avisos laborales en internet", "Internet job ads"),
            t(f"En {f.period(a_when, 'MONTHLY')}, el índice de avisos laborales en internet (IALI) estaba "
              f"{f.pct(abs(a_v))} {'por encima' if a_v >= 0 else 'por debajo'} de su nivel de un año antes.",
              f"In {f.period(a_when, 'MONTHLY')}, the internet job-ads index (IALI) was {f.pct(abs(a_v))} "
              f"{'above' if a_v >= 0 else 'below'} its level a year earlier."),
            [level_change(
                f,
                chart(f, "chart-jobads-level", t("IALI, índice 2018 = 100", "IALI, index 2018 = 100"),
                      [(t("Avisos laborales (IALI)", "Job ads (IALI)"), ads, 1)], since="2019-01-01", unit="", decimals=1),
                chart(f, "chart-jobads-yoy", t("IALI, variación en 12 meses, %", "IALI, 12-month change, %"),
                      [(t("Avisos laborales (IALI)", "Job ads (IALI)"), ads_yoy, 1)], since="2019-01-01",
                      fmt=lambda x: f.pct(x, signed=True)),
                default="change")],
            t("Estadística experimental del Banco Central.", "An experimental Banco Central statistic."),
        )]))

    nominal, real = real_wages(d)
    if nominal is not None:
        w_when, w_v = last(nominal)
        _, r_v = last(real)
        icl = d("labor_cost_icl")
        cost = metrics.yoy(icl, "MONTHLY").dropna() if icl is not None else None
        c_when, c_v = last(cost)
        cost_text = t(f" El costo laboral por hora (ICL) subió {f.pct(c_v)} en 12 meses a {f.period(c_when, 'MONTHLY')}.",
                      f" The hourly labor cost (ICL) rose {f.pct(c_v)} in the 12 months to {f.period(c_when, 'MONTHLY')}.") \
            if cost is not None and len(cost) else ""
        wage_lines = [(t("Nominales", "Nominal"), nominal, 1), (t("Reales", "Real"), real, 2)]
        if cost is not None and len(cost):
            wage_lines.append((t("Costo laboral (ICL)", "Labor cost (ICL)"), cost, 3))
        from chilelatido.site.labor_costs import ulc_panel
        from chilelatido.site.taxable_pay import taxable_pay_panels

        sections.append(Section("salarios", t("Salarios", "Wages"), t(
            "Cuánto suben las remuneraciones y el costo del trabajo, en pesos y descontada la inflación.",
            "How fast pay and labor costs rise, in pesos and after inflation."), [Panel(
            t("Remuneraciones nominales y reales", "Nominal and real wages"),
            t(f"Las remuneraciones nominales subieron {f.pct(w_v)} en los 12 meses a {f.period(w_when, 'MONTHLY')}. Descontada "
              f"la inflación, {moved(f, r_v, plural=True)}.",
              f"Nominal wages rose {f.pct(w_v)} in the 12 months to {f.period(w_when, 'MONTHLY')}. After inflation they "
              f"{moved(f, r_v, plural=True)}.") + cost_text,
            [chart(f, "chart-wages", t("Variación en 12 meses, %", "12-month change, %"), wage_lines, since="2019-01-01",
                   fmt=lambda x: f.pct(x, signed=True))],
            t("Índice de remuneraciones (IR) e índice de costos laborales (ICL) del INE, series empalmadas base 2023. Reales: "
              "deflactadas por el IPC del INE. El ICL suma a los salarios otros costos del empleador, por hora pagada.",
              "INE's wage index (IR) and labor cost index (ICL), spliced 2023 base. Real: deflated by INE's CPI. The ICL adds the "
              "employer's other costs to wages, per hour paid."),
        )] + [p for p in [ulc_panel(d, f)] if p is not None] + taxable_pay_panels(d, f),
            bars=[b for b in (wages_by_sector(d, f),) if b is not None]))

    from chilelatido.site.labor_panels import informality_section, underutilization_row, underutilization_section

    page_rows = labor_rows(d, f)
    su4 = underutilization_row(d, f)
    if su4 is not None:
        page_rows.insert(2, su4)
    sections.append(Section("datos", t("Últimos datos", "Latest readings"), tables=[Table(t("Mercado laboral", "Labor"), page_rows)]))
    from chilelatido.site.productivity import sectors_jobs_section

    ids = [sec.id for sec in sections]
    at = ids.index("desocupacion") + 1 if "desocupacion" in ids else 0
    for extra in (underutilization_section(d, f), informality_section(d, f), sectors_jobs_section(d, f)):
        if extra is not None:
            sections.insert(at, extra)
            at += 1
    from chilelatido.site.tracker_panels import beveridge_panel, regions_section, tightness_panel

    regions = regions_section(d, f)
    if regions is not None:
        ids = [sec.id for sec in sections]
        sections.insert(ids.index("datos") if "datos" in ids else len(sections), regions)
    from chilelatido.site.labor_panels import age_adjusted_panel, groups_section, unemployment_rise_panel

    groups = groups_section(d, f)
    if groups is not None:
        ids = [sec.id for sec in sections]
        at = ids.index("sectores") + 1 if "sectores" in ids else (ids.index("datos") if "datos" in ids else len(sections))
        sections.insert(at, groups)
    from chilelatido.site.labor_panels import flows_section

    flows = flows_section(d, f)
    if flows is not None:
        ids = [sec.id for sec in sections]
        at = ids.index("grupos") + 1 if "grupos" in ids else (ids.index("datos") if "datos" in ids else len(sections))
        sections.insert(at, flows)

    # Participation beside its age-adjusted version, the unemployment rate beside its rise from the low, then the
    # prime-age employment rate.
    from chilelatido.site.labor_panels import extra_payments_panel, prime_age_panel

    for extra, at in ((age_adjusted_panel(d, f), 1), (unemployment_rise_panel(d, f), None),
                      (extra_payments_panel(d, f), None), (prime_age_panel(d, f), None)):
        if extra is None:
            continue
        for sec in sections:
            if sec.id == "desocupacion":
                sec.panels.insert(len(sec.panels) if at is None else at, extra)
                break
    for extra in (tightness_panel(d, f), beveridge_panel(d, f)):
        if extra is None:
            continue
        for sec in sections:
            if sec.id == "avisos":
                sec.panels.append(extra)
                break
    from chilelatido.site.slack import slack_section

    slack = slack_section(d, f)
    if slack is not None:
        ids = [sec.id for sec in sections]
        at = ids.index("avisos") + 1 if "avisos" in ids else (ids.index("datos") if "datos" in ids else len(sections))
        sections.insert(at, slack)
    return Page("empleo", t("Empleo", "Jobs"), t(
        "¿Cuán débil está el mercado laboral? Desocupación, empleo formal, avisos de trabajo y salarios.",
        "How weak is the labor market? Unemployment, formal jobs, job ads and wages."), sections)


# ---------------------------------------------------------------- Inflación


def division_contributions(d: Data) -> tuple[pd.Timestamp | None, list[tuple[int, float, float, float]]]:
    """Each CPI division's contribution to 12-month inflation, in percentage points.

    The 2023-basket CPI is a fixed-weight index (2023 = 100), so with weights w and division
    indices I, the headline is sum(w I) / sum(w) and division i adds
    w_i (I_i,t - I_i,t-12) / sum(w I_t-12) to the 12-month change. Returns the month and
    (division, weight %, 12-month change %, contribution pp) for each division.
    """
    indices, weights = {}, {}
    for n in range(1, 14):
        index, weight = d(f"cpi_div{n:02d}"), d(f"cpi_w{n:02d}")
        if index is None or weight is None or weight.dropna().empty:
            continue
        indices[n], weights[n] = index, float(weight.dropna().iloc[-1])
    if len(indices) < 13:
        return None, []
    frame = pd.DataFrame(indices).dropna()
    if len(frame) < 13:
        return None, []
    now, before = frame.iloc[-1], frame.iloc[-13]
    if frame.index[-13] != frame.index[-1] - pd.DateOffset(months=12):
        return None, []
    total_before = sum(weights[n] * before[n] for n in frame.columns)
    rows = []
    for n in frame.columns:
        change = (now[n] / before[n] - 1) * 100
        contribution = weights[n] * (now[n] - before[n]) / total_before * 100
        rows.append((n, weights[n], change, contribution))
    return frame.index[-1], rows


def headline_from_divisions(d: Data) -> pd.Series | None:
    """The 12-month change of the weighted division indices: should match INE's headline."""
    indices, weights = {}, {}
    for n in range(1, 14):
        index, weight = d(f"cpi_div{n:02d}"), d(f"cpi_w{n:02d}")
        if index is None or weight is None or weight.dropna().empty:
            return None
        indices[n], weights[n] = index, float(weight.dropna().iloc[-1])
    frame = pd.DataFrame(indices).dropna()
    total = sum(frame[n] * weights[n] for n in frame.columns) / sum(weights.values())
    return (total / total.shift(12) - 1) * 100


def division_name(f: F, n: int) -> str:
    from chilelatido.ine import DIVISIONS

    es, en = DIVISIONS.get(int(n), (str(n), str(n)))
    return f.t(es, en)


def components_section(d: Data, f: F) -> Section | None:
    t = f.t
    goods_sv, services_sv = d("cpi_goods_sv_yoy"), d("cpi_services_sv_yoy")
    panels, bars, grids = [], [], []
    from chilelatido.site.cpi_parts import cpi_parts_panel

    contributions = cpi_parts_panel(d, f)
    if contributions is not None:
        panels.append(contributions)
    if goods_sv is not None and services_sv is not None:
        when, s_v = last(services_sv)
        _, g_v = last(goods_sv)
        panels.append(Panel(
            t("Bienes y servicios", "Goods and services"),
            t(f"Sin volátiles, los precios de los servicios subieron {f.pct(s_v)} en los 12 meses a {f.period(when, 'MONTHLY')} "
              f"y los de los bienes {f.pct(g_v)}.",
              f"Excluding volatile items, services prices rose {f.pct(s_v)} in the 12 months to {f.period(when, 'MONTHLY')} "
              f"and goods prices {f.pct(g_v)}."),
            [chart(f, "chart-goods-services", t("Sin volátiles, variación en 12 meses, %", "Excluding volatile items, 12-month change, %"),
                   [(t("Servicios", "Services"), services_sv, 1), (t("Bienes", "Goods"), goods_sv, 2)], since="2019-01-01",
                   refs=[{"name": t("Meta", "Target"), "value": 3}])],
            t("Empalme de la canasta 2023 del Banco Central. Los servicios reaccionan más a los salarios y a la "
              "indexación, y los bienes, al tipo de cambio.",
              "The Banco Central's 2023-basket splice. Services respond more to wages and indexation, and goods to the "
              "exchange rate."),
        ))
    tradables, nontradables = d("cpi_tradables"), d("cpi_nontradables")
    if tradables is not None and nontradables is not None:
        tr, nt = metrics.yoy(tradables, "MONTHLY").dropna(), metrics.yoy(nontradables, "MONTHLY").dropna()
        when, tr_v = last(tr)
        _, nt_v = last(nt)
        panels.append(Panel(
            t("Transables y no transables", "Tradables and non-tradables"),
            t(f"Los precios de lo transable subieron {f.pct(tr_v)} en los 12 meses a {f.period(when, 'MONTHLY')} y los de lo no "
              f"transable {f.pct(nt_v)}.",
              f"Tradable prices rose {f.pct(tr_v)} in the 12 months to {f.period(when, 'MONTHLY')} and non-tradable prices "
              f"{f.pct(nt_v)}."),
            [chart(f, "chart-tradables", t("Variación en 12 meses, %", "12-month change, %"),
                   [(t("No transables", "Non-tradables"), nt, 1), (t("Transables", "Tradables"), tr, 2)], since="2019-01-01",
                   refs=[{"name": t("Meta", "Target"), "value": 3}])],
            t("Series empalmadas del INE. Transables: bienes y servicios que se comercian con el exterior, cuyos precios "
              "siguen más al tipo de cambio y a los precios externos. No transables: los que se producen y consumen en el "
              "país, como la mayoría de los servicios.",
              "INE's spliced series. Tradables: goods and services traded with the rest of the world, whose prices follow the "
              "exchange rate and foreign prices more. Non-tradables: those produced and consumed at home, like most services."),
        ))
    month, rows = division_contributions(d)
    if rows:
        items = [(division_name(f, n), contribution, f.pct(change, signed=True), False) for n, _, change, contribution in rows]
        total = sum(r[3] for r in rows)
        bars.append(bar_table(
            f, t(f"Aporte a la inflación en 12 meses, por división, {f.period(month, 'MONTHLY')}",
                 f"Contribution to 12-month inflation, by division, {f.period(month, 'MONTHLY')}"),
            items, fmt=lambda v: f.num(v, 2, signed=True) + " pp",
            head=[t("División", "Division"), t("Aporte", "Contribution"), t("12 meses", "12 months")],
            note=t(f"Peso de cada división en la canasta 2023 por su variación, sobre el índice de hace un año. Suman "
                   f"{f.pct(total)}, la variación en 12 meses del IPC de base 2023.",
                   f"Each division's 2023-basket weight times its change, over the index a year earlier. They add up to "
                   f"{f.pct(total)}, the 12-month change of the 2023-base CPI."),
        ))

    def row(name, index_key=None, yoy_key=None, monthly_key=None):
        if yoy_key:
            yearly = d(yoy_key)
            monthly = None
        else:
            index = d(index_key)
            yearly = metrics.yoy(index, "MONTHLY") if index is not None else None
            monthly = metrics.pct_change(index, 1) if index is not None else None
        clean = yearly.dropna() if yearly is not None else pd.Series(dtype=float)
        m = last(monthly)[1] if monthly is not None else float("nan")
        return [name, f.pct(m, signed=True), f.pct(clean.iloc[-1] if len(clean) else float("nan")),
                f.pct(clean.iloc[-13] if len(clean) > 12 else float("nan"))]

    if d("cpi_food") is not None:
        when, _ = last(d("cpi_food"))
        grids.append(Grid(
            t(f"Grupos de la canasta, {f.period(when, 'MONTHLY')}, %", f"Basket groups, {f.period(when, 'MONTHLY')}, %"),
            [t("Grupo", "Group"), t("Mensual", "Month"), t("12 meses", "12 months"), t("12 meses, un año antes", "12 months, a year earlier")],
            [row(t("Alimentos", "Food"), "cpi_food"), row(t("Energía", "Energy"), "cpi_energy"),
             row(t("Bienes", "Goods"), "cpi_goods"), row(t("Servicios", "Services"), "cpi_services"),
             row(t("Servicios sin vivienda", "Services excluding housing"), "cpi_services_ex_housing"),
             row(t("Volátiles (empalme BCCh)", "Volatile items (BCCh splice)"), yoy_key="cpi_volatile_yoy")],
            t("Series empalmadas del INE, salvo los volátiles. Variaciones mensuales sin desestacionalizar.",
              "INE's spliced series, except volatile items. Monthly changes are not seasonally adjusted."),
        ))
    if not (panels or bars or grids):
        return None
    return Section("componentes", t("Componentes", "Components"), t(
        "Qué partes de la canasta empujan la inflación.", "Which parts of the basket push inflation."),
        panels, grids, bars)


PPI_SECTORS = [  # registry key, Spanish, English
    ("ppi_total", "IPP de Industrias", "Industries PPI"),
    ("ppi_mining", "Minería", "Mining"),
    ("ppi_manufacturing", "Industria manufacturera", "Manufacturing"),
    ("ppi_utilities", "Electricidad, gas y agua", "Electricity, gas and water"),
    ("ppi_agriculture", "Agricultura (índice aparte)", "Agriculture (separate index)"),
]


def producer_section(d: Data, f: F) -> Section | None:
    """Producer prices (INE's IPP) and the prices of what Chile sells and buys abroad (BCCh)."""
    t = f.t
    if d("ppi_total") is None:
        return None
    yearly = {key: metrics.yoy(d(key), "MONTHLY") for key, _, _ in PPI_SECTORS if d(key) is not None}
    monthly = {key: metrics.pct_change(d(key), 1) for key, _, _ in PPI_SECTORS if d(key) is not None}
    when, total = last(yearly.get("ppi_total"))
    _, mining = last(yearly.get("ppi_mining"))
    _, manuf = last(yearly.get("ppi_manufacturing"))
    panels = [Panel(
        t("Precios de productor", "Producer prices"),
        t(f"Los precios que reciben los productores de minería, manufactura y electricidad, gas y agua (IPP de Industrias del "
          f"INE) variaron {f.pct(total, signed=True)} en los 12 meses a {f.period(when, 'MONTHLY')}: minería "
          f"{f.pct(mining, signed=True)}, industria manufacturera {f.pct(manuf, signed=True)}.",
          f"Prices received by producers in mining, manufacturing and utilities (INE's industries PPI) changed "
          f"{f.pct(total, signed=True)} in the 12 months to {f.period(when, 'MONTHLY')}: mining {f.pct(mining, signed=True)}, "
          f"manufacturing {f.pct(manuf, signed=True)}."),
        [chart(f, "chart-ppi", t("IPP, variación en 12 meses, %", "PPI, 12-month change, %"),
               [(t("IPP de Industrias", "Industries PPI"), yearly.get("ppi_total"), 1), (t("Industria manufacturera", "Manufacturing"),
                 yearly.get("ppi_manufacturing"), 2), (t("Minería", "Mining"), yearly.get("ppi_mining"), 3)],
               since="2021-01-01", fmt=lambda x: f.pct(x, signed=True))],
        t("Índice de precios de productor del INE (promedio 2019 = 100), precios de primera venta sin impuestos. El IPP de "
          "Industrias agrega minería, industria manufacturera y electricidad, gas y agua. El de agricultura es un índice "
          "aparte. La minería sigue de cerca al cobre.",
          "INE's producer price index (2019 average = 100), first-sale prices before taxes. The industries PPI combines "
          "mining, manufacturing and electricity, gas and water. Agriculture is a separate index. Mining tracks copper "
          "closely."),
    )]
    grid = Grid(
        t(f"IPP por sector, {f.period(when, 'MONTHLY')}, %", f"PPI by sector, {f.period(when, 'MONTHLY')}, %"),
        [t("Sector", "Sector"), t("Mensual", "Month"), t("12 meses", "12 months")],
        [[t(es, en), f.pct(last(monthly.get(key))[1], signed=True), f.pct(last(yearly.get(key))[1], signed=True)]
         for key, es, en in PPI_SECTORS if key in yearly],
    )
    grids = [grid]
    exports, imports, tot = d("export_prices"), d("import_prices"), d("terms_of_trade")
    if exports is not None and imports is not None:
        ex_y, im_y = metrics.yoy(exports, "QUARTERLY"), metrics.yoy(imports, "QUARTERLY")
        q_when, ex_v = last(ex_y)
        _, im_v = last(im_y)
        _, tot_v = last(metrics.yoy(tot, "QUARTERLY") if tot is not None else None)
        panels.append(Panel(
            t("Precios del comercio exterior", "Trade prices"),
            t(f"En el {f.period(q_when, 'QUARTERLY')}, los precios de las exportaciones de bienes variaron {f.pct(ex_v, signed=True)} "
              f"en 12 meses y los de las importaciones {f.pct(im_v, signed=True)}. Los términos de intercambio, "
              f"{f.pct(tot_v, signed=True)}.",
              f"In {f.period(q_when, 'QUARTERLY')}, goods export prices changed {f.pct(ex_v, signed=True)} over 12 months and "
              f"import prices {f.pct(im_v, signed=True)}. The terms of trade, {f.pct(tot_v, signed=True)}."),
            [chart(f, "chart-trade-prices", t("Variación en 12 meses, %", "12-month change, %"),
                   [(t("Exportaciones", "Exports"), ex_y, 1), (t("Importaciones", "Imports"), im_y, 2)],
                   since="2019-01-01", xfmt="quarter", frequency="QUARTERLY", rows=12, fmt=lambda x: f.pct(x, signed=True))],
            t("Índices de precios del comercio exterior del Banco Central (2018 = 100), trimestrales. Los precios de importación "
              "pesan en los costos de las empresas y en los precios de los bienes.",
              "The Banco Central's trade price indices (2018 = 100), quarterly. Import prices feed into firms' costs and goods "
              "prices."),
        ))
    return Section("productor", t("Productores", "Producers"), t(
        "Los precios en las etapas previas al consumidor: lo que reciben los productores y lo que se paga y cobra en el "
        "comercio exterior.",
        "Prices before they reach consumers: what producers receive, and what is paid and charged in foreign trade."),
        panels, grids)


def division_price_changes(d: Data, f: F) -> Grid | None:
    """INE microdata: how many prices changed in the latest month, by division."""
    frame = d.ine("cpi_price_changes_by_division")
    if frame is None or frame.empty:
        return None
    latest = frame[frame["month"] == frame["month"].max()].sort_values("share_changed", ascending=False)
    when = pd.Timestamp(latest["month"].iloc[0])
    t = f.t
    return Grid(
        t(f"Por división, {f.period(when, 'MONTHLY')}", f"By division, {f.period(when, 'MONTHLY')}"),
        [t("División", "Division"), t("Cotizaciones", "Quotes"), t("Cambiaron", "Changed"), t("Subieron", "Rose"),
         t("Bajaron", "Fell"), t("Mediana del cambio", "Median change")],
        [[division_name(f, r["division"]), f.num(r["quotes"], 0), f.pct(r["share_changed"]), f.pct(r["share_up"]),
          f.pct(r["share_down"]), f.pct(r["median_abs_change_pct"])] for _, r in latest.iterrows() if pd.notna(r["division"])],
        t("Sin ponderar. Divisiones con pocas cotizaciones cambian mucho de un mes a otro.",
          "Unweighted. Divisions with few quotes swing from month to month."),
    )


def inflation_page(d: Data, f: F) -> Page:
    from chilelatido.site.momentum import momentum_panel
    from chilelatido.site.underlying import underlying_panel

    t = f.t
    cpi, core, sae_index = d("cpi_yoy"), d("cpi_core_sv_yoy"), d("cpi_sae")
    sae = metrics.yoy(sae_index, "MONTHLY") if sae_index is not None else None
    sections = []
    c_when, c_v = last(cpi)
    _, core_v = last(core)
    _, sae_v = last(sae)

    def measure(name, monthly, yearly):
        m = last(monthly)[1] if monthly is not None else float("nan")
        clean = yearly.dropna() if yearly is not None else pd.Series(dtype=float)
        y = clean.iloc[-1] if len(clean) else float("nan")
        y_ago = clean.iloc[-13] if len(clean) > 12 else float("nan")
        return [name, f.pct(m, signed=True), f.pct(y), f.pct(y_ago)]

    grid = Grid(
        t(f"Medidas de inflación, {f.period(c_when, 'MONTHLY')}, %", f"Inflation measures, {f.period(c_when, 'MONTHLY')}, %"),
        [t("Medida", "Measure"), t("Mensual", "Month"), t("12 meses", "12 months"), t("12 meses, un año antes", "12 months, a year earlier")],
        [measure(t("IPC", "CPI"), d("cpi_var"), cpi),
         measure(t("IPC sin alimentos ni energía (SAE)", "CPI excluding food and energy (SAE)"),
                 metrics.pct_change(sae_index, 1) if sae_index is not None else None, sae),
         measure(t("IPC sin volátiles", "CPI excluding volatile items"),
                 metrics.pct_change(d("cpi_core_sv"), 1) if d("cpi_core_sv") is not None else None, core)],
        t("IPC e IPC sin alimentos ni energía (SAE): series empalmadas del INE. IPC sin volátiles: empalme de la canasta "
          "2023 del Banco Central. Variaciones mensuales sin desestacionalizar.",
          "CPI and CPI excluding food and energy (SAE): INE's spliced series. CPI excluding volatile items: the Banco "
          "Central's 2023-basket splice. Monthly changes are not seasonally adjusted."),
    )
    sections.append(Section("subyacente", t("IPC y subyacente", "CPI and core"), t(
        "La meta del Banco Central es 3% en 12 meses, en un horizonte de dos años.",
        "The Banco Central targets 3% over 12 months, on a two-year horizon."), [Panel(
        t("Inflación total y subyacente", "Headline and core inflation"),
        t(f"El IPC subió {f.pct(c_v)} en los 12 meses a {f.period(c_when, 'MONTHLY')}. Sin alimentos ni energía, "
          f"{f.pct(sae_v)}. Sin volátiles, {f.pct(core_v)}.",
          f"The CPI rose {f.pct(c_v)} in the 12 months to {f.period(c_when, 'MONTHLY')}. Excluding food and energy, "
          f"{f.pct(sae_v)}. Excluding volatile items, {f.pct(core_v)}."),
        [chart(f, "chart-inflation-core", t("Variación en 12 meses, %", "12-month change, %"),
               [(t("IPC", "CPI"), cpi, 1), (t("IPC sin volátiles", "CPI excluding volatile items"), core, 2),
                (t("IPC sin alimentos ni energía (SAE)", "CPI excluding food and energy (SAE)"), sae, 3)],
               since="2018-01-01", refs=[{"name": t("Meta", "Target"), "value": 3}])],
        t("El IPC sin volátiles excluye los precios más volátiles: parte de los alimentos, la energía y otros productos. "
          "El SAE excluye todos los alimentos y la energía. Cada serie usa su propia historia: el INE y el Banco Central "
          "empalman distinto las canastas anteriores.",
          "The CPI excluding volatile items leaves out the most volatile prices: some foods, energy and other products. The "
          "SAE leaves out all food and energy. Each series uses its own history: INE and the Banco Central splice earlier "
          "baskets differently."),
    )] + [p for p in [momentum_panel(d, f), underlying_panel(d, f)] if p is not None] + trend_panels(d, f, cpi), [grid]))

    components = components_section(d, f)
    if components is not None:
        sections.append(components)
    from chilelatido.site.fuel import fuel_section

    fuel = fuel_section(d, f)
    if fuel is not None:
        sections.append(fuel)
    producer = producer_section(d, f)
    if producer is not None:
        sections.append(producer)

    frame = price_setting(d)
    if frame is not None:
        lastrow = frame.iloc[-1]
        month = f.period(frame.index[-1], "MONTHLY")
        size = chart(f, "chart-price-size", t("Tamaño típico de un cambio de precio, % (mediana, en valor absoluto)",
                                             "Typical size of a price change, % (median, absolute)"),
                     [(t("Mediana del cambio", "Median change"), frame["median_abs_change_pct"], 1)], since="2024-01-01", rows=36)
        recent = Grid(t("Últimos meses", "Recent months"),
                      [t("Mes", "Month"), t("Cotizaciones", "Quotes"), t("Cambiaron", "Changed"), t("Subieron", "Rose"),
                       t("Bajaron", "Fell"), t("Mediana del cambio", "Median change")],
                      [[f.period(when, "MONTHLY"), f.num(row["quotes"], 0), f.pct(row["share_changed"]), f.pct(row["share_up"]),
                        f.pct(row["share_down"]), f.pct(row["median_abs_change_pct"])]
                       for when, row in frame.tail(6).iloc[::-1].iterrows()])
        sections.append(Section("precios", t("Cambios de precios", "Price changes"), t(
            "Una medida propia con los microdatos del IPC que publica el INE: cuántos precios cambian cada mes y cuánto.",
            "A house measure from INE's CPI microdata: how many prices change each month, and by how much."), [Panel(
            t("Cuántos precios cambian", "How many prices change"),
            t(f"En {month}, {f.pct(lastrow['share_changed'])} de las cotizaciones comparables cambió de precio respecto del mes "
              f"anterior: {f.pct(lastrow['share_up'])} subió y {f.pct(lastrow['share_down'])} bajó. Entre las que cambiaron, "
              f"el cambio típico fue de {f.pct(lastrow['median_abs_change_pct'])}.",
              f"In {month}, {f.pct(lastrow['share_changed'])} of comparable quotes changed price from the month before: "
              f"{f.pct(lastrow['share_up'])} rose and {f.pct(lastrow['share_down'])} fell. Among those that changed, the "
              f"typical change was {f.pct(lastrow['median_abs_change_pct'])}."),
            [price_setting_chart(d, f, "chart-price-setting-page"), size],
            t(*PRICE_SETTING_NOTE) + t(f" Los microdatos llegan hasta {month}. El INE los publica con rezago.",
                                       f" The microdata run to {month}. INE publishes them with a lag."),
        )], [g for g in (recent, division_price_changes(d, f)) if g is not None]))
        from chilelatido.site.sticky import sticky_panel

        sticky = sticky_panel(d, f)
        if sticky is not None:
            sections[-1].panels.append(sticky)

    surprises = cpi_surprise_table(d)
    if surprises is not None and not surprises.empty:
        sections.append(Section("sorpresas", t("Sorpresas", "Surprises"), t(
            "Cada mes, la Encuesta de Operadores Financieros (EOF) pregunta por la variación del IPC de ese mes. La sorpresa "
            "es la cifra del INE menos la mediana de la última encuesta antes de su publicación.",
            "Each month, the traders' survey (EOF) asks about that month's CPI change. The surprise is INE's figure minus "
            "the median of the last survey before it came out."), [Panel(
            t("IPC: efectivo frente a lo esperado", "CPI: actual against expected"),
            cpi_surprise_sentence(d, f).strip(),
            [chart(f, "chart-cpi-surprise", t("IPC mensual: efectivo menos lo esperado, pp", "Monthly CPI: actual minus expected, pp"),
                   [(t("Sorpresa", "Surprise"), surprises["surprise"], 1, "bars")], since="2023-01-01", unit=" pp",
                   decimals=1, signed=True, fmt=lambda x: f.pp(x))],
            t("Positivo: la inflación del mes superó lo esperado.", "Positive: the month's inflation beat expectations."),
        )], [surprise_grid(f, surprises, t("Últimos meses", "Recent months"), with_survey=True)]))

    e11, e23 = d("eee_infl_11m"), d("eee_infl_23m")
    b2 = breakeven_2y(d)
    b10 = None
    if d("bcp_10y") is not None and d("bcu_10y") is not None:
        both = pd.concat([d("bcp_10y"), d("bcu_10y")], axis=1, join="inner").dropna()
        b10 = both.iloc[:, 0] - both.iloc[:, 1]
    e_when, e23_v = last(e23)
    _, e11_v = last(e11)
    _, b2_v = last(b2)
    _, b10_v = last(b10)
    sections.append(Section("expectativas", t("Expectativas", "Expectations"), t(
        "Cuánta inflación esperan los economistas y las empresas, y cuánta descuentan los bonos.",
        "How much inflation economists and firms expect, and how much bonds price in."), [
        Panel(t("Encuesta de economistas", "Economists' survey"),
              t(f"En la encuesta de {f.period(e_when, 'MONTHLY')}, los economistas esperan una inflación de {f.pct(e11_v)} a 11 "
                f"meses y {f.pct(e23_v)} a 23 meses.",
                f"In the {f.period(e_when, 'MONTHLY')} survey, economists expect inflation of {f.pct(e11_v)} 11 months ahead "
                f"and {f.pct(e23_v)} 23 months ahead."),
              [chart(f, "chart-eee", t("Inflación esperada, %", "Expected inflation, %"),
                     [(t("A 11 meses", "11 months ahead"), e11, 1), (t("A 23 meses", "23 months ahead"), e23, 2)],
                     since="2019-01-01", refs=[{"name": t("Meta", "Target"), "value": 3}])],
              t("Mediana de la Encuesta de Expectativas Económicas (EEE) del Banco Central, fechada por el mes de la encuesta.",
                "Median of the Banco Central's economists' survey (EEE), dated by survey month.")),
        Panel(t("Compensación inflacionaria", "Inflation compensation"),
              t(f"Los mercados compensan una inflación de {f.pct(b2_v, 2)} a 2 años (swaps) y {f.pct(b10_v, 2)} a 10 años (bonos).",
                f"Markets price inflation compensation of {f.pct(b2_v, 2)} over 2 years (swaps) and {f.pct(b10_v, 2)} over 10 "
                f"years (bonds)."),
              [chart(f, "chart-breakevens", t("Tasa en pesos menos tasa en UF, %", "Peso yield minus UF yield, %"),
                     [(t("2 años, swaps", "2 years, swaps"), b2, 1), (t("10 años, bonos", "10 years, bonds"), b10, 2)],
                     since="2023-01-01", xfmt="day", frequency="DAILY", decimals=2,
                     refs=[{"name": t("Meta", "Target"), "value": 3}])],
              t("Incluye premios por plazo y liquidez, y el rezago de la UF frente al IPC: no es una expectativa pura.",
                "Includes term and liquidity premia and the UF's lag behind the CPI: not a pure expectation.")),
    ]))
    from chilelatido.site.sentiment import firms_inflation_panel

    firms = firms_inflation_panel(d, f)
    if firms is not None:
        sections[-1].panels.insert(1, firms)

    sections.append(Section("datos", t("Últimos datos", "Latest readings"), tables=[Table(t("Precios y expectativas", "Prices and expectations"), price_rows(d, f))]))
    from chilelatido.site.composite import composite_section

    composite = composite_section(d, f, "inflation")
    if composite is not None:
        ids = [sec.id for sec in sections]
        sections.insert(ids.index("datos") if "datos" in ids else len(sections), composite)
    from chilelatido.site.tools import calculator_section

    calculator = calculator_section(d, f)
    if calculator is not None:
        ids = [sec.id for sec in sections]
        sections.insert(ids.index("datos") if "datos" in ids else len(sections), calculator)
    return Page("inflacion", t("Inflación", "Inflation"), t(
        "¿Vuelve la inflación al 3%? Medidas subyacentes, qué partes de la canasta la empujan, cuántos precios cambian, las "
        "sorpresas y lo que esperan los mercados.",
        "Is inflation returning to 3%? Core measures, which parts of the basket push it, how many prices change, surprises "
        "and what markets expect."), sections)


# ---------------------------------------------------------------- Mercados


def markets_page(d: Data, f: F) -> Page:
    t = f.t
    sections = []
    path_chart, facts = policy_chart(d, f, "chart-policy-path")
    tpm = d("tpm")
    history = chart(f, "chart-tpm-history", t("TPM, %", "Policy rate, %"), [(t("TPM", "Policy rate (TPM)"), tpm, 1, "step")],
                    since="2015-01-01", xfmt="day", frequency="DAILY", decimals=2, rows=24)
    sections.append(Section("tpm", t("Banco Central", "Banco Central"), t(
        "La tasa de política monetaria (TPM) y lo que el mercado espera de ella.",
        "The monetary policy rate (TPM) and what markets expect of it."), [
        Panel(t("Trayectoria esperada de la TPM", "The priced path of the policy rate"), policy_reading(d, f, facts),
              [path_chart], t(*POLICY_NOTE)),
        Panel(t("La TPM desde 2015", "The policy rate since 2015"), policy_cycle_reading(d, f), [history],
              t("Tasa vigente cada día. Un ciclo es una seguidilla de movimientos en la misma dirección. La TPM real resta "
                "la inflación que esperan los economistas a 11 meses (EEE).",
                "The rate in force each day. A cycle is a run of moves in the same direction. The real policy rate subtracts "
                "the inflation economists expect 11 months ahead (EEE).")),
    ]))

    from chilelatido.site.policy_rules import rules_section

    rules = rules_section(d, f)
    if rules is not None:
        sections.append(rules)
    b2, b10, u10 = d("bcp_2y"), d("bcp_10y"), d("bcu_10y")
    when, v10 = last(b10)
    _, v2 = last(b2)
    _, vu = last(u10)
    # The slope: 10-year minus 2-year nominal yields on the days both traded, in basis points.
    both = pd.concat([b10, b2], axis=1, keys=["ten", "two"], sort=True).dropna() if b2 is not None and b10 is not None else None
    slope = (both["ten"] - both["two"]) * 100 if both is not None and len(both) else None
    slope_es = slope_en = ""
    slope_charts = []
    if slope is not None and len(slope) > 260:
        s_when, s_now = slope.index[-1], float(slope.iloc[-1])
        ago = slope.loc[: s_when - pd.DateOffset(years=1)]
        # Daily slopes are noisy (thin trading); monthly averages decide when the curve was last inverted and are charted.
        monthly = slope.resample("MS").mean().dropna()
        inverted = monthly[monthly < 0]
        slope_es = (f" El {f.day(s_when)}, la tasa a 10 años {'superaba' if s_now >= 0 else 'estaba bajo'} la de 2 años "
                    f"{'en' if s_now >= 0 else 'por'} {f.num(abs(s_now), 0)} pb")
        slope_en = (f" On {f.day(s_when)}, the 10-year yield was {f.num(abs(s_now), 0)} bp "
                    f"{'above' if s_now >= 0 else 'below'} the 2-year")
        if len(ago):
            slope_es += f", frente a {f.num(float(ago.iloc[-1]), 0)} pb un año antes"
            slope_en += f", against {f.num(float(ago.iloc[-1]), 0)} bp a year earlier"
        slope_es += "."
        slope_en += "."
        if s_now >= 0 and len(inverted):
            slope_es += (f" En promedio mensual, la curva estuvo invertida por última vez en "
                         f"{f.period(inverted.index[-1], 'MONTHLY')}.")
            slope_en += f" On monthly averages, the curve was last inverted in {f.period(inverted.index[-1], 'MONTHLY')}."
        slope_charts = [chart(f, "chart-yield-slope", t("10 años menos 2 años, promedio mensual, pb",
                                                        "10 years minus 2 years, monthly average, bp"),
                              [(t("Pendiente (pesos)", "Slope (pesos)"), monthly, 1)], since="2010-01-01",
                              refs=[{"name": "", "value": 0}], decimals=0, unit=t(" pb", " bp"))]
    sections.append(Section("tasas", t("Tasas", "Yields"), t(
        "Bonos del Banco Central y de la Tesorería en el mercado secundario. Las tasas en UF son reales.",
        "Banco Central and Treasury bonds in the secondary market. Yields in UF are real."), [Panel(
        t("Curva de rendimientos", "The yield curve"),
        t(f"Al {f.day(when)}, la tasa nominal a 10 años era {f.pct(v10, 2)}, la de 2 años {f.pct(v2, 2)} y la real a 10 años "
          f"(UF) {f.pct(vu, 2)}." + slope_es,
          f"On {f.day(when)}, the 10-year nominal yield was {f.pct(v10, 2)}, the 2-year {f.pct(v2, 2)} and the 10-year real "
          f"(UF) yield {f.pct(vu, 2)}." + slope_en),
        [chart(f, "chart-yields", t("Tasas de bonos, %", "Bond yields, %"),
               [(t("10 años, pesos", "10 years, pesos"), b10, 1), (t("2 años, pesos", "2 years, pesos"), b2, 2),
                (t("10 años, UF (real)", "10 years, UF (real)"), u10, 3)],
               since="2023-01-01", xfmt="day", frequency="DAILY", decimals=2)] + slope_charts,
        t("BCP/BTP en pesos y BCU/BTU en UF, promedio diario de transacciones. La pendiente usa solo los días en que se "
          "transaron bonos a 2 y a 10 años. Una pendiente negativa (curva invertida) indica tasas largas bajo las cortas.",
          "BCP/BTP in pesos and BCU/BTU in UF, daily average of trades. The slope uses only the days on which both 2- and "
          "10-year bonds traded. A negative slope (an inverted curve) means long rates below short ones."),
    )]))

    from chilelatido.site.long_rates import long_rates_section  # imports this module

    long = long_rates_section(d, f)
    if long is not None:
        sections.append(long)
    risk = sovereign_risk_section(d, f)
    if risk is not None:
        sections.append(risk)

    usd, cu = d("usd_observed"), d.copper()
    u_when, u_v = last(usd)
    c_when, c_v = last(cu)
    lme_from = d.copper_from_cochilco()
    sections.append(Section("peso", t("Peso y cobre", "Peso and copper"), t(
        "El dólar en pesos, el precio del cobre y el tipo de cambio real.",
        "The dollar in pesos, the copper price and the real exchange rate."), [
        Panel(t("Dólar observado", "Observed dollar"),
              t(f"El dólar observado fue ${f.num(u_v, 2)} el {f.day(u_when)}.", f"The observed dollar was ${f.num(u_v, 2)} on {f.day(u_when)}."),
              [level_change(
                  f,
                  chart(f, "chart-usd", t("Pesos por dólar", "Pesos per dollar"), [(t("Dólar observado", "Observed dollar"), usd, 1)],
                        since="2023-01-01", xfmt="day", frequency="DAILY", unit="", decimals=0, fmt=lambda x: f.num(x, 2)),
                  chart(f, "chart-usd-change", t("Pesos por dólar, variación frente al mismo día de un año antes, % (positivo: "
                                                 "peso más débil)", "Pesos per dollar, change from the same day a year earlier, "
                                                 "% (positive: a weaker peso)"),
                        [(t("Dólar observado", "Observed dollar"), year_change(usd, "DAILY"), 1)], since="2023-01-01",
                        xfmt="day", frequency="DAILY", signed=True))],
              t("Un alza es una depreciación del peso.", "A rise is a weaker peso.")),
        Panel(t("Cobre", "Copper"),
              t(f"El precio contado del cobre en la Bolsa de Metales de Londres fue US${f.num(c_v, 2)} la libra el "
                f"{f.day(c_when)}.",
                f"Copper's cash price on the London Metal Exchange was US${f.num(c_v, 2)} a pound on {f.day(c_when)}."),
              [level_change(
                  f,
                  chart(f, "chart-copper", t("Cobre, US$ por libra", "Copper, US$ per pound"), [(t("Cobre", "Copper"), cu, 1)],
                        since="2023-01-01", xfmt="day", frequency="DAILY", unit="", decimals=2),
                  chart(f, "chart-copper-change", t("Cobre, variación frente al mismo día de un año antes, %",
                                                    "Copper, change from the same day a year earlier, %"),
                        [(t("Cobre", "Copper"), year_change(cu, "DAILY"), 1)], since="2023-01-01", xfmt="day",
                        frequency="DAILY", signed=True))],
              t("Cobre grado A, precio contado oficial de la Bolsa de Metales de Londres, que Cochilco publica cada día "
                f"hábil hacia las 10:30 (desde el {f.day(lme_from)}). Antes, el precio de referencia diario del Banco "
                "Central.", "Grade A copper, the London Metal Exchange's official cash price, which Cochilco publishes "
                f"each trading day by about 10:30 Santiago time (since {f.day(lme_from)}). Before, the Banco Central's "
                "daily reference price.") if lme_from is not None
              else t("Cobre refinado, precio de referencia diario del Banco Central.",
                     "Refined copper, the Banco Central's daily reference price.")),
    ] + [panel for panel in (real_exchange_rate_panel(d, f),) if panel is not None]))

    stocks = stocks_section(d, f)
    if stocks is not None:
        sections.append(stocks)
    stress = stress_section(d, f)
    if stress is not None:
        uncertain = uncertainty_panel(d, f)
        if uncertain is not None:
            stress.panels.append(uncertain)
            stress.title = t("Estrés e incertidumbre", "Stress and uncertainty")
        sections.append(stress)
    from chilelatido.site.fci import fci_section

    conditions = fci_section(d, f)
    if conditions is not None:
        sections.append(conditions)
    from chilelatido.site.fiscal import credit_section

    credit = credit_section(d, f)
    if credit is not None:
        sections.append(credit)

    from chilelatido.site.surveys import surveys_section

    surveys = surveys_section(d, f)
    if surveys is not None:
        sections.append(surveys)
    from chilelatido.site.surprise_index import surprises_section

    surprise = surprises_section(d, f)
    if surprise is not None:
        sections.append(surprise)
    sections.append(Section("datos", t("Últimos datos", "Latest readings"), tables=[Table(t("Política monetaria y mercados", "Policy and markets"), market_rows(d, f))]))
    return Page("mercados", t("Mercados", "Markets"), t(
        "¿Qué esperan los mercados para la TPM? La trayectoria que incorporan los precios, la curva de tasas, el peso, "
        "el cobre, las acciones, un índice de condiciones financieras y las sorpresas frente a las encuestas.",
        "What do markets expect for the policy rate? The path priced in, the yield curve, the peso, copper, stocks, a "
        "financial conditions index and surprises against the surveys."), sections)


def policy_cycle_reading(d: Data, f: F) -> str:
    """What the policy rate has done: the current run of moves, the one before it, and the real rate."""
    t = f.t
    tpm = d("tpm")
    if tpm is None:
        return ""
    cycles = metrics.policy_cycles(tpm)
    if not cycles:
        return ""
    now = cycles[-1]
    level = float(tpm.dropna().iloc[-1])
    up = now.direction > 0
    size = f.num(abs(now.to_level - now.from_level) * 100, 0)
    prev = cycles[-2] if len(cycles) > 1 else None
    if prev is not None:
        p_es, p_en = ("alzas", "hikes") if prev.direction > 0 else ("recortes", "cuts")
        p_count_es = f"{prev.moves} {p_es}" if prev.moves > 1 else ("un alza" if prev.direction > 0 else "un recorte")
        p_count_en = f"{prev.moves} {p_en}" if prev.moves > 1 else ("one hike" if prev.direction > 0 else "one cut")
        span_es = (f", del {f.day(prev.start)} al {f.day(prev.end)}," if prev.moves > 1 else f" el {f.day(prev.start)},")
        span_en = (f", from {f.day(prev.start)} to {f.day(prev.end)}," if prev.moves > 1 else f" on {f.day(prev.start)},")
    if now.moves == 1:
        text_es = f"La TPM está en {f.pct(level, 2)} desde el {f.day(now.end)}, tras {'un alza' if up else 'un recorte'} de {size} pb."
        text_en = f"The policy rate has been {f.pct(level, 2)} since {f.day(now.end)}, after a {size} bp {'hike' if up else 'cut'}."
        if prev is not None:
            text_es += (f" Fue el primer movimiento después de {p_count_es}{span_es} que la habían llevado de "
                        f"{f.pct(prev.from_level, 2)} a {f.pct(prev.to_level, 2)}.")
            text_en += (f" It was the first move after {p_count_en}{span_en} which had taken it from "
                        f"{f.pct(prev.from_level, 2)} to {f.pct(prev.to_level, 2)}.")
    else:
        text_es = (f"La TPM está en {f.pct(level, 2)}: {now.moves} {'alzas' if up else 'recortes'} desde el {f.day(now.start)}, "
                   f"que suman {size} pb.")
        text_en = (f"The policy rate is {f.pct(level, 2)}: {now.moves} {'hikes' if up else 'cuts'} since {f.day(now.start)}, "
                   f"adding up to {size} bp.")
        if prev is not None:
            text_es += f" Antes hubo {p_count_es}{span_es} de {f.pct(prev.from_level, 2)} a {f.pct(prev.to_level, 2)}."
            text_en += f" Before that came {p_count_en}{span_en} from {f.pct(prev.from_level, 2)} to {f.pct(prev.to_level, 2)}."
    expected = d("eee_infl_11m")
    if expected is not None and len(expected):
        e_when, e_v = last(expected)
        text_es += (f" Descontada la inflación esperada a 11 meses ({f.pct(e_v)}, EEE de {f.period(e_when, 'MONTHLY')}), la TPM real "
                    f"es {f.pct(level - e_v, 2)}.")
        text_en += (f" Net of expected inflation 11 months ahead ({f.pct(e_v)}, {f.period(e_when, 'MONTHLY')} EEE), the real policy "
                    f"rate is {f.pct(level - e_v, 2)}.")
    return t(text_es, text_en)


def stress_section(d: Data, f: F) -> Section | None:
    """The Banco Central's local financial stress index (BDE, daily) and its two components."""
    t = f.t
    total, fx, sovereign = d("stress_local"), d("stress_fx"), d("stress_sovereign")
    if total is None or len(total) < 500:
        return None
    when, value = last(total)
    share = float((total <= value).mean() * 100)
    year_ago = metrics.value_days_ago(total, 365)
    peak_when = total.idxmax()
    parts_es = parts_en = ""
    if fx is not None and sovereign is not None and when in fx.index and when in sovereign.index:
        parts_es = f" ({f.num(fx[when], 2)} del tipo de cambio y {f.num(sovereign[when], 2)} de la tasa soberana)"
        parts_en = f" ({f.num(fx[when], 2)} from the exchange rate and {f.num(sovereign[when], 2)} from the sovereign rate)"
    weekly = {name: s.resample("W-FRI").mean().dropna() for name, s in
              ((t("Total", "Total"), total), (t("Tipo de cambio", "Exchange rate"), fx), (t("Tasa soberana", "Sovereign rate"), sovereign))
              if s is not None}
    return Section("estres", t("Estrés financiero", "Financial stress"), t(
        "Una medida diaria de tensión en los mercados locales.", "A daily gauge of strain in local markets."), [Panel(
        t("Índice de estrés financiero local", "Local financial stress index"),
        t(f"El índice de estrés local del Banco Central marcó {f.num(value, 2)} el {f.day(when)}{parts_es}: más alto que en el "
          f"{f.num(share, 0)}% de los días desde 2007, frente a {f.num(year_ago, 2)} un año antes. Su máximo fue "
          f"{f.num(total.max(), 2)}, el {f.day(peak_when)}.",
          f"The Banco Central's local stress index stood at {f.num(value, 2)} on {f.day(when)}{parts_en}: higher than on "
          f"{f.num(share, 0)}% of days since 2007, against {f.num(year_ago, 2)} a year earlier. Its peak was "
          f"{f.num(total.max(), 2)}, on {f.day(peak_when)}."),
        [chart(f, "chart-stress", t("Índice, promedios semanales (más alto, más estrés)", "Index, weekly averages (higher, more stress)"),
               [(name, s, i + 1) for i, (name, s) in enumerate(weekly.items())], since="2008-01-01", xfmt="day",
               frequency="DAILY", unit="", decimals=2)],
        t("Índice de stress local del Banco Central de Chile, diario: la suma de sus componentes de tipo de cambio y de tasa "
          "soberana. El gráfico usa promedios semanales.",
          "The Banco Central de Chile's local stress index, daily: the sum of its exchange-rate and sovereign-rate components. "
          "The chart uses weekly averages."),
    )])


def uncertainty_panel(d: Data, f: F) -> Panel | None:
    """The Banco Central's daily economic uncertainty index (IDIE, 30-day average) and the economic policy uncertainty
    indices for Chile and the world (monthly), as the BDE publishes them."""
    t = f.t
    daily = d("idie")
    if daily is None or len(daily) < 400:
        return None
    smooth = daily.sort_index().rolling(30, min_periods=20).mean().dropna()
    when, value = last(smooth)
    share = float((smooth <= value).mean() * 100)
    reading_es = (f"El índice diario de incertidumbre económica del Banco Central promedió {f.num(value, 0)} en los 30 días al "
                  f"{f.day(when)}: más que en el {f.num(share, 0)}% de los días desde {smooth.index[0].year} (su mediana es "
                  f"{f.num(float(smooth.median()), 0)}).")
    reading_en = (f"The Banco Central's daily economic uncertainty index averaged {f.num(value, 0)} in the 30 days to "
                  f"{f.day(when)}: higher than on {f.num(share, 0)}% of days since {smooth.index[0].year} (its median is "
                  f"{f.num(float(smooth.median()), 0)}).")
    charts = [chart(f, "chart-uncertainty-daily", t("Índice diario de incertidumbre económica, promedio de 30 días",
                                                    "Daily economic uncertainty index, 30-day average"),
                    [(t("Incertidumbre (IDIE)", "Uncertainty (IDIE)"), smooth.resample("W-FRI").last().dropna(), 1)],
                    since="2012-01-01", xfmt="day", frequency="DAILY", unit="", decimals=0)]
    chile, world = d("epu_chile"), d("epu_global")
    if chile is not None and len(chile) > 24:
        c_when, c_value = last(chile)
        reading_es += (f" El índice de incertidumbre de política económica para Chile, basado en noticias de prensa, marcó "
                       f"{f.num(c_value, 0)} en {f.period(c_when, 'MONTHLY')} (mediana desde {chile.index[0].year}: "
                       f"{f.num(float(chile.median()), 0)}).")
        reading_en += (f" The economic policy uncertainty index for Chile, based on newspaper coverage, stood at "
                       f"{f.num(c_value, 0)} in {f.period(c_when, 'MONTHLY')} (median since {chile.index[0].year}: "
                       f"{f.num(float(chile.median()), 0)}).")
        lines = [(t("Chile", "Chile"), chile, 1)] + ([(t("Mundial", "Global"), world, 2)] if world is not None else [])
        charts.append(chart(f, "chart-uncertainty-policy", t("Incertidumbre de política económica, índice",
                                                             "Economic policy uncertainty, index"),
                            lines, since="2015-01-01", unit="", decimals=0))
    return Panel(
        t("Incertidumbre", "Uncertainty"), t(reading_es, reading_en), charts,
        t("Índice diario de incertidumbre económica (IDIE) del Banco Central de Chile. Índices de incertidumbre de política "
          "económica (EPU) de Chile y mundial, que republica la BDE. Más alto, más incertidumbre.",
          "The Banco Central de Chile's daily economic uncertainty index (IDIE). The economic policy uncertainty (EPU) indices "
          "for Chile and the world, republished in the BDE. Higher means more uncertainty."),
    )


def real_exchange_rate_panel(d: Data, f: F) -> Panel | None:
    """The Banco Central's real exchange rate (TCR) against its average of the last 20 years."""
    t = f.t
    rer = d("rer")
    if rer is None or len(rer) < 240:
        return None
    when, value = last(rer)
    window = rer[rer.index > when - pd.DateOffset(years=20)]
    average = float(window.mean())
    gap = (value / average - 1) * 100
    side_es = "más depreciado" if gap > 0 else "más apreciado"
    side_en = "weaker" if gap > 0 else "stronger"
    return Panel(
        t("Tipo de cambio real", "Real exchange rate"),
        t(f"En {f.period(when, 'MONTHLY')}, el tipo de cambio real estaba {f.pct(abs(gap))} "
          f"{'por encima' if gap > 0 else 'por debajo'} de su promedio de los últimos 20 años: un peso {side_es} que lo habitual "
          f"frente a las monedas de los socios comerciales, descontadas las inflaciones.",
          f"In {f.period(when, 'MONTHLY')}, the real exchange rate was {f.pct(abs(gap))} {'above' if gap > 0 else 'below'} its "
          f"average of the last 20 years: a {side_en} peso than usual against trading partners' currencies, after inflation."),
        [chart(f, "chart-rer", t("Índice, 1986 = 100", "Index, 1986 = 100"), [(t("Tipo de cambio real", "Real exchange rate"), rer, 1)],
               since="2006-01-01", unit="", decimals=1,
               refs=[{"name": t("Promedio de 20 años", "20-year average"), "value": round(average, 1)}])],
        t("Índice TCR del Banco Central: el peso frente a una canasta de monedas, ajustado por las inflaciones. Un alza es una "
          "depreciación real del peso.",
          "The Banco Central's TCR index: the peso against a basket of currencies, adjusted for inflation. A rise is a real "
          "depreciation of the peso."),
    )


# ---------------------------------------------------------------- Internacional

ECONOMIES = [  # key suffix, Spanish, English
    ("chl", "Chile", "Chile"),
    ("per", "Perú", "Peru"),
    ("col", "Colombia", "Colombia"),
    ("mex", "México", "Mexico"),
    ("bra", "Brasil", "Brazil"),
    ("usa", "Estados Unidos", "United States"),
    ("eur", "Zona euro", "Euro area"),
    ("chn", "China", "China"),
]
PACIFIC = ["chl", "per", "col", "mex"]  # the Pacific Alliance, charted over time


def international_page(d: Data, f: F) -> Page:
    t = f.t
    sections = []
    names = {k: t(es, en) for k, es, en in ECONOMIES}

    def latest(key):
        s = d(key)
        when, value = last(s)
        return value, (f.period(when, d.freq(key) or "MONTHLY") if when is not None else DASH)

    gdp_items, cpi_items = [], []
    for code, _, _ in ECONOMIES:
        g, g_period = latest(f"intl_gdp_{code}")
        gdp_items.append((names[code], g, g_period, code == "chl"))
        c, c_period = latest("cpi_yoy" if code == "chl" else f"intl_cpi_{code}")
        cpi_items.append((names[code], c, c_period, code == "chl"))

    gdp_lines = [(names[c], d(f"intl_gdp_{c}"), i + 1) for i, c in enumerate(PACIFIC)]
    sections.append(Section("crecimiento", t("Crecimiento", "Growth"), t(
        "Variación del PIB frente al mismo trimestre del año anterior.", "GDP change against the same quarter a year earlier."),
        [Panel(t("Chile y la Alianza del Pacífico", "Chile and the Pacific Alliance"), "",
               [chart(f, "chart-intl-gdp", t("PIB, variación en 12 meses, %", "GDP, 12-month change, %"), gdp_lines,
                      since="2022-01-01", xfmt="quarter", frequency="QUARTERLY", rows=12, fmt=lambda x: f.pct(x, signed=True))],
               t("Datos de cada país recopilados por el Banco Central de Chile.", "Each country's data as compiled by the Banco Central de Chile."))],
        bars=[bar_table(f, t("Último dato", "Latest reading"), gdp_items)], side=True))

    cpi_lines = [(names[c], d("cpi_yoy" if c == "chl" else f"intl_cpi_{c}"), i + 1) for i, c in enumerate(PACIFIC)]
    sections.append(Section("inflacion", t("Inflación", "Inflation"), t(
        "Variación del IPC en 12 meses. Las metas son de 3% en Chile, Colombia y México, y de 2% en Perú, Estados Unidos y la zona euro.",
        "CPI change over 12 months. Targets are 3% in Chile, Colombia and Mexico, and 2% in Peru, the United States and the euro area."),
        [Panel(t("Chile y la Alianza del Pacífico", "Chile and the Pacific Alliance"), "",
               [chart(f, "chart-intl-cpi", t("IPC, variación en 12 meses, %", "CPI, 12-month change, %"), cpi_lines,
                      since="2021-01-01")],
               t("Chile: IPC del INE. Resto: datos de cada país recopilados por el Banco Central de Chile.",
                 "Chile: INE's CPI. Others: each country's data as compiled by the Banco Central de Chile."))],
        bars=[bar_table(f, t("Último dato", "Latest reading"), cpi_items, signed=False)], side=True))

    unemp_key = {code: ("unemployment" if code == "chl" else f"intl_unemp_{code}") for code, _, _ in ECONOMIES}
    if sum(d(key) is not None for key in unemp_key.values()) >= 4:
        unemp_items = []
        for code, _, _ in ECONOMIES:
            u, u_period = latest(unemp_key[code])
            unemp_items.append((names[code], u, u_period, code == "chl"))
        unemp_lines = [(names[c], d(unemp_key[c]), i + 1) for i, c in enumerate(PACIFIC) if d(unemp_key[c]) is not None]
        sections.append(Section("desempleo", t("Desempleo", "Unemployment"), t(
            "La tasa de desempleo de cada país según su propia encuesta. Las definiciones y los ajustes estacionales "
            "difieren, así que conviene comparar tendencias más que niveles.",
            "Each country's unemployment rate from its own survey. Definitions and seasonal adjustment differ, so trends "
            "compare better than levels."),
            [Panel(t("Chile y la Alianza del Pacífico", "Chile and the Pacific Alliance"), "",
                   [chart(f, "chart-intl-unemployment", t("Tasa de desempleo, %", "Unemployment rate, %"), unemp_lines,
                          since="2019-01-01")],
                   t("Chile: tasa desestacionalizada del INE. Resto: datos de cada país recopilados por el Banco Central de Chile.",
                     "Chile: INE's seasonally adjusted rate. Others: each country's data as compiled by the Banco Central de "
                     "Chile."))],
            bars=[bar_table(f, t("Último dato", "Latest reading"), unemp_items, signed=False)], side=True))

    tpm, fed = d("tpm"), d("us_policy_rate")
    if tpm is not None and fed is not None:
        when, tv = last(tpm)
        _, fv = last(fed)
        gap = (tv - fv) * 100
        sections.append(Section("tasas", t("Tasas de política", "Policy rates"), t(
            "Las tasas de política de los bancos centrales de la región, la Reserva Federal y el Banco Central Europeo, y "
            "en qué parte de su ciclo está cada uno.",
            "The policy rates of the region's central banks, the Federal Reserve and the European Central Bank, and where "
            "each stands in its cycle."), [Panel(
            t("La TPM y la Reserva Federal", "The TPM and the Federal Reserve"),
            t(f"La TPM ({f.pct(tv, 2)}) está {f.num(abs(gap), 0)} pb {'por encima' if gap >= 0 else 'por debajo'} del límite superior "
              f"del rango de la Reserva Federal ({f.pct(fv, 2)}).",
              f"The TPM ({f.pct(tv, 2)}) is {f.num(abs(gap), 0)} bp {'above' if gap >= 0 else 'below'} the top of the Federal "
              f"Reserve's range ({f.pct(fv, 2)})."),
            [chart(f, "chart-tpm-fed", t("Tasas de política monetaria, %", "Policy rates, %"),
                   [(t("TPM (Chile)", "TPM (Chile)"), tpm, 1, "step"), (t("Fed, límite superior", "Fed, upper bound"), fed, 2, "step")],
                   since="2019-01-01", xfmt="day", frequency="DAILY", decimals=2)],
            t("Tasas de política vigentes cada día: la TPM del Banco Central de Chile y el límite superior del rango de la "
              "Reserva Federal. La diferencia entre ambas es uno de los factores que pesan en el tipo de cambio.",
              "Policy rates in force each day: the Banco Central de Chile's TPM and the upper end of the Federal Reserve's "
              "range. The gap between them is one of the factors that bear on the exchange rate."),
        )], side=True))  # with the region's rates (below), the charts on one half and the real-rate table on the other

    peers = peer_rates_panel(d, f, names)
    if peers is not None:
        panel, table = peers
        cycles, sentence = policy_cycle_table(d, f, names)
        panel.reading += sentence
        for sec in sections:
            if sec.id == "tasas":
                sec.panels.insert(0, panel)
                sec.bars.append(table)
                if cycles is not None:
                    sec.bars.append(cycles)
                break
    from chilelatido.site.currencies import currencies_section  # imports this module
    currencies = currencies_section(d, f)
    if currencies is not None:
        sections.append(currencies)
    from chilelatido.site.world import world_markets_section  # imports this module

    from chilelatido.site.weo import compare_section

    world, compare = world_markets_section(d, f), compare_section(d, f)
    # The page opens with the world's markets, then the comparison of economies the reader picks.
    sections[:0] = [s for s in (world, compare) if s is not None]
    return Page("internacional", t("Internacional", "International"), t(
        "Chile frente a sus vecinos y las grandes economías: crecimiento, inflación, tasas y monedas, y los mercados "
        "globales.",
        "Chile against its neighbors and the large economies: growth, inflation, rates and currencies, and world "
        "markets."), sections)


def peer_rates_panel(d: Data, f: F, names: dict):
    """Policy rates of Chile and its neighbors over time, and every economy's policy rate minus its latest 12-month
    inflation (an ex post real rate), as (panel, bar table), or None."""
    t = f.t
    # China is left out: the rate the BDE carries for it is the old one-year benchmark, no longer the policy tool.
    policy = {"chl": d("tpm"), "usa": d("us_policy_rate"), **{c: d(f"intl_policy_{c}") for c in ("per", "col", "mex", "bra", "eur")}}
    if sum(s is not None for s in policy.values()) < 5:
        return None
    items = []
    for code, _, _ in ECONOMIES:
        if code not in policy:
            continue
        rate, cpi = policy.get(code), d("cpi_yoy" if code == "chl" else f"intl_cpi_{code}")
        if rate is None or cpi is None or rate.dropna().empty or cpi.dropna().empty:
            items.append((names[code], float("nan"), "", code == "chl"))
            continue
        r_v, c_when, c_v = float(rate.dropna().iloc[-1]), cpi.dropna().index[-1], float(cpi.dropna().iloc[-1])
        items.append((names[code], r_v - c_v, t(f"{f.pct(r_v, 2)} menos {f.pct(c_v)} ({f.short_period(c_when, 'MONTHLY')})",
                                                f"{f.pct(r_v, 2)} minus {f.pct(c_v)} ({f.short_period(c_when, 'MONTHLY')})"),
                      code == "chl"))
    table = bar_table(f, t("Tasa de política menos la inflación en 12 meses, puntos", "Policy rate minus 12-month inflation, points"),
                      items, signed=True, fmt=lambda v: f.num(v, 1, signed=True),
                      head=[t("Economía", "Economy"), t("Real ex post", "Real, ex post"), t("Cálculo", "Calculation")],
                      note=t("La tasa de política vigente menos la inflación en 12 meses más reciente de cada país: una tasa real "
                             "mirando hacia atrás. En azul, Chile.",
                             "The policy rate in force minus each country's latest 12-month inflation: a backward-looking real "
                             "rate. In blue, Chile."))
    lines = [(names[c], policy[c], i + 1, "step") for i, c in enumerate(PACIFIC) if policy.get(c) is not None]
    latest = {c: float(policy[c].dropna().iloc[-1]) for c in PACIFIC if policy.get(c) is not None and not policy[c].dropna().empty}
    text_es = ", ".join(f"{names[c]} {f.pct(v, 2)}" for c, v in latest.items())
    panel = Panel(
        t("Las tasas de la región", "Rates in the region"),
        t(f"Tasas de política vigentes: {text_es}.", f"Policy rates in force: {text_es}."),
        [chart(f, "chart-peer-policy", t("Tasas de política monetaria, %", "Policy rates, %"), lines, since="2021-01-01",
               xfmt="day", frequency="DAILY", decimals=2)],
        t("Tasas de cada banco central recopiladas por el Banco Central de Chile.",
          "Each central bank's rate as compiled by the Banco Central de Chile."),
    )
    return panel, table


CYCLE_ACTIVE_DAYS = 183  # a bank that moved in the last six months is in its cycle, otherwise it is pausing
CYCLE_BANKS = ["chl", "usa", "eur", "per", "col", "mex", "bra"]  # China's BDE rate is no longer its policy tool


def policy_cycle_table(d: Data, f: F, names: dict):
    """Where each central bank stands in its policy cycle: the run of moves in the same direction that ends with its
    last move (metrics.policy_cycles), how much it has moved the rate, and whether it moved in the last six months.
    Returns (bar table, sentence in the reader's language) or (None, "")."""
    t = f.t
    policy = {"chl": d("tpm"), "usa": d("us_policy_rate"), **{c: d(f"intl_policy_{c}") for c in ("per", "col", "mex", "bra", "eur")}}
    in_sentence = {"usa": t("Estados Unidos", "the United States"), "eur": t("la zona euro", "the euro area")}
    items, up, down = [], [], []
    for code in CYCLE_BANKS:
        s = policy.get(code)
        if s is None or s.dropna().empty:
            continue
        s = s.dropna()
        cycles = metrics.policy_cycles(s)
        if not cycles:
            continue
        c = cycles[-1]
        hikes = c.direction > 0
        since = f.period(c.start, "MONTHLY")
        if (s.index[-1] - c.end).days <= CYCLE_ACTIVE_DAYS:
            (up if hikes else down).append(in_sentence.get(code, names[code]))
            if c.moves == 1:
                detail = t(f"{'Un alza' if hikes else 'Un recorte'} en {since}", f"One {'hike' if hikes else 'cut'} in {since}")
            else:
                detail = t(f"{c.moves} {'alzas' if hikes else 'recortes'} desde {since}",
                           f"{c.moves} {'hikes' if hikes else 'cuts'} since {since}")
        else:
            detail = t(f"Sin cambios desde {f.period(c.end, 'MONTHLY')}", f"No change since {f.period(c.end, 'MONTHLY')}")
        items.append((names[code], (c.to_level - c.from_level) * 100, detail, code == "chl"))
    if len(items) < 5:
        return None, ""
    table = bar_table(f, t("Ciclo de cada banco central: cuánto ha movido su tasa, pb", "Each central bank's cycle: how far it has moved its rate, bp"),
                      items, signed=True, fmt=lambda v: f.num(v, 0, signed=True),
                      head=[t("Economía", "Economy"), t("Ciclo", "Cycle"), t("Movimientos", "Moves")],
                      note=t("Un ciclo es una seguidilla de movimientos de la tasa en la misma dirección. La barra suma los del "
                             "último ciclo de cada banco central. Si no movió su tasa en los últimos seis meses, la tabla dice "
                             "desde cuándo. Zona euro: la tasa de depósito. Estados Unidos: el límite superior del rango. En "
                             "azul, Chile.",
                             "A cycle is a run of moves of the rate in the same direction. The bar adds up those of each "
                             "central bank's latest cycle. If it has not moved its rate in the last six months, the table says "
                             "since when. Euro area: the deposit rate. United States: the top of the range. In blue, Chile."))

    def listed(names_: list[str]) -> str:
        if len(names_) == 1:
            return names_[0]
        return ", ".join(names_[:-1]) + t(" y ", " and ") + names_[-1]

    parts_es, parts_en = [], []
    if up:
        parts_es.append(f"{'subió' if len(up) == 1 else 'subieron'} su tasa {listed(up)}")
        parts_en.append(f"{listed(up)} raised {'its rate' if len(up) == 1 else 'their rates'}")
    if down:
        verb = "bajó" if len(down) == 1 else "bajaron"
        parts_es.append(f"la {verb} {listed(down)}" if up else f"{verb} su tasa {listed(down)}")
        parts_en.append(f"{listed(down)} cut {'its rate' if len(down) == 1 else 'theirs' if up else 'their rates'}")
    if not parts_es:
        return table, ""
    sentence = t(" En los últimos seis meses, " + ", y ".join(parts_es) + ".",
                 " Over the last six months, " + ", and ".join(parts_en) + ".")
    return table, sentence


def section_pages(d: Data, f: F) -> list[Page]:
    from chilelatido.site.fiscal import fiscal_page
    from chilelatido.site.risk import risk_page
    from chilelatido.site.trade import trade_page

    return [activity_page(d, f), jobs_page(d, f), inflation_page(d, f), markets_page(d, f), trade_page(d, f),
            fiscal_page(d, f), risk_page(d, f), international_page(d, f)]


EMBIG_PEERS = [("chile", "Chile", "Chile", 1), ("peru", "Perú", "Peru", 2), ("colombia", "Colombia", "Colombia", 3),
               ("mexico", "México", "Mexico", 4)]


def sovereign_risk_section(d: Data, f: F) -> Section | None:
    """Sovereign spreads: JP Morgan's EMBIG for Chile and its Pacific Alliance peers, from Peru's central bank. Public CDS
    quotes for Chile do not exist (they are commercial data), so this is the public measure of the same risk."""
    t = f.t
    frame = d.embig()
    if frame is None or "chile" not in frame or frame["chile"].dropna().empty:
        return None
    chile = frame["chile"].dropna()
    when, value = chile.index[-1], float(chile.iloc[-1])
    month_ago = metrics.value_days_ago(chile, 30)
    year_ago = metrics.value_days_ago(chile, 365)
    peers = sorted((float(frame[key].dropna().iloc[-1]), es, en) for key, es, en, _ in EMBIG_PEERS
                   if key != "chile" and key in frame and not frame[key].dropna().empty and frame[key].dropna().index[-1] == when)
    lowest = all(value <= v for v, *_ in peers)
    peers_es = ", ".join(f"{es} {f.num(v, 0)} pb" for v, es, _ in peers)
    peers_en = ", ".join(f"{en} {f.num(v, 0)} bp" for v, _, en in peers)
    rank_es = (f" Era el menor entre sus pares de la Alianza del Pacífico: {peers_es}." if lowest and peers
               else f" Sus pares de la Alianza del Pacífico: {peers_es}." if peers else "")
    rank_en = (f" It was the lowest among its Pacific Alliance peers: {peers_en}." if lowest and peers
               else f" Its Pacific Alliance peers: {peers_en}." if peers else "")
    reading = t(
        f"El {f.day(when)}, los bonos soberanos de Chile en dólares rendían {f.num(value, 0)} pb más que los del Tesoro de "
        f"EE.UU. (spread EMBIG), frente a {f.num(month_ago, 0)} pb un mes antes y {f.num(year_ago, 0)} pb un año antes."
        + rank_es,
        f"On {f.day(when)}, Chile's dollar sovereign bonds yielded {f.num(value, 0)} bp more than US Treasuries (EMBIG "
        f"spread), against {f.num(month_ago, 0)} bp a month earlier and {f.num(year_ago, 0)} bp a year earlier." + rank_en)
    lines = [(t(es, en), frame[key], slot) for key, es, en, slot in EMBIG_PEERS if key in frame]
    return Section("riesgo", t("Riesgo soberano", "Sovereign risk"), t(
        "Cuánto más rinden los bonos del Estado en dólares que los del Tesoro de EE.UU.: el premio que piden los inversionistas "
        "por el riesgo de crédito del país.",
        "How much more the government's dollar bonds yield than US Treasuries: the premium investors ask for the country's "
        "credit risk."), [Panel(
        t("Spread soberano (EMBIG)", "Sovereign spread (EMBIG)"),
        reading,
        [chart(f, "chart-embig", t("Spread EMBIG, puntos básicos", "EMBIG spread, basis points"), lines, since="2020-01-01",
               start="1998-01-01", xfmt="day", frequency="DAILY", unit=t(" pb", " bp"), decimals=0)],
        t("EMBI Global de JP Morgan, que publica el Banco Central de Reserva del Perú (BCRPData), con unos tres días hábiles "
          "de rezago: la diferencia entre el rendimiento de los bonos soberanos en dólares de cada país y el de bonos del "
          "Tesoro de EE.UU. comparables. No es el CDS: las cotizaciones de los CDS soberanos son datos comerciales, sin una "
          "fuente pública gratuita. Ambos miden el riesgo de crédito del país y suelen moverse juntos. Antes de 2016, las "
          "series anteriores del BCRP, que en los días en que coinciden difieren en a lo más 2 pb para Chile y 10 pb para "
          "México. Promedios mensuales antes de los últimos seis años.",
          "JP Morgan's EMBI Global, published by Peru's central bank (BCRPData) about three business days late: the yield on "
          "each country's dollar sovereign bonds minus that on comparable US Treasuries. It is not the CDS: sovereign CDS "
          "quotes are commercial data with no free public source. Both measure the country's credit risk and usually move "
          "together. Before 2016, the BCRP's earlier series, which on the days both exist differ by at most 2 bp for Chile "
          "and 10 bp for Mexico. Monthly averages before the last six years."),
    )])


def stocks_section(d: Data, f: F) -> Section | None:
    """The IPSA: daily closes when the licensed file is there, else the Banco Central's monthly averages."""
    t = f.t
    daily, monthly = d.ipsa_daily(), d("ipsa")
    if daily is not None:
        when, value = last(daily)
        year_ago = metrics.value_days_ago(daily, 365)
        last_year = daily[daily.index.year < when.year]
        ytd = (value / last_year.iloc[-1] - 1) * 100 if len(last_year) else float("nan")
        over_year = f.pct((value / year_ago - 1) * 100, 1, signed=True)
        if d.ipsa_source() == "cmf":
            reading = t(f"Según la estimación diaria, el IPSA estaba en {f.num(value, 0)} puntos el {f.day(when)}: {over_year} "
                        f"en un año y {f.pct(ytd, 1, signed=True)} en lo que va de {when.year}.",
                        f"By the daily estimate, the IPSA stood at {f.num(value, 0)} points on {f.day(when)}: {over_year} over a "
                        f"year and {f.pct(ytd, 1, signed=True)} so far in {when.year}.")
            title = t("IPSA, puntos, estimación diaria", "IPSA, points, daily estimate")
            note = t("Estimación de Latido: el valor cuota diario del fondo ETF It Now MSCI IPSA, que sigue al índice, "
                     "publicado por la CMF, escalado cada mes para que su promedio sea el IPSA mensual del Banco Central. "
                     "Después del último mes publicado sigue al fondo. Desde el 1 de septiembre de 2026 el índice lo calcula "
                     "MSCI, en reemplazo de S&P Dow Jones Indices.",
                     "Latido's estimate: the daily share value of the ETF It Now MSCI IPSA fund, which follows the index, "
                     "published by the CMF, scaled each month so that its average is the Banco Central's monthly IPSA. After "
                     "the last published month it follows the fund. Since September 1, 2026 MSCI calculates the index, "
                     "replacing S&P Dow Jones Indices.")
        else:
            reading = t(f"El IPSA cerró en {f.num(value, 0)} puntos el {f.day(when)}: {over_year} en un año y "
                        f"{f.pct(ytd, 1, signed=True)} en lo que va de {when.year}.",
                        f"The IPSA closed at {f.num(value, 0)} points on {f.day(when)}: {over_year} over a year and "
                        f"{f.pct(ytd, 1, signed=True)} so far in {when.year}.")
            title = t("IPSA, puntos, cierre diario", "IPSA, points, daily close")
            first = daily.index[0]
            note = t(f"Cierres oficiales del boletín diario de la Bolsa de Santiago, dueña del índice, desde el {f.day(first)}. "
                     "Antes, promedios mensuales del Banco Central. Desde el 1 de septiembre de 2026 el índice lo calcula "
                     "MSCI, en reemplazo de S&P Dow Jones Indices. Como son datos de un índice con licencia, se muestran "
                     "pero no se ofrecen para descarga.",
                     f"Official closes from the daily bulletin of the Santiago exchange, which owns the index, since "
                     f"{f.day(first)}. Before that, the Banco Central's monthly averages. Since September 1, 2026 MSCI "
                     "calculates the index, replacing S&P Dow Jones Indices. As licensed index data, they are shown but not "
                     "offered for download.")
        return Section("acciones", t("Acciones", "Stocks"), t(
        "El IPSA, el índice de las principales acciones de la Bolsa de Santiago.",
        "The IPSA, the index of the Santiago exchange's main stocks."), [Panel(
            t("IPSA", "IPSA"), reading,
            [level_change(
                f,
                chart(f, "chart-ipsa", title, [("IPSA", d.ipsa_history() if d.ipsa_source() == "bolsa" else daily, 1)],
                      since=f"{when.year - 2}-01-01", xfmt="day", frequency="DAILY", unit="", decimals=0,
                      download=d.ipsa_source() == "cmf"),  # licensed closes may be shown, not passed on
                chart(f, "chart-ipsa-change", t("IPSA, variación frente al mismo día de un año antes, %",
                                                "IPSA, change from the same day a year earlier, %"),
                      [("IPSA", year_change(daily, "DAILY"), 1)], since=f"{when.year - 2}-01-01", xfmt="day",
                      frequency="DAILY", signed=True, download=d.ipsa_source() == "cmf"))],
            note,
        )])
    if monthly is None:
        return None
    i_when, i_v = last(monthly)
    return Section("acciones", t("Acciones", "Stocks"), t(
        "El IPSA, el índice de las principales acciones de la Bolsa de Santiago.",
        "The IPSA, the index of the Santiago exchange's main stocks."), [Panel(
        t("IPSA", "IPSA"),
        t(f"El IPSA promedió {f.num(i_v, 0)} puntos en {f.period(i_when, 'MONTHLY')}.",
          f"The IPSA averaged {f.num(i_v, 0)} points in {f.period(i_when, 'MONTHLY')}."),
        [level_change(
            f,
            chart(f, "chart-ipsa", t("IPSA, puntos, promedio mensual", "IPSA, points, monthly average"), [("IPSA", monthly, 1)],
                  since="2015-01-01", unit="", decimals=0),
            chart(f, "chart-ipsa-change", t("IPSA, promedio mensual, variación en 12 meses, %",
                                            "IPSA, monthly average, 12-month change, %"),
                  [("IPSA", year_change(monthly, "MONTHLY"), 1)], since="2015-01-01", signed=True))],
        t("Promedio mensual publicado por el Banco Central.", "Monthly average published by the Banco Central."),
    )])


def cpi_trend(d: Data) -> pd.DataFrame | None:
    """House trend measures computed from INE's CPI by product (data/ine/cpi_products.csv), indexed by
    month, plus the average of the underlying measures (SAE, sin volátiles, median, trimmed mean)."""
    if "_cpi_trend" in d._cache:
        return d._cache["_cpi_trend"]
    from chilelatido.ine import underlying

    products = d.ine("cpi_products")
    frame = None
    if products is not None and not products.empty:
        products = products.assign(month=pd.to_datetime(products["month"]), code=products["code"].astype(str))
        frame = underlying(products)
        if frame.empty:
            frame = None
        else:
            frame.index = pd.to_datetime(frame.pop("month"))
            sae = d("cpi_sae")
            sae_yoy = (sae / sae.shift(12) - 1) * 100 if sae is not None else None  # an index: take its 12-month change
            others = [s.reindex(frame.index) for s in (sae_yoy, d("cpi_core_sv_yoy")) if s is not None]
            parts = pd.concat([frame["median"], frame["trimmed_mean"], *others], axis=1)
            frame["average"] = parts.mean(axis=1, skipna=False) if len(others) == 2 else float("nan")
    d._cache["_cpi_trend"] = frame
    return frame


def trend_panels(d: Data, f: F, cpi: pd.Series | None) -> list[Panel]:
    """Weighted median, trimmed mean and the share of the basket above 3%, across the CPI's products."""
    t = f.t
    frame = cpi_trend(d)
    if frame is None:
        return []
    when, row = frame.index[-1], frame.iloc[-1]
    month = f.period(when, "MONTHLY")
    official = cpi.get(when, float("nan")) if cpi is not None else float("nan")
    return [Panel(
        t("Tendencia: mediana y media recortada", "Trend: median and trimmed mean"),
        t(f"En {month}, la mediana ponderada de las variaciones en 12 meses de los {f.num(row['products'], 0)} productos del IPC "
          f"fue {f.pct(row['median'])} y la media recortada, {f.pct(row['trimmed_mean'])}, frente al {f.pct(official)} del IPC total. "
          f"El promedio de cuatro medidas subyacentes (sin alimentos ni energía, sin volátiles, mediana y media recortada) fue "
          f"{f.pct(row['average'])}. El {f.pct(row['share_above_threshold'], 0)} de la canasta subió más de 3% en 12 meses, y el "
          f"promedio superó a la mediana en {f.num(row['skew'], 1)} puntos: unas pocas alzas grandes pesan más que el resto.",
          f"In {month}, the weighted median of the 12-month changes of the CPI's {f.num(row['products'], 0)} products was "
          f"{f.pct(row['median'])} and the trimmed mean {f.pct(row['trimmed_mean'])}, against {f.pct(official)} for the whole CPI. "
          f"The average of four underlying measures (excluding food and energy, excluding volatile items, median and trimmed "
          f"mean) was {f.pct(row['average'])}. {f.pct(row['share_above_threshold'], 0)} of the basket rose more than 3% over 12 "
          f"months, and the average exceeded the median by {f.num(row['skew'], 1)} points: a few large increases weigh more "
          f"than the rest.") if row["skew"] >= 0 else
        t(f"En {month}, la mediana ponderada de las variaciones en 12 meses de los {f.num(row['products'], 0)} productos del IPC "
          f"fue {f.pct(row['median'])} y la media recortada, {f.pct(row['trimmed_mean'])}, frente al {f.pct(official)} del IPC total. "
          f"El promedio de cuatro medidas subyacentes fue {f.pct(row['average'])}. El {f.pct(row['share_above_threshold'], 0)} de la "
          f"canasta subió más de 3% en 12 meses, y el promedio quedó {f.num(-row['skew'], 1)} puntos bajo la mediana.",
          f"In {month}, the weighted median of the 12-month changes of the CPI's {f.num(row['products'], 0)} products was "
          f"{f.pct(row['median'])} and the trimmed mean {f.pct(row['trimmed_mean'])}, against {f.pct(official)} for the whole CPI. "
          f"The average of four underlying measures was {f.pct(row['average'])}. {f.pct(row['share_above_threshold'], 0)} of the "
          f"basket rose more than 3% over 12 months, and the average was {f.num(-row['skew'], 1)} points below the median."),
        [chart(f, "chart-cpi-trend", t("Variación en 12 meses, %", "12-month change, %"),
               [(t("IPC", "CPI"), cpi, 1), (t("Mediana ponderada", "Weighted median"), frame["median"], 2),
                (t("Media recortada", "Trimmed mean"), frame["trimmed_mean"], 3),
                (t("Promedio de subyacentes", "Average of core measures"), frame["average"], 4)],
               since=frame.index[0].strftime("%Y-%m-%d"), refs=[{"name": t("Meta", "Target"), "value": 3}]),
         chart(f, "chart-cpi-dispersion", t("Dispersión y sesgo de las variaciones de precios, puntos porcentuales",
                                            "Dispersion and skew of price changes, percentage points"),
               [(t("Dispersión (desviación estándar)", "Dispersion (standard deviation)"), frame["dispersion"], 1),
                (t("Sesgo (promedio menos mediana)", "Skew (mean minus median)"), frame["skew"], 2)],
               since=frame.index[0].strftime("%Y-%m-%d"), unit="", decimals=1),
         chart(f, "chart-cpi-breadth", t("Parte de la canasta que subió más de 3% en 12 meses, %",
                                         "Share of the basket up more than 3% over 12 months, %"),
               [(t("Sobre 3%", "Above 3%"), frame["share_above_threshold"], 1, "bars")],
               since=frame.index[0].strftime("%Y-%m-%d"), decimals=0)],
        t("Medidas propias con los índices por producto del IPC del INE (canasta 2023). Cada producto pesa según su ponderación "
          "por su índice de hace un año, con lo que el promedio sin recortar es exactamente la variación del IPC. La media "
          "recortada deja fuera el 10% de la ponderación en cada extremo. La dispersión es la desviación estándar ponderada de "
          "las variaciones y el sesgo, el promedio menos la mediana. IPC: variación en 12 meses "
          "publicada por el INE.",
          "House measures from INE's CPI indices by product (2023 basket). Each product weighs its basket weight times its "
          "index a year earlier, so the untrimmed average is exactly the CPI's change. The trimmed mean leaves out 10% of the "
          "weight at each end. Dispersion is the weighted standard deviation of the changes and skew the mean minus the "
          "median. CPI: INE's published 12-month change."),
    )]
