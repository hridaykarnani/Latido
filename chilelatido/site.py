"""Build the front page from data/series: tiles, Coming up, the four questions and tables.

The page is built twice from the same numbers, in Spanish (the default) and English, and
a button switches between them. Spanish uses Chilean formats: decimal comma, thousands
point, "23 dic 2026". Everything on the page is computed here; the template only lays it
out and site/static/charts.js only draws the charts from the JSON specs built below.
Missing series do not break the build: their tiles and rows show a dash.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup

from chilelatido import metrics
from chilelatido.calendar import _fold, read_calendar
from chilelatido.tidy import read_meta, read_series

ROOT = Path(__file__).resolve().parents[1]
SITE_DIR = ROOT / "site"
DASH = "–"
MINUS = "−"


# ---------------------------------------------------------------- data access


class Data:
    """Reads tidy series and their frequencies; caches each file once."""

    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.meta = read_meta(self.root)
        self._cache: dict[str, pd.Series | None] = {}

    def __call__(self, key: str) -> pd.Series | None:
        if key not in self._cache:
            series = read_series(key, self.root)
            self._cache[key] = series if series is not None and len(series) else None
        return self._cache[key]

    def freq(self, key: str) -> str:
        return self.meta.loc[key, "frequency"] if key in self.meta.index else ""

    def as_of(self) -> str:
        if self.meta.empty or "changed_at" not in self.meta:
            return ""
        stamps = [s for s in self.meta["changed_at"] if s]
        return max(stamps) if stamps else ""


# ---------------------------------------------------------------- languages and formats


def _ok(value) -> bool:
    return value is not None and not (isinstance(value, float) and math.isnan(value))


@dataclass(frozen=True)
class Lang:
    code: str
    months: tuple[str, ...]
    days: tuple[str, ...]
    decimal: str
    group: str


ES = Lang("es", ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sept", "oct", "nov", "dic"),
          ("lun", "mar", "mié", "jue", "vie", "sáb", "dom"), ",", ".")
EN = Lang("en", tuple(metrics.MONTHS), ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"), ".", ",")
QUARTERS_ES = {1: "1er", 2: "2º", 3: "3er", 4: "4º"}


class F:
    """Formats numbers, dates and phrases in one language."""

    def __init__(self, lang: Lang):
        self.lang = lang
        self.es = lang.code == "es"

    def t(self, es: str, en: str) -> str:
        return es if self.es else en

    # numbers
    def num(self, value, decimals: int = 1, signed: bool = False) -> str:
        if not _ok(value):
            return DASH
        text = f"{abs(value):,.{decimals}f}"
        if self.es:
            text = text.translate(str.maketrans({",": ".", ".": ","}))
        if text.strip("0.,") == "":
            return text  # zero: no sign
        if value < 0:
            return MINUS + text
        return ("+" if signed else "") + text

    def pct(self, value, decimals: int = 1, signed: bool = False) -> str:
        return DASH if not _ok(value) else self.num(value, decimals, signed) + "%"

    def pp(self, value, decimals: int = 1) -> str:
        if not _ok(value):
            return DASH
        text = self.num(value, decimals, signed=True)
        return self.t("sin cambio", "unchanged") if text.strip("+0.,") == "" else text + " pp"

    def bp(self, value) -> str:
        if not _ok(value):
            return DASH
        text = self.num(value, 0, signed=True)
        return self.t("sin cambio", "unchanged") if text.strip("+0.,") == "" else text + self.t(" pb", " bp")

    def updown(self, value, decimals: int = 1) -> str:
        """'up 1.5 points' / 'un alza de 1,5 puntos', or 'unchanged'."""
        if not _ok(value):
            return DASH
        text = self.num(abs(value), decimals)
        if text.strip("0.,") == "":
            return self.t("sin cambio", "unchanged")
        if self.es:
            return f"{'un alza' if value > 0 else 'una baja'} de {text} puntos"
        return f"{'up' if value > 0 else 'down'} {text} points"

    def higher_lower(self, value, decimals: int = 1) -> str:
        """'1.0% lower than' / '1,0% menor que'."""
        if not _ok(value):
            return DASH
        size = self.pct(abs(value), decimals)
        if self.es:
            return f"{size} {'mayor' if value >= 0 else 'menor'} que"
        return f"{size} {'higher' if value >= 0 else 'lower'} than"

    # dates
    def period(self, when, frequency: str) -> str:
        if when is None:
            return DASH
        month = self.lang.months[when.month - 1]
        if frequency == "QUARTERLY":
            q = (when.month - 1) // 3 + 1
            return f"{QUARTERS_ES[q]} trim. {when.year}" if self.es else f"Q{q} {when.year}"
        if frequency == "MONTHLY":
            return f"{month} {when.year}"
        if frequency == "ANNUAL":
            return str(when.year)
        return f"{when.day} {month} {when.year}" if self.es else f"{month} {when.day}, {when.year}"

    def day(self, when) -> str:
        return self.period(when, "DAILY")

    def short_period(self, when, frequency: str) -> str:
        """Comparison period: 'Oct', 'Q2' ('oct', '2º trim.')."""
        if when is None:
            return DASH
        full = self.period(when, frequency)
        return full.rsplit(" ", 1)[0] if frequency in ("MONTHLY", "QUARTERLY") else full

    def rolling_quarter(self, when) -> str:
        """ENE rates are three-month averages dated by their last month: 2026-10 is Aug-Oct 2026."""
        if when is None:
            return DASH
        start = when - pd.DateOffset(months=2)
        a, b = self.lang.months[start.month - 1], self.lang.months[when.month - 1]
        if start.year == when.year:
            return f"{a}–{b} {when.year}"
        return f"{a} {start.year}–{b} {when.year}"

    def since(self, label: str) -> str:
        """'from Oct' / 'vs. oct'."""
        return f"vs. {label}" if self.es else f"from {label}"


def last(series: pd.Series | None):
    if series is None:
        return None, float("nan")
    clean = series.dropna()
    if clean.empty:
        return None, float("nan")
    return clean.index[-1], float(clean.iloc[-1])


# ---------------------------------------------------------------- sparklines


def sparkline(series: pd.Series | None, points: int = 24) -> Markup:
    """A static trend line for a stat tile: history in the de-emphasis ink, last point accented."""
    if series is None:
        return Markup("")
    values = series.dropna().tail(points)
    if len(values) < 2:
        return Markup("")
    w, h, pad = 120.0, 32.0, 4.0
    lo, hi = float(values.min()), float(values.max())
    span = hi - lo or 1.0
    xs = [pad + i * (w - 2 * pad) / (len(values) - 1) for i in range(len(values))]
    ys = [h - pad - (v - lo) / span * (h - 2 * pad) for v in values]
    path = " ".join(f"{'M' if i == 0 else 'L'}{x:.1f},{y:.1f}" for i, (x, y) in enumerate(zip(xs, ys)))
    return Markup(
        f'<svg class="spark" viewBox="0 0 {w:.0f} {h:.0f}" aria-hidden="true" focusable="false">'
        f'<path d="{path}" class="spark-line"/>'
        f'<circle cx="{xs[-1]:.1f}" cy="{ys[-1]:.1f}" r="3" class="spark-dot"/></svg>'
    )


# ---------------------------------------------------------------- tiles


@dataclass
class Tile:
    label: str
    value: str
    period: str
    detail: str = ""
    note: str = ""
    spark: Markup = field(default_factory=lambda: Markup(""))


def yoy_series(d: Data, key: str) -> pd.Series | None:
    s = d(key)
    return metrics.yoy(s, d.freq(key)).dropna() if s is not None else None


def month_change(d: Data, key: str) -> float:
    s = d(key)
    return float(metrics.pct_change(s, 1).iloc[-1]) if s is not None and len(s) > 1 else float("nan")


def tiles(d: Data, f: F) -> list[Tile]:
    out: list[Tile] = []

    nm_yoy = yoy_series(d, "imacec_nonmining")
    when, value = last(nm_yoy)
    out.append(Tile(f.t("Imacec no minero", "Non-mining IMACEC"), f.pct(value, signed=True), f.period(when, "MONTHLY"),
                    f.t(f"variación en 12 meses · mes desest. {f.pct(month_change(d, 'imacec_nonmining_sa'), signed=True)}",
                        f"12-month change · s.a. month {f.pct(month_change(d, 'imacec_nonmining_sa'), signed=True)}"),
                    "BCCh", sparkline(nm_yoy)))

    gdp_yoy = yoy_series(d, "gdp_q")
    when, value = last(gdp_yoy)
    nm_q = f.pct(month_change(d, "gdp_nonmining_sa"), signed=True)
    out.append(Tile(f.t("PIB real", "Real GDP"), f.pct(value, signed=True), f.period(when, "QUARTERLY"),
                    f.t(f"variación en 12 meses · no minero, trim. desest. {nm_q}",
                        f"12-month change · non-mining s.a. quarter {nm_q}"),
                    "BCCh", sparkline(gdp_yoy, 12)))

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
                    f.t(f"variación en 12 meses · mes {f.pct(mom, signed=True)}",
                        f"12-month change · month {f.pct(mom, signed=True)}"),
                    "INE", sparkline(cpi)))

    core = d("cpi_core_sv_yoy")
    when, value = last(core)
    prev, prev_when = (core.iloc[-2], core.index[-2]) if core is not None and len(core) > 1 else (float("nan"), None)
    since = f.since(f.short_period(prev_when, "MONTHLY"))
    out.append(Tile(f.t("IPC sin volátiles", "Core CPI (sin volátiles)"), f.pct(value), f.period(when, "MONTHLY"),
                    f.t(f"variación en 12 meses · {f.pp(value - prev)} {since}",
                        f"12-month change · {f.pp(value - prev)} {since}"),
                    f.t("empalme BCCh", "BCCh splice"), sparkline(core)))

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

    ipsa = d("ipsa")
    when, value = last(ipsa)
    ipsa_yoy = metrics.yoy(ipsa, "MONTHLY").iloc[-1] if ipsa is not None else float("nan")
    out.append(Tile(f.t("IPSA", "IPSA stocks"), f.num(value, 0), f.period(when, "MONTHLY"),
                    f.t(f"mensual · {f.pct(ipsa_yoy, signed=True)} en un año", f"monthly · {f.pct(ipsa_yoy, signed=True)} in a year"),
                    "BCCh", sparkline(ipsa)))

    cu = d("copper_lme")
    when, value = last(cu)
    change = (value / metrics.value_days_ago(cu, 30) - 1) * 100 if cu is not None else float("nan")
    out.append(Tile(f.t("Cobre", "Copper"), f"US${f.num(value, 2)}/lb" if _ok(value) else DASH, f.day(when),
                    f.t(f"Bolsa de Metales de Londres · {f.pct(change, signed=True)} en un mes",
                        f"London Metal Exchange · {f.pct(change, signed=True)} in a month"),
                    "BCCh", sparkline(cu, 250)))

    usd = d("usd_observed")
    when, value = last(usd)
    change = (value / metrics.value_days_ago(usd, 30) - 1) * 100 if usd is not None else float("nan")
    out.append(Tile(f.t("Dólar", "Dollar"), f"${f.num(value, 2)}" if _ok(value) else DASH, f.day(when),
                    f.t(f"dólar observado, pesos por US$ · {f.pct(change, signed=True)} en un mes",
                        f"observed rate, pesos per US$ · {f.pct(change, signed=True)} in a month"),
                    "BCCh", sparkline(usd, 250)))

    e23 = d("eee_infl_23m")
    when, value = last(e23)
    prev, prev_when = (e23.iloc[-2], e23.index[-2]) if e23 is not None and len(e23) > 1 else (float("nan"), None)
    since = f.since(f.short_period(prev_when, "MONTHLY"))
    out.append(Tile(f.t("Inflación esperada a 2 años", "Inflation expected in 2 years"), f.pct(value), f.period(when, "MONTHLY"),
                    f.t(f"mediana EEE, 23 meses · {f.pp(value - prev)} {since}",
                        f"EEE median, 23 months ahead · {f.pp(value - prev)} {since}"),
                    f.t("encuesta BCCh", "BCCh survey"), sparkline(e23)))
    return out


# ---------------------------------------------------------------- charts


def _points(series: pd.Series | None, since: str) -> list[list]:
    if series is None:
        return []
    s = series.dropna()
    s = s[s.index >= pd.Timestamp(since)]
    return [[t.strftime("%Y-%m-%d"), round(float(v), 4)] for t, v in s.items()]


def _steps(series: pd.Series | None, since: str) -> list[list]:
    """A step series reduced to its change points, plus the first and last days."""
    if series is None:
        return []
    s = series.dropna()
    s = s[s.index >= pd.Timestamp(since)]
    if s.empty:
        return []
    keep = s[(s.diff().fillna(1) != 0)]
    keep = pd.concat([keep, s.iloc[[-1]]])
    keep = keep[~keep.index.duplicated()]
    return [[t.strftime("%Y-%m-%d"), round(float(v), 4)] for t, v in keep.items()]


@dataclass
class Chart:
    id: str
    title: str
    spec: dict
    table_head: list[str]
    table_rows: list[list[str]]

    @property
    def spec_json(self) -> Markup:
        # Safe inside <script type="application/json">: escape the characters that could close it.
        text = json.dumps(self.spec, ensure_ascii=False, separators=(",", ":"))
        return Markup(text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))


def _table(f: F, frames: dict[str, pd.Series | None], frequency: str, rows: int, fmt) -> tuple[list[str], list[list[str]]]:
    present = {k: v for k, v in frames.items() if v is not None}
    head = [f.t("Período", "Period")]
    if not present:
        return head, []
    joined = pd.concat(present, axis=1).sort_index().tail(rows).iloc[::-1]
    body = [[f.period(t, frequency), *[fmt(v) for v in row]] for t, row in zip(joined.index, joined.to_numpy())]
    return head + list(present.keys()), body


@dataclass
class Question:
    title: str
    reading: str
    charts: list[Chart]
    footnote: str = ""


def _spec(f: F, **parts) -> dict:
    return {"lang": f.lang.code, **parts}


def q_inflation(d: Data, f: F) -> Question:
    cpi, core = d("cpi_yoy"), d("cpi_core_sv_yoy")
    t_cpi, v_cpi = last(cpi)
    _, v_core = last(core)
    t_e, v_e = last(d("eee_infl_23m"))
    reading = f.t(
        f"Los precios al consumidor subieron {f.pct(v_cpi)} en los 12 meses a {f.period(t_cpi, 'MONTHLY')}; la inflación "
        f"subyacente, que excluye los precios volátiles, fue {f.pct(v_core)}. Los economistas de la encuesta del Banco "
        f"Central ({f.period(t_e, 'MONTHLY')}) esperan {f.pct(v_e)} a dos años. La meta es 3%.",
        f"Consumer prices rose {f.pct(v_cpi)} in the 12 months to {f.period(t_cpi, 'MONTHLY')}; core inflation, which "
        f"leaves out volatile prices, was {f.pct(v_core)}. Economists in the Banco Central's survey "
        f"({f.period(t_e, 'MONTHLY')}) expect {f.pct(v_e)} two years out. The target is 3%.",
    )
    names = (f.t("IPC", "CPI"), f.t("IPC sin volátiles", "Core (sin volátiles)"))
    spec = _spec(f, y={"unit": "%", "decimals": 1}, xfmt="month", series=[
        {"name": names[0], "slot": 1, "kind": "line", "points": _points(cpi, "2018-01-01")},
        {"name": names[1], "slot": 2, "kind": "line", "points": _points(core, "2018-01-01")},
    ], refs=[{"name": f.t("Meta", "Target"), "value": 3}])
    head, rows = _table(f, {names[0]: cpi, names[1]: core}, "MONTHLY", 24, lambda v: f.pct(v))
    return Question(
        f.t("¿Vuelve la inflación al 3%?", "Is inflation returning to 3%?"),
        reading,
        [Chart(f"{f.lang.code}-chart-inflation", f.t("Variación en 12 meses, %", "12-month change, %"), spec, head, rows)],
        f.t("IPC: serie empalmada base 2023 del INE. Sin volátiles: empalme de la canasta 2023 del Banco Central. "
            "Las dos historias no coinciden mes a mes.",
            "CPI: INE's spliced 2023-base series. Core: the Banco Central's 2023-basket splice. "
            "The two histories do not match month by month."),
    )


def q_labor(d: Data, f: F) -> Question:
    u, ads = d("unemployment"), d("iali")
    t_u, v_u = last(u)
    year_ago = u.iloc[-13] if u is not None and len(u) > 12 else float("nan")
    ads_yoy = metrics.yoy(ads, "MONTHLY") if ads is not None else None
    t_a, v_a = last(ads_yoy)
    size = f.pct(abs(v_a)) if _ok(v_a) else DASH
    above = _ok(v_a) and v_a >= 0
    reading = f.t(
        f"La tasa de desocupación fue {f.pct(v_u)} en {f.rolling_quarter(t_u)} (desestacionalizada), "
        f"{f.updown(v_u - year_ago)} respecto de un año antes. En {f.period(t_a, 'MONTHLY')}, los avisos laborales en "
        f"internet estaban {size} {'por encima' if above else 'por debajo'} de su nivel de un año antes.",
        f"The unemployment rate was {f.pct(v_u)} in {f.rolling_quarter(t_u)} (seasonally adjusted), "
        f"{f.updown(v_u - year_ago)} from a year earlier. Internet job ads were {size} "
        f"{'above' if above else 'below'} their level a year before in {f.period(t_a, 'MONTHLY')}.",
    )
    u_name = f.t("Tasa de desocupación, desest.", "Unemployment rate, s.a.")
    a_name = f.t("Avisos laborales (IALI)", "Job-ads index (IALI)")
    u_spec = _spec(f, y={"unit": "%", "decimals": 1}, xfmt="month",
                   series=[{"name": u_name, "slot": 1, "kind": "line", "points": _points(u, "2018-01-01")}])
    a_spec = _spec(f, y={"unit": "", "decimals": 0}, xfmt="month",
                   series=[{"name": a_name, "slot": 1, "kind": "line", "points": _points(ads, "2018-01-01")}])
    h1, r1 = _table(f, {u_name: u}, "MONTHLY", 24, lambda v: f.pct(v))
    h2, r2 = _table(f, {a_name: ads}, "MONTHLY", 24, lambda v: f.num(v, 1))
    return Question(
        f.t("¿Qué tan profundo es el deterioro del empleo?", "How deep is the labor slump?"),
        reading,
        [Chart(f"{f.lang.code}-chart-unemployment",
               f.t("Tasa de desocupación, %, desestacionalizada", "Unemployment rate, %, seasonally adjusted"), u_spec, h1, r1),
         Chart(f"{f.lang.code}-chart-jobads",
               f.t("Índice de avisos laborales de internet (IALI)", "Internet job-ads index (IALI)"), a_spec, h2, r2)],
        f.t("Las tasas de la ENE son promedios móviles de tres meses fechados por su último mes. Próximamente: "
            "empleo formal desde registros administrativos.",
            "ENE rates are three-month averages dated by their last month. Formal jobs from "
            "administrative records come next."),
    )


def q_activity(d: Data, f: F) -> Question:
    nm, total, mining = d("imacec_nonmining_sa"), d("imacec_sa"), d("imacec_mining_sa")
    nm3 = metrics.annualized(nm, 3, "MONTHLY") if nm is not None else None
    tot3 = metrics.annualized(total, 3, "MONTHLY") if total is not None else None
    t, v = last(nm3)
    _, nm_yoy = last(yoy_series(d, "imacec_nonmining"))
    _, mining_yoy = last(metrics.yoy(mining, "MONTHLY") if mining is not None else None)
    grew = _ok(v) and v >= 0
    contrast = _ok(v) and _ok(nm_yoy) and (v >= 0) != (nm_yoy >= 0)
    pace = f.pct(abs(v)) if _ok(v) else DASH
    reading = f.t(
        f"La actividad no minera {'creció' if grew else 'cayó'} a un ritmo anualizado de {pace} en los tres meses a "
        f"{f.period(t, 'MONTHLY')} (desestacionalizada), {'pero' if contrast else 'y'} fue {f.higher_lower(nm_yoy)} un año "
        f"antes. La producción minera, que se grafica aparte porque oscila con el clima, las mantenciones y las leyes del "
        f"mineral, fue {f.higher_lower(mining_yoy)} un año antes.",
        f"Non-mining activity {'grew' if grew else 'shrank'} at a {pace} annualized pace in the three months to "
        f"{f.period(t, 'MONTHLY')} (seasonally adjusted), {'but' if contrast else 'and'} was {f.higher_lower(nm_yoy)} a year "
        f"earlier. Mining output, charted apart because it swings with weather, maintenance and ore grades, was "
        f"{f.higher_lower(mining_yoy)} a year earlier.",
    )
    names = (f.t("Imacec no minero", "Non-mining IMACEC"), f.t("Imacec total", "Total IMACEC"))
    spec = _spec(f, y={"unit": "%", "decimals": 1}, xfmt="month", series=[
        {"name": names[0], "slot": 1, "kind": "line", "points": _points(nm3, "2023-01-01")},
        {"name": names[1], "slot": 2, "kind": "line", "points": _points(tot3, "2023-01-01")},
    ])
    head, rows = _table(f, {names[0]: nm3, names[1]: tot3}, "MONTHLY", 24, lambda x: f.pct(x, signed=True))
    m_name = f.t("Imacec minero, desest. (2018 = 100)", "Mining IMACEC, s.a. (2018 = 100)")
    mining_spec = _spec(f, y={"unit": "", "decimals": 1}, xfmt="month",
                        series=[{"name": m_name, "slot": 1, "kind": "line", "points": _points(mining, "2018-01-01")}])
    h2, r2 = _table(f, {m_name: mining}, "MONTHLY", 24, lambda x: f.num(x, 1))
    return Question(
        f.t("¿Está tocando fondo la actividad?", "Is activity bottoming?"),
        reading,
        [Chart(f"{f.lang.code}-chart-activity",
               f.t("Variación de 3 meses anualizada, %, desestacionalizada", "3-month annualized change, %, seasonally adjusted"),
               spec, head, rows),
         Chart(f"{f.lang.code}-chart-mining",
               f.t("Imacec minero, índice 2018 = 100, desestacionalizado", "Mining IMACEC, index 2018 = 100, seasonally adjusted"),
               mining_spec, h2, r2)],
        f.t("El Imacec se revisa a medida que llegan las cuentas nacionales trimestrales; ChileLatido guarda cada "
            "descarga para evaluar las primeras cifras.",
            "IMACEC is revised as quarterly GDP arrives; ChileLatido keeps every pull to score first prints."),
    )


def q_policy(d: Data, f: F) -> Question:
    tpm = d("tpm")
    _, v_now = last(tpm)
    step = metrics.last_step(tpm) if tpm is not None else None
    eof12, eof24, eof_next = d("eof_tpm_12m"), d("eof_tpm_24m"), d("eof_tpm")
    t12, v12 = last(eof12)
    _, v24 = last(eof24)
    series = [{"name": f.t("TPM", "Policy rate (TPM)"), "slot": 1, "kind": "step", "points": _steps(tpm, "2024-01-01")}]
    if t12 is not None:
        eof_points = [[(t12 + pd.DateOffset(months=12)).strftime("%Y-%m-%d"), v12]]
        if _ok(v24):
            eof_points.append([(t12 + pd.DateOffset(months=24)).strftime("%Y-%m-%d"), v24])
        series.append({"name": f.t(f"Mediana EOF ({f.day(t12)})", f"Traders' median (EOF, {f.day(t12)})"),
                       "slot": 2, "kind": "dots", "points": eof_points})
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
            survey = f.t(f"Los operadores encuestados el {f.day(t12)} {what}; preveían {path}.",
                         f"Traders surveyed on {f.day(t12)} {what}; they saw {path}.")
        else:
            survey = f.t(f"Los operadores encuestados el {f.day(surprise_day)} {what}; la última encuesta ({f.day(t12)}) prevé {path}.",
                         f"Traders surveyed on {f.day(surprise_day)} {what}; the latest survey ({f.day(t12)}) puts the rate at {path}.")
    else:
        survey = f.t(f"La encuesta de operadores del {f.day(t12)} prevé {path}.",
                     f"The traders' survey of {f.day(t12)} puts the rate at {path}.")
    reading = f.t(
        f"La tasa de política monetaria es {f.pct(v_now, 2)}{move}. {survey} Las tasas swap incorporan un promedio de "
        f"{f.pct(avg_next_year, 2)} para el próximo año.",
        f"The policy rate is {f.pct(v_now, 2)}{move}. {survey} Swap rates price an average of "
        f"{f.pct(avg_next_year, 2)} over the next year.",
    )
    rows = []
    if step is not None:
        rows.append([f.t("TPM actual", "Policy rate now"), f.pct(v_now, 2)])
    if t12 is not None:
        rows += [[f.t("Mediana EOF, 12 meses", "Traders' median, 12 months"), f.pct(v12, 2)],
                 [f.t("Mediana EOF, 24 meses", "Traders' median, 24 months"), f.pct(v24, 2)]]
    rows += swap_rows
    return Question(
        f.t("¿Hasta dónde llegará el Banco Central?", "How far will the Banco Central go?"),
        reading,
        [Chart(f"{f.lang.code}-chart-policy", f.t("TPM y trayectoria esperada, %", "Policy rate and the priced path, %"),
               _spec(f, y={"unit": "%", "decimals": 2}, xfmt="day", series=series),
               [f.t("Medida", "Measure"), f.t("Tasa", "Rate")], rows)],
        f.t("Las tasas implícitas en swaps promedian la tasa interbancaria de cada tramo e incluyen premios por plazo: "
            "una guía aproximada, no un pronóstico. Reuniones de política monetaria: 8 al año.",
            "Swap-implied rates average the overnight rate over each span and include term premia: "
            "a rough guide, not a forecast. Policy meetings: 8 a year."),
    )


# ---------------------------------------------------------------- tables


@dataclass
class Row:
    label: str
    value: str
    period: str
    change: str
    note: str = ""


def _row_level(d, f, key, name, decimals=1, unit="%", change="year", note="", signed=False) -> Row:
    s = d(key)
    when, value = last(s)
    freq = d.freq(key) or "MONTHLY"
    fmt = (lambda v: f.pct(v, decimals, signed)) if unit == "%" else (lambda v: f.num(v, decimals, signed))
    if s is None:
        return Row(name, DASH, DASH, DASH, note)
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
    return Row(name, fmt(value), period, delta, note)


def _row_growth(d, f, key, name, note="", sa_mom_key=None, signed=True, sa_label=("", "")) -> Row:
    s = d(key)
    if s is None:
        return Row(name, DASH, DASH, DASH, note)
    freq = d.freq(key) or "MONTHLY"
    when, value = last(metrics.yoy(s, freq))
    change = ""
    if sa_mom_key and d(sa_mom_key) is not None:
        quarterly = d.freq(sa_mom_key) == "QUARTERLY"
        moved = f.pct(metrics.pct_change(d(sa_mom_key), 1).iloc[-1], signed=True)
        change = f.t(f"{sa_label[0]}{'trim.' if quarterly else 'mes'} desest. {moved}",
                     f"{sa_label[1]}s.a. {'quarter' if quarterly else 'month'} {moved}")
    return Row(name, f.pct(value, signed=signed), f.period(when, freq), change, note)


@dataclass
class Table:
    title: str
    rows: list[Row]


def tables(d: Data, f: F) -> list[Table]:
    t = f.t
    activity = [
        _row_growth(d, f, "imacec_nonmining", t("Imacec no minero, variación en 12 meses", "Non-mining IMACEC, 12-month change"),
                    sa_mom_key="imacec_nonmining_sa"),
        _row_growth(d, f, "imacec", t("Imacec, variación en 12 meses", "IMACEC, 12-month change"), sa_mom_key="imacec_sa"),
        _row_growth(d, f, "imacec_mining_sa", t("Imacec minero (desest.), variación en 12 meses", "Mining IMACEC (s.a.), 12-month change")),
        _row_growth(d, f, "gdp_q", t("PIB real, variación en 12 meses", "Real GDP, 12-month change"), sa_mom_key="gdp_nonmining_sa",
                    sa_label=("no minero, ", "non-mining, ")),
        _row_level(d, f, "ipec", t("Percepción de la economía (IPEC)", "Consumer perceptions (IPEC)"), 1, unit="",
                   change="points", note="GfK Adimark"),
        _row_growth(d, f, "ipv", t("Precios de vivienda (IPV), variación en 12 meses", "House prices (IPV), 12-month change")),
    ]
    retail = d("ivdcm")
    if retail is not None and len(retail) > 400:
        avg = retail.rolling(28).mean().dropna()
        when, value = last(avg)
        prev = metrics.value_days_ago(avg, 364)
        activity.insert(4, Row(t("Ventas diarias del comercio minorista (IVDCM), promedio 28 días",
                                 "Daily retail sales (IVDCM), 28-day average"),
                               f.pct((value / prev - 1) * 100, signed=True), f.day(when),
                               t("vs. los mismos 28 días de un año antes", "vs the same 28 days a year earlier"),
                               t("experimental y nominal; puede revisarse significativamente",
                                 "experimental and nominal; may be revised significantly")))
    labor = [
        _row_level(d, f, "unemployment", t("Tasa de desocupación, desest.", "Unemployment rate, s.a.")),
        _row_level(d, f, "unemployment_nsa", t("Tasa de desocupación, sin desest.", "Unemployment rate, unadjusted")),
        _row_growth(d, f, "iali", t("Avisos laborales en internet (IALI), variación en 12 meses",
                                    "Internet job ads (IALI), 12-month change")),
        _row_growth(d, f, "wages_ir", t("Remuneraciones nominales (IR), variación en 12 meses",
                                        "Nominal wages (IR), 12-month change"), note="INE"),
    ]
    inei = t("serie empalmada del INE", "INE spliced series")
    prices = [
        _row_level(d, f, "cpi_yoy", t("IPC, variación en 12 meses", "CPI, 12-month change"), change="month", note=inei),
        _row_level(d, f, "cpi_var", t("IPC, variación mensual", "CPI, monthly change"), change="", note="INE", signed=True),
        _row_level(d, f, "cpi_core_sv_yoy", t("IPC sin volátiles, variación en 12 meses", "Core CPI (sin volátiles), 12-month change"),
                   change="month", note=t("empalme BCCh", "BCCh splice")),
        _row_growth(d, f, "cpi_sae", t("IPC sin alimentos ni energía (SAE), variación en 12 meses",
                                       "CPI excluding food and energy (SAE), 12-month change"), note=inei, signed=False),
        _row_level(d, f, "eee_infl_11m", t("Inflación esperada a 11 meses (EEE)", "Expected inflation, 11 months ahead (EEE)"),
                   change="month"),
        _row_level(d, f, "eee_infl_23m", t("Inflación esperada a 23 meses (EEE)", "Expected inflation, 23 months ahead (EEE)"),
                   change="month"),
        _row_level(d, f, "eof_cpi", t("IPC esperado por operadores para el mes de la encuesta (EOF)",
                                      "Traders' expected CPI change for the survey month (EOF)"),
                   change="", signed=True, note=t("cada encuesta pregunta por su propio mes", "each survey asks about its own month")),
    ]
    if d("spc_2y") is not None and d("spc_2y_uf") is not None:
        both = pd.concat([d("spc_2y"), d("spc_2y_uf")], axis=1, join="inner").dropna()
        if not both.empty:
            comp = both.iloc[:, 0] - both.iloc[:, 1]
            when, value = last(comp)
            prices.append(Row(t("Compensación inflacionaria a 2 años (swaps)", "2-year inflation compensation (swaps)"),
                              f.pct(value, 2), f.day(when),
                              f"{f.bp((value - metrics.value_days_ago(comp, 30)) * 100)} {t('en un mes', 'in a month')}",
                              t("swap en pesos menos swap en UF; incluye premios y el rezago de la UF",
                                "peso minus UF swap; includes premia and the UF lag")))
    markets = [
        _row_level(d, f, "tpm", t("Tasa de política monetaria (TPM)", "Policy rate (TPM)"), 2, change="year"),
        _row_level(d, f, "eof_tpm_12m", t("TPM esperada en 12 meses (EOF)", "Traders' expected TPM in 12 months (EOF)"), 2,
                   change="survey"),
        _row_level(d, f, "spc_360d", t("Tasa swap a 360 días (SPC)", "Swap rate, 360 days (SPC)"), 2, change="month"),
        _row_level(d, f, "spc_2y", t("Tasa swap a 2 años (SPC)", "Swap rate, 2 years (SPC)"), 2, change="month"),
        _row_level(d, f, "bcp_2y", t("Tasa a 2 años (BCP/BTP)", "2-year yield (BCP/BTP)"), 2, change="month"),
        _row_level(d, f, "bcp_10y", t("Tasa a 10 años (BCP/BTP)", "10-year yield (BCP/BTP)"), 2, change="month"),
        _row_level(d, f, "bcu_10y", t("Tasa real a 10 años en UF (BCU/BTU)", "10-year real yield in UF (BCU/BTU)"), 2,
                   change="month", note="real"),
        _row_level(d, f, "usd_observed", t("Dólar, pesos por US$", "Dollar, pesos per US$"), 2, unit="", change="month"),
        _row_level(d, f, "tcm", t("Tipo de cambio multilateral (TCM)", "Multilateral exchange rate (TCM)"), 2, unit="", change="month"),
        _row_level(d, f, "copper_lme", t("Cobre, US$ por libra", "Copper, US$ per pound"), 3, unit="", change="month"),
        _row_level(d, f, "ipsa", t("Índice IPSA", "IPSA stock index"), 0, unit="", change="year", note=t("mensual", "monthly")),
    ]
    return [
        Table(t("Actividad", "Activity"), activity),
        Table(t("Mercado laboral", "Labor"), labor),
        Table(t("Precios y expectativas", "Prices and expectations"), prices),
        Table(t("Política monetaria y mercados", "Policy and markets"), markets),
    ]


# ---------------------------------------------------------------- calendar

KEY_RELEASES = [
    "imacec",
    "cuentas nacionales trimestrales",
    "expectativas economicas",
    "operadores financieros",
    "precios de vivienda",
    "indice de precios al consumidor",
    "empleo nacional",
    "remuneraciones",
    "produccion industrial",
    "actividad del comercio",
    "precios de productor",
]


@dataclass
class Upcoming:
    day: str
    time: str
    release: str
    source: str
    url: str


def upcoming(calendar_path: str | Path, today, f: F | None = None, days: int = 14, limit: int = 8) -> list[Upcoming]:
    """Key releases in the next ``days`` days from the release calendar. Release names stay in Spanish."""
    f = f or F(EN)
    cal = read_calendar(calendar_path)
    if cal.empty:
        return []
    start, end = pd.Timestamp(today), pd.Timestamp(today) + pd.Timedelta(days=days)
    when = pd.to_datetime(cal["date"], errors="coerce")
    picked = cal[(when >= start) & (when <= end)]
    picked = picked[picked["release"].map(lambda r: any(k in _fold(r) for k in KEY_RELEASES))]
    out = []
    for _, row in picked.head(limit).iterrows():
        d = pd.Timestamp(row["date"])
        weekday, month = f.lang.days[d.weekday()], f.lang.months[d.month - 1]
        label = f"{weekday} {d.day} {month}" if f.es else f"{weekday} {month} {d.day}"
        out.append(Upcoming(label, row["time"], row["release"], row["source"], row["url"]))
    return out


# ---------------------------------------------------------------- render


@dataclass
class Version:
    lang: str
    s: dict
    tiles: list[Tile]
    upcoming: list[Upcoming]
    questions: list[Question]
    tables: list[Table]


def strings(f: F, as_of: datetime | None, now: datetime) -> dict:
    stamp = lambda x: f"{f.day(pd.Timestamp(x.date()))}, {x:%H:%M} UTC"  # noqa: E731
    return {
        "tagline": f.t("El pulso de la economía chilena", "A running read on the Chilean economy"),
        "as_of": f.t(f"Datos al {stamp(as_of)}", f"Data as of {stamp(as_of)}") if as_of else "",
        "headline": f.t("Cifras principales", "Headline numbers"),
        "coming_up": f.t("Próximas publicaciones", "Coming up"),
        "coming_note": f.t("Del calendario estadístico del Banco Central y la agenda del INE; hora de Santiago cuando la fuente la informa.",
                           "From the Banco Central's statistical calendar and INE's agenda; times are Santiago time where the source gives them."),
        "four_questions": f.t("La economía en cuatro preguntas", "The economy in four questions"),
        "latest": f.t("Últimos datos", "Latest readings"),
        "data_table": f.t("Tabla de datos", "Data table"),
        "th": [f.t("Indicador", "Indicator"), f.t("Último", "Latest"), f.t("Período", "Period"), f.t("Cambio", "Change")],
        "chart_hint": f.t("Use las flechas izquierda y derecha para leer valores; la tabla de datos debajo los lista.",
                          "Use the left and right arrow keys to read values; the data table below lists them."),
        "footer_source": f.t("Fuente: Banco Central de Chile, Base de Datos Estadísticos (BDE), incluidas series del INE que la BDE publica. "
                             "Las transformaciones son de ChileLatido.",
                             "Source: Banco Central de Chile, Base de Datos Estadísticos (BDE), including INE series that the BDE "
                             "republishes. Transformations are ChileLatido's own."),
        "footer_notes": f.t("Las series desestacionalizadas son las del Banco Central y del INE. Las tasas en UF son reales. Las estadísticas "
                            "experimentales del Banco Central pueden revisarse significativamente. Cada descarga de datos se archiva para "
                            "evaluar después las primeras cifras y sus revisiones.",
                            "Seasonally adjusted series are the Banco Central's and INE's own. Yields in UF are real. Experimental Banco "
                            "Central statistics may be revised significantly. Every data pull is archived so that first prints and "
                            "revisions can be scored later."),
        "code": f.t("Código", "Code"),
        "built": f.t(f"Página generada el {stamp(now)}", f"Page built {stamp(now)}"),
    }


def build(
    series_root: str | Path,
    out_dir: str | Path,
    *,
    now: datetime | None = None,
    calendar_path: str | Path | None = None,
) -> Path:
    """Render the front page to ``out_dir/index.html``: one self-contained file, Spanish first."""
    d = Data(series_root)
    now = now or datetime.now(timezone.utc)
    calendar_path = calendar_path if calendar_path is not None else ROOT / "registry" / "calendar.csv"
    as_of = datetime.fromisoformat(d.as_of()) if d.as_of() else None
    versions = []
    for lang in (ES, EN):
        f = F(lang)
        versions.append(Version(
            lang=lang.code,
            s=strings(f, as_of, now),
            tiles=tiles(d, f),
            upcoming=upcoming(calendar_path, now.date(), f),
            questions=[q_inflation(d, f), q_labor(d, f), q_activity(d, f), q_policy(d, f)],
            tables=tables(d, f),
        ))
    env = Environment(
        loader=FileSystemLoader(SITE_DIR / "templates"),
        autoescape=select_autoescape(["html", "j2"]),
        trim_blocks=True,
        lstrip_blocks=True,
    )
    page = env.get_template("index.html.j2").render(
        versions=versions,
        css=Markup((SITE_DIR / "static" / "style.css").read_text(encoding="utf-8")),
        js=Markup((SITE_DIR / "static" / "charts.js").read_text(encoding="utf-8")),
    )
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    path = out / "index.html"
    path.write_text(page, encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    return path
