"""Build the front page from data/series: tiles, the four questions and compact tables.

Everything on the page is computed here from the tidy files; the template only lays it
out and site/static/charts.js only draws the charts from the JSON specs built below.
Missing series do not break the build: their tiles and rows show a dash.
"""

from __future__ import annotations

import html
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


# ---------------------------------------------------------------- formatting


def _ok(value) -> bool:
    return value is not None and not (isinstance(value, float) and math.isnan(value))


def num(value, decimals: int = 1, signed: bool = False) -> str:
    if not _ok(value):
        return DASH
    text = f"{abs(value):,.{decimals}f}"
    if text.strip("0.,") == "":
        return text  # zero: no sign
    if value < 0:
        return MINUS + text
    return ("+" if signed else "") + text


def pct(value, decimals: int = 1, signed: bool = False) -> str:
    return DASH if not _ok(value) else num(value, decimals, signed) + "%"


def pp(value, decimals: int = 1) -> str:
    if not _ok(value):
        return DASH
    text = num(value, decimals, signed=True)
    return "unchanged" if text.strip("0.,") == "" else text + " pp"


def bp(value) -> str:
    if not _ok(value):
        return DASH
    text = num(value, 0, signed=True)
    return "unchanged" if text.strip("0.,") == "" else text + " bp"


def updown(value, decimals: int = 1, unit: str = " points") -> str:
    """'up 1.5 points', 'down 0.3 points' or 'unchanged'."""
    if not _ok(value):
        return DASH
    text = num(abs(value), decimals)
    if text.strip("0.,") == "":
        return "unchanged"
    return f"{'up' if value > 0 else 'down'} {text}{unit}"


def higher_lower(value, decimals: int = 1) -> str:
    """'1.0% lower than' / '2.3% higher than' a reference."""
    if not _ok(value):
        return DASH
    return f"{pct(abs(value), decimals)} {'higher' if value >= 0 else 'lower'} than"


def short_period(when, frequency: str) -> str:
    """Label for a comparison period: 'Oct', 'Q2', or with the year when it differs."""
    if when is None:
        return DASH
    full = metrics.period_label(when, frequency)
    return full.rsplit(" ", 1)[0] if frequency in ("MONTHLY", "QUARTERLY") else full


def last(series: pd.Series | None):
    if series is None:
        return None, float("nan")
    clean = series.dropna()
    if clean.empty:
        return None, float("nan")
    return clean.index[-1], float(clean.iloc[-1])


def label(when, frequency: str) -> str:
    return metrics.period_label(when, frequency) if when is not None else DASH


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


