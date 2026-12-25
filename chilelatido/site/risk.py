"""Riesgos: a monitor of financial and macroeconomic risks, and the record of classic recession signals.

Monitor. Each indicator is scored by where its latest value sits in its own history: its percentile, the share of
its observations (months or quarters) that were as risky or less, with the sign set so that a high percentile always
means more risk (more debt, more delinquency, more stress, a flatter curve, a deeper fall in stocks, a weaker current
account, a larger deficit). The dot is the same indicator a year earlier, scored against the same history. Percentiles
use each series' whole history, so the past is judged with what came after. The average over time (the chart) takes
the indicators with at least ten years of history, averages them within each area and then the areas.

Signals. Seven readings that have often turned before recessions elsewhere: an inverted yield curve (10 minus 2
years), unemployment 0.5 points above its 12-month low (Claudia Sahm's rule), stocks 20% below their 12-month high in
real terms, copper 20% cheaper than a year earlier, business confidence below 50, consumer confidence 10 points lower
than a year earlier, and the sovereign spread 100 basis points wider than a year earlier. Each is checked against the
falls in GDP since 1996 found by the rule in chilelatido.site.recessions (two quarters in a row): a signal warned if it
was on in the four quarters before the peak or in the peak's quarter, came late if it turned on in the four after, and
gave a false alarm each time it turned on with no peak within four quarters either side. Turns in the last four
quarters are not judged yet.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from chilelatido.site.charts import Switch, chart
from chilelatido.site.data import Data
from chilelatido.site.fmt import DASH, F, _ok
from chilelatido.site.home import Panel
from chilelatido.site.sections import Grid, Page, Section, bar_table

AREAS = [
    ("hogares", "Hogares", "Households"),
    ("empresas", "Empresas", "Firms"),
    ("bancos", "Bancos y crédito", "Banks and credit"),
    ("mercados", "Mercados", "Markets"),
    ("externo", "Sector externo", "External accounts"),
    ("fisco", "Fisco", "Public finances"),
]
CHART_START = "2008-01-01"
MIN_YEARS = 10  # history an indicator needs to enter the average over time
MIN_OBS = {"MONTHLY": 36, "QUARTERLY": 12}  # history an indicator needs to be scored at all
LEAD = 4  # quarters: a signal on within this many quarters before a peak warned of it
CARRY = 4  # months a reading stands in the averages after its period, waiting for the next one


@dataclass
class Indicator:
    key: str
    area: str
    es: str
    en: str
    riskier: int  # +1: a higher value is riskier, -1: a lower one is
    series: pd.Series  # monthly or quarterly, dated by the first month of the period
    frequency: str  # "MONTHLY" or "QUARTERLY"
    unit: str = "%"  # "%", " pp", " pb" or ""
    decimals: int = 1
    short: tuple[str, str] = ("", "")  # the label in the tables
    suffix: tuple[str, str] = ("", "")  # what the value is, after it in the tables ("del PIB")

    @property
    def years(self) -> float:
        s = self.series.dropna()
        return (s.index[-1] - s.index[0]).days / 365.25 if len(s) > 1 else 0.0


def by_month(s: pd.Series | None, how: str = "mean") -> pd.Series | None:
    """A daily or monthly series by calendar month (first-of-month dates)."""
    if s is None or s.dropna().empty:
        return None
    s = s.dropna().sort_index()
    grouped = s.groupby(s.index.to_period("M"))
    out = grouped.mean() if how == "mean" else grouped.last()
    out.index = out.index.to_timestamp()
    return out


def by_quarter(s: pd.Series | None) -> pd.Series | None:
    """A quarterly series dated by the first month of its quarter."""
    if s is None or s.dropna().empty:
        return None
    s = s.dropna().sort_index().copy()
    s.index = s.index.to_period("Q").to_timestamp()
    return s[~s.index.duplicated(keep="last")]


def scores(s: pd.Series, riskier: int) -> pd.Series:
    """Each value's percentile in the series' whole history, oriented so that 100 is the riskiest."""
    s = s.dropna()
    return (s if riskier > 0 else -s).rank(method="max", pct=True) * 100


def score_of(s: pd.Series, value: float, riskier: int) -> float:
    s = s.dropna()
    if s.empty or not _ok(value):
        return float("nan")
    share = (s <= value).mean() if riskier > 0 else (s >= value).mean()
    return float(share * 100)


def year_ago(s: pd.Series) -> tuple[pd.Timestamp | None, float]:
    s = s.dropna()
    if s.empty:
        return None, float("nan")
    target = s.index[-1] - pd.DateOffset(years=1)
    before = s[s.index <= target]
    if before.empty or (target - before.index[-1]).days > 100:
        return None, float("nan")
    return before.index[-1], float(before.iloc[-1])


# ---------------------------------------------------------------- the indicators

LABELS = {  # key: ((short label es, en), (what the value is, es, en))
    "hh_debt": (("Deuda de los hogares", "Household debt"), ("del ingreso disponible", "of disposable income")),
    "homes": (("Vivienda frente a salarios", "Homes against wages"), ("(2019 = 100)", "(2019 = 100)")),
    "delinquency_consumer": (("Morosidad, consumo", "Delinquency, consumer"), ("de los créditos", "of loans")),
    "firm_debt": (("Deuda de las empresas", "Firms' debt"), ("del PIB", "of GDP")),
    "delinquency_commercial": (("Morosidad, comercial", "Delinquency, commercial"), ("de los créditos", "of loans")),
    "epu": (("Incertidumbre (EPU)", "Uncertainty (EPU)"), ("", "")),
    "delinquency_total": (("Morosidad, total", "Delinquency, all loans"), ("de los créditos", "of loans")),
    "standards": (("Estándares de crédito", "Lending standards"), ("(neto más flexibles)", "(net easier)")),
    "stress": (("Estrés financiero local", "Local financial stress"), ("", "")),
    "embig": (("Spread soberano (EMBIG)", "Sovereign spread (EMBIG)"), ("", "")),
    "curve": (("Curva, 10 menos 2 años", "Curve, 10 minus 2 years"), ("", "")),
    "ipsa_drawdown": (("IPSA real frente a su máximo", "Real IPSA against its high"), ("en 12 meses", "in 12 months")),
    "current_account": (("Cuenta corriente", "Current account"), ("del PIB", "of GDP")),
    "external_debt": (("Deuda externa bruta", "Gross external debt"), ("del PIB", "of GDP")),
    "niip": (("Posición de inversión neta", "Net investment position"), ("del PIB", "of GDP")),
    "public_debt": (("Deuda pública bruta", "Gross public debt"), ("del PIB", "of GDP")),
    "interest": (("Intereses de la deuda pública", "Interest on public debt"), ("del PIB", "of GDP")),
    "balance": (("Balance fiscal", "Fiscal balance"), ("del PIB", "of GDP")),
}


def indicators(d: Data) -> list[Indicator]:
    from chilelatido.site.fiscal import bank_delinquency, gdp_four_quarters, interest_burden, share_of_gdp
    from chilelatido.site.recessions import real
    from chilelatido.site.trade import monthly, rolling12
    from chilelatido.site.tracker_panels import homes_to_wages

    out: list[Indicator] = []

    def add(key, area, es, en, riskier, series, frequency, unit="%", decimals=1):
        if series is None:
            return
        s = series.dropna()
        if len(s) >= MIN_OBS[frequency]:
            short, suffix = LABELS[key]
            out.append(Indicator(key, area, es, en, riskier, s, frequency, unit, decimals, short, suffix))

    delinquency = bank_delinquency(d)

    def cmf(column):
        if delinquency is None or column not in delinquency:
            return None
        return by_month(delinquency[column], "last")

    # Households
    add("hh_debt", "hogares", "Deuda de los hogares, % del ingreso disponible", "Household debt, % of disposable income",
        1, by_quarter(d("hh_debt_income")), "QUARTERLY")
    homes = homes_to_wages(d)
    add("homes", "hogares", "Precio de la vivienda frente a salarios, 2019 = 100", "House prices against wages, 2019 = 100",
        1, homes, "QUARTERLY", "", 0)
    add("delinquency_consumer", "hogares", "Morosidad de 90 días o más, consumo", "Loans 90 days or more overdue, consumer",
        1, cmf("consumer"), "MONTHLY", "%", 2)
    # Firms
    add("firm_debt", "empresas", "Deuda de las empresas no financieras, % del PIB", "Non-financial firms' debt, % of GDP",
        1, by_quarter(d("firm_debt_gdp")), "QUARTERLY")
    add("delinquency_commercial", "empresas", "Morosidad de 90 días o más, comercial",
        "Loans 90 days or more overdue, commercial", 1, cmf("commercial"), "MONTHLY", "%", 2)
    add("epu", "empresas", "Incertidumbre de política económica (EPU)", "Economic policy uncertainty (EPU)", 1,
        by_month(d("epu_chile")), "MONTHLY", "", 0)
    # Banks and credit
    add("delinquency_total", "bancos", "Morosidad de 90 días o más, total", "Loans 90 days or more overdue, all loans", 1,
        cmf("total"), "MONTHLY", "%", 2)
    groups = [d(f"bls_standards_{g}") for g in ("consumer", "mortgage", "sme", "large")]
    if all(g is not None for g in groups):
        standards = pd.concat(groups, axis=1, join="inner", sort=True).mean(axis=1)
        add("standards", "bancos", "Estándares de crédito bancario, % neto más flexibles",
            "Bank lending standards, net % easier", -1, by_quarter(standards), "QUARTERLY", "", 0)
    # Markets
    add("stress", "mercados", "Índice de estrés financiero local (Banco Central)", "Local financial stress index (Banco Central)",
        1, by_month(d("stress_local")), "MONTHLY", "", 2)
    embig = d.embig()
    if embig is not None and "chile" in embig:
        add("embig", "mercados", "Spread soberano EMBIG Chile, pb", "EMBIG sovereign spread, Chile, bp", 1,
            by_month(embig["chile"]), "MONTHLY", " pb", 0)
    b10, b2 = d("bcp_10y"), d("bcp_2y")
    if b10 is not None and b2 is not None:
        both = pd.concat([b10, b2], axis=1, join="inner", sort=True).dropna()
        add("curve", "mercados", "Pendiente de la curva, 10 menos 2 años, pp", "Yield curve, 10 minus 2 years, pp", -1,
            by_month(both.iloc[:, 0] - both.iloc[:, 1]), "MONTHLY", " pp", 2)
    ipsa = real(d, "ipsa")
    if ipsa is not None:
        ipsa = by_month(ipsa)
        drawdown = (ipsa / ipsa.rolling(12, min_periods=12).max() - 1) * 100
        add("ipsa_drawdown", "mercados", "IPSA real, distancia a su máximo de 12 meses",
            "Real IPSA, distance from its 12-month high", -1, drawdown, "MONTHLY")
    # External accounts
    add("current_account", "externo", "Cuenta corriente, % del PIB, 12 meses", "Current account, % of GDP, 12 months", -1,
        by_quarter(d("current_account_gdp")), "QUARTERLY")
    add("external_debt", "externo", "Deuda externa bruta, % del PIB", "Gross external debt, % of GDP", 1,
        by_quarter(d("external_debt_gdp")), "QUARTERLY")
    add("niip", "externo", "Posición de inversión internacional neta, % del PIB",
        "Net international investment position, % of GDP", -1, by_quarter(d("niip_gdp")), "QUARTERLY")
    # Public finances
    add("public_debt", "fisco", "Deuda bruta del Gobierno Central, % del PIB", "Central government gross debt, % of GDP", 1,
        by_quarter(d("fiscal_debt_gdp")), "QUARTERLY")
    interest, _ = interest_burden(d)
    add("interest", "fisco", "Intereses de la deuda pública, % del PIB, 12 meses", "Interest on public debt, % of GDP, 12 months",
        1, interest, "MONTHLY", "%", 2)
    revenue, spending = monthly(d, "fiscal_revenue"), monthly(d, "fiscal_spending")
    if revenue is not None and spending is not None:
        balance = share_of_gdp(rolling12((revenue - spending).dropna()), gdp_four_quarters(d))
        add("balance", "fisco", "Balance del Gobierno Central, % del PIB, 12 meses",
            "Central government balance, % of GDP, 12 months", -1, balance, "MONTHLY")
    return out


def lower_first(text: str) -> str:
    """'Cobre 20% ...' -> 'cobre 20% ...', but 'IPSA real ...' stays."""
    first = text.split(" ")[0]
    return text if first.isupper() or not text else text[0].lower() + text[1:]


def listing(items: list[str], lang: str) -> str:
    """'a, b y c' / 'a, b and c'."""
    if not items:
        return DASH
    joiner = " y " if lang == "es" else " and "
    return ", ".join(items[:-1]) + joiner + items[-1] if len(items) > 1 else items[0]


def value_text(f: F, ind: Indicator, value: float) -> str:
    if ind.unit == "%":
        return f.pct(value, ind.decimals)
    if ind.unit == " pp":
        return f"{f.num(value, ind.decimals, signed=True)} pp"
    return f.num(value, ind.decimals) + ind.unit


def composite(found: list[Indicator]) -> tuple[pd.Series, dict[str, pd.Series], dict[str, pd.Series]]:
    """The monthly average percentile over time: by indicator (quarterly values held for their quarter), by area, and
    overall (the average of the areas, in the months that have all of them or all but one). Only indicators with
    MIN_YEARS of history enter the averages."""
    per: dict[str, pd.Series] = {}
    for ind in found:
        s = scores(ind.series, ind.riskier)
        if ind.frequency == "QUARTERLY":
            months = pd.date_range(s.index[0], s.index[-1] + pd.offsets.MonthBegin(2), freq="MS")
            s = s.reindex(months, method="ffill", limit=2)
        per[ind.key] = s
    # In the averages, a reading stands until the next one, for up to CARRY months past its period (a quarter's
    # figure comes out two or three months after it ends), so the latest months keep every area.
    end = max(s.index[-1] for s in per.values()) if per else None
    carried = {}
    for ind in found:
        s = per[ind.key]
        months = pd.date_range(s.index[0], end, freq="MS")
        carried[ind.key] = s.reindex(months).ffill(limit=CARRY + (2 if ind.frequency == "QUARTERLY" else 0))
    areas: dict[str, pd.Series] = {}
    for area, *_ in AREAS:
        members = [carried[i.key] for i in found if i.area == area and i.years >= MIN_YEARS]
        if members:
            areas[area] = pd.concat(members, axis=1, sort=True).mean(axis=1).dropna()
    if not areas:
        return pd.Series(dtype=float), areas, per
    table = pd.concat(list(areas.values()), axis=1, sort=True)
    overall = table.mean(axis=1)[table.notna().sum(axis=1) >= len(areas) - 1].dropna()
    return overall, areas, per


# ---------------------------------------------------------------- signals


@dataclass
class Signal:
    key: str
    es: str
    en: str
    on: pd.Series  # monthly, bool
    value: pd.Series  # the reading the rule is applied to
    unit: str
    decimals: int


def signals(d: Data) -> list[Signal]:
    from chilelatido.site.labor_panels import SAHM_THRESHOLD, rise_from_low
    from chilelatido.site.recessions import real, unemployment_sa

    out: list[Signal] = []

    def add(key, es, en, value, rule, unit, decimals):
        if value is None:
            return
        value = value.dropna()
        if len(value) >= 24:
            out.append(Signal(key, es, en, rule(value), value, unit, decimals))

    b10, b2 = d("bcp_10y"), d("bcp_2y")
    if b10 is not None and b2 is not None:
        both = pd.concat([b10, b2], axis=1, join="inner", sort=True).dropna()
        add("curve", "Curva invertida: 10 años bajo 2 años", "Inverted curve: 10 years below 2 years",
            by_month(both.iloc[:, 0] - both.iloc[:, 1]), lambda v: v < 0, " pp", 2)
    rate = unemployment_sa(d)
    if rate is not None:
        add("unemployment", "Desocupación 0,5 puntos sobre su mínimo de 12 meses",
            "Unemployment 0.5 points above its 12-month low", rise_from_low(rate),
            lambda v: v >= SAHM_THRESHOLD, " pp", 1)
    ipsa = real(d, "ipsa")
    if ipsa is not None:
        ipsa = by_month(ipsa)
        add("ipsa", "IPSA real 20% bajo su máximo de 12 meses", "Real IPSA 20% below its 12-month high",
            (ipsa / ipsa.rolling(12, min_periods=12).max() - 1) * 100, lambda v: v <= -20, "%", 1)
    copper = d("copper_lme_monthly")
    if copper is not None:
        copper = by_month(copper)
        add("copper", "Cobre 20% más barato que hace un año", "Copper 20% cheaper than a year earlier",
            (copper / copper.shift(12) - 1) * 100, lambda v: v <= -20, "%", 1)
    imce = d("imce")
    if imce is not None:
        add("imce", "Confianza empresarial (IMCE) bajo 50", "Business confidence (IMCE) below 50", by_month(imce),
            lambda v: v < 50, "", 1)
    ipec = d("ipec")
    if ipec is not None:
        ipec = by_month(ipec)
        add("ipec", "Confianza del consumidor (IPEC) 10 puntos bajo la de hace un año",
            "Consumer confidence (IPEC) 10 points below a year earlier", ipec - ipec.shift(12), lambda v: v <= -10, "",
            1)
    embig = d.embig()
    if embig is not None and "chile" in embig:
        spread = by_month(embig["chile"])
        add("embig", "Spread soberano 100 pb más alto que hace un año", "Sovereign spread 100 bp wider than a year earlier",
            spread - spread.shift(12), lambda v: v >= 100, " pb", 0)
    return out


def quarterly_on(on: pd.Series) -> pd.Series:
    """On in a quarter when on in any of its months."""
    q = on.astype(bool).groupby(on.index.to_period("Q")).any()
    q.index = q.index.to_timestamp()
    return q


@dataclass
class Record:
    judged: int  # peaks the signal's history covers
    warned: int
    late: int
    false_alarms: int
    share_on: float  # % of quarters on
    first: pd.Timestamp


def record(signal: Signal, peaks: list[pd.Timestamp], last_quarter: pd.Timestamp) -> Record:
    q = quarterly_on(signal.on)
    lead = pd.DateOffset(months=3 * LEAD)
    judged = warned = late = 0
    for p in peaks:
        if q.index[0] > p - lead or q.index[-1] < p + lead:
            continue
        judged += 1
        before = q[(q.index >= p - lead) & (q.index <= p)]
        after = q[(q.index > p) & (q.index <= p + lead)]
        if before.any():
            warned += 1
        elif after.any():
            late += 1
    onsets = q[q & ~q.shift(1, fill_value=False)].index
    false_alarms = 0
    for when in onsets:
        if when > last_quarter - lead:
            continue  # too recent to judge
        if not any(p - lead <= when <= p + lead for p in peaks):
            false_alarms += 1
    return Record(judged, warned, late, false_alarms, float(q.mean() * 100), q.index[0])


def since_on(on: pd.Series) -> pd.Timestamp | None:
    """The first month of the current run of months on, or None when off."""
    on = on.astype(bool)
    if on.empty or not on.iloc[-1]:
        return None
    off = on[~on]
    return on.index[0] if off.empty else on[on.index > off.index[-1]].index[0]


# ---------------------------------------------------------------- the page


def monitor_section(d: Data, f: F) -> Section | None:
    t = f.t
    found = indicators(d)
    if len(found) < 6:
        return None
    bars = []
    latest_scores: list[tuple[Indicator, float]] = []
    for area, es, en in AREAS:
        items = []
        for ind in [i for i in found if i.area == area]:
            s = ind.series
            when, value = s.index[-1], float(s.iloc[-1])
            score = score_of(s, value, ind.riskier)
            _, before = year_ago(s)
            before_score = score_of(s, before, ind.riskier)
            latest_scores.append((ind, score))
            young = ind.years < MIN_YEARS
            label = t(ind.short[0] + (f" (desde {s.index[0].year})" if young else ""),
                      ind.short[1] + (f" (since {s.index[0].year})" if young else ""))
            what = t(ind.suffix[0], ind.suffix[1])
            items.append((label, score, f"{value_text(f, ind, value)}{' ' + what if what else ''}, "
                                        f"{f.period(when, ind.frequency)}", False, before_score))
        if items:
            bars.append(bar_table(
                f, t(es, en), items, signed=False, fmt=lambda v: f.num(v, 0), limits=(0, 100), wide=True,
                head=[t("Indicador", "Indicator"), t("Percentil", "Percentile"), t("Último dato", "Latest")],
                second_head=t("Hace un año", "A year ago"), legend=(t("Hoy", "Today"), t("Hace un año", "A year ago"))))
    overall, areas, per = composite(found)
    summary = []
    for area, es, en in AREAS:
        if area not in areas or areas[area].empty:
            continue
        a = areas[area]
        ago_a = a[a.index <= a.index[-1] - pd.DateOffset(years=1)]
        n = sum(1 for i in found if i.area == area and i.years >= MIN_YEARS)
        summary.append((t(es, en), float(a.iloc[-1]), t(f"{n} {'indicador' if n == 1 else 'indicadores'}",
                                                         f"{n} {'indicator' if n == 1 else 'indicators'}"), False,
                        float(ago_a.iloc[-1]) if not ago_a.empty else float("nan")))
    if summary:
        bars.insert(0, bar_table(
            f, t("Por área", "By area"), summary, signed=False, fmt=lambda v: f.num(v, 0), limits=(0, 100),
            head=[t("Área", "Area"), t("Percentil", "Percentile"), t("Promedia", "Averages")],
            second_head=t("Hace un año", "A year ago"), legend=(t("Hoy", "Today"), t("Hace un año", "A year ago")),
            note=t("Promedio de los percentiles de los indicadores de cada área con al menos diez años de historia.",
                   "The average percentile of each area's indicators with at least ten years of history.")))
    charts, labels = [], []
    if not overall.empty:
        charts.append(chart(f, "chart-risk-average", t("Percentil promedio de los indicadores de riesgo",
                                                       "Average percentile of the risk indicators"),
                            [(t("Promedio", "Average"), overall, 1)], since=CHART_START, start=CHART_START, unit="",
                            decimals=0, refs=[{"name": "", "value": 50}], view_years=8))
        labels.append(t("Promedio", "Average"))
    for area, es, en in AREAS:
        members = [i for i in found if i.area == area]
        if not members:
            continue
        lines = [(t(i.es, i.en), per[i.key], slot) for slot, i in enumerate(members[:4], start=1)]
        charts.append(chart(f, f"chart-risk-{area}", t(f"{es}: percentil de cada indicador", f"{en}: each indicator's percentile"),
                            lines, since=CHART_START, start=CHART_START, unit="", decimals=0,
                            refs=[{"name": "", "value": 50}], view_years=8))
        labels.append(t(es, en))
    if not charts:
        return None
    when = overall.index[-1] if not overall.empty else None
    now = float(overall.iloc[-1]) if not overall.empty else float("nan")
    ago = overall[overall.index <= when - pd.DateOffset(years=1)] if when is not None else overall
    then = float(ago.iloc[-1]) if not ago.empty else float("nan")
    ranked = sorted((x for x in latest_scores if _ok(x[1])), key=lambda x: x[1], reverse=True)
    top = [x for x in ranked if x[1] >= 80][:3] or ranked[:2]
    low = [x for x in ranked[::-1] if x[1] <= 20][:2]

    def names(xs, lang):
        word = "percentil" if lang == "es" else "percentile"
        bits = [f"{lower_first((i.es if lang == 'es' else i.en).split(',')[0])} ({word} {f.num(v, 0)})" for i, v in xs]
        return listing(bits, lang)

    reading = t(
        (f"En {f.period(when, 'MONTHLY')}, los indicadores estaban en promedio en el percentil {f.num(now, 0)} de su propia "
         f"historia, frente a {f.num(then, 0)} un año antes. " if when is not None and _ok(now) and _ok(then) else "")
        + f"Los más altos frente a su historia: {names(top, 'es')}."
        + (f" Los más bajos: {names(low, 'es')}." if low else ""),
        (f"In {f.period(when, 'MONTHLY')}, the indicators stood on average at percentile {f.num(now, 0)} of their own "
         f"history, against {f.num(then, 0)} a year earlier. " if when is not None and _ok(now) and _ok(then) else "")
        + f"The highest against their history: {names(top, 'en')}."
        + (f" The lowest: {names(low, 'en')}." if low else ""))
    note = t(
        "Percentil: la proporción de los meses o trimestres de la historia de cada indicador con un valor igual o menos "
        "riesgoso que el último, de modo que 100 es lo más riesgoso registrado. Se cuentan como más riesgosos más deuda, "
        "morosidad, estrés, incertidumbre, spread, intereses o precio de la vivienda frente a salarios, y una curva más "
        "plana, una caída mayor del IPSA, estándares de crédito más restrictivos, una cuenta corriente, una posición de "
        "inversión o un balance fiscal más bajos. El percentil usa toda la historia de cada serie, también la posterior "
        "a cada fecha. El promedio toma los indicadores con al menos diez años de historia, promedia cada área y luego "
        "las áreas. Fuentes: Banco Central de Chile (cuentas financieras, estrés, curva, balanza de pagos, encuesta de "
        "crédito, IPSA, incertidumbre), CMF (morosidad), JP Morgan vía el Banco Central de Reserva del Perú (EMBIG), "
        "Dipres (fiscal).",
        "Percentile: the share of the months or quarters in each indicator's history with a value as risky as the latest "
        "or less, so 100 is the riskiest on record. Riskier means more debt, delinquency, stress, uncertainty, spread, "
        "interest or house prices against wages, and a flatter curve, a deeper fall in the IPSA, tighter lending "
        "standards, or a lower current account, investment position or fiscal balance. The percentile uses each series' "
        "whole history, including what came after each date. The average takes the indicators with at least ten years "
        "of history, averages each area and then the areas. Sources: Banco Central de Chile (financial accounts, stress, "
        "curve, balance of payments, lending survey, IPSA, uncertainty), CMF (delinquency), JP Morgan through Peru's "
        "central bank (EMBIG), Dipres (fiscal).")
    return Section("monitor", t("Monitor de riesgos", "Risk monitor"), t(
        "Hogares, empresas, bancos, mercados, sector externo y fisco: dónde está cada indicador frente a su propia "
        "historia.",
        "Households, firms, banks, markets, external accounts and public finances: where each indicator stands against "
        "its own history."),
        [Panel(t("Frente a su historia", "Against their history"), reading, [Switch(charts, labels, 0)], note)],
        bars=bars)


def signals_section(d: Data, f: F) -> Section | None:
    from chilelatido.site.recessions import falls

    t = f.t
    gdp = d("gdp_sa")
    found = signals(d)
    if gdp is None or len(found) < 3:
        return None
    peaks = [e.peak for e in falls(gdp)]
    last_quarter = gdp.dropna().index[-1]
    rows, on_now = [], []
    for s in found:
        r = record(s, peaks, last_quarter)
        start = since_on(s.on)
        latest = float(s.value.iloc[-1])
        shown = (f.pct(latest, s.decimals, signed=True) if s.unit == "%" else
                 f"{f.num(latest, s.decimals, signed=True)}{s.unit}" if s.unit else f.num(latest, s.decimals))
        state = (t(f"Encendida desde {f.period(start, 'MONTHLY')}", f"On since {f.period(start, 'MONTHLY')}")
                 if start is not None else t("Apagada", "Off"))
        if start is not None:
            on_now.append(s)
        rows.append([t(s.es, s.en), f"{state} ({shown}, {f.period(s.value.index[-1], 'MONTHLY')})",
                     t(f"{r.warned} de {r.judged}", f"{r.warned} of {r.judged}"), f.num(r.late, 0),
                     f.num(r.false_alarms, 0), f.pct(r.share_on, 0), str(r.first.year)])
    head = [t("Señal", "Signal"), t("Hoy", "Today"), t("Avisó antes", "Warned before"), t("Tarde", "Late"),
            t("Falsas alarmas", "False alarms"), t("Encendida, % del tiempo", "On, % of the time"),
            t("Desde", "Since")]
    note = t(
        "Episodios: dos o más trimestres seguidos de caída del PIB desestacionalizado, con su máximo en el trimestre "
        "anterior a la primera caída (la regla de Recesiones anteriores, en Actividad). Avisó antes: la señal estuvo "
        "encendida algún mes de los cuatro trimestres previos al máximo o del trimestre del máximo, entre los episodios "
        "que su historia cubre. Tarde: se encendió en los cuatro trimestres siguientes. Falsa alarma: se encendió sin un "
        "máximo cuatro trimestres antes o después (no se juzgan los encendidos del último año). Las reglas vienen de otras "
        "economías: la curva invertida y la regla de Sahm de Estados Unidos. Ninguna es un pronóstico.",
        "Episodes: two or more quarters in a row of falling seasonally adjusted GDP, peaking in the quarter before the "
        "first fall (the rule of Past recessions, under Activity). Warned before: the signal was on in some month of the "
        "four quarters before the peak or of the peak's quarter, among the episodes its history covers. Late: it turned "
        "on in the four quarters after. False alarm: it turned on with no peak within four quarters either side (turns in "
        "the last year are not judged). The rules come from other economies: the inverted curve and Sahm's rule from the "
        "United States. None of them is a forecast.")
    grid = Grid(t("Señales y su historial", "Signals and their record"), head, rows, note, wide=True)
    names_es = listing([lower_first(s.es.split(":")[0]) for s in on_now], "es")
    names_en = listing([lower_first(s.en.split(":")[0]) for s in on_now], "en")
    years = listing([str(p.year) for p in peaks], "es")
    years_en = listing([str(p.year) for p in peaks], "en")
    reading = t(
        f"Hoy {'está encendida' if len(on_now) == 1 else 'están encendidas'} {len(on_now)} de las {len(found)} señales"
        + (f": {names_es}." if on_now else ".")
        + f" Desde 1996, el PIB cayó dos trimestres seguidos en episodios que partieron en {years}. La tabla dice "
        "cuántos de esos episodios anticipó cada señal y cuántas veces se encendió sin que viniera uno.",
        f"Today {len(on_now)} of the {len(found)} signals {'is' if len(on_now) == 1 else 'are'} on"
        + (f": {names_en}." if on_now else ".")
        + f" Since 1996, GDP fell two quarters in a row in episodes that began in {years_en}. The table shows how many "
        "of them each signal anticipated and how many times it turned on with none following.")
    return Section("senales", t("Señales de recesión", "Recession signals"), reading, grids=[grid])


def risk_page(d: Data, f: F) -> Page:
    t = f.t
    sections = [s for s in (monitor_section(d, f), signals_section(d, f)) if s is not None]
    return Page("riesgos", t("Riesgos", "Risks"), t(
        "Vulnerabilidades financieras y macroeconómicas frente a su historia, y las señales que suelen anticipar una "
        "recesión.",
        "Financial and macroeconomic vulnerabilities against their history, and the signals that often come before a "
        "recession."), sections)
