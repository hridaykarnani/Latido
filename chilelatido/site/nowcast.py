"""Actividad, Seguimiento: the next IMACEC. The site estimates the IMACEC's 12-month change, total and non-mining, in
two stages and shows how such estimates did out of sample:

- Early, once the economists' survey (EEE) that asks about the month is out (around the middle of the following month):
  the non-mining IMACEC's 12-month change in t-1 (the last one published), the difference in business days between t
  and t-12 (weekdays less Chile's holidays, from the holidays package) and the EEE median taken in t+1, which asks
  about t.
- With INE's indices, once INE publishes them for the month (at the end of the following month, a day or two before
  the Banco Central publishes the IMACEC): the same plus INE's production indices for mining, manufacturing and
  electricity, gas and water and its retail trade index, each as its 12-month change times the sector's share of GDP
  at current prices in the year before (in January, two years before: the fourth quarter is not out yet; retail takes
  commerce's share). The non-mining model leaves mining out and divides the shares by non-mining GDP's.
- Fit: least squares with a constant on every earlier month that has all the variables, leaving out March 2020 to
  December 2021, at least MIN_TRAIN months.
- Choice and record: each structure was chosen among a few alternatives on the errors from 2013 to 2019. Each month
  from START is estimated with a fit on the months before it only, and the page reports the errors from TEST_START
  against the EEE's and the last published reading's, with a Diebold-Mariano test on squared errors. That is pseudo
  out of sample: the data are today's, which the Banco Central and INE have revised since.
- Findings from 2022: the early stage did no better than the EEE for the total (mean absolute error 1.42 against 1.42)
  and better for non-mining (1.25 against 1.40, mostly because the survey expected too little: its errors averaged
  +0.6 points). INE's indices bring the total's error down to 0.98, mostly through mining.

scripts/record_nowcast.py keeps the estimates as they are made, in data/nowcast/estimates.csv, so a real-time record
builds up. measures/imacec_nowcast rebuilds the record and the latest estimates independently.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd

from chilelatido.site.charts import Switch, chart
from chilelatido.site.data import Data
from chilelatido.site.fmt import F, _ok
from chilelatido.site.home import Panel

START = "2013-01-01"  # first month estimated
TEST_START = "2022-01-01"  # the record shown: the specification was chosen on 2013-2019
COVID = ("2020-03-01", "2021-12-01")  # left out of every fit
MIN_TRAIN = 36
DM_LAGS = 3  # Newey-West lags in the Diebold-Mariano variance
SECTORS = {  # predictor: (INE index, the GDP at current prices whose share weights it)
    "min": ("ine_mining_production", "gdp_nominal_mining_q"),
    "man": ("ine_manufacturing_production", "gdp_nominal_manufacturing_q"),
    "util": ("ine_utilities_production", "gdp_nominal_utilities_q"),
    "ret": ("ine_retail_activity", "gdp_nominal_commerce_q"),
}
TARGETS = ("nonmining", "total")  # non-mining first, as the site shows activity
STAGES = ("ine", "early")  # with INE's sector indices, and before them
MODELS = {
    ("total", "ine"): ("lag_nm", "bdays", "w_min", "w_man", "w_util", "w_ret", "eee"),
    ("nonmining", "ine"): ("lag_nm", "bdays", "n_man", "n_util", "n_ret", "eee"),
    ("total", "early"): ("lag_nm", "bdays", "eee"),
    ("nonmining", "early"): ("lag_nm", "bdays", "eee"),
}


def yoy(s: pd.Series | None) -> pd.Series:
    """12-month change in % of a monthly series dated on the first of the month."""
    if s is None:
        return pd.Series(dtype=float)
    s = s.dropna()
    s = s[~s.index.duplicated(keep="last")]
    before = s.copy()
    before.index = before.index + pd.DateOffset(months=12)
    return ((s / before.reindex(s.index) - 1) * 100).dropna()


def business_days(months: pd.DatetimeIndex) -> pd.Series:
    """Weekdays in each month less Chile's public holidays (the holidays package)."""
    import holidays

    years = range(months.min().year - 1, months.max().year + 2)
    off = np.array(sorted(holidays.Chile(years=years).keys()), dtype="datetime64[D]")
    first = months.values.astype("datetime64[D]")
    after = (months + pd.offsets.MonthBegin(1)).values.astype("datetime64[D]")
    return pd.Series(np.busday_count(first, after, holidays=off), index=months)


