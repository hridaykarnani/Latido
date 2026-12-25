"""Mercados, Encuestas: what the Banco Central's surveys expect, in one table, after Econvitals' "What Forecasters
Expect". The economists' survey (EEE) is monthly and dated by survey month; the financial traders' survey (EOF) runs
twice a month and is dated by the day of each round (CLAUDE.md rule 9). Each row gives the latest median, the round
before and, where there is one, today's figure to read it against."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from chilelatido.site.data import Data
from chilelatido.site.fmt import F, _ok


@dataclass(frozen=True)
class Question:
    key: str
    es: str
    en: str
    survey: str  # "EEE" or "EOF"
    unit: str  # "%" or "pesos"
    now: str = ""  # registry key of today's figure, if any


def gdp_questions(d: Data) -> list[Question]:
    """The years the latest EEE still asks about (the current year and the next two), then long-run growth."""
    out, latest = [], None
    years = {}
    for year in range(2020, 2040):
        s = d(f"eee_gdp_{year}")
        if s is not None and not s.dropna().empty:
            years[year] = s.dropna().index[-1]
    if years:
        latest = max(years.values())
    for year, when in sorted(years.items()):
        if when == latest:
            out.append(Question(f"eee_gdp_{year}", f"PIB {year}", f"GDP {year}", "EEE", "%"))
    out.append(Question("eee_gdp_lr", "PIB, largo plazo", "GDP, long run", "EEE", "%"))
    return out


OTHER_QUESTIONS = [
    Question("eee_infl_11m", "Inflación a 11 meses", "Inflation, 11 months ahead", "EEE", "%",
             "cpi_yoy"),
    Question("eee_infl_23m", "Inflación a 23 meses", "Inflation, 23 months ahead", "EEE", "%"),
    Question("eof_infl_12m", "Inflación, próximos 12 meses", "Inflation, next 12 months", "EOF", "%", "cpi_yoy"),
    Question("eof_infl_13_24m", "Inflación, de 13 a 24 meses", "Inflation, 13 to 24 months", "EOF", "%"),
    Question("eee_tpm_next", "TPM, próxima reunión", "Policy rate, next meeting", "EEE", "%", "tpm"),
    Question("eof_tpm", "TPM, próxima reunión", "Policy rate, next meeting", "EOF", "%", "tpm"),
    Question("eee_tpm_11m", "TPM a 11 meses", "Policy rate, 11 months", "EEE", "%", "tpm"),
    Question("eof_tpm_12m", "TPM a 12 meses", "Policy rate, 12 months", "EOF", "%", "tpm"),
    Question("eee_tpm_23m", "TPM a 23 meses", "Policy rate, 23 months", "EEE", "%", "tpm"),
    Question("eof_tpm_24m", "TPM a 24 meses", "Policy rate, 24 months", "EOF", "%", "tpm"),
    Question("eee_tpm_lr", "TPM, largo plazo", "Policy rate, long run", "EEE", "%", "tpm"),
    Question("eee_fx_11m", "Dólar a 11 meses", "Dollar, 11 months", "EEE", "pesos", "usd_observed"),
    Question("eee_fx_23m", "Dólar a 23 meses", "Dollar, 23 months", "EEE", "pesos", "usd_observed"),
    Question("eof_fx_28d", "Dólar a 28 días", "Dollar, 28 days", "EOF", "pesos", "usd_observed"),
]


def _value(f: F, q: Question, v: float) -> str:
    if not _ok(v):
        return "–"
    return f.num(v, 0) if q.unit == "pesos" else f.pct(v, 2 if q.key.startswith(("eee_tpm", "eof_tpm")) else 1)


def _when(f: F, q: Question, when: pd.Timestamp) -> str:
    return f.day(when) if q.survey == "EOF" else f.period(when, "MONTHLY")


NEXT_MEETING = ("eee_tpm_next", "eof_tpm")  # the surveys' question about the policy rate at the next meeting


def meeting_days(d: Data) -> list[pd.Timestamp]:
    """Policy meetings: those with a statement (data/bcch/rpm.csv) and the coming ones in the release calendar."""
    days: set[pd.Timestamp] = set()
    frame = d.rpm()
    if frame is not None:
        days.update(pd.DatetimeIndex(frame.index).normalize())
    cal = d.calendar
    if cal is not None and not cal.empty and "release" in cal:
        rows = cal[cal["release"].astype(str).str.contains("Reunión de Política Monetaria", case=False, regex=False)]
        days.update(pd.to_datetime(rows["date"], errors="coerce").dropna())
    return sorted(days)


def meeting_after(d: Data, when: pd.Timestamp) -> pd.Timestamp | None:
    """The first policy meeting on or after a survey's date: the meeting its question about the next one is about. The
    EEE is dated by its month, and its round comes out before that month's meeting."""
    for day in meeting_days(d):
        if day >= pd.Timestamp(when).normalize():
            return day
    return None


