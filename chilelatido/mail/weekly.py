"""The weekly email, "Datos de la semana", sent on Saturday mornings.

It holds the week's releases that update the site (from the release calendar, Saturday to Friday), each with its
figure, the figure before (the previous observation of the same series as the data show it today) and the Banco
Central's survey median where a survey asks about it; up to two of the site's charts, picked by how much the week's
figures surprised (against the survey, or against the series' own history of changes); the week in markets for Chile
and the world, each row with its change over the calendar week and over the year; and next week's releases.

Every number is computed here from the site's data and formatted through F, so the Spanish and English emails carry
the same figures. The text describes what the numbers did and never forecasts the Banco Central's decisions
(CLAUDE.md rule 13). Release names from the calendars stay in Spanish (rule 11).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import pandas as pd

from chilelatido import metrics
from chilelatido.calendar import _fold
from chilelatido.dollar import market_days
from chilelatido.releases import updates_site
from chilelatido.site.data import Data
from chilelatido.site.fmt import DASH, DAYS_FULL, EN, ES, SITE, F, _ok

WEB = SITE + "correo/semana/"  # web copies: <WEB><date>/ (Spanish) and <WEB><date>/en/
SUBSCRIBE = SITE  # until the subscription page exists, "subscribe" leads to the site
NAME = ("Datos de la semana", "This week's data")
MAX_PICKS = 2
CALM = ("2020-03-01", "2021-12-31")  # left out when measuring how unusual a change is

# Placeholders the sending step fills for each reader (chilelatido.mail.render keeps them as they are).
UNSUBSCRIBE_LIST = "{{unsubscribe_list_url}}"
UNSUBSCRIBE_ALL = "{{unsubscribe_all_url}}"
MANAGE = "{{manage_url}}"

GREEN, RED = "up", "down"


# ---------------------------------------------------------------- the email's parts


@dataclass
class Release:
    title: str  # "Precios de productor (IPP de industrias), noviembre"
    meta: str  # "INE, jueves 24 dic, 9:00"
    value: list[str]  # the figure: a headline line and detail lines
    before: list[str]  # the same lines for the previous observation
    survey: str  # the survey median, or "Sin encuesta"
    url: str  # the figure's chart on the site
    has_survey: bool = False
    score: float = 0.0  # how unusual the figure was (surprise or change in standard deviations)
    order: int = 0  # importance: the order of SPECS
    main: bool = True  # whether its chart can be one of the week's picks (Spec.main and Spec.picture)
    chart: str = ""
    page: str = ""
    reading: str = ""  # a sentence on the figure for the chart picks
    short: str = ""  # the short name for the subject line


@dataclass
class Change:
    text: str
    tone: str = ""  # GREEN, RED or "" (unchanged)


@dataclass
class MarketRow:
    label: str
    dated: str  # "(23 dic)" when the last value is older than the table's last market day
    value: str
    week: Change
    year: Change
    url: str


@dataclass
class MarketGroup:
    title: str
    rows: list[MarketRow]


@dataclass
class Coming:
    day: str
    time: str
    title: str
    source: str
    before: str
    survey: str
    url: str


@dataclass
class Pick:
    cid: str  # the chart's id on the site, without the language prefix: "chart-ppi"
    page: str
    title: str
    reading: str
    alt: str
    url: str
    image: str = ""  # the PNG's address, filled when the images are drawn


@dataclass
class Weekly:
    lang: str
    issue: str  # the Saturday it goes out, ISO
    subject: str
    preheader: str
    kicker: str
    dateline: str
    lede: list[str]
    releases: list[Release]
    also: str
    releases_note: str
    picks: list[Pick]
    chile: list[MarketGroup]
    world: list[MarketGroup]
    markets_note: str
    coming: list[Coming]
    coming_note: str
    web_url: str
    site_url: str
    labels: dict[str, str] = field(default_factory=dict)
    footer: list[str] = field(default_factory=list)

    def strings(self) -> list[str]:
        """Every text the email can show, for the guard's number check."""
        out = [self.subject, self.preheader, self.kicker, self.dateline, self.also, self.releases_note,
               self.markets_note, self.coming_note, *self.lede, *self.labels.values(), *self.footer]
        for r in self.releases:
            out += [r.title, r.meta, r.survey, r.reading, *r.value, *r.before]
        for p in self.picks:
            out += [p.title, p.reading, p.alt]
        for g in self.chile + self.world:
            out.append(g.title)
            for row in g.rows:
                out += [row.label, row.dated, row.value, row.week.text, row.year.text]
        for c in self.coming:
            out += [c.day, c.time, c.title, c.source, c.before, c.survey]
        return [s for s in out if s]


# ---------------------------------------------------------------- small helpers


def _s(series: pd.Series | None) -> pd.Series | None:
    if series is None:
        return None
    clean = series.dropna().sort_index()
    return clean if not clean.empty else None


def _at(series: pd.Series | None, when) -> float:
    if series is None or when is None:
        return float("nan")
    value = series.get(pd.Timestamp(when), float("nan"))
    return float(value) if _ok(value) else float("nan")


def _on_or_before(series: pd.Series | None, when) -> tuple[pd.Timestamp | None, float]:
    if series is None:
        return None, float("nan")
    earlier = series[series.index <= pd.Timestamp(when)]
    return (earlier.index[-1], float(earlier.iloc[-1])) if not earlier.empty else (None, float("nan"))


def _previous(series: pd.Series | None, when) -> pd.Timestamp | None:
    if series is None or when is None:
        return None
    earlier = series.index[series.index < pd.Timestamp(when)]
    return earlier[-1] if len(earlier) else None


def _yoy(d: Data, key: str) -> pd.Series | None:
    s = _s(d(key))
    return _s(metrics.yoy(s, d.freq(key) or "MONTHLY")) if s is not None else None


def _change(d: Data, key: str) -> pd.Series | None:
    s = _s(d(key))
    return _s(metrics.pct_change(s, 1)) if s is not None else None


def calm(series: pd.Series | None) -> pd.Series | None:
    """The series without the pandemic months, whose swings would make every later change look small."""
    if series is None:
        return None
    return series[(series.index < CALM[0]) | (series.index > CALM[1])]


def change_score(measure: pd.Series | None, when) -> float:
    """How large the change to ``when`` was against the series' changes since 2010, in standard deviations."""
    if measure is None or when not in measure.index:
        return 0.0
    moves = calm(measure.diff().dropna())
    moves = moves[moves.index >= "2010-01-01"] if moves is not None else None
    if moves is None or len(moves) < 12 or not moves.std():
        return 0.0
    return abs(float(measure.diff().get(when, 0.0))) / float(moves.std())