def calendar_years(s: pd.Series | None) -> pd.Series:
    """Sums over calendar years with all four quarters."""
    if s is None:
        return pd.Series(dtype=float)
    s = s.dropna()
    groups = s.groupby(s.index.year)
    return groups.sum()[groups.count() == 4]


def shares(d: Data, months: pd.DatetimeIndex) -> pd.DataFrame:
    """Each sector's share of GDP at current prices in the year before each month (two years before in January)."""
    total = calendar_years(d("gdp_nominal_q"))
    out = {}
    for name, (_, key) in SECTORS.items():
        ratio = (calendar_years(d(key)) / total).dropna()
        out[name] = pd.Series([ratio.get(m.year - (2 if m.month == 1 else 1), np.nan) for m in months], index=months,
                              dtype=float)
    return pd.DataFrame(out, index=months)


def features(d: Data) -> pd.DataFrame | None:
    """Targets, predictors and the survey medians by month, through two months after the last IMACEC."""
    y, nm = yoy(d("imacec")), yoy(d("imacec_nonmining"))
    eee = d("eee_imacec")
    if y.empty or nm.empty or eee is None:
        return None
    months = pd.date_range(min(y.index.min(), nm.index.min()), y.index.max() + pd.DateOffset(months=2), freq="MS")
    frame = pd.DataFrame(index=months)
    frame["total"], frame["nonmining"] = y, nm
    frame["lag_nm"] = nm.shift(1, freq="MS")
    days = business_days(pd.date_range(months.min() - pd.DateOffset(months=12), months.max(), freq="MS"))
    frame["bdays"] = (days - days.shift(12)).reindex(months)

    def about(key):  # the survey taken in month m+1 asks about month m
        s = d(key)
        if s is None:
            return pd.Series(dtype=float)
        s = s.dropna().copy()
        s.index = s.index - pd.DateOffset(months=1)
        return s

    frame["eee"], frame["eee_nm"] = about("eee_imacec"), about("eee_imacec_nonmining")
    weights = shares(d, months)
    for name, (key, _) in SECTORS.items():
        frame["w_" + name] = weights[name] * yoy(d(key)).reindex(months)
    for name in ("man", "util", "ret"):
        frame["n_" + name] = frame["w_" + name] / (1 - weights["min"])
    return frame


def estimate(frame: pd.DataFrame, target: str, t: pd.Timestamp, stage: str = "ine") -> float:
    """The estimate for month t from a fit on the months before t only, or NaN."""
    cols = list(MODELS[(target, stage)])
    if t not in frame.index:
        return float("nan")
    row = frame.loc[t, cols].astype(float)
    if row.isna().any():
        return float("nan")
    train = frame.loc[frame.index < t, [target] + cols].dropna()
    train = train[(train.index < pd.Timestamp(COVID[0])) | (train.index > pd.Timestamp(COVID[1]))]
    if len(train) < MIN_TRAIN:
        return float("nan")
    x = np.column_stack([np.ones(len(train)), train[cols].to_numpy(dtype=float)])
    beta = np.linalg.lstsq(x, train[target].to_numpy(dtype=float), rcond=None)[0]
    return float(np.r_[1.0, row.to_numpy()] @ beta)


def backtest(frame: pd.DataFrame, target: str, stage: str = "ine") -> pd.Series:
    months = frame[target].dropna().loc[START:].index
    return pd.Series({t: estimate(frame, target, t, stage) for t in months}, dtype=float).dropna()


def record(actual: pd.Series, estimate_: pd.Series, start: str = TEST_START) -> dict:
    errors = (actual - estimate_).loc[start:].dropna()
    if errors.empty:
        return {"n": 0, "mae": float("nan"), "rmse": float("nan"), "bias": float("nan"), "first": None, "last": None}
    return {"n": len(errors), "mae": float(errors.abs().mean()), "rmse": float(math.sqrt((errors ** 2).mean())),
            "bias": float(errors.mean()), "first": errors.index[0], "last": errors.index[-1]}