def tiles(d: Data) -> list[Tile]:
    out: list[Tile] = []

    nm_yoy = yoy_series(d, "imacec_nonmining")
    when, value = last(nm_yoy)
    nm_sa = d("imacec_nonmining_sa")
    mom = metrics.pct_change(nm_sa, 1).iloc[-1] if nm_sa is not None else float("nan")
    out.append(Tile("Non-mining IMACEC", pct(value, signed=True), label(when, "MONTHLY"),
                    f"12-month change · s.a. month {pct(mom, signed=True)}", "BCCh", sparkline(nm_yoy)))

    gdp_yoy = yoy_series(d, "gdp_q")
    when, value = last(gdp_yoy)
    nm_gdp = d("gdp_nonmining_sa")
    nm_q = metrics.pct_change(nm_gdp, 1).iloc[-1] if nm_gdp is not None else float("nan")
    out.append(Tile("Real GDP", pct(value, signed=True), label(when, "QUARTERLY"),
                    f"12-month change · non-mining s.a. quarter {pct(nm_q, signed=True)}", "BCCh",
                    sparkline(gdp_yoy, 12)))

    u = d("unemployment")
    when, value = last(u)
    _, nsa = last(d("unemployment_nsa"))
    change = value - u.iloc[-4] if u is not None and len(u) > 3 else float("nan")
    out.append(Tile("Unemployment rate", pct(value), metrics.rolling_quarter_label(when) if when is not None else DASH,
                    f"s.a. · {pp(change)} in 3 months · unadjusted {pct(nsa)}", "INE", sparkline(u)))

    cpi = d("cpi_yoy")
    when, value = last(cpi)
    _, mom = last(d("cpi_var"))
    out.append(Tile("CPI inflation", pct(value), label(when, "MONTHLY"),
                    f"12-month change · month {pct(mom, signed=True)}", "INE", sparkline(cpi)))

    core = d("cpi_core_sv_yoy")
    when, value = last(core)
    prev = core.iloc[-2] if core is not None and len(core) > 1 else float("nan")
    prev_when = core.index[-2] if core is not None and len(core) > 1 else None
    out.append(Tile("Core CPI (sin volátiles)", pct(value), label(when, "MONTHLY"),
                    f"12-month change · {pp(value - prev)} from {short_period(prev_when, 'MONTHLY')}",
                    "BCCh splice", sparkline(core)))

    tpm = d("tpm")
    when, value = last(tpm)
    step = metrics.last_step(tpm) if tpm is not None else None
    detail = f"{bp(step.change * 100)}, effective {metrics.period_label(step.date, 'DAILY')}" if step else ""
    out.append(Tile("Policy rate (TPM)", pct(value, 2), label(when, "DAILY"), detail, "BCCh",
                    sparkline(tpm.iloc[-750:] if tpm is not None else None, 750)))

    b10 = d("bcp_10y")
    when, value = last(b10)
    change = (value - metrics.value_days_ago(b10, 30)) * 100 if b10 is not None else float("nan")
    out.append(Tile("10-year yield", pct(value, 2), label(when, "DAILY"),
                    f"BCP/BTP in pesos · {bp(change)} in a month", "BCCh", sparkline(b10, 250)))

    spread = None
    if b10 is not None and d("bcp_2y") is not None:
        both = pd.concat([b10, d("bcp_2y")], axis=1, join="inner").dropna()
        spread = (both.iloc[:, 0] - both.iloc[:, 1]) * 100
    when, value = last(spread)
    change = value - metrics.value_days_ago(spread, 30) if spread is not None else float("nan")
    out.append(Tile("10-year minus 2-year", num(value, 0) + " bp" if _ok(value) else DASH, label(when, "DAILY"),
                    f"BCP/BTP · {bp(change)} in a month", "BCCh", sparkline(spread, 250)))

    ipsa = d("ipsa")
    when, value = last(ipsa)
    ipsa_yoy = metrics.yoy(ipsa, "MONTHLY").iloc[-1] if ipsa is not None else float("nan")
    out.append(Tile("IPSA stocks", num(value, 0), label(when, "MONTHLY"),
                    f"monthly · {pct(ipsa_yoy, signed=True)} in a year", "BCCh", sparkline(ipsa)))

    cu = d("copper_lme")
    when, value = last(cu)
    change = (value / metrics.value_days_ago(cu, 30) - 1) * 100 if cu is not None else float("nan")
    out.append(Tile("Copper", f"US${num(value, 2)}/lb" if _ok(value) else DASH, label(when, "DAILY"),
                    f"London Metal Exchange · {pct(change, signed=True)} in a month", "BCCh", sparkline(cu, 250)))

    usd = d("usd_observed")
    when, value = last(usd)
    change = (value / metrics.value_days_ago(usd, 30) - 1) * 100 if usd is not None else float("nan")
    out.append(Tile("Dollar", f"${num(value, 2)}" if _ok(value) else DASH, label(when, "DAILY"),
                    f"observed rate, pesos per US$ · {pct(change, signed=True)} in a month", "BCCh",
                    sparkline(usd, 250)))

    e23 = d("eee_infl_23m")
    when, value = last(e23)
    prev = e23.iloc[-2] if e23 is not None and len(e23) > 1 else float("nan")
    prev_when = e23.index[-2] if e23 is not None and len(e23) > 1 else None
    out.append(Tile("Inflation expected in 2 years", pct(value), label(when, "MONTHLY"),
                    f"EEE median, 23 months ahead · {pp(value - prev)} from {short_period(prev_when, 'MONTHLY')}",
                    "BCCh survey", sparkline(e23)))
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
    caption: str = ""

    @property
    def spec_json(self) -> Markup:
        # Safe inside <script type="application/json">: escape the characters that could close it.
        text = json.dumps(self.spec, ensure_ascii=False, separators=(",", ":"))
        return Markup(text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))