def surprise_score(table: pd.DataFrame | None, when) -> float | None:
    """The surprise for ``when`` (actual minus survey) against the series' surprises, in standard deviations."""
    if table is None or table.empty:
        return None
    month = pd.Timestamp(when).to_period("M").to_timestamp()
    if month not in table.index:
        return None
    history = calm(table["surprise"])
    if history is None or len(history) < 12 or not history.std():
        return None
    return abs(float(table.loc[month, "surprise"])) / float(history.std())


def weekday_day(f: F, when) -> str:
    """'jueves 24 dic' / 'Thursday, Dec 24'."""
    when = pd.Timestamp(when)
    name, month = DAYS_FULL[f.lang.code][when.weekday()], f.lang.months[when.month - 1]
    return f"{name} {when.day} {month}" if f.es else f"{name}, {month} {when.day}"


def short(f: F, when) -> str:
    """'24 dic' / 'Dec 24'."""
    when = pd.Timestamp(when)
    month = f.lang.months[when.month - 1]
    return f"{when.day} {month}" if f.es else f"{month} {when.day}"


def clock(text: str) -> str:
    """'08:30' as '8:30'."""
    text = str(text or "").strip()
    return text[1:] if len(text) == 5 and text.startswith("0") else text


def chart_url(f: F, page: str, cid: str) -> str:
    """The chart on the site, in the email's language (CLAUDE.md: English links carry ?lang=en)."""
    base = SITE + (f"{page}/" if page else "")
    if not cid:
        return base + ("?lang=en" if not f.es else "")
    return base + ("?lang=en" if not f.es else "") + f"#{f.lang.code}-{cid}"


QUARTER = {"es": ("primer", "segundo", "tercer", "cuarto"), "en": ("first", "second", "third", "fourth")}


def quarter_words(f: F, when) -> str:
    return f.t(f"{QUARTER['es'][(when.month - 1) // 3]} trimestre", f"{QUARTER['en'][(when.month - 1) // 3]} quarter")


def month_words(f: F, when) -> str:
    return f.month_name(when)


def moving_quarter(f: F, when) -> str:
    """The ENE's moving quarter: 'septiembre a noviembre' / 'September to November'."""
    start = when - pd.DateOffset(months=2)
    return f.t(f"{f.month_name(start)} a {f.month_name(when)}", f"{f.month_name(start)} to {f.month_name(when)}")


# ---------------------------------------------------------------- the releases


@dataclass
class Spec:
    """A release the site follows: which calendar entries it matches, the series it brings and how to show it."""

    pattern: str  # folded calendar name, as in chilelatido.releases
    key: str  # the series whose release date chilelatido.releases knows
    name: tuple[str, str]
    short: tuple[str, str]
    measure: Callable[[Data], pd.Series | None]  # the headline measure over time
    lines: Callable[[Data, F, pd.Timestamp], list[str]]  # the figure for one observation
    period: Callable[[F, pd.Timestamp], str] = month_words
    page: str = ""
    chart: str = ""
    survey: Callable[[Data, F, pd.Timestamp], str] | None = None
    surprises: Callable[[Data], pd.DataFrame | None] | None = None
    main: bool = True  # a main release, whose chart can be one of the week's picks (not the weekly or experimental ones)
    picture: bool = True  # the linked chart shows the figure itself (the regional chart shows four-quarter growth)


def _pct_line(f: F, value: float, es: str, en: str, decimals: int = 1) -> str:
    return f"{f.pct(value, decimals, signed=True)} {f.t(es, en)}" if _ok(value) else ""


def _imacec_lines(d: Data, f: F, when) -> list[str]:
    total, nm = _yoy(d, "imacec"), _yoy(d, "imacec_nonmining")
    return [_pct_line(f, _at(total, when), "a/a", "y/y"),
            f.t(f"no minero {f.pct(_at(nm, when), 1, signed=True)}", f"non-mining {f.pct(_at(nm, when), 1, signed=True)}")
            if _ok(_at(nm, when)) else ""]


def _imacec_survey(d: Data, f: F, when) -> str:
    eee, nm = _s(d("eee_imacec")), _s(d("eee_imacec_nonmining"))
    survey = pd.Timestamp(when) + pd.DateOffset(months=1)  # the EEE of month m asks about m-1
    value, other = _at(eee, survey), _at(nm, survey)
    if not _ok(value):
        return ""
    extra = f.t(f", no minero {f.pct(other, 1, signed=True)}", f", non-mining {f.pct(other, 1, signed=True)}") \
        if _ok(other) else ""
    return f.t(f"EEE de {f.month_name(survey)}: {f.pct(value, 1, signed=True)}{extra}",
               f"{f.month_name(survey)} EEE: {f.pct(value, 1, signed=True)}{extra}")


def _imacec_table(d: Data):
    from chilelatido.site.home import imacec_surprise_table

    return imacec_surprise_table(d)


def _cpi_lines(d: Data, f: F, when) -> list[str]:
    mom, yoy = _s(d("cpi_var")), _s(d("cpi_yoy"))
    return [_pct_line(f, _at(mom, when), "en el mes", "in the month"),
            _pct_line(f, _at(yoy, when), "en 12 meses", "over 12 months")]


def _cpi_survey(d: Data, f: F, when) -> str:
    eof = _s(d("eof_cpi"))
    if eof is None:
        return ""
    month = pd.Timestamp(when).to_period("M")
    rounds = eof[eof.index.to_period("M") == month]
    if rounds.empty:
        return ""
    day = rounds.index[-1]
    return f.t(f"EOF del {short(f, day)}: {f.pct(float(rounds.iloc[-1]), 1, signed=True)} en el mes",
               f"{short(f, day)} EOF: {f.pct(float(rounds.iloc[-1]), 1, signed=True)} in the month")


def _cpi_table(d: Data):
    from chilelatido.site.home import cpi_surprise_table

    return cpi_surprise_table(d)


def _jobs_lines(d: Data, f: F, when) -> list[str]:
    rate = _s(d("unemployment_nsa"))
    value = _at(rate, when)
    year = _at(rate, pd.Timestamp(when) - pd.DateOffset(months=12))
    lines = [f.t(f"desocupación {f.pct(value)}", f"unemployment {f.pct(value)}") if _ok(value) else ""]
    if _ok(year):
        lines.append(f.t(f"{f.pp(value - year)} en un año", f"{f.pp(value - year)} in a year"))
    return lines


def _gdp_lines(d: Data, f: F, when) -> list[str]:
    yoy, sa = _yoy(d, "gdp_q"), _change(d, "gdp_sa")
    lines = [_pct_line(f, _at(yoy, when), "a/a", "y/y")]
    if _ok(_at(sa, when)):
        lines.append(f.t(f"desest. {f.pct(_at(sa, when), 1, signed=True)} t/t",
                         f"s.a. {f.pct(_at(sa, when), 1, signed=True)} q/q"))
    return lines