def diebold_mariano(actual: pd.Series, one: pd.Series, other: pd.Series, start: str = TEST_START,
                    lags: int = DM_LAGS) -> tuple[float, float]:
    """t statistic and two-sided p-value for equal squared errors (negative t: ``one`` is more accurate), with a
    Newey-West variance."""
    loss = ((actual - one) ** 2 - (actual - other) ** 2).loc[start:].dropna()
    n = len(loss)
    if n < 12:
        return float("nan"), float("nan")
    u = (loss - loss.mean()).to_numpy()
    var = u @ u / n + 2 * sum((1 - k / (lags + 1)) * (u[k:] @ u[:-k]) / n for k in range(1, lags + 1))
    if var <= 0:
        return float("nan"), float("nan")
    stat = float(loss.mean() / math.sqrt(var / n))
    return stat, float(math.erfc(abs(stat) / math.sqrt(2)))


def release_day(d: Data, source: str, starts: str, month: pd.Timestamp) -> pd.Timestamp | None:
    """The calendar's date for a release about ``month`` (names folded: no accents, lower case)."""
    from chilelatido.calendar import MONTHS, _fold

    cal = d.calendar
    if cal is None or cal.empty:
        return None
    label = f"{MONTHS[month.month - 1]} {month.year}"
    days = [pd.Timestamp(row.date) for row in cal.itertuples()
            if row.source == source and _fold(row.release).startswith(starts) and label in _fold(row.release)]
    return max(days) if days else None


@dataclass
class Nowcast:
    month: pd.Timestamp  # the first month without an IMACEC
    estimates: dict  # (target, stage) -> the site's estimate for ``month``, NaN while its inputs are not out
    survey: dict  # target -> the EEE median for ``month`` (NaN if the survey is not out)
    history: pd.DataFrame  # by month: <target>, <target>_ine, <target>_early and <target>_eee for both targets
    records: dict  # (target, "ine" | "early" | "eee" | "last") -> record()
    tests: dict  # (target, stage) -> Diebold-Mariano (t, p) of the stage against the EEE
    ine_day: pd.Timestamp | None = None  # when INE publishes its sector indices for ``month``
    imacec_day: pd.Timestamp | None = None  # when the Banco Central publishes the IMACEC for ``month``
    last_scored: pd.Timestamp | None = None  # the last month with an IMACEC

    def stage(self) -> str | None:
        """The latest stage with estimates for ``month`` for both targets."""
        for stage in STAGES:
            if all(_ok(self.estimates[(target, stage)]) for target in TARGETS):
                return stage
        return None


def imacec_nowcast(d: Data) -> Nowcast | None:
    frame = features(d)
    if frame is None:
        return None
    last_scored = frame["total"].dropna().index.max()
    month = last_scored + pd.DateOffset(months=1)
    history, records, tests, estimates, survey = {}, {}, {}, {}, {}
    for target in TARGETS:
        actual = frame[target].dropna()
        bench = frame["eee" if target == "total" else "eee_nm"]
        survey[target] = float(bench.get(month, np.nan))
        history[target], history[target + "_eee"] = actual, bench
        for stage in STAGES:
            site = backtest(frame, target, stage)
            if site.empty:
                return None
            estimates[(target, stage)] = value = estimate(frame, target, month, stage)
            shown = site.copy()
            if _ok(value):
                shown.loc[month] = value
            history[f"{target}_{stage}"] = shown.sort_index()
            records[(target, stage)] = record(actual, site)
            tests[(target, stage)] = diebold_mariano(actual, site, bench.reindex(site.index))
        scored = history[f"{target}_ine"].loc[:last_scored].index
        records[(target, "eee")] = record(actual, bench.reindex(scored))
        records[(target, "last")] = record(actual, actual.shift(1, freq="MS").reindex(scored))
    return Nowcast(month, estimates, survey, pd.DataFrame(history).loc[TEST_START:], records, tests,
                   ine_day=release_day(d, "INE", "indice de produccion industrial", month),
                   imacec_day=release_day(d, "BCCh", "imacec", month), last_scored=last_scored)