def _label(d: Data, f: F, q: Question, when: pd.Timestamp) -> str:
    """The question as asked. For the next meeting, the meeting it is about, so a median read after that meeting (and
    before the next round) is not taken for the following one."""
    if q.key in NEXT_MEETING:
        meeting = meeting_after(d, when)
        if meeting is not None:
            return f.t(f"TPM en la reunión del {f.day(meeting)}", f"Policy rate at the {f.day(meeting)} meeting")
    return f.t(q.es, q.en)


def survey_rows(d: Data, f: F) -> list[list[str]]:
    rows = []
    for q in gdp_questions(d) + OTHER_QUESTIONS:
        s = d(q.key)
        if s is None or s.dropna().empty:
            continue
        s = s.dropna()
        when, value = s.index[-1], float(s.iloc[-1])
        before = float(s.iloc[-2]) if len(s) > 1 else float("nan")
        now = float("nan")
        if q.now:
            today = d(q.now)
            if today is not None and not today.dropna().empty:
                now = float(today.dropna().iloc[-1])
        rows.append([_label(d, f, q, when), _value(f, q, value), f"{q.survey}, {_when(f, q, when)}", _value(f, q, before),
                     _value(f, q, now) if q.now else ""])
    return rows


def latest(d: Data, key: str) -> tuple[pd.Timestamp | None, float]:
    s = d(key)
    if s is None or s.dropna().empty:
        return None, float("nan")
    s = s.dropna()
    return s.index[-1], float(s.iloc[-1])


def surveys_section(d: Data, f: F):
    from chilelatido.site.sections import Grid, Section

    t = f.t
    rows = survey_rows(d, f)
    if len(rows) < 5:
        return None
    when, tpm11 = latest(d, "eee_tpm_11m")
    _, tpm23 = latest(d, "eee_tpm_23m")
    _, fx11 = latest(d, "eee_fx_11m")
    _, infl23 = latest(d, "eee_infl_23m")
    next_year = (when.year + 1) if when is not None else None
    _, gdp_next = latest(d, f"eee_gdp_{next_year}") if next_year else (None, float("nan"))
    if when is None:
        return None
    month = f.period(when, "MONTHLY")
    parts_es = [f"la TPM en {f.pct(tpm11, 2)} dentro de 11 meses y en {f.pct(tpm23, 2)} dentro de 23"]
    parts_en = [f"the policy rate at {f.pct(tpm11, 2)} in 11 months and {f.pct(tpm23, 2)} in 23"]
    if _ok(infl23):
        parts_es.append(f"una inflación de {f.pct(infl23)} a dos años")
        parts_en.append(f"inflation of {f.pct(infl23)} two years out")
    if _ok(fx11):
        parts_es.append(f"el dólar en {f.num(fx11, 0)} pesos dentro de 11 meses")
        parts_en.append(f"the dollar at {f.num(fx11, 0)} pesos in 11 months")
    if _ok(gdp_next):
        parts_es.append(f"un crecimiento del PIB de {f.pct(gdp_next)} en {next_year}")
        parts_en.append(f"GDP growth of {f.pct(gdp_next)} in {next_year}")
    intro = t(
        f"En la encuesta de {month}, la mediana de los economistas espera " + ", ".join(parts_es[:-1]) + " y "
        + parts_es[-1] + ".",
        f"In the {month} survey, the economists' median expects " + ", ".join(parts_en[:-1]) + " and " + parts_en[-1] + ".")
    grid = Grid(
        t("Qué esperan, mediana de cada encuesta", "What they expect, each survey's median"),
        [t("Pregunta", "Question"), t("Mediana", "Median"), t("Encuesta", "Survey"), t("Anterior", "Previous"),
         t("Hoy", "Today")],
        rows,
        t("EEE: Encuesta de Expectativas Económicas del Banco Central, mensual, a economistas. Fechada por el mes de la "
          "encuesta. EOF: Encuesta de Operadores Financieros, dos rondas al mes. Fechada por el día de cada ronda. PIB e "
          "inflación: variación en 12 meses. Dólar: pesos por dólar. La pregunta por la próxima reunión se refiere a la primera "
          "reunión después de la encuesta, que la fila nombra. Anterior: la ronda previa de la misma encuesta. Hoy: la "
          "TPM vigente, el dólar observado y la inflación en 12 meses del INE, para comparar.",
          "EEE: the Banco Central's monthly survey of economists, dated by survey month. EOF: the survey of financial "
          "traders, two rounds a month, dated by the day of each round. GDP and inflation: 12-month changes. Dollar: pesos "
          "per dollar. The question about the next meeting refers to the first meeting after the survey, which the row names. "
          "Previous: the same survey's round before. Today: the policy rate in force, the observed dollar and INE's 12-month "
          "inflation, for comparison."),
    )
    return Section("encuestas", t("Encuestas", "Surveys"), intro, [], grids=[grid])