def _growth_lines(key: str, extra: list[tuple[str, str, str]] | None = None, month_key: str | None = None):
    """The 12-month change of ``key`` with detail lines: other series' 12-month changes ("minería", "mining") and the
    monthly change of ``month_key``."""

    def lines(d: Data, f: F, when) -> list[str]:
        out = [_pct_line(f, _at(_yoy(d, key), when), "a/a", "y/y")]
        if month_key:
            out.append(_pct_line(f, _at(_change(d, month_key), when), "en el mes", "in the month"))
        for other, es, en in extra or []:
            value = _at(_yoy(d, other), when)
            if _ok(value):
                out.append(f"{f.t(es, en)} {f.pct(value, 1, signed=True)}")
        return out

    return lines


def _money(f: F, value: float) -> str:
    return f.t(f"US${f.num(value, 0)} mill.", f"US${f.num(value, 0)} mn") if _ok(value) else ""


def _weekly_exports_lines(d: Data, f: F, when) -> list[str]:
    total, copper = _s(d("exports_weekly")), _s(d("exports_copper_weekly"))
    lines = [_money(f, _at(total, when))]
    if _ok(_at(copper, when)):
        lines.append(f.t(f"cobre {_money(f, _at(copper, when))}", f"copper {_money(f, _at(copper, when))}"))
    return lines


def _monthly_exports_lines(d: Data, f: F, when) -> list[str]:
    from chilelatido.site.trade import monthly

    total, copper = monthly(d, "exports_total"), monthly(d, "exports_copper")
    month = pd.Timestamp(when).to_period("M").to_timestamp()
    lines = [_money(f, _at(total, month))]
    year = _at(total, month - pd.DateOffset(months=12))
    if _ok(year) and year > 0:
        lines.append(_pct_line(f, (_at(total, month) / year - 1) * 100, "a/a", "y/y"))
    if _ok(_at(copper, month)):
        lines.append(f.t(f"cobre {_money(f, _at(copper, month))}", f"copper {_money(f, _at(copper, month))}"))
    return lines


def _retail_measure(d: Data) -> pd.Series | None:
    """The 28-day change at each month's last day: each monthly release of the index ends on one."""
    from chilelatido.site.home import retail_yoy

    daily = _s(retail_yoy(d))
    if daily is None:
        return None
    ends = daily.groupby(daily.index.to_period("M")).tail(1)
    return _s(ends[ends.index == ends.index.to_period("M").to_timestamp("M")])


def _retail_lines(d: Data, f: F, when) -> list[str]:
    return [_pct_line(f, _at(_retail_measure(d), when), "a/a", "y/y"), f.t("pesos corrientes", "current pesos")]


def _eee_lines(d: Data, f: F, when) -> list[str]:
    infl, tpm = _s(d("eee_infl_11m")), _s(d("eee_tpm_11m"))
    lines = [f.t(f"inflación en 11 meses {f.pct(_at(infl, when))}", f"inflation in 11 months {f.pct(_at(infl, when))}")
             if _ok(_at(infl, when)) else ""]
    if _ok(_at(tpm, when)):
        lines.append(f.t(f"TPM en 11 meses {f.pct(_at(tpm, when), 2)}", f"TPM in 11 months {f.pct(_at(tpm, when), 2)}"))
    return lines


def _eof_lines(d: Data, f: F, when) -> list[str]:
    cpi, tpm = _s(d("eof_cpi")), _s(d("eof_tpm"))
    lines = [f.t(f"IPC de {f.month_name(when)} {f.pct(_at(cpi, when), 1, signed=True)}",
                 f"{f.month_name(when)} CPI {f.pct(_at(cpi, when), 1, signed=True)}") if _ok(_at(cpi, when)) else ""]
    if _ok(_at(tpm, when)):
        lines.append(f.t(f"TPM en la próxima reunión {f.pct(_at(tpm, when), 2)}",
                         f"TPM at the next meeting {f.pct(_at(tpm, when), 2)}"))
    return lines


def _permits_lines(d: Data, f: F, when) -> list[str]:
    s = _s(d("permits_dwellings"))
    value = _at(s, when)
    lines = [f.t(f"{f.num(value, 0)} viviendas", f"{f.num(value, 0)} dwellings") if _ok(value) else ""]
    year = _at(s, pd.Timestamp(when) - pd.DateOffset(months=12))
    if _ok(year) and year > 0:
        lines.append(_pct_line(f, (value / year - 1) * 100, "a/a", "y/y"))
    return lines


def _tpm_measure(d: Data) -> pd.Series | None:
    tpm = _s(d("tpm"))
    if tpm is None:
        return None
    steps = tpm[tpm.diff().fillna(0) != 0]
    return steps if not steps.empty else None


def _rpm_lines(d: Data, f: F, when) -> list[str]:
    tpm = _s(d("tpm"))
    level = _at(tpm, when)
    before = _on_or_before(tpm, pd.Timestamp(when) - pd.Timedelta(days=1))[1]
    lines = [f"TPM {f.pct(level, 2)}" if _ok(level) else ""]
    if _ok(before):
        lines.append(f.bp((level - before) * 100))
    return lines


def _ipv_lines(d: Data, f: F, when) -> list[str]:
    return [_pct_line(f, _at(_yoy(d, "ipv"), when), "a/a", "y/y")]


def _regional_measure(d: Data) -> pd.Series | None:
    s = _s(d("gdp_regionalized"))
    return _yoy_quarterly(s)


def _yoy_quarterly(s: pd.Series | None) -> pd.Series | None:
    return _s(metrics.yoy(s, "QUARTERLY")) if s is not None else None


def _regional_lines(d: Data, f: F, when) -> list[str]:
    """The two regions that fell most and the one that grew most, in the quarter against a year earlier."""
    from chilelatido.site.tracker_panels import GDP_REGIONS

    names = dict(GDP_REGIONS)
    rows = {}
    for code, _ in GDP_REGIONS:
        yoy = _yoy_quarterly(_s(d(f"gdp_r{code}")))
        if _ok(_at(yoy, when)):
            rows[code] = _at(yoy, when)
    if len(rows) < 12:
        return []
    ranked = sorted(rows.items(), key=lambda item: item[1])
    picked = [ranked[0], ranked[1], ranked[-1]]
    return [f"{names[code]} {f.pct(value, 1, signed=True)}" for code, value in picked]


def _regional_before(d: Data, f: F, when, now) -> list[str]:
    """The same regions as the latest quarter's lines, one quarter earlier (the email's "Antes")."""
    from chilelatido.site.tracker_panels import GDP_REGIONS

    names = {v: k for k, v in GDP_REGIONS}
    out = []
    for line in _regional_lines(d, f, now):
        region = line.rsplit(" ", 1)[0]
        code = names.get(region)
        yoy = _yoy_quarterly(_s(d(f"gdp_r{code}"))) if code else None
        out.append(f"{region} {f.pct(_at(yoy, when), 1, signed=True)}" if _ok(_at(yoy, when)) else DASH)
    return out


