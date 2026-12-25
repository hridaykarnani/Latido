"""Mercados, Tono del Consejo: the tone of the Banco Central's monetary policy statements and minutes, meeting by meeting
since 2015 (data/bcch/rpm.csv, read by scripts/pull_rpm.py and scored by chilelatido.rpm).

The score counts direction words (aumento, baja, mayor, menor...) beside a subject (inflation, activity, the TPM,
slack), after Apel and Blix Grimaldi (2012): (hawkish - dovish) / (hawkish + dovish), from -1 to +1. A statement's
decision sentence and vote are left out, and so are a minutes' attendance list and votes. The statement's tone splits
into themes (inflation, activity, slack, policy) that add up to it, a stacked view of the chart.

How the tone lines up with the decisions (`record`), shown beside the chart as the method's support: its correlation
with the change in the TPM at the same meeting and at the next one, and how often its sign matched the direction of
the next move, against a plain rule that repeats the direction of the last move. The minutes come out about two weeks
after their meeting, before the next one. Each statement's rate is checked against the BDE's TPM in the week after the
meeting (`checked`): a statement whose rate does not match is left out.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from chilelatido.site.charts import Switch, chart
from chilelatido.site.data import Data
from chilelatido.site.fmt import DASH, F, _ok
from chilelatido.site.home import Panel
from chilelatido.site.sections import Grid, Section

TABLE_ROWS = 8
RECENT = 4  # meetings the latest tone is compared with
GAP_DAYS = 80  # regular meetings are four to eight weeks apart: a longer gap means statements that could not be read
THEMES = [  # (column, slot, Spanish, English)
    ("tone_inflation", 1, "Inflación", "Inflation"),
    ("tone_activity", 2, "Actividad", "Activity"),
    ("tone_slack", 3, "Holguras", "Slack"),
    ("tone_policy", 4, "Política monetaria", "Monetary policy"),
]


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
class Record:
    """How one tone lines up with the decisions."""

    meetings: int  # meetings with this tone
    same: float  # correlation with the change at the same meeting
    next: float  # with the change at the next meeting
    moves: int  # next meetings that moved the rate
    matched: int  # of those, how many the tone's sign got right
    up_avg: float  # average next change (bp) when the tone was hawkish
    down_avg: float  # and when it was dovish

    @property
    def share(self) -> float:
        return self.matched / self.moves * 100 if self.moves else float("nan")


def record(frame: pd.DataFrame, column: str = "tone") -> Record | None:
    if column not in frame:
        return None
    tone = pd.to_numeric(frame[column], errors="coerce")
    change = frame["change_bp"].astype(float)
    nxt = change.shift(-1)
    have = tone.notna()
    if have.sum() < 8:
        return None
    moved = have & nxt.notna() & (nxt != 0)
    matched = int(((tone[moved] > 0) == (nxt[moved] > 0)).sum())
    both = have & nxt.notna()
    return Record(int(have.sum()), float(tone[have].corr(change[have])), float(tone[both].corr(nxt[both])),
                  int(moved.sum()), matched, float(nxt[both & (tone > 0)].mean()), float(nxt[both & (tone < 0)].mean()))


def persistence(frame: pd.DataFrame, column: str = "tone") -> tuple[int, int]:
    """(right, moves): the plain rule that the next move repeats the direction of the last one, on the same moves the
    tone is judged on."""
    tone = pd.to_numeric(frame[column], errors="coerce") if column in frame else pd.Series(dtype=float)
    change = frame["change_bp"].astype(float)
    nxt = change.shift(-1)
    last = change.replace(0.0, float("nan")).ffill()
    moved = tone.notna() & nxt.notna() & (nxt != 0) & last.notna()
    return int(((last[moved] > 0) == (nxt[moved] > 0)).sum()), int(moved.sum())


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


def gap_text(f: F, frame: pd.DataFrame, lang: str) -> str:
    """' Entre el 4 dic 2019 y el 1 sept 2020 no hay comunicados que se puedan leer.' for each gap between statements."""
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


def signed(f: F, value) -> str:
    return f.num(float(value), 2, signed=True) if _ok(value) else DASH


def support_grid(f: F, frame: pd.DataFrame) -> Grid | None:
    """The method's support, briefly: how each tone lines up with the decisions."""
    t = f.t
    st, mi = record(frame, "tone"), record(frame, "minutes_tone")
    if st is None:
        return None
    right, moves = persistence(frame, "tone")

    def both(get, fmt):
        return [fmt(get(st)), fmt(get(mi)) if mi is not None else DASH]

    def share(r: Record) -> str:
        return t(f"{f.pct(r.share, 0)} ({r.matched} de {r.moves})", f"{f.pct(r.share, 0)} ({r.matched} of {r.moves})")

    def bp(value: float) -> str:
        return (f"{f.num(value, 0, signed=True)} {t('pb', 'bp')}" if _ok(value) else DASH)

    rows = [
        [t("Correlación con el cambio de la TPM en la misma reunión", "Correlation with the TPM change at the same meeting"),
         *both(lambda r: r.same, lambda v: f.num(v, 2))],
        [t("Correlación con el cambio en la reunión siguiente", "Correlation with the change at the next meeting"),
         *both(lambda r: r.next, lambda v: f.num(v, 2))],
        [t("Signo correcto en las reuniones siguientes que movieron la tasa",
           "Right sign at the next meetings that moved the rate"), share(st), share(mi) if mi is not None else DASH],
        [t("Cambio medio en la reunión siguiente, tono restrictivo", "Average change at the next meeting, hawkish tone"),
         *both(lambda r: r.up_avg, bp)],
        [t("Cambio medio en la reunión siguiente, tono expansivo", "Average change at the next meeting, dovish tone"),
         *both(lambda r: r.down_avg, bp)],
    ]
    note = t(
        f"Desde {f.period(frame.index[0], 'MONTHLY')}, {st.meetings} comunicados y "
        f"{mi.meetings if mi is not None else 0} minutas. Como referencia, repetir la dirección del último cambio acierta "
        f"en {right} de {moves} reuniones siguientes que movieron la tasa: los ciclos de la TPM duran varias reuniones, y "
        "el tono suma sobre todo en los cambios de dirección. Las minutas se publican unas dos semanas después de su "
        "reunión, antes de la siguiente.",
        f"Since {f.period(frame.index[0], 'MONTHLY')}, {st.meetings} statements and {mi.meetings if mi is not None else 0} "
        f"minutes. For reference, repeating the direction of the last move is right at {right} of {moves} next meetings "
        "that moved the rate: TPM cycles last several meetings, and the tone adds most at turns. Minutes come out about "
        "two weeks after their meeting, before the next one.")
    return Grid(t("El tono frente a las decisiones", "The tone against the decisions"),
                [t("Medida", "Measure"), t("Comunicados", "Statements"), t("Minutas", "Minutes")], rows, note)