def _table(frames: dict[str, pd.Series | None], frequency: str, rows: int, fmt) -> tuple[list[str], list[list[str]]]:
    present = {k: v for k, v in frames.items() if v is not None}
    if not present:
        return ["Period"], []
    joined = pd.concat(present, axis=1).sort_index().tail(rows).iloc[::-1]
    head = ["Period", *present.keys()]
    body = [[label(t, frequency), *[fmt(v) for v in row]] for t, row in zip(joined.index, joined.to_numpy())]
    return head, body


@dataclass
class Question:
    title: str
    reading: str
    charts: list[Chart]
    footnote: str = ""


def q_inflation(d: Data) -> Question:
    cpi, core = d("cpi_yoy"), d("cpi_core_sv_yoy")
    t_cpi, v_cpi = last(cpi)
    _, v_core = last(core)
    t_e, v_e = last(d("eee_infl_23m"))
    reading = (
        f"Consumer prices rose {pct(v_cpi)} in the 12 months to {label(t_cpi, 'MONTHLY')}; core inflation, "
        f"which leaves out volatile prices, was {pct(v_core)}. Economists in the Banco Central's survey "
        f"({label(t_e, 'MONTHLY')}) expect {pct(v_e)} two years out. The target is 3%."
    )
    spec = {
        "y": {"unit": "%", "decimals": 1},
        "xfmt": "month",
        "series": [
            {"name": "CPI", "slot": 1, "kind": "line", "points": _points(cpi, "2018-01-01")},
            {"name": "Core (sin volátiles)", "slot": 2, "kind": "line", "points": _points(core, "2018-01-01")},
        ],
        "refs": [{"name": "Target", "value": 3}],
    }
    head, rows = _table({"CPI": cpi, "Core (sin volátiles)": core}, "MONTHLY", 24, lambda v: pct(v))
    chart = Chart("chart-inflation", "12-month change, %", spec, head, rows)
    return Question(
        "Is inflation returning to 3%?",
        reading,
        [chart],
        "CPI: INE's spliced 2023-base series. Core: the Banco Central's 2023-basket splice. "
        "The two histories do not match month by month.",
    )


def q_labor(d: Data) -> Question:
    u, ads = d("unemployment"), d("iali")
    t_u, v_u = last(u)
    year_ago = u.iloc[-13] if u is not None and len(u) > 12 else float("nan")
    ads_yoy = metrics.yoy(ads, "MONTHLY") if ads is not None else None
    t_a, v_a = last(ads_yoy)
    reading = (
        f"The unemployment rate was {pct(v_u)} in {metrics.rolling_quarter_label(t_u) if t_u is not None else DASH} "
        f"(seasonally adjusted), {updown(v_u - year_ago)} from a year earlier. Internet job ads were "
        f"{pct(abs(v_a)) if _ok(v_a) else DASH} {'above' if _ok(v_a) and v_a >= 0 else 'below'} their level a year "
        f"before in {label(t_a, 'MONTHLY')}."
    )
    u_spec = {"y": {"unit": "%", "decimals": 1}, "xfmt": "month",
              "series": [{"name": "Unemployment rate, s.a.", "slot": 1, "kind": "line", "points": _points(u, "2018-01-01")}]}
    a_spec = {"y": {"unit": "", "decimals": 0}, "xfmt": "month",
              "series": [{"name": "Job-ads index (IALI)", "slot": 1, "kind": "line", "points": _points(ads, "2018-01-01")}]}
    h1, r1 = _table({"Unemployment rate, s.a.": u}, "MONTHLY", 24, lambda v: pct(v))
    h2, r2 = _table({"Job-ads index": ads}, "MONTHLY", 24, lambda v: num(v, 1))
    return Question(
        "How deep is the labor slump?",
        reading,
        [Chart("chart-unemployment", "Unemployment rate, %, seasonally adjusted", u_spec, h1, r1),
         Chart("chart-jobads", "Internet job-ads index (IALI)", a_spec, h2, r2)],
        "ENE rates are three-month averages dated by their last month. Formal jobs from "
        "administrative records come next.",
    )