def _invoices_lines(d: Data, f: F, when) -> list[str]:
    return [_pct_line(f, _at(_yoy(d, "invoices_total"), when), "a/a", "y/y"), f.t("pesos corrientes", "current pesos")]


def _wages_lines(d: Data, f: F, when) -> list[str]:
    nominal = _yoy(d, "wages_ir")
    lines = [_pct_line(f, _at(nominal, when), "a/a nominal", "y/y nominal")]
    cpi = _s(d("cpi_index"))
    wages = _s(d("wages_ir"))
    if cpi is not None and wages is not None:
        real = _s(metrics.yoy((wages / cpi.reindex(wages.index)).dropna(), "MONTHLY"))
        if _ok(_at(real, when)):
            lines.append(_pct_line(f, _at(real, when), "real", "real"))
    return lines


def _ppi_lines(d: Data, f: F, when) -> list[str]:
    return _growth_lines("ppi_total", month_key="ppi_total")(d, f, when)


SPECS: list[Spec] = [
    Spec("reunion de politica monetaria", "tpm", ("Reunión de Política Monetaria", "Monetary Policy Meeting"),
         ("la RPM", "the RPM"), _tpm_measure, _rpm_lines, period=lambda f, w: short(f, w), page="mercados",
         chart="chart-tpm-history"),
    Spec("precios al consumidor", "cpi_var", ("IPC", "CPI"), ("IPC", "CPI"), lambda d: _s(d("cpi_var")), _cpi_lines,
         page="inflacion", chart="chart-cpi-contributions", survey=_cpi_survey, surprises=_cpi_table),
    Spec("imacec", "imacec", ("Imacec", "IMACEC"), ("Imacec", "IMACEC"), lambda d: _yoy(d, "imacec"), _imacec_lines,
         page="actividad", chart="chart-imacec-changes", survey=_imacec_survey, surprises=_imacec_table),
    Spec("cuentas nacionales trimestrales", "gdp_q", ("PIB", "GDP"), ("PIB", "GDP"), lambda d: _yoy(d, "gdp_q"),
         _gdp_lines, period=quarter_words, page="actividad", chart="chart-gdp"),
    Spec("empleo nacional", "unemployment_nsa", ("Empleo Nacional", "Employment survey"), ("empleo", "jobs"),
         lambda d: _s(d("unemployment_nsa")), _jobs_lines, period=moving_quarter, page="empleo",
         chart="chart-unemployment-both"),
    Spec("comercio exterior -", "exports_total", ("Comercio exterior", "Foreign trade"), ("exportaciones", "exports"),
         lambda d: _yoy(d, "exports_total"), _monthly_exports_lines, page="comercio", chart="chart-exports-sector"),
    Spec("remuneraciones", "wages_ir", ("Remuneraciones", "Wages"), ("salarios", "wages"), lambda d: _yoy(d, "wages_ir"),
         _wages_lines, page="empleo", chart="chart-wages"),
    Spec("encuesta de expectativas economicas", "eee_infl_11m", ("Encuesta de Expectativas Económicas",
                                                                  "Economic Expectations Survey"),
         ("la EEE", "the EEE"), lambda d: _s(d("eee_infl_11m")), _eee_lines, page="inflacion", chart="chart-eee"),
    Spec("operadores financieros", "eof_cpi", ("Encuesta de Operadores Financieros", "Financial Traders' Survey"),
         ("la EOF", "the EOF"), lambda d: _s(d("eof_cpi")), _eof_lines, period=lambda f, w: short(f, w),
         page="mercados", chart="chart-policy-path"),
    Spec("precios de productor", "ppi_total", ("Precios de productor (IPP de industrias)", "Producer prices (industry PPI)"),
         ("precios de productor", "producer prices"), lambda d: _yoy(d, "ppi_total"), _ppi_lines, page="inflacion",
         chart="chart-ppi"),
    Spec("produccion industrial", "ine_industrial_production", ("Producción industrial (INE)", "Industrial production (INE)"),
         ("producción industrial", "industrial production"), lambda d: _yoy(d, "ine_industrial_production"),
         _growth_lines("ine_industrial_production", [("ine_mining_production", "minería", "mining"),
                                                     ("ine_manufacturing_production", "manufactura", "manufacturing")]),
         page="actividad", chart="chart-ine-production"),
    Spec("actividad del comercio", "ine_commerce_activity", ("Actividad del comercio (INE)", "Commerce activity (INE)"),
         ("comercio", "commerce"), lambda d: _yoy(d, "ine_commerce_activity"),
         _growth_lines("ine_commerce_activity", [("supermarket_sales_real", "supermercados", "supermarkets")]),
         page="actividad", chart="chart-ine-production"),
    Spec("pib regional trimestral", "gdp_r13", ("PIB regional real", "Real regional GDP"),
         ("PIB regional real", "real regional GDP"), _regional_measure, _regional_lines,
         period=lambda f, w: f.t(f"{quarter_words(f, w)}, frente a un año antes",
                                 f"{quarter_words(f, w)}, against a year earlier"),
         page="actividad", chart="chart-gdp-regions", picture=False),
    Spec("permisos de edificacion autorizada", "permits_dwellings", ("Permisos de edificación", "Building permits"),
         ("permisos de edificación", "building permits"), lambda d: _yoy(d, "permits_dwellings"), _permits_lines,
         page="actividad", chart="chart-permits-dwellings-change"),
    Spec("avisos laborales de internet", "iali", ("Avisos laborales en internet", "Internet job ads"),
         ("avisos laborales", "job ads"), lambda d: _yoy(d, "iali"), _growth_lines("iali"), page="empleo",
         chart="chart-jobads-yoy"),
    Spec("indice de precios de vivienda", "ipv", ("Precios de vivienda (IPV)", "House prices (IPV)"),
         ("precios de vivienda", "house prices"), lambda d: _yoy(d, "ipv"), _ipv_lines, period=quarter_words,
         page="actividad", chart="chart-ipv"),
    Spec("comercio exterior semanal", "exports_weekly", ("Exportaciones de bienes", "Goods exports"),
         ("exportaciones de la semana", "weekly exports"), lambda d: _s(d("exports_weekly")), _weekly_exports_lines,
         page="comercio", chart="chart-trade-weekly", main=False),
    Spec("ventas diarias del comercio minorista", "ivdcm", ("Ventas diarias del comercio minorista",
                                                             "Daily retail sales"),
         ("ventas del comercio", "retail sales"), _retail_measure, _retail_lines, page="actividad",
         chart="chart-retail", main=False),
    Spec("compraventas por actividad economica", "invoices_total", ("Compraventas con factura electrónica (CVAE)",
                                                                     "Sales with electronic invoices (CVAE)"),
         ("compraventas", "invoiced sales"), lambda d: _yoy(d, "invoices_total"), _invoices_lines, page="actividad",
         chart="chart-invoices", main=False),
]