_MISSING = object()


def cached_nowcast(d: Data) -> Nowcast | None:
    """imacec_nowcast(d), computed once per Data (the front page, the calendar and Actividad all use it)."""
    found = getattr(d, "_nowcast", _MISSING)
    if found is _MISSING:
        found = imacec_nowcast(d)
        d._nowcast = found
    return found


def nowcast_sentence(d: Data, f: F) -> str:
    """One sentence for the front page's activity question: the site's latest estimate for the next IMACEC and the
    EEE median, or ""."""
    n = cached_nowcast(d)
    stage = n.stage() if n is not None else None
    if stage is None:
        return ""
    t = f.t
    month = f.period(n.month, "MONTHLY")
    value = f.pct(n.estimates[("total", stage)], 1, signed=True)
    which = t("la estimación temprana del sitio" if stage == "early" else "la estimación del sitio con los índices del INE",
              "the site's early estimate" if stage == "early" else "the site's estimate with INE's indices")
    survey = n.survey["total"]
    tail = t(f" y la mediana de la EEE, {f.pct(survey, 1, signed=True)}", f" and the EEE median {f.pct(survey, 1, signed=True)}"
             ) if _ok(survey) else ""
    return t(f" Para el Imacec de {month}, {which} es {value} en 12 meses{tail}.",
             f" For the IMACEC of {month}, {which} is {value} over 12 months{tail}.")


def site_estimate_note(d: Data, f: F, month: pd.Timestamp) -> str:
    """", estimación del sitio +x%" for the calendar's IMACEC row about ``month``, or ""."""
    n = cached_nowcast(d)
    if n is None or n.month != month or n.stage() is None:
        return ""
    value = f.pct(n.estimates[("total", n.stage())], 1, signed=True)
    return f.t(f", estimación del sitio {value}", f", site's estimate {value}")


def nowcast_measures(d: Data) -> dict:
    """The record and the latest estimates, for the replication check (measures/imacec_nowcast)."""
    n = imacec_nowcast(d)
    if n is None:
        return {}
    out = {}
    for target in TARGETS:
        out[f"nowcast_{target}_eee_mae"] = (n.records[(target, "eee")]["last"], n.records[(target, "eee")]["mae"])
        for stage in STAGES:
            r = n.records[(target, stage)]
            out[f"nowcast_{target}_{stage}_mae"] = (r["last"], r["mae"])
            scored = n.history[f"{target}_{stage}"].loc[:n.last_scored].dropna()
            out[f"nowcast_{target}_{stage}_last"] = (scored.index[-1], scored.iloc[-1])
            out[f"nowcast_{target}_{stage}_next"] = (n.month, n.estimates[(target, stage)])
    return {k: {"date": pd.Timestamp(w).strftime("%Y-%m-%d"), "value": float(v)} for k, (w, v) in out.items()
            if w is not None and _ok(v)}