def q_activity(d: Data) -> Question:
    nm, total, mining = d("imacec_nonmining_sa"), d("imacec_sa"), d("imacec_mining_sa")
    nm3 = metrics.annualized(nm, 3, "MONTHLY") if nm is not None else None
    tot3 = metrics.annualized(total, 3, "MONTHLY") if total is not None else None
    t, v = last(nm3)
    _, nm_yoy = last(yoy_series(d, "imacec_nonmining"))
    _, mining_yoy = last(metrics.yoy(mining, "MONTHLY") if mining is not None else None)
    verb = "grew" if _ok(v) and v >= 0 else "shrank"
    reading = (
        f"Non-mining activity {verb} at a {pct(abs(v)) if _ok(v) else DASH} annualized pace in the three months "
        f"to {label(t, 'MONTHLY')} (seasonally adjusted), but was {higher_lower(nm_yoy)} a year earlier. "
        f"Mining output, charted apart because it swings with weather, maintenance and ore grades, was "
        f"{higher_lower(mining_yoy)} a year earlier."
    )
    spec = {
        "y": {"unit": "%", "decimals": 1},
        "xfmt": "month",
        "series": [
            {"name": "Non-mining IMACEC", "slot": 1, "kind": "line", "points": _points(nm3, "2023-01-01")},
            {"name": "Total IMACEC", "slot": 2, "kind": "line", "points": _points(tot3, "2023-01-01")},
        ],
    }
    head, rows = _table({"Non-mining": nm3, "Total": tot3}, "MONTHLY", 24, lambda v: pct(v, signed=True))
    mining_spec = {"y": {"unit": "", "decimals": 1}, "xfmt": "month",
                   "series": [{"name": "Mining IMACEC, s.a. (2018 = 100)", "slot": 1, "kind": "line",
                               "points": _points(mining, "2018-01-01")}]}
    h2, r2 = _table({"Mining IMACEC, s.a.": mining}, "MONTHLY", 24, lambda v: num(v, 1))
    return Question(
        "Is activity bottoming?",
        reading,
        [Chart("chart-activity", "3-month annualized change, %, seasonally adjusted", spec, head, rows),
         Chart("chart-mining", "Mining IMACEC, index 2018 = 100, seasonally adjusted", mining_spec, h2, r2)],
        "IMACEC is revised as quarterly GDP arrives; ChileLatido keeps every pull to score first prints.",
    )