def spec_for(release: str) -> Spec | None:
    name = _fold(release)
    return next((s for s in SPECS if s.pattern in name), None)


SOURCE_NAMES = {"BCCh": ("Banco Central", "Banco Central"), "INE": ("INE", "INE")}


def _source(f: F, source: str) -> str:
    es, en = SOURCE_NAMES.get(str(source), (str(source), str(source)))
    return f.t(es, en)


def _period_text(spec: Spec, f: F, when, d: Data) -> str:
    if spec.key == "exports_weekly":
        series = _s(d("exports_weekly"))
        start = _previous(series, when)
        first = (start + pd.Timedelta(days=1)) if start is not None else None
        if first is None:
            return short(f, when)
        if first.month == when.month:
            return f.t(f"{first.day} al {short(f, when)}", f"{f.lang.months[when.month - 1]} {first.day} to {when.day}")
        return f.t(f"{short(f, first)} al {short(f, when)}", f"{short(f, first)} to {short(f, when)}")
    if spec.key == "ivdcm":
        return f.t(f"28 días al {short(f, when)}", f"28 days to {short(f, when)}")
    return spec.period(f, when)


def _released(d: Data, spec: Spec, when) -> pd.Timestamp | None:
    day, _how = d.releases.lookup(spec.key, pd.Timestamp(when), d.freq(spec.key) or "MONTHLY")
    return pd.Timestamp(day) if day is not None else None


def _meta(f: F, entry) -> str:
    meta = f"{_source(f, entry['source'])}, {weekday_day(f, entry['when'])}"
    return meta + (f", {clock(entry['time'])}" if clock(entry.get("time", "")) else "")


def _rpm_row(d: Data, f: F, entry, spec: Spec) -> Release | None:
    """The policy rate the meeting set (in force from the next day) against the rate before and the median of the last
    financial traders' survey (EOF) taken in the three weeks before the meeting."""
    tpm = _s(d("tpm"))
    day = pd.Timestamp(entry["when"])
    if tpm is None:
        return None
    after = tpm[tpm.index > day]
    _, before = _on_or_before(tpm, day)
    if after.empty or not _ok(before):
        return None
    level = float(after.iloc[0])
    moved = (level - before) * 100
    eof = _s(d("eof_tpm"))
    rounds = eof[(eof.index <= day) & (eof.index >= day - pd.Timedelta(days=21))] if eof is not None else None
    survey, score, has_survey = f.t("Sin encuesta", "No survey"), 0.0, False
    if rounds is not None and not rounds.empty:
        has_survey = True
        expected = float(rounds.iloc[-1])
        survey = f.t(f"EOF del {short(f, rounds.index[-1])}: {f.pct(expected, 2)}",
                     f"{short(f, rounds.index[-1])} EOF: {f.pct(expected, 2)}")
        score = abs(level - expected) / 0.25
    return Release(title=f"{f.t(*spec.name)}, {short(f, day)}", meta=_meta(f, entry),
                   value=[f"TPM {f.pct(level, 2)}", f.bp(moved)], before=[f"TPM {f.pct(before, 2)}"], survey=survey,
                   url=chart_url(f, spec.page, spec.chart), score=score, has_survey=has_survey,
                   order=SPECS.index(spec), chart=spec.chart,
                   page=spec.page, short=f.t(*spec.short))


def release_rows(d: Data, f: F, start: pd.Timestamp, end: pd.Timestamp) -> tuple[list[Release], list[str]]:
    """The week's releases that update the site, as rows, and the names of those whose figures the data do not have
    yet (or that the email does not show)."""
    cal = d.calendar.copy()
    if cal.empty:
        return [], []
    cal["when"] = pd.to_datetime(cal["date"], errors="coerce")
    cal = cal[(cal["when"] >= start) & (cal["when"] <= end)].sort_values(["when", "time"])
    rows, missing, seen = [], [], set()
    for _, entry in cal.iterrows():
        if not updates_site(entry["release"]):
            continue
        spec = spec_for(entry["release"])
        if spec is None:
            missing.append(entry["release"])
            continue
        if spec.pattern in seen:
            continue
        if spec.key == "tpm":
            row = _rpm_row(d, f, entry, spec)
            if row is None:
                missing.append(entry["release"])
            else:
                seen.add(spec.pattern)
                rows.append(row)
            continue
        measure = spec.measure(d)
        if measure is None:
            continue
        when = measure.index[-1]
        day = _released(d, spec, when)
        if day is None or not (start <= day <= end):
            missing.append(entry["release"])  # the calendar lists it, the data do not have it yet
            continue
        seen.add(spec.pattern)
        prev = _previous(measure, when)
        lines = [x for x in spec.lines(d, f, when) if x]
        if spec.key == "gdp_r13":
            before = _regional_before(d, f, prev, when) if prev is not None else []
        else:
            before = [x for x in spec.lines(d, f, prev) if x and x not in lines] if prev is not None else []
        survey = spec.survey(d, f, when) if spec.survey else ""
        score = None
        if spec.surprises is not None:
            score = surprise_score(spec.surprises(d), when)
        if score is None:
            score = change_score(measure, when)
        meta = _meta(f, entry)
        rows.append(Release(
            title=f"{f.t(*spec.name)}, {_period_text(spec, f, when, d)}", meta=meta, value=lines, before=before,
            survey=survey or f.t("Sin encuesta", "No survey"), url=chart_url(f, spec.page, spec.chart), score=score,
            has_survey=bool(survey), order=SPECS.index(spec), main=spec.main and spec.picture, chart=spec.chart,
            page=spec.page, short=f.t(*spec.short)))
    rows.sort(key=lambda r: r.order)
    return rows, missing


# ---------------------------------------------------------------- markets


@dataclass
class Market:
    key: str
    label: tuple[str, str]
    series: Callable[[Data], pd.Series | None]
    kind: str  # "pct", "bp" (rates in %), "bp_level" (spreads in bp) or "pts"
    decimals: int
    page: str
    chart: str
    prefix: str = ""
    suffix: str = ""
    inverted: bool = False  # rates, spreads and the VIX: a fall is green
    dated: bool = True  # show the market day when it is older than the table's last day


def _shifted(key: str):
    """A Banco Central daily series moved back to its market day (it dates each value by the day it applies)."""
    return lambda d: market_days(_s(d(key)))