def nowcast_panel(d: Data, f: F) -> tuple[Panel, list[tuple]] | None:
    """The panel and its two record tables, each (title, head, rows, note), or None."""
    t = f.t
    n = imacec_nowcast(d)
    if n is None:
        return None
    month = f.period(n.month, "MONTHLY")
    est, eee = n.estimates, n.survey

    def pct(v):
        return f.pct(v, 1, signed=True)

    def day(ts):
        return f.day(ts.date())

    def pair(stage):
        return pct(est[("nonmining", stage)]), pct(est[("total", stage)])

    survey_text = ""
    if _ok(eee["total"]) and _ok(eee["nonmining"]):
        survey_text = t(f"La mediana de la EEE espera {pct(eee['nonmining'])} y {pct(eee['total'])}.",
                        f"The EEE median expects {pct(eee['nonmining'])} and {pct(eee['total'])}.")
    elif _ok(eee["total"]):
        survey_text = t(f"La mediana de la EEE espera {pct(eee['total'])} en el total.",
                        f"The EEE median expects {pct(eee['total'])} in total.")
    stage = n.stage()
    if stage == "ine":
        nm, tot = pair("ine")
        early_nm, early_tot = pair("early")
        reading = t(f"Con los índices sectoriales del INE de {month}, la estimación del sitio para el Imacec de ese mes es "
                    f"{nm} en 12 meses en el no minero y {tot} en el total. La estimación temprana era {early_nm} y "
                    f"{early_tot}. ",
                    f"With INE's sector indices for {month}, the site's estimate for that month's IMACEC is {nm} over 12 "
                    f"months for non-mining and {tot} in total. The early estimate was {early_nm} and {early_tot}. ")
        reading += survey_text
        if n.imacec_day is not None:
            reading += " " + t(f"El Banco Central lo publica el {day(n.imacec_day)}.",
                               f"The Banco Central publishes it on {day(n.imacec_day)}.")
    elif stage == "early":
        nm, tot = pair("early")
        reading = t(f"Con el último Imacec, los días hábiles y la EEE, la estimación temprana del sitio para el Imacec de "
                    f"{month} es {nm} en 12 meses en el no minero y {tot} en el total. ",
                    f"With the last IMACEC, business days and the EEE, the site's early estimate for the IMACEC of "
                    f"{month} is {nm} over 12 months for non-mining and {tot} in total. ")
        reading += survey_text
        if n.ine_day is not None:
            reading += " " + t(f"La estimación con los índices sectoriales del INE llega el {day(n.ine_day)}.",
                               f"The estimate with INE's sector indices comes on {day(n.ine_day)}.")
        if n.imacec_day is not None:
            reading += " " + t(f"El Banco Central publica el Imacec el {day(n.imacec_day)}.",
                               f"The Banco Central publishes the IMACEC on {day(n.imacec_day)}.")
    else:
        reading = t(f"El Imacec de {month} se publica"
                    + (f" el {day(n.imacec_day)}." if n.imacec_day is not None else " el próximo mes.")
                    + " La estimación del sitio llega con la EEE que pregunta por ese mes.",
                    f"The IMACEC for {month} comes out"
                    + (f" on {day(n.imacec_day)}." if n.imacec_day is not None else " next month.")
                    + " The site's estimate comes with the EEE that asks about that month.")
    r = n.records
    if r[("total", "ine")]["n"]:
        since = f.period(r[("total", "ine")]["first"], "MONTHLY")

        def mae(target, who):
            return f.num(r[(target, who)]["mae"], 2)

        reading += " " + t(
            f"Desde {since}, fuera de la muestra, la estimación con el INE se equivocó en promedio por "
            f"{mae('nonmining', 'ine')} puntos en el no minero y {mae('total', 'ine')} en el total, la temprana por "
            f"{mae('nonmining', 'early')} y {mae('total', 'early')}, y la EEE por {mae('nonmining', 'eee')} y "
            f"{mae('total', 'eee')}.",
            f"Since {since}, out of sample, the estimate with INE's indices missed by {mae('nonmining', 'ine')} points on "
            f"average for non-mining and {mae('total', 'ine')} in total, the early one by {mae('nonmining', 'early')} and "
            f"{mae('total', 'early')}, and the EEE by {mae('nonmining', 'eee')} and {mae('total', 'eee')}.")

    views = []
    for target, cid, name in (("nonmining", "chart-imacec-nowcast-nm", t("Imacec no minero", "Non-mining IMACEC")),
                              ("total", "chart-imacec-nowcast", t("Imacec total", "Total IMACEC"))):
        h = n.history
        views.append(chart(f, cid, t(f"{name}, variación en 12 meses, %", f"{name}, 12-month change, %"),
                           [(t("Efectivo", "Actual"), h[target], 1),
                            (t("Estimación con el INE", "Estimate with INE's indices"), h[f"{target}_ine"], 2, "points"),
                            (t("Mediana de la EEE", "EEE median"), h[f"{target}_eee"].dropna(), 3, "points")]
                           + ([(t(f"Estimación temprana, {month}", f"Early estimate, {month}"),
                                pd.Series({n.month: est[(target, "early")]}), 4, "points")]
                              if stage == "early" else []),
                           since=TEST_START, signed=True, rows=24))
    switch = Switch(views, [t("No minero", "Non-mining"), t("Total", "Total")])

    def p_value(p):
        if not _ok(p):
            return "–"
        return f.num(p, 3) if p >= 0.001 else ("< 0,001" if f.es else "< 0.001")

    tests = t("Prueba de Diebold y Mariano de igual error cuadrático que la EEE, valor p, con el INE: "
              f"no minero {p_value(n.tests[('nonmining', 'ine')][1])}, total {p_value(n.tests[('total', 'ine')][1])}. "
              f"Temprana: no minero {p_value(n.tests[('nonmining', 'early')][1])}, total "
              f"{p_value(n.tests[('total', 'early')][1])}.",
              "Diebold-Mariano test of squared errors equal to the EEE's, p-value, with INE's indices: non-mining "
              f"{p_value(n.tests[('nonmining', 'ine')][1])}, total {p_value(n.tests[('total', 'ine')][1])}. Early: "
              f"non-mining {p_value(n.tests[('nonmining', 'early')][1])}, total {p_value(n.tests[('total', 'early')][1])}.")
    footnote = t(
        "Estimación del sitio: la variación en 12 meses del Imacec se explica con la del Imacec no minero del mes "
        "anterior, la diferencia de días hábiles con el mismo mes del año anterior y la mediana de la EEE (estimación "
        "temprana) y, cuando salen, con los índices de producción minera, manufacturera y de electricidad, gas y agua "
        "y el de comercio minorista del INE, ponderados por el peso de cada sector en el PIB nominal del año anterior. "
        "Cada mes se estima solo con los meses anteriores, sin marzo de 2020 a diciembre de 2021, con los datos "
        "revisados de hoy. " + tests + " Ver Métodos.",
        "The site's estimate: the IMACEC's 12-month change is explained by the non-mining IMACEC's in the month before, "
        "the difference in business days from the same month a year earlier and the EEE median (early estimate) and, "
        "once they are out, by INE's mining, manufacturing and electricity, gas and water production indices and its "
        "retail trade index, weighted by each sector's share of nominal GDP in the year before. Each month is estimated "
        "with earlier months only, without March 2020 to December 2021, on today's revised data. " + tests
        + " See Methods.")
    panel = Panel(t("Próximo Imacec", "Next IMACEC"), reading, [switch], footnote)

    def rows(stat):
        names = ((t("Con los índices del INE", "With INE's indices"), "ine"), (t("Temprana", "Early"), "early"),
                 (t("Mediana de la EEE", "EEE median"), "eee"),
                 (t("Último dato publicado", "Last published reading"), "last"))
        return [[name] + [f.num(r[(target, who)][stat], 2) for target in TARGETS] for name, who in names]

    head = [t("Estimación", "Estimate"), t("No minero", "Non-mining"), t("Total", "Total")]
    first, last_, count = r[("total", "ine")]["first"], r[("total", "ine")]["last"], r[("total", "ine")]["n"]
    span = t(f"De {f.period(first, 'MONTHLY')} a {f.period(last_, 'MONTHLY')}, {count} meses.",
             f"From {f.period(first, 'MONTHLY')} to {f.period(last_, 'MONTHLY')}, {count} months.") if count else ""
    grids = [
        (t("Error absoluto medio fuera de la muestra, puntos", "Out-of-sample mean absolute error, points"), head,
         rows("mae"), t("Último dato publicado: suponer que la variación en 12 meses se repite. ",
                        "Last published reading: assuming the 12-month change repeats. ") + span),
        (t("Raíz del error cuadrático medio fuera de la muestra, puntos",
           "Out-of-sample root mean squared error, points"), head, rows("rmse"),
         t("Pesa más los errores grandes. La prueba de Diebold y Mariano compara estos errores al cuadrado.",
           "Weighs large errors more. The Diebold-Mariano test compares these errors squared.")),
    ]
    return panel, grids