def q_policy(d: Data) -> Question:
    tpm = d("tpm")
    t_now, v_now = last(tpm)
    step = metrics.last_step(tpm) if tpm is not None else None
    eof12, eof24, eof_next = d("eof_tpm_12m"), d("eof_tpm_24m"), d("eof_tpm")
    t12, v12 = last(eof12)
    _, v24 = last(eof24)
    series = [{"name": "Policy rate (TPM)", "slot": 1, "kind": "step", "points": _steps(tpm, "2024-01-01")}]
    if t12 is not None:
        eof_points = [[(t12 + pd.DateOffset(months=12)).strftime("%Y-%m-%d"), v12]]
        if _ok(v24):
            eof_points.append([(t12 + pd.DateOffset(months=24)).strftime("%Y-%m-%d"), v24])
        series.append({"name": f"Traders' median (EOF, {metrics.period_label(t12, 'DAILY')})", "slot": 2,
                       "kind": "dots", "points": eof_points})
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
            segments = metrics.swap_forwards(rates)
            pts = []
            for start, end, rate in segments:
                pts.append([(day + pd.Timedelta(days=round(start * 365))).strftime("%Y-%m-%d"),
                            (day + pd.Timedelta(days=round(end * 365))).strftime("%Y-%m-%d"), round(rate, 3)])
                swap_rows.append([f"{start:g}–{end:g} years", pct(rate, 2)])
            series.append({"name": f"Swap-implied average ({metrics.period_label(day, 'DAILY')})", "slot": 3,
                           "kind": "segments", "points": pts})
    surprise, surprise_day = "", None
    if step is not None and eof_next is not None:
        before = eof_next[eof_next.index < step.date]
        if not before.empty:
            expected = float(before.iloc[-1])
            surprise_day = before.index[-1]
            if abs(expected - step.level) < 1e-9:
                surprise = "had expected the move"
            else:
                surprise = f"had expected {pct(expected, 2)} at that meeting"
    if step is not None:
        size = num(abs(step.change) * 100, 0)
        direction = "increase" if step.change > 0 else "cut"
        move = f"after a {size} bp {direction} effective {metrics.period_label(step.date, 'DAILY')}"
    else:
        move = ""
    path = f"{pct(v12, 2)} in 12 months and {pct(v24, 2)} in 24"
    if surprise and surprise_day == t12:
        survey = f"Traders surveyed on {metrics.period_label(t12, 'DAILY')} {surprise}; they saw {path}."
    elif surprise:
        survey = (f"Traders surveyed on {metrics.period_label(surprise_day, 'DAILY')} {surprise}; the latest survey "
                  f"({label(t12, 'DAILY')}) puts the rate at {path}.")
    else:
        survey = f"The traders' survey of {label(t12, 'DAILY')} puts the rate at {path}."
    reading = (
        f"The policy rate is {pct(v_now, 2)} {move}. {survey} Swap rates price an average of "
        f"{pct(avg_next_year, 2)} over the next year."
    )
    spec = {"y": {"unit": "%", "decimals": 2}, "xfmt": "day", "series": series}
    rows = []
    if step is not None:
        rows.append(["Policy rate now", pct(v_now, 2)])
    if t12 is not None:
        rows += [["Traders' median, 12 months", pct(v12, 2)], ["Traders' median, 24 months", pct(v24, 2)]]
    rows += [[f"Swap-implied, {r[0]}", r[1]] for r in swap_rows]
    return Question(
        "How far will the Banco Central go?",
        reading,
        [Chart("chart-policy", "Policy rate and the priced path, %", spec, ["Measure", "Rate"], rows)],
        "Swap-implied rates average the overnight rate over each span and include term premia: "
        "a rough guide, not a forecast. Policy meetings: 8 a year.",
    )


# ---------------------------------------------------------------- tables


@dataclass
class Row:
    label: str
    value: str
    period: str
    change: str
    note: str = ""


def _row_level(d, key, name, decimals=1, unit="%", change="year", note="", signed=False) -> Row:
    s = d(key)
    when, value = last(s)
    freq = d.freq(key) or "MONTHLY"
    fmt = (lambda v: pct(v, decimals, signed)) if unit == "%" else (lambda v: num(v, decimals, signed))
    if s is None:
        return Row(name, DASH, DASH, DASH, note)
    rate = unit == "%" and decimals >= 2
    if change == "survey":
        prev, prev_when = (s.iloc[-2], s.index[-2]) if len(s) > 1 else (float("nan"), None)
        moved = bp((value - prev) * 100) if rate else pp(value - prev)
        delta = f"{moved} from the {label(prev_when, 'DAILY')} survey" if prev_when is not None else ""
    elif change == "points":
        prev, prev_when = (s.iloc[-2], s.index[-2]) if len(s) > 1 else (float("nan"), None)
        moved = num(value - prev, decimals, signed=True)
        delta = ("unchanged" if moved.strip("+0.,") == "" else f"{moved} points") + f" from {short_period(prev_when, freq)}"
    elif change == "year":
        if freq == "DAILY":
            prev = metrics.value_days_ago(s, 365)
        else:
            n = metrics.PERIODS_PER_YEAR.get(freq, 12)
            prev = s.iloc[-1 - n] if len(s) > n else float("nan")
        if rate:
            delta = bp((value - prev) * 100) + " in a year"
        else:
            delta = (pp(value - prev) if unit == "%" else pct((value / prev - 1) * 100, 1, signed=True)) + " in a year"
    elif change == "month":
        prev = metrics.value_days_ago(s, 30) if freq == "DAILY" else (s.iloc[-2] if len(s) > 1 else float("nan"))
        if freq == "DAILY":
            delta = (bp((value - prev) * 100) if unit == "%" else pct((value / prev - 1) * 100, 1, signed=True)) + " in a month"
        else:
            prev_label = short_period(s.index[-2], freq) if len(s) > 1 else DASH
            moved = bp((value - prev) * 100) if rate else (pp(value - prev) if unit == "%" else pct((value / prev - 1) * 100, 1, signed=True))
            delta = moved + f" from {prev_label}"
    else:
        delta = ""
    period = metrics.rolling_quarter_label(when) if key.startswith("unemployment") else label(when, freq)
    return Row(name, fmt(value), period, delta, note)