def _euro(d: Data) -> pd.Series | None:
    parity = market_days(_s(d("fx_eur")))  # euros per dollar
    return (1 / parity) if parity is not None else None


def _embig_chile(d: Data) -> pd.Series | None:
    frame = d.embig()
    return _s(frame["chile"]) if frame is not None and "chile" in frame else None


def _licensed(name: str):
    def read(d: Data) -> pd.Series | None:
        from chilelatido.globalmarkets import SOURCES

        return _s(d.licensed(SOURCES[name].key, SOURCES[name].name))

    return read


CHILE = [
    (("Dólar, acciones y cobre", "Dollar, stocks and copper"), [
        Market("usd", ("Dólar observado", "Observed dollar"), _shifted("usd_observed"), "pct", 2, "mercados", "chart-usd",
               prefix="$"),
        Market("ipsa", ("IPSA", "IPSA"), lambda d: _s(d.ipsa_daily()), "pct", 2, "mercados", "chart-ipsa"),
        Market("copper", ("Cobre, US$ por libra", "Copper, US$ per pound"), lambda d: _s(d.copper()), "pct", 2,
               "mercados", "chart-copper"),
    ]),
    (("Tasas y riesgo", "Rates and risk"), [
        Market("tpm", ("Tasa de política monetaria", "Monetary policy rate"), lambda d: _s(d("tpm")), "bp", 2,
               "mercados", "chart-tpm-history", suffix="%", inverted=True, dated=False),
        Market("swap2", ("Swap a 2 años", "2-year swap"), lambda d: _s(d("spc_2y")), "bp", 2, "mercados",
               "chart-policy-path", suffix="%", inverted=True),
        Market("bcp10", ("Bono en pesos a 10 años", "10-year peso bond"), lambda d: _s(d("bcp_10y")), "bp", 2,
               "mercados", "chart-yields", suffix="%", inverted=True),
        Market("embig", ("Riesgo soberano, EMBI", "Sovereign risk, EMBI"), _embig_chile, "bp_level", 0, "mercados",
               "chart-embig", inverted=True),
    ]),
]

WORLD = [
    (("Acciones y volatilidad", "Stocks and volatility"), [
        Market("sp500", ("S&P 500", "S&P 500"), _licensed("sp500"), "pct", 2, "internacional", "chart-sp500"),
        Market("vix", ("Volatilidad, VIX", "Volatility, VIX"), _licensed("vix"), "pts", 1, "internacional", "chart-vix",
               inverted=True),
    ]),
    (("Tasas de Estados Unidos", "US rates"), [
        Market("ust2", ("Tesoro a 2 años", "2-year Treasury"), lambda d: _s(d.us_yield("dgs2")), "bp", 2,
               "internacional", "chart-us-10y", suffix="%", inverted=True),
        Market("ust10", ("Tesoro a 10 años", "10-year Treasury"), lambda d: _s(d.us_yield("dgs10")), "bp", 2,
               "internacional", "chart-us-10y", suffix="%", inverted=True),
    ]),
    (("Monedas", "Currencies"), [
        Market("broad", ("Dólar global, índice de la Fed", "Broad dollar, Fed index"), lambda d: _s(d.broad_dollar()),
               "pct", 1, "internacional", "chart-usd-broad"),
        Market("eur", ("Euro, US$ por euro", "Euro, US$ per euro"), _euro, "pct", 4, "internacional",
               "chart-currencies"),
    ]),
    (("Materias primas", "Commodities"), [
        Market("gold", ("Oro, US$ por onza", "Gold, US$ per ounce"), _shifted("gold"), "pct", 0, "internacional",
               "chart-gold"),
    ]),
]


def _value_text(f: F, m: Market, value: float) -> str:
    if m.kind == "bp_level":
        return f"{f.num(value, 0)} {f.t('pb', 'bp')}"
    return f"{m.prefix}{f.num(value, m.decimals)}{m.suffix}"


def _move(f: F, m: Market, now: float, then: float) -> Change:
    if not (_ok(now) and _ok(then)) or (m.kind == "pct" and not then):
        return Change(DASH)
    if m.kind == "pct":
        size = (now / then - 1) * 100
        text = f.pct(size, 1, signed=True)
        zero = f.num(abs(size), 1).strip("0.,") == ""
    elif m.kind in ("bp", "bp_level"):
        size = (now - then) * (100 if m.kind == "bp" else 1)
        text = f"{f.num(size, 0, signed=True)} {f.t('pb', 'bp')}"
        zero = f.num(abs(size), 0).strip("0.,") == ""
    else:
        size = now - then
        text = f"{f.num(size, 1, signed=True)} {f.t('pts', 'pts')}"
        zero = f.num(abs(size), 1).strip("0.,") == ""
    if zero:
        return Change(text, "")
    up = size > 0
    return Change(text, (RED if up else GREEN) if m.inverted else (GREEN if up else RED))


def market_groups(d: Data, f: F, groups, end: pd.Timestamp, week_ref: pd.Timestamp, year_ref: pd.Timestamp
                  ) -> tuple[list[MarketGroup], pd.Timestamp | None]:
    """The tables' rows: the last value on or before ``end`` (the week's last day), its change against the last
    value on or before ``week_ref`` (the end of the week before) and ``year_ref`` (the end of last year). Rows whose
    series is missing are left out."""
    computed = []
    for title, markets in groups:
        rows = []
        for m in markets:
            s = m.series(d)
            when, value = _on_or_before(s, end)
            if when is None:
                continue
            rows.append((m, s, when, value))
        computed.append((title, rows))
    days = [when for _, rows in computed for m, _, when, _ in rows if m.dated]
    last_day = max(days) if days else None
    out = []
    for title, rows in computed:
        made = []
        for m, s, when, value in rows:
            _, week = _on_or_before(s, week_ref)
            _, year = _on_or_before(s, year_ref)
            dated = f"({short(f, when)})" if m.dated and last_day is not None and when < last_day else ""
            made.append(MarketRow(f.t(*m.label), dated, _value_text(f, m, value), _move(f, m, value, week),
                                  _move(f, m, value, year), chart_url(f, m.page, m.chart)))
        if made:
            out.append(MarketGroup(f.t(*title), made))
    return out, last_day