def tone_section(d: Data, f: F) -> Section | None:
    t = f.t
    frame = checked(d)
    if frame is None or len(frame) < 8:
        return None
    start = frame.index[0].strftime("%Y-%m-01")
    tone = frame["tone"].astype(float)
    lines = [(t("Comunicado", "Statement"), tone, 1, "bars")]
    if "minutes_tone" in frame and pd.to_numeric(frame["minutes_tone"], errors="coerce").notna().sum() >= 8:
        lines.append((t("Minuta", "Minutes"), pd.to_numeric(frame["minutes_tone"], errors="coerce").dropna(), 2))
    views = [chart(f, "chart-rpm-tone", t("Tono de cada reunión, de −1 (expansivo) a +1 (restrictivo)",
                                          "Tone of each meeting, from −1 (dovish) to +1 (hawkish)"),
                   lines, since=start, start=start, unit="", decimals=2, signed=True, xfmt="day", frequency="DAILY",
                   refs=[{"name": "", "value": 0}], view_years=12)]
    labels = [t("Tono", "Tone")]
    if all(col in frame for col, *_ in THEMES):
        parts = [(t(es, en), frame[col].astype(float), slot, "stack") for col, slot, es, en in THEMES]
        parts.append((t("Tono del comunicado", "Statement's tone"), tone, 1, "total"))
        views.append(chart(f, "chart-rpm-themes", t("Tono del comunicado por tema, aporte de cada tema",
                                                    "Statement's tone by theme, each theme's part"),
                           parts, since=start, start=start, unit="", decimals=2, signed=True, xfmt="day",
                           frequency="DAILY", view_years=12))
        labels.append(t("Por tema", "By theme"))
    last = frame.iloc[-1]
    when = frame.index[-1]
    before = tone.iloc[-RECENT - 1:-1]
    avg = float(before.mean()) if len(before) else float("nan")
    minutes_now = pd.to_numeric(pd.Series([last.get("minutes_tone")]), errors="coerce").iloc[0]
    themes = {col: float(last[col]) for col, *_ in THEMES if col in frame and _ok(last[col])}
    lead = max(themes, key=lambda c: abs(themes[c])) if themes else None
    lead_es = next((es.lower() for col, _, es, _ in THEMES if col == lead), "")
    lead_en = next((en.lower() for col, _, _, en in THEMES if col == lead), "")
    reading = t(
        f"El comunicado del {f.day(when)} tuvo un tono de {signed(f, last['tone'])}, con {int(last['hawkish'])} "
        f"{'palabra' if int(last['hawkish']) == 1 else 'palabras'} en sentido restrictivo y {int(last['dovish'])} en "
        f"sentido expansivo"
        + (f", frente a un promedio de {signed(f, avg)} en las {len(before)} reuniones anteriores" if _ok(avg) else "")
        + "."
        + (f" El tema que más pesó fue {lead_es} ({signed(f, themes[lead])})." if lead else "")
        + (f" Su minuta tuvo un tono de {signed(f, minutes_now)}." if _ok(minutes_now) else ""),
        f"The statement of {f.day(when)} had a tone of {signed(f, last['tone'])}, with {int(last['hawkish'])} hawkish "
        f"{'word' if int(last['hawkish']) == 1 else 'words'} and {int(last['dovish'])} dovish ones"
        + (f", against an average of {signed(f, avg)} over the previous {len(before)} meetings" if _ok(avg) else "")
        + "."
        + (f" The theme that weighed most was {lead_en} ({signed(f, themes[lead])})." if lead else "")
        + (f" Its minutes had a tone of {signed(f, minutes_now)}." if _ok(minutes_now) else ""))
    note = t(
        "Se cuentan las palabras de subida (aumento, alza, mayor, subir) y de bajada (disminución, baja, menor) con un tema "
        "a no más de cuatro palabras en la misma oración: inflación, actividad, salarios, crédito o la TPM, donde un alza es "
        "restrictiva, y holguras, desempleo o el impulso monetario, donde un alza es expansiva. Restrictiva y expansiva "
        "cuentan junto a política monetaria. Tono = (restrictivas − expansivas) / (restrictivas + expansivas). En el "
        "comunicado no se cuenta la frase de la decisión ni la votación, y en la minuta solo la discusión del Consejo y "
        "el análisis de las opciones. Por tema, cada barra es el saldo de palabras de ese tema sobre el total, y las "
        "barras suman el tono. Adaptado de Apel y Blix Grimaldi (2012, Riksbank). Comunicados y minutas de la página de "
        "documentación del Banco Central." + gap_text(f, frame, "es") + " La tasa de cada comunicado se compara con la "
        "TPM de la BDE.",
        "Counts words for a rise (aumento, alza, mayor, subir) or a fall (disminución, baja, menor) within four words of a "
        "subject in the same sentence: inflation, activity, wages, credit or the TPM, where a rise is hawkish, and slack, "
        "unemployment or the monetary impulse, where a rise is dovish. Restrictive and expansionary count next to "
        "monetary policy. Tone = (hawkish − dovish) / (hawkish + dovish). The statement's decision sentence and vote are "
        "not counted, and in the minutes only the Consejo's discussion and its analysis of the options. By theme, each "
        "bar is that theme's net words over the total, and the bars add up to the tone. Adapted from Apel and Blix "
        "Grimaldi (2012, Riksbank). Statements and minutes from the Banco Central's documentation page."
        + gap_text(f, frame, "en") + " Each statement's rate is checked against the BDE's TPM.")
    rows = []
    for meeting, row in frame.iloc[::-1].head(TABLE_ROWS).iterrows():
        rows.append([f.day(meeting), decision_text(f, row["action"], int(row["change_bp"]), float(row["level"])),
                     vote_text(f, row), signed(f, row["tone"]),
                     signed(f, row["minutes_tone"]) if "minutes_tone" in frame else DASH])
    meetings = Grid(t("Últimas reuniones", "Latest meetings"),
                    [t("Reunión", "Meeting"), t("Decisión", "Decision"), t("Votación", "Vote"),
                     t("Tono del comunicado", "Statement's tone"), t("Tono de la minuta", "Minutes' tone")], rows,
                    wide=True)
    grids = [g for g in (support_grid(f, frame), meetings) if g is not None]
    return Section("tono", t("Tono del Consejo", "The Consejo's tone"), t(
        "Qué tan restrictivo o expansivo es el lenguaje de los comunicados y las minutas de cada reunión de política "
        "monetaria, medido con un diccionario de palabras.",
        "How hawkish or dovish the language of each monetary policy meeting's statement and minutes is, measured with a "
        "dictionary of words."),
        [Panel(t("Comunicados y minutas", "Statements and minutes"), reading, [Switch(views, labels, 0)], note)],
        grids=grids)