def _row_growth(d, key, name, kind="yoy", note="", sa_mom_key=None, signed=True, sa_label="") -> Row:
    s = d(key)
    if s is None:
        return Row(name, DASH, DASH, DASH, note)
    freq = d.freq(key) or "MONTHLY"
    growth = metrics.yoy(s, freq)
    when, value = last(growth)
    change = ""
    if sa_mom_key and d(sa_mom_key) is not None:
        sa = d(sa_mom_key)
        step = "quarter" if d.freq(sa_mom_key) == "QUARTERLY" else "month"
        change = f"{sa_label}s.a. {step} {pct(metrics.pct_change(sa, 1).iloc[-1], signed=True)}"
    return Row(name, pct(value, signed=signed), label(when, freq), change, note)


@dataclass
class Table:
    title: str
    rows: list[Row]


def tables(d: Data) -> list[Table]:
    activity = [
        _row_growth(d, "imacec_nonmining", "Non-mining IMACEC, 12-month change", sa_mom_key="imacec_nonmining_sa"),
        _row_growth(d, "imacec", "IMACEC, 12-month change", sa_mom_key="imacec_sa"),
        _row_growth(d, "imacec_mining_sa", "Mining IMACEC (s.a.), 12-month change"),
        _row_growth(d, "gdp_q", "Real GDP, 12-month change", sa_mom_key="gdp_nonmining_sa",
                    sa_label="non-mining, "),
        _row_level(d, "ipec", "Consumer perceptions (IPEC)", 1, unit="", change="points", note="GfK Adimark"),
        _row_growth(d, "ipv", "House prices (IPV), 12-month change"),
    ]
    retail = d("ivdcm")
    if retail is not None and len(retail) > 400:
        avg = retail.rolling(28).mean().dropna()
        when, value = last(avg)
        prev = metrics.value_days_ago(avg, 364)
        activity.insert(4, Row("Daily retail sales (IVDCM), 28-day average", pct((value / prev - 1) * 100, signed=True),
                               label(when, "DAILY"), "vs the same 28 days a year earlier",
                               "experimental and nominal; may be revised significantly"))
    labor = [
        _row_level(d, "unemployment", "Unemployment rate, s.a."),
        _row_level(d, "unemployment_nsa", "Unemployment rate, unadjusted"),
        _row_growth(d, "iali", "Internet job ads (IALI), 12-month change"),
        _row_growth(d, "wages_ir", "Nominal wages (IR), 12-month change", note="INE"),
    ]
    prices = [
        _row_level(d, "cpi_yoy", "CPI, 12-month change", change="month", note="INE spliced series"),
        _row_level(d, "cpi_var", "CPI, monthly change", change="", note="INE", signed=True),
        _row_level(d, "cpi_core_sv_yoy", "Core CPI (sin volátiles), 12-month change", change="month",
                   note="BCCh splice"),
        _row_growth(d, "cpi_sae", "CPI excluding food and energy (SAE), 12-month change", note="INE spliced series",
                    signed=False),
        _row_level(d, "eee_infl_11m", "Expected inflation, 11 months ahead (EEE)", change="month"),
        _row_level(d, "eee_infl_23m", "Expected inflation, 23 months ahead (EEE)", change="month"),
        _row_level(d, "eof_cpi", "Traders' expected CPI change for the survey month (EOF)", change="",
                   signed=True, note="each survey asks about its own month"),
    ]
    comp = None
    if d("spc_2y") is not None and d("spc_2y_uf") is not None:
        both = pd.concat([d("spc_2y"), d("spc_2y_uf")], axis=1, join="inner").dropna()
        if not both.empty:
            comp = both.iloc[:, 0] - both.iloc[:, 1]
            when, value = last(comp)
            prices.append(Row("2-year inflation compensation (swaps)", pct(value, 2), label(when, "DAILY"),
                              bp((value - metrics.value_days_ago(comp, 30)) * 100) + " in a month",
                              "peso minus UF swap; includes premia and the UF lag"))
    markets = [
        _row_level(d, "tpm", "Policy rate (TPM)", 2, change="year"),
        _row_level(d, "eof_tpm_12m", "Traders' expected TPM in 12 months (EOF)", 2, change="survey"),
        _row_level(d, "spc_360d", "Swap rate, 360 days (SPC)", 2, change="month"),
        _row_level(d, "spc_2y", "Swap rate, 2 years (SPC)", 2, change="month"),
        _row_level(d, "bcp_2y", "2-year yield (BCP/BTP)", 2, change="month"),
        _row_level(d, "bcp_10y", "10-year yield (BCP/BTP)", 2, change="month"),
        _row_level(d, "bcu_10y", "10-year real yield in UF (BCU/BTU)", 2, change="month", note="real"),
        _row_level(d, "usd_observed", "Dollar, pesos per US$", 2, unit="", change="month"),
        _row_level(d, "tcm", "Multilateral exchange rate (TCM)", 2, unit="", change="month"),
        _row_level(d, "copper_lme", "Copper, US$ per pound", 3, unit="", change="month"),
        _row_level(d, "ipsa", "IPSA stock index", 0, unit="", change="year", note="monthly"),
    ]
    return [
        Table("Activity", activity),
        Table("Labor", labor),
        Table("Prices and expectations", prices),
        Table("Policy and markets", markets),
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
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


@dataclass
class Upcoming:
    day: str
    time: str
    release: str
    source: str
    url: str


def upcoming(calendar_path: str | Path, today, days: int = 14, limit: int = 8) -> list[Upcoming]:
    """Key releases in the next ``days`` days from the release calendar."""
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
        out.append(Upcoming(f"{DAYS[d.weekday()]} {metrics.MONTHS[d.month - 1]} {d.day}", row["time"],
                            row["release"], row["source"], row["url"]))
    return out


# ---------------------------------------------------------------- render


def build(
    series_root: str | Path,
    out_dir: str | Path,
    *,
    now: datetime | None = None,
    calendar_path: str | Path | None = None,
) -> Path:
    """Render the front page to ``out_dir/index.html`` (one self-contained file)."""
    d = Data(series_root)
    now = now or datetime.now(timezone.utc)
    calendar_path = calendar_path if calendar_path is not None else ROOT / "registry" / "calendar.csv"
    env = Environment(
        loader=FileSystemLoader(SITE_DIR / "templates"),
        autoescape=select_autoescape(["html", "j2"]),
        trim_blocks=True,
        lstrip_blocks=True,
    )
    as_of = d.as_of()
    as_of_text = ""
    if as_of:
        stamp = datetime.fromisoformat(as_of)
        as_of_text = f"{metrics.period_label(pd.Timestamp(stamp.date()), 'DAILY')}, {stamp:%H:%M} UTC"
    page = env.get_template("index.html.j2").render(
        tiles=tiles(d),
        upcoming=upcoming(calendar_path, now.date()),
        questions=[q_inflation(d), q_labor(d), q_activity(d), q_policy(d)],
        tables=tables(d),
        as_of=as_of_text,
        built=f"{metrics.period_label(pd.Timestamp(now.date()), 'DAILY')}, {now:%H:%M} UTC",
        css=Markup((SITE_DIR / "static" / "style.css").read_text(encoding="utf-8")),
        js=Markup((SITE_DIR / "static" / "charts.js").read_text(encoding="utf-8")),
    )
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    path = out / "index.html"
    path.write_text(page, encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    return path


def escape(text: str) -> str:  # kept for templates that need plain escaping
    return html.escape(text)