def markets_note(d: Data, f: F, last_day: pd.Timestamp | None, year_ref: pd.Timestamp) -> str:
    t = f.t
    parts = []
    if last_day is not None:
        parts.append(t(f"Último dato al cierre del {f.long_day(last_day, year=False)}, salvo la fecha entre paréntesis, "
                       f"que es la del mercado.",
                       f"Last value at the close on {f.long_day(last_day, year=False)}, except where a date in "
                       f"brackets gives the market's day."))
    observed = _s(d("usd_observed"))
    if observed is not None and last_day is not None:
        applies = observed.index[observed.index > last_day]
        if len(applies):
            day = applies[0]
            parts.append(t(f"Dólar observado y euro: los que el Banco Central calculó con los negocios de ese día, que "
                           f"rigen el {f.long_day(day, year=False)}.",
                           f"Observed dollar and euro: the rates the Banco Central computed from that day's trades, "
                           f"which apply on {f.long_day(day, year=False)}."))
    if d.ipsa_source() == "cmf":
        parts.append(t("IPSA: estimación diaria a partir de un fondo indexado (CMF).",
                       "IPSA: daily estimate from an index fund (CMF)."))
    else:
        parts.append(t("IPSA: cierre oficial del boletín de la Bolsa de Santiago.",
                       "IPSA: official close in the Santiago exchange's bulletin."))
    parts.append(t("Cobre: precio contado de la Bolsa de Metales de Londres, de La Rueda de Cochilco.",
                   "Copper: London Metal Exchange cash price, from Cochilco's La Rueda."))
    parts.append(t("Bonos: el Banco Central publica sus tasas al día siguiente. EMBI: el de JP Morgan, que el Banco "
                   "Central de Reserva del Perú publica uno o dos días hábiles después.",
                   "Bonds: the Banco Central posts their yields the next day. EMBI: JP Morgan's, which Peru's central "
                   "bank posts one or two business days later."))
    parts.append(t("Tesoro: curva diaria del Tesoro de Estados Unidos. Dólar global: el índice amplio de la Reserva "
                   "Federal, publicado los lunes, llevado día a día por Latido con sus ponderaciones y las paridades del "
                   "Banco Central. Oro: el Banco Central lo fecha el día hábil siguiente.",
                   "Treasuries: the US Treasury's daily yield curve. Broad dollar: the Federal Reserve's broad index, "
                   "published on Mondays, carried day by day by Latido with its weights and the Banco Central's "
                   "parities. Gold: the Banco Central dates it the next business day."))
    parts.append(t(f"Semana: frente al último dato de la semana anterior. En el año: frente al último dato de "
                   f"{year_ref.year}. Colores en Semana: verde si suben precios, índices y monedas o bajan tasas, spreads "
                   f"y el VIX, rojo al revés.",
                   f"Week: against the last value of the week before. Year: against the last value of {year_ref.year}. "
                   f"Colors in Week: green when prices, indices and currencies rise or rates, spreads and the VIX fall, "
                   f"red the other way."))
    return " ".join(parts)


# ---------------------------------------------------------------- next week


def coming_rows(d: Data, f: F, start: pd.Timestamp, end: pd.Timestamp) -> list[Coming]:
    from chilelatido.site.home import survey_expectation

    cal = d.calendar.copy()
    if cal.empty:
        return []
    cal["when"] = pd.to_datetime(cal["date"], errors="coerce")
    cal = cal[(cal["when"] >= start) & (cal["when"] <= end)].sort_values(["when", "time"])
    out = []
    for _, entry in cal.iterrows():
        if not updates_site(entry["release"]):
            continue
        spec = spec_for(entry["release"])
        before = ""
        url = SITE
        if spec is not None:
            measure = spec.measure(d)
            if measure is not None:
                when = measure.index[-1]
                lines = [x for x in spec.lines(d, f, when) if x]
                if lines:
                    label = _period_text(spec, f, when, d)
                    before = f.t(f"Antes: {', '.join(lines)} ({label}).", f"Before: {', '.join(lines)} ({label}).")
            url = chart_url(f, spec.page, spec.chart)
        out.append(Coming(weekday_day(f, entry["when"]), clock(entry.get("time", "")), entry["release"],
                          _source(f, entry["source"]), before, survey_expectation(d, entry["release"], f), url))
    return out


# ---------------------------------------------------------------- the picks


def picks(d: Data, f: F, releases: list[Release], readings: dict[str, str]) -> list[Pick]:
    """Up to two of the site's charts: the week's main releases that surprised most, against the survey where one
    asks, or against the series' own history of changes. Weekly and experimental figures do not get a chart."""
    ranked = sorted((r for r in releases if r.chart and r.main), key=lambda r: (-r.score, r.order))
    out, seen = [], set()
    for r in ranked:
        if r.chart in seen:
            continue
        seen.add(r.chart)
        reading = readings.get(r.chart, "")
        alt = f.t(f"Gráfico de Latido: {r.title}. {' '.join(r.value)}.",
                  f"Latido chart: {r.title}. {' '.join(r.value)}.")
        out.append(Pick(r.chart, r.page, r.title, reading, alt, r.url))
        if len(out) == MAX_PICKS:
            break
    return out


def readings_by_chart(d: Data, f: F, issue: pd.Timestamp) -> dict[str, str]:
    """The week note's sentences (chilelatido.site.front), keyed by the chart of the release each one is about."""
    from chilelatido.site import front

    start, end = issue - pd.Timedelta(days=front.WINDOW_DAYS), issue
    out = {}
    charts = {front._tpm: "chart-tpm-history", front._cpi: "chart-cpi-contributions", front._imacec: "chart-imacec-changes",
              front._gdp: "chart-gdp", front._jobs: "chart-unemployment-both", front._exports: "chart-exports-sector",
              front._eee: "chart-eee", front._eof: "chart-policy-path", front._regions: "chart-gdp-regions",
              front._retail: "chart-retail"}
    for item, chart in charts.items():
        try:
            got = item(d, f, start, end)
        except (KeyError, IndexError, ValueError, TypeError):
            got = None
        if got is not None:
            out[chart] = got[1]
    for key, chart, es, en, verbs in (
            ("ppi_total", "chart-ppi", "Los precios de productor (IPP de industrias) de {month}",
             "Producer prices (industry PPI)", front.RISE_PLURAL),
            ("wages_ir", "chart-wages", "Las remuneraciones nominales de {month}", "Nominal wages", front.RISE_PLURAL),
            ("iali", "chart-jobads-yoy", "Los avisos laborales en internet de {month}", "Internet job ads",
             front.GROW_PLURAL)):
        try:
            got = front._growth_sentence(d, f, start, end, key, es, en, verbs)
        except (KeyError, IndexError, ValueError, TypeError):
            got = None
        if got is not None:
            out[chart] = got[1]
    return out


# ---------------------------------------------------------------- the email


