"""Two newspaper elements of the front page.

``daily_values``: the reference values a Chilean reader looks up every day (UF, dólar observado, euro, UTM), set in
the masthead the way newspapers print them beside the nameplate.

``week_note``: "La semana en datos", a few sentences on the figures this site shows that were released in the last
seven days, each built from the same series and release dates as the tables (chilelatido.releases). The sentences say
what the numbers did and how they compare with a year earlier or with the Banco Central's surveys; they do not
forecast or take sides (CLAUDE.md rule 13).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from chilelatido import metrics
from chilelatido.site.data import Data
from chilelatido.site.fmt import F, _ok, last

WINDOW_DAYS = 7  # the note covers releases from a week ago (that weekday included) to today
FALLBACK_DAYS = 14  # a quiet week (fewer than MIN_ITEMS releases) looks back two weeks instead
MIN_ITEMS = 2
MAX_ITEMS = 5


@dataclass
class DailyValue:
    label: str
    value: str
    when: str


@dataclass
class WeekNote:
    title: str
    span: str
    items: list[str] = field(default_factory=list)
    days: int = WINDOW_DAYS


def _on_or_before(series: pd.Series | None, day: pd.Timestamp):
    """The last (date, value) at or before ``day``, or (None, nan)."""
    if series is None:
        return None, float("nan")
    clean = series.dropna()
    clean = clean[clean.index <= day]
    return (clean.index[-1], float(clean.iloc[-1])) if not clean.empty else (None, float("nan"))


def daily_values(d: Data, f: F, today) -> list[DailyValue]:
    """UF and the dollar and euro for ``today`` (or the last day published before it) and the month's UTM."""
    day = pd.Timestamp(today)
    out: list[DailyValue] = []
    for key, label, decimals in (("uf", "UF", 2), ("usd_observed", f.t("Dólar observado", "Observed dollar"), 2),
                                 ("fx_eur_clp", "Euro", 2)):
        when, value = _on_or_before(d(key), day)
        if when is not None:
            out.append(DailyValue(label, "$" + f.num(value, decimals), f.short_day(when)))
    when, value = _on_or_before(d("utm"), day)
    if when is not None:
        out.append(DailyValue("UTM", "$" + f.num(value, 0), f.period(when, "MONTHLY")))
    return out


# ---------------------------------------------------------------- the week's note


def _released(d: Data, key: str, when) -> pd.Timestamp | None:
    """The day the figure for ``when`` was released (calendar or first pull), None for daily series or unknown."""
    if when is None:
        return None
    day, how = d.releases.lookup(key, pd.Timestamp(when), d.freq(key) or "MONTHLY")
    return None if how == "daily" or day is None else pd.Timestamp(day)


def _moved(f: F, value: float, es: tuple[str, str, str], en: tuple[str, str, str], decimals: int = 1) -> str:
    """'subió 0,6%' / 'rose 0.6%', with the verbs given for up, down and unchanged."""
    size = f.pct(abs(value), decimals)
    if f.num(abs(value), decimals).strip("0.,") == "":
        return f.t(es[2], en[2])
    words = es if f.es else en
    return f"{words[0] if value > 0 else words[1]} {size}"


GROW = (("creció", "cayó", "no varió"), ("grew", "fell", "was unchanged"))
RISE = (("subió", "bajó", "no varió"), ("rose", "fell", "was unchanged"))
RISE_PLURAL = (("subieron", "bajaron", "no variaron"), ("rose", "fell", "were unchanged"))
GROW_PLURAL = (("aumentaron", "cayeron", "no variaron"), ("rose", "fell", "were unchanged"))


def _same_month(index_value, when) -> bool:
    return pd.Timestamp(index_value).to_period("M") == pd.Timestamp(when).to_period("M")
QUARTER_WORDS = {"es": ("primer", "segundo", "tercer", "cuarto"), "en": ("first", "second", "third", "fourth")}


