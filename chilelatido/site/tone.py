"""Mercados, Tono del Consejo: the tone of the Banco Central's monetary policy statements, meeting by meeting
(data/bcch/rpm.csv, read by scripts/pull_rpm.py and scored by chilelatido.rpm), beside the policy rate.

The score counts the statement's words for a direction (aumento, baja, mayor, menor...) beside a subject (inflation,
activity, the TPM, slack), after Apel and Blix Grimaldi (2012): (hawkish - dovish) / (hawkish + dovish), from -1 to
+1. The decision's own sentence and the vote are left out. How the score lines up with the decisions (`agreement`): its
correlation with the change in the TPM at the same meeting and at the next one, and how often its sign matched the
next move. Each statement's rate is checked against the BDE's TPM in the week after the meeting (`checked`): a
statement whose rate does not match is left out.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from chilelatido.site.charts import chart
from chilelatido.site.data import Data
from chilelatido.site.fmt import DASH, F, _ok
from chilelatido.site.home import Panel
from chilelatido.site.sections import Grid, Section

START = "2019-12-01"
TABLE_ROWS = 8
RECENT = 4  # meetings the latest tone is compared with


def checked(d: Data) -> pd.DataFrame | None:
    """The statements whose rate matches the TPM the BDE gives in the week after the meeting."""
    frame, tpm = d.rpm(), d("tpm")
    if frame is None or tpm is None:
        return None
    tpm = tpm.dropna()
    keep = []
    for when, row in frame.iterrows():
        after = tpm[(tpm.index > when) & (tpm.index <= when + pd.Timedelta(days=7))]
        keep.append(bool(len(after)) and _ok(row["level"]) and abs(float(after.iloc[0]) - float(row["level"])) < 1e-6)
    out = frame[keep]
    return out if not out.empty else None


@dataclass
class Agreement:
    same: float  # correlation of the tone with the change at the same meeting
    next: float  # with the change at the next meeting
    moves: int  # next meetings that moved the rate
    matched: float  # % of those whose direction the tone's sign matched


def agreement(frame: pd.DataFrame) -> Agreement | None:
    if len(frame) < 8:
        return None
    nxt = frame["change_bp"].shift(-1)
    moved = frame.assign(next_bp=nxt).dropna(subset=["next_bp"])
    moved = moved[moved["next_bp"] != 0]
    matched = float(((moved["tone"] > 0) == (moved["next_bp"] > 0)).mean() * 100) if len(moved) else float("nan")
    return Agreement(float(frame["tone"].corr(frame["change_bp"])), float(frame["tone"].corr(nxt)), len(moved), matched)


def decision_text(f: F, action: str, change: int, level: float) -> str:
    rate = f.pct(level, 2)
    if action == "hold":
        return f.t(f"Mantuvo en {rate}", f"Held at {rate}")
    size = f"{abs(change)} pb" if f.lang.code == "es" else f"{abs(change)} bp"
    if action == "hike":
        return f.t(f"Subió {size} a {rate}", f"Raised {size} to {rate}")
    return f.t(f"Bajó {size} a {rate}", f"Cut {size} to {rate}")


def vote_text(f: F, row) -> str:
    unanimous = str(row["unanimous"]).strip().lower()
    if unanimous == "yes":
        return f.t("Unánime", "Unanimous")
    if unanimous != "no":
        return DASH
    dissent = row["dissent_bp"]
    if not _ok(dissent):
        return f.t("Dividida", "Split")
    dissent = int(dissent)
    if dissent == 0:
        return f.t("Dividida, un voto por mantener", "Split, a vote to hold")
    size = abs(dissent)
    if dissent > 0:
        return f.t(f"Dividida, un voto por subir {size} pb", f"Split, a vote to raise {size} bp")
    return f.t(f"Dividida, un voto por bajar {size} pb", f"Split, a vote to cut {size} bp")


def tone_section(d: Data, f: F) -> Section | None:
    t = f.t
    frame = checked(d)
    if frame is None or len(frame) < 8:
        return None
    frame = frame[frame.index >= pd.Timestamp(START)]
    tone = frame["tone"].astype(float)
    tpm = d("tpm")
    charts = [chart(f, "chart-rpm-tone", t("Tono de cada comunicado, de −1 (expansivo) a +1 (restrictivo)",
                                           "Tone of each statement, from −1 (dovish) to +1 (hawkish)"),
                    [(t("Tono", "Tone"), tone, 1, "bars")], since=START, start=START, unit="", decimals=2, signed=True,
                    xfmt="day", frequency="DAILY", refs=[{"name": "", "value": 0}], view_years=8)]
    if tpm is not None:
        charts.append(chart(f, "chart-rpm-tpm", t("TPM, %", "Policy rate, %"), [(t("TPM", "Policy rate (TPM)"), tpm, 1, "step")],
                            since=START, start=START, xfmt="day", frequency="DAILY", decimals=2, view_years=8))
    last = frame.iloc[-1]
    when = frame.index[-1]
    before = tone.iloc[-RECENT - 1:-1]
    avg = float(before.mean()) if len(before) else float("nan")
    vote = vote_text(f, last)
    reading = t(
        f"En la reunión del {f.day(when)}, el Consejo {lower(decision_text(f, last['action'], int(last['change_bp']), float(last['level'])))}"
        f" ({lower(vote)}). El tono del comunicado fue {f.num(float(last['tone']), 2, signed=True)}, con "
        f"{int(last['hawkish'])} {'palabra' if int(last['hawkish']) == 1 else 'palabras'} en sentido restrictivo y "
        f"{int(last['dovish'])} en sentido expansivo"
        + (f", frente a un promedio de {f.num(avg, 2, signed=True)} en las {len(before)} reuniones anteriores." if _ok(avg)
           else "."),
        f"At the meeting of {f.day(when)}, the Consejo {lower(decision_text(f, last['action'], int(last['change_bp']), float(last['level'])))}"
        f" ({lower(vote)}). The statement's tone was {f.num(float(last['tone']), 2, signed=True)}, with "
        f"{int(last['hawkish'])} hawkish {'word' if int(last['hawkish']) == 1 else 'words'} and {int(last['dovish'])} "
        f"dovish ones"
        + (f", against an average of {f.num(avg, 2, signed=True)} over the previous {len(before)} meetings." if _ok(avg)
           else "."))
    fit = agreement(frame)
    record_es = record_en = ""
    if fit is not None:
        record_es = (f" Desde {f.period(frame.index[0], 'MONTHLY')}, la correlación entre el tono y el cambio de la TPM en la "
                     f"reunión siguiente es {f.num(fit.next, 2)} (en la misma reunión, {f.num(fit.same, 2)}), y en las "
                     f"{fit.moves} reuniones siguientes que movieron la tasa el signo del tono coincidió con la dirección "
                     f"del cambio el {f.pct(fit.matched, 0)} de las veces.")
        record_en = (f" Since {f.period(frame.index[0], 'MONTHLY')}, the correlation between the tone and the change in the "
                     f"TPM at the next meeting is {f.num(fit.next, 2)} (at the same meeting, {f.num(fit.same, 2)}), and at "
                     f"the {fit.moves} next meetings that moved the rate the tone's sign matched the direction of the move "
                     f"{f.pct(fit.matched, 0)} of the time.")
    note = t(
        "Cuenta las palabras de subida (aumento, alza, mayor) y de bajada (disminución, baja, menor) junto a un tema a no más de cuatro "
        "palabras en la misma oración: inflación, actividad, salarios, crédito o la TPM (un alza es restrictiva) y holguras, "
        "desempleo o el impulso monetario (un alza es expansiva). También cuentan restrictiva y expansiva junto a política "
        "monetaria, y desinflación. Tono = (restrictivas − expansivas) / (restrictivas + expansivas). No se cuenta la frase "
        "de la decisión ni la votación. Adaptado de Apel y Blix Grimaldi (2012, Riksbank). Comunicados de las reuniones "
        "ordinarias, de su página en el sitio del Banco Central o de su PDF, desde diciembre de 2019." + gap_text(f, frame, "es")
        + " La tasa de cada comunicado se compara con la TPM de la BDE." + record_es,
        "Counts words for a rise (aumento, alza, mayor) or a fall (disminución, baja, menor) within four words of a subject in the "
        "same sentence: inflation, activity, wages, credit or the TPM (a rise is hawkish) and slack, unemployment or the "
        "monetary impulse (a rise is dovish). Restrictive and expansionary next to monetary policy, and disinflation, count "
        "too. Tone = (hawkish − dovish) / (hawkish + dovish). The decision's sentence and the vote are not counted. Adapted "
        "from Apel and Blix Grimaldi (2012, Riksbank). Statements of the regular meetings, from their page on the Banco "
        "Central's site or their PDF, since December 2019." + gap_text(f, frame, "en") + " Each statement's rate is "
        "checked against the BDE's TPM." + record_en)
    rows = []
    for meeting, row in frame.iloc[::-1].head(TABLE_ROWS).iterrows():
        rows.append([f.day(meeting), decision_text(f, row["action"], int(row["change_bp"]), float(row["level"])),
                     vote_text(f, row), f.num(float(row["tone"]), 2, signed=True),
                     f"{int(row['hawkish'])} / {int(row['dovish'])}"])
    grid = Grid(t("Últimas reuniones", "Latest meetings"),
                [t("Reunión", "Meeting"), t("Decisión", "Decision"), t("Votación", "Vote"), t("Tono", "Tone"),
                 t("Palabras restrictivas / expansivas", "Hawkish / dovish words")], rows)
    return Section("tono", t("Tono del Consejo", "The Consejo's tone"), t(
        "Qué tan restrictivo o expansivo es el lenguaje de cada comunicado de política monetaria, medido con un "
        "diccionario de palabras.",
        "How hawkish or dovish the language of each monetary policy statement is, measured with a dictionary of words."),
        [Panel(t("Comunicados de política monetaria", "Monetary policy statements"), reading, charts, note)], grids=[grid])


GAP_DAYS = 80  # regular meetings are six to eight weeks apart: a longer gap means statements that could not be read


def gap_text(f: F, frame: pd.DataFrame, lang: str) -> str:
    """' No hay comunicado legible entre el 4 dic 2019 y el 1 sept 2020.' for each gap between statements."""
    dates = list(frame.index)
    spans = [(a, b) for a, b in zip(dates, dates[1:]) if (b - a).days > GAP_DAYS]
    if not spans:
        return ""
    if lang == "es":
        bits = [f"el {f.day(a)} y el {f.day(b)}" for a, b in spans]
        joined = ", entre ".join(bits[:-1]) + " y entre " + bits[-1] if len(bits) > 1 else bits[0]
        return f" Entre {joined} no hay comunicados que se puedan leer."
    bits = [f"{f.day(a)} and {f.day(b)}" for a, b in spans]
    joined = ", between ".join(bits[:-1]) + " and between " + bits[-1] if len(bits) > 1 else bits[0]
    return f" Between {joined} there are no statements that can be read."


def lower(text: str) -> str:
    return text[:1].lower() + text[1:] if text else text