def week_bounds(issue) -> dict[str, pd.Timestamp]:
    """For a Saturday issue: the releases from the Saturday before to Friday, the markets' week ending Friday against
    the Friday before, the year against December 31 of last year, and next week's Monday to Friday."""
    issue = pd.Timestamp(issue).normalize()
    friday = issue - pd.Timedelta(days=(issue.weekday() - 4) % 7)  # the Friday on or before the issue
    return {
        "issue": issue,
        "start": issue - pd.Timedelta(days=7),
        "end": issue - pd.Timedelta(days=1),
        "market_end": friday,
        "week_ref": friday - pd.Timedelta(days=7),
        "year_ref": pd.Timestamp(friday.year - 1, 12, 31),
        "next_start": friday + pd.Timedelta(days=3),
        "next_end": friday + pd.Timedelta(days=7),
    }


def _subject(f: F, releases: list[Release]) -> str:
    names = []
    for r in releases:
        if r.short and r.short not in names:
            names.append(r.short)
    if not names:
        return f.t(NAME[0], NAME[1])
    names = names[:3]
    joined = names[0] if len(names) == 1 else ", ".join(names[:-1]) + f.t(" y ", " and ") + names[-1]
    return f"{f.t(*NAME)}: {joined}"


def build_weekly(d: Data, lang: str, issue) -> Weekly:
    """The weekly email for the Saturday ``issue``, in ``lang`` ("es" or "en")."""
    from chilelatido.site import front

    b = week_bounds(issue)
    f = F(ES if lang == "es" else EN, today=b["issue"])
    t = f.t
    releases, missing = release_rows(d, f, b["start"], b["end"])
    note = front.week_note(d, f, b["issue"])
    lede = list(note.items[:2]) if note is not None else []
    readings = readings_by_chart(d, f, b["issue"])
    for r in releases:
        r.reading = readings.get(r.chart, "")
    chile, chile_day = market_groups(d, f, CHILE, b["market_end"], b["week_ref"], b["year_ref"])
    world, world_day = market_groups(d, f, WORLD, b["market_end"], b["week_ref"], b["year_ref"])
    last_day = max([x for x in (chile_day, world_day) if x is not None], default=None)
    also = ""
    if missing:
        listed = sorted(set(missing), key=missing.index)
        also = t("También se publicó: ", "Also released: ") + ", ".join(listed) + "."
    regional = any(r.chart == "chart-gdp-regions" for r in releases)
    releases_note = t("Antes: el dato anterior de la misma serie, como se publica hoy.",
                      "Before: the previous figure of the same series, as published today.")
    if regional:
        releases_note += t(" Para el PIB regional real, el trimestre anterior de las mismas regiones.",
                           " For real regional GDP, the previous quarter of the same regions.")
    coming = coming_rows(d, f, b["next_start"], b["next_end"])
    web = WEB + b["issue"].strftime("%Y-%m-%d") + ("/" if f.es else "/en/")
    dateline = f.long_day(b["issue"])
    dateline = dateline[0].upper() + dateline[1:]
    subject = _subject(f, releases)
    preheader = lede[0] if lede else t("Lo que se publicó en la semana, los mercados y lo que viene.",
                                       "What came out this week, the markets and what comes next.")
    labels = {
        "brand": "Latido", "tagline": t("Indicadores Económicos de Chile", "Economic Indicators for Chile"),
        "web": t("Leer en la web", "Read on the web"),
        "released": t("Lo que se publicó", "What came out"),
        "col_release": t("Publicación", "Release"), "col_value": t("Dato", "Figure"),
        "col_before": t("Antes", "Before"), "col_survey": t("Encuesta", "Survey"),
        "picks": t("Gráficos de la semana", "Charts of the week"), "see": t("Ver en Latido", "See it on Latido"),
        "markets": t("Mercados en la semana", "Markets this week"), "chile": "Chile", "world": t("Mundo", "World"),
        "col_last": t("Último", "Last"), "col_week": t("Semana", "Week"), "col_year": t("En el año", "Year"),
        "coming": t("Próxima semana", "Next week"),
        "none_coming": t("No hay publicaciones que actualicen Latido la próxima semana.",
                         "No releases update Latido next week."),
        "none_released": t("Esta semana no hubo publicaciones que actualicen Latido.",
                           "No releases updated Latido this week."),
    }
    footer = [
        t(f"Recibes {NAME[0]} porque te suscribiste en Latido.", f"You get {NAME[1]} because you subscribed on Latido."),
        t("Escrito con IA a partir de datos públicos, sin revisión humana antes del envío. Puede contener errores. Para "
          "corregir algo, responde este correo.",
          "Written with AI from public data, without human review before sending. It may contain mistakes. To correct "
          "something, reply to this email."),
        t("Fuentes: Banco Central de Chile, INE, Cochilco, Bolsa de Santiago, Banco Central de Reserva del Perú, Tesoro "
          "y Reserva Federal de Estados Unidos, Cboe y S&P Dow Jones Indices. Las transformaciones son de Latido. No es "
          "asesoría financiera.",
          "Sources: Banco Central de Chile, INE, Cochilco, Santiago exchange, Banco Central de Reserva del Perú, US "
          "Treasury and Federal Reserve, Cboe and S&P Dow Jones Indices. Transformations are Latido's. Not financial "
          "advice."),
        t("Latido es un proyecto de Hriday Karnani.", "Latido is a project by Hriday Karnani."),
    ]
    labels.update({
        "unsubscribe_list": t("Darte de baja de este correo", "Unsubscribe from this email"),
        "unsubscribe_all": t("de todos", "from all"),
        "manage": t("cambiar tus correos y el idioma", "change your emails and language"),
        "unsubscribe_all_long": t("Darte de baja de todos los correos de Latido", "Unsubscribe from all Latido emails"),
        "manage_long": t("Cambiar tus correos y el idioma", "Change your emails and language"),
        "forwarded": t("¿Te lo reenviaron?", "Forwarded to you?"),
        "subscribe": t("Suscríbete en Latido", "Subscribe on Latido"),
    })
    return Weekly(lang=lang, issue=b["issue"].strftime("%Y-%m-%d"), subject=subject, preheader=preheader,
                  kicker=t(*NAME), dateline=dateline, lede=lede, releases=releases, also=also,
                  releases_note=releases_note, picks=picks(d, f, releases, readings), chile=chile, world=world,
                  markets_note=markets_note(d, f, last_day, b["year_ref"]), coming=coming,
                  coming_note=t("Hora de Santiago. Encuesta: la mediana de la última encuesta del Banco Central que "
                                "pregunta por la cifra.",
                                "Santiago time. Survey: the median of the Banco Central's latest survey that asks "
                                "about the figure."),
                  web_url=web, site_url=SITE + ("?lang=en" if not f.es else ""), labels=labels, footer=footer)


def latest_issue(today) -> pd.Timestamp:
    """The Saturday on or before ``today``."""
    today = pd.Timestamp(today).normalize()
    return today - pd.Timedelta(days=(today.weekday() - 5) % 7)


__all__ = ["SPECS", "Weekly", "build_weekly", "latest_issue", "spec_for", "week_bounds"]