def _quarter(f: F, when) -> str:
    return QUARTER_WORDS["es" if f.es else "en"][(when.month - 1) // 3]


def _months_span(f: F, when) -> str:
    """The ENE's moving quarter in words: 'agosto–octubre' / 'August–October'."""
    start = when - pd.DateOffset(months=2)
    return f"{f.month_name(start)}–{f.month_name(when)}"


def _tpm(d: Data, f: F, start, end):
    tpm = d("tpm")
    step = metrics.last_step(tpm) if tpm is not None else None
    if step is None or not (start <= step.date <= end):
        return None
    before = step.level - step.change
    verb = f.t("subió" if step.change > 0 else "bajó", "raised" if step.change > 0 else "cut")
    return step.date, f.t(
        f"El Banco Central {verb} la tasa de política monetaria de {f.pct(before, 2)} a {f.pct(step.level, 2)}, "
        f"vigente desde el {f.long_day(step.date, year=False)}.",
        f"The Banco Central {verb} the monetary policy rate from {f.pct(before, 2)} to {f.pct(step.level, 2)}, "
        f"effective {f.long_day(step.date, year=False)}.")


def _cpi(d: Data, f: F, start, end):
    when, mom = last(d("cpi_var"))
    day = _released(d, "cpi_var", when)
    if day is None or not (start <= day <= end):
        return None
    _, yoy = _on_or_before(d("cpi_yoy"), when)
    _, core = _on_or_before(d("cpi_core_sv_yoy"), when)
    month = f.month_name(when)
    moved = _moved(f, mom, *RISE)
    text = f.t(f"El IPC de {month} {moved} en el mes y {f.pct(yoy)} en 12 meses",
               f"The CPI {moved} in {month} and {f.pct(yoy)} over 12 months")
    if _ok(core):
        text += f.t(f". Sin volátiles, {f.pct(core)}", f". Excluding volatile items, {f.pct(core)}")
    text += "."
    from chilelatido.site.home import cpi_surprise_table

    table = cpi_surprise_table(d)
    if table is not None and not table.empty and _same_month(table.index[-1], when):
        expected, survey = float(table["expected"].iloc[-1]), pd.Timestamp(table["survey"].iloc[-1])
        text += f.t(f" Los operadores financieros esperaban {f.pct(expected, 1, signed=True)} en el mes "
                    f"(EOF del {f.long_day(survey, weekday=False, year=False)}).",
                    f" Traders expected {f.pct(expected, 1, signed=True)} for the month "
                    f"(EOF of {f.long_day(survey, weekday=False, year=False)}).")
    return day, text


def _imacec(d: Data, f: F, start, end):
    total = d("imacec")
    yoy = metrics.yoy(total, "MONTHLY").dropna() if total is not None else None
    when, value = last(yoy)
    day = _released(d, "imacec", when)
    if day is None or not (start <= day <= end):
        return None
    nm = d("imacec_nonmining")
    nm_yoy = metrics.yoy(nm, "MONTHLY").dropna() if nm is not None else None
    _, nm_value = _on_or_before(nm_yoy, when)
    month = f.month_name(when)
    text = f.t(f"El Imacec de {month} {_moved(f, value, *GROW)} respecto de un año antes",
               f"The IMACEC {_moved(f, value, *GROW)} from a year earlier in {month}")
    if _ok(nm_value):
        text += f.t(f". El no minero {_moved(f, nm_value, *GROW)}", f". Non-mining activity {_moved(f, nm_value, *GROW)}")
    text += "."
    from chilelatido.site.home import imacec_surprise_table

    table = imacec_surprise_table(d)
    if table is not None and not table.empty and _same_month(table.index[-1], when):
        expected = float(table["expected"].iloc[-1])
        text += f.t(f" La mediana de la Encuesta de Expectativas Económicas esperaba {f.pct(expected, 1, signed=True)}.",
                    f" The Economic Expectations Survey's median expected {f.pct(expected, 1, signed=True)}.")
    return day, text


def _gdp(d: Data, f: F, start, end):
    gdp = d("gdp_q")
    yoy = metrics.yoy(gdp, "QUARTERLY").dropna() if gdp is not None else None
    when, value = last(yoy)
    day = _released(d, "gdp_q", when)
    if day is None or not (start <= day <= end):
        return None
    return day, f.t(f"El PIB del {_quarter(f, when)} trimestre {_moved(f, value, *GROW)} respecto de un año antes.",
                    f"GDP {_moved(f, value, *GROW)} from a year earlier in the {_quarter(f, when)} quarter.")


def _jobs(d: Data, f: F, start, end):
    u = d("unemployment")
    when, value = last(u)
    day = _released(d, "unemployment", when)
    if day is None or not (start <= day <= end):
        return None
    _, before = _on_or_before(u, when - pd.DateOffset(months=12))
    text = f.t(f"La tasa de desocupación desestacionalizada de {_months_span(f, when)} fue {f.pct(value)}",
               f"The seasonally adjusted unemployment rate for {_months_span(f, when)} was {f.pct(value)}")
    if _ok(before):
        change = value - before
        if f.num(abs(change), 1).strip("0.,") == "":
            text += f.t(", igual que un año antes", ", the same as a year earlier")
        else:
            size = f.num(abs(change), 1)
            text += f.t(f", {size} puntos {'más alta' if change > 0 else 'más baja'} que un año antes",
                        f", {size} points {'higher' if change > 0 else 'lower'} than a year earlier")
    return day, text + "."


def _exports(d: Data, f: F, start, end):
    from chilelatido.site.trade import money, monthly

    s = monthly(d, "exports_total")
    when, value = last(s)
    day = _released(d, "exports_total", when)
    if day is None or not (start <= day <= end):
        return None
    _, before = _on_or_before(s, when - pd.DateOffset(months=12))
    _, copper = _on_or_before(monthly(d, "exports_copper"), when)
    month = f.month_name(when)
    text = f.t(f"Las exportaciones de bienes de {month} sumaron {money(f, value)}",
               f"Goods exports totaled {money(f, value)} in {month}")
    if _ok(before) and before > 0:
        change = (value / before - 1) * 100
        text += f.t(f", {f.pct(abs(change))} {'más' if change >= 0 else 'menos'} que un año antes",
                    f", {f.pct(abs(change))} {'more' if change >= 0 else 'less'} than a year earlier")
    if _ok(copper):
        text += f.t(f". Las de cobre, {money(f, copper)}", f". Copper, {money(f, copper)}")
    return day, text + "."


def _growth_sentence(d: Data, f: F, start, end, key: str, es: str, en: str, verbs=GROW):
    """'<Name> de <mes> <verbo> X% en 12 meses.' for a monthly index released on its own."""
    s = d(key)
    yoy = metrics.yoy(s, d.freq(key) or "MONTHLY").dropna() if s is not None else None
    when, value = last(yoy)
    day = _released(d, key, when)
    if day is None or not (start <= day <= end):
        return None
    month = f.month_name(when)
    return day, f.t(f"{es.format(month=month)} {_moved(f, value, *verbs)} en 12 meses.",
                    f"{en.format(month=month)} {_moved(f, value, *verbs)} from a year earlier in {month}.")


def _eee(d: Data, f: F, start, end):
    when, infl = last(d("eee_infl_23m"))
    day = _released(d, "eee_infl_23m", when)
    if day is None or not (start <= day <= end):
        return None
    _, tpm = _on_or_before(d("eee_tpm_11m"), when)
    month = f.month_name(when)
    text = f.t(f"En la Encuesta de Expectativas Económicas de {month}, la mediana de la inflación esperada a dos años "
               f"fue {f.pct(infl)}",
               f"In {f.month_name(when)}'s Economic Expectations Survey, the median inflation expected two years ahead was "
               f"{f.pct(infl)}")
    if _ok(tpm):
        text += f.t(f" y la de la tasa de política en 11 meses, {f.pct(tpm, 2)}",
                    f" and the policy rate expected 11 months ahead, {f.pct(tpm, 2)}")
    return day, text + "."


def _eof(d: Data, f: F, start, end):
    when, value = last(d("eof_cpi"))
    day = _released(d, "eof_cpi", when)
    if day is None or not (start <= day <= end):
        return None
    return day, f.t(f"En la Encuesta de Operadores Financieros del {f.long_day(when, weekday=False, year=False)}, la "
                    f"mediana del IPC esperado para {f.month_name(when)} fue {f.pct(value, 1, signed=True)}.",
                    f"In the Financial Traders' Survey of {f.long_day(when, weekday=False, year=False)}, the median "
                    f"expected CPI change for {f.month_name(when)} was {f.pct(value, 1, signed=True)}.")


def _regions(d: Data, f: F, start, end):
    """The regional accounts: the quarter against the same quarter a year earlier, as the Banco Central reports it."""
    from chilelatido.site.tracker_panels import GDP_REGIONS, extremes, regional_gdp

    when, rows = regional_gdp(d)
    if when is None or len(rows) < 12:
        return None
    day = _released(d, "gdp_r13", when)
    if day is None or not (start <= day <= end):
        return None
    names = dict(GDP_REGIONS)

    def name(code: str, lang: str = "es") -> str:
        if code == "13":
            return "la Región Metropolitana" if lang == "es" else "the Metropolitan Region"
        return names[code]

    es, en = extremes(f, rows, name, 1)
    return day, f.t(
        f"En las cuentas regionales del {_quarter(f, when)} trimestre, frente al mismo trimestre de {when.year - 1}, {es}.",
        f"In the regional accounts for the {_quarter(f, when)} quarter, against the same quarter of {when.year - 1}, {en}.")


def _retail(d: Data, f: F, start, end):
    from chilelatido.site.home import retail_yoy

    when, value = last(retail_yoy(d))
    day = _released(d, "ivdcm", when)
    if day is None or not (start <= day <= end):
        return None
    to = f.long_day(when, weekday=False, year=False)
    return day, f.t(
        f"Las ventas diarias del comercio minorista de los 28 días al {to} fueron {f.pct(abs(value))} "
        f"{'mayores' if value >= 0 else 'menores'} que un año antes, en pesos corrientes (estadística experimental "
        f"del Banco Central).",
        f"Daily retail sales in the 28 days to {to} were {f.pct(abs(value))} {'higher' if value >= 0 else 'lower'} "
        f"than a year earlier, in current pesos (an experimental Banco Central statistic).")


# In order of importance: the note keeps the first MAX_ITEMS released in the window.
ITEMS = [
    _tpm, _cpi, _imacec, _gdp, _jobs, _exports,
    lambda d, f, s, e: _growth_sentence(d, f, s, e, "wages_ir", "Las remuneraciones nominales de {month}",
                                        "Nominal wages", RISE_PLURAL),
    _eee, _eof,
    lambda d, f, s, e: _growth_sentence(d, f, s, e, "ppi_total", "Los precios de productor (IPP de industrias) de {month}",
                                        "Producer prices (industry PPI)", RISE_PLURAL),
    lambda d, f, s, e: _growth_sentence(d, f, s, e, "iali", "Los avisos laborales en internet de {month}",
                                        "Internet job ads", GROW_PLURAL),
    _regions, _retail,
]


def _span(f: F, start: pd.Timestamp, end: pd.Timestamp) -> str:
    if start.month == end.month:
        return f.t(f"Publicaciones del {start.day} al {end.day} de {f.month_name(end)}",
                   f"Releases from {f.month_name(end)} {start.day} to {end.day}")
    return f.t(f"Publicaciones del {start.day} de {f.month_name(start)} al {end.day} de {f.month_name(end)}",
               f"Releases from {f.month_name(start)} {start.day} to {f.month_name(end)} {end.day}")


def week_note(d: Data, f: F, today) -> WeekNote | None:
    """The note for the week ending ``today``, or None when nothing on the site was released in two weeks."""
    end = pd.Timestamp(today)
    for days in (WINDOW_DAYS, FALLBACK_DAYS):
        start = end - pd.Timedelta(days=days)
        found = []
        for item in ITEMS:
            try:
                got = item(d, f, start, end)
            except (KeyError, IndexError, ValueError, TypeError):
                got = None  # a missing or malformed series leaves its sentence out
            if got is not None:
                found.append(got[1])
        if len(found) >= MIN_ITEMS or (days == FALLBACK_DAYS and found):
            title = f.t("La semana en datos", "The week in data") if days == WINDOW_DAYS else \
                f.t("Las últimas dos semanas en datos", "The last two weeks in data")
            return WeekNote(title, _span(f, start, end), found[:MAX_ITEMS], days)
    return None


__all__ = ["DailyValue", "WeekNote", "daily_values", "week_note"]


def how_to(f: F) -> tuple[str, str, str]:
    """The front page's opening: (a heading for screen readers, what the page holds, how to use the site)."""
    return (f.t("Qué hay en esta página y cómo usarla", "What this page holds and how to use it"),
            f.t("Esta página resume la economía chilena con los datos públicos más recientes: lo que se publicó en la "
                "semana, las cifras principales, cuatro preguntas sobre inflación, empleo, actividad y la tasa de "
                "política, un mapa de actividad e inflación y tablas con los últimos datos.",
                "This page sums up Chile's economy with the latest public data: what came out this week, the headline "
                "numbers, four questions on inflation, jobs, activity and the policy rate, a map of activity against "
                "inflation and tables with the latest readings."),
            f.t("El menú de arriba lleva a cada tema en detalle y el buscador (o la tecla /) encuentra cualquier "
                "indicador. En cada gráfico, los botones cambian el período o pasan de nivel a variación, y bajo él están "
                "sus datos, para leer o descargar. Calendario lista las próximas publicaciones, Métodos explica cada "
                "cálculo y Acerca de cuenta quién hace el sitio.",
                "The menu at the top leads to each topic in detail, and the search box (or the / key) finds any "
                "indicator. On each chart, the buttons change the period or switch between level and change, and its "
                "data sit below it, to read or download. Calendar lists upcoming releases, Methods explains each "
                "calculation and About says who makes the site."))
