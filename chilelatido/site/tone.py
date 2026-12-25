"""Mercados, Tono del Consejo: the tone of the Banco Central's monetary policy statements and minutes, meeting by meeting
since 2015 (data/bcch/rpm.csv, read by scripts/pull_rpm.py and scored by chilelatido.rpm).

The score counts direction words (aumento, baja, mayor, menor...) beside a subject (inflation, activity, the TPM,
slack), after Apel and Blix Grimaldi (2012): (hawkish - dovish) / (hawkish + dovish), from -1 to +1. A statement's
decision sentence and vote are left out, and so are a minutes' attendance list and votes. The statement's tone splits
into themes (inflation, activity, slack, policy) that add up to it, a stacked view of the chart.

How the tone lines up with the decisions (`record`), shown beside the chart as the method's support: its correlation
with the change in the TPM at the same meeting and at the next one, and how often its sign matched the direction of
the next move, against a plain rule that repeats the direction of the last move. The minutes come out after their
meeting and before the next one. The reading quotes a few of the phrases the latest statement was scored on
(`examples`, from data/bcch/rpm_phrases.csv). Each statement's rate is checked against the BDE's TPM in the week after the
meeting (`checked`): a statement whose rate does not match is left out.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from chilelatido.rpm import options_lean
from chilelatido.site.charts import Switch, chart
from chilelatido.site.data import Data
from chilelatido.site.fmt import DASH, F, _ok
from chilelatido.site.home import Panel
from chilelatido.site.sections import Grid, Section

TABLE_ROWS = 8
OPEN_YEARS = 5  # the charts open on the last five years, about forty meetings: the range bar reaches back to 2015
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


def parse_options(value) -> list[int] | None:
    """'0 +25 +50' (rpm.csv's options) as [0, 25, 50]; None when the minutes are not out or say nothing."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return [int(x) for x in value.split()]
    except ValueError:
        return None


def with_lean(frame: pd.DataFrame) -> pd.DataFrame:
    """The meetings with an options_lean column: +1 when the options the minutes weighed lean to a higher rate, -1 to a
    lower one, 0 when they lean neither way, NaN without minutes."""
    out = frame.copy()
    opts = out["options"].apply(parse_options) if "options" in out else pd.Series(None, index=out.index, dtype=object)
    out["options_lean"] = [float(options_lean(o)) if o is not None else float("nan") for o in opts]
    return out


@dataclass
class Lean:
    """How the options' lean lines up with the next decision. A meeting whose options lean neither way makes no call,
    and counts as a miss among the moves."""

    meetings: int
    next: float
    moves: int
    matched: int
    silent: int  # moves after a meeting whose options leaned neither way
    up_avg: float
    down_avg: float

    @property
    def share(self) -> float:
        return self.matched / self.moves * 100 if self.moves else float("nan")


def lean_record(frame: pd.DataFrame) -> Lean | None:
    lean = frame["options_lean"] if "options_lean" in frame else with_lean(frame)["options_lean"]
    nxt = frame["change_bp"].astype(float).shift(-1)
    have = lean.notna()
    if have.sum() < 8:
        return None
    moved = have & nxt.notna() & (nxt != 0)
    calls = moved & (lean != 0)
    both = have & nxt.notna()
    return Lean(int(have.sum()), float(lean[both].corr(nxt[both])), int(moved.sum()),
                int(((lean[calls] > 0) == (nxt[calls] > 0)).sum()), int((moved & (lean == 0)).sum()),
                float(nxt[both & (lean > 0)].mean()), float(nxt[both & (lean < 0)].mean()))


def after_holds(frame: pd.DataFrame) -> list[tuple[str, int, int, int, int]]:
    """For the meetings that held the rate, by what else their minutes weighed (a rise, a cut, nothing else): how many,
    and how often the next decision raised, held or cut."""
    nxt = frame["change_bp"].astype(float).shift(-1)
    out = []
    for kind in ("up", "down", "none"):
        n = up = hold = down = 0
        for (when, row), after in zip(frame.iterrows(), nxt):
            opts = parse_options(row.get("options"))
            if opts is None or int(row["change_bp"]) != 0 or pd.isna(after):
                continue
            others = [o for o in opts if o != 0]
            if (kind == "up" and any(o > 0 for o in others)) or (kind == "down" and any(o < 0 for o in others)) \
                    or (kind == "none" and not others):
                n += 1
                up, hold, down = up + (after > 0), hold + (after == 0), down + (after < 0)
        out.append((kind, n, up, hold, down))
    return out


def options_text(f: F, options: list[int] | None) -> str:
    """'Mantener o subir 25 o 50 pb' / 'Hold or raise 25 or 50 bp', 'Bajar 75 o 100 pb', 'Mantener'."""
    if not options:
        return DASH
    es = f.lang.code == "es"
    unit = "pb" if es else "bp"
    joiner = " o " if es else " or "

    def sizes(values: list[int]) -> str:
        text = [f.num(v, 0) for v in sorted(values)]
        return (", ".join(text[:-1]) + joiner + text[-1] if len(text) > 1 else text[0]) + f" {unit}"

    parts = []
    if 0 in options:
        parts.append("mantener" if es else "hold")
    downs = [-o for o in options if o < 0]
    ups = [o for o in options if o > 0]
    if downs:
        parts.append(("bajar " if es else "cut ") + sizes(downs))
    if ups:
        parts.append(("subir " if es else "raise ") + sizes(ups))
    text = joiner.join(parts)
    return text[0].upper() + text[1:]


def sign(v: float) -> float:
    return float("nan") if pd.isna(v) or v == 0 else (1.0 if v > 0 else -1.0)


def last_moves(frame: pd.DataFrame, tpm: pd.Series | None = None, *, including: bool = True) -> pd.Series:
    """The sign of the last change in the TPM up to each meeting, its own decision included or not. From the BDE's daily
    TPM when given, so the first meetings have one too and a meeting missing from the data does not hide a move (a
    change shows the day after its meeting), else from the meetings alone."""
    change = frame["change_bp"].astype(float)
    if tpm is None or tpm.dropna().empty:
        moves = change.replace(0.0, float("nan"))
        last = moves.ffill() if including else moves.ffill().shift(1)
        return last.apply(sign)
    steps = tpm.dropna().sort_index().diff()
    steps = steps[steps.fillna(0) != 0]
    reach = pd.Timedelta(days=7) if including else pd.Timedelta(0)
    out = []
    for when in frame.index:
        before = steps[steps.index <= when + reach]
        out.append(float("nan") if before.empty else sign(before.iloc[-1]))
    return pd.Series(out, index=frame.index)


def persistence(frame: pd.DataFrame, column: str = "tone", tpm: pd.Series | None = None) -> tuple[int, int]:
    """(right, moves): the plain rule that the next move repeats the direction of the last one, on the same moves the
    tone is judged on."""
    tone = pd.to_numeric(frame[column], errors="coerce") if column in frame else pd.Series(dtype=float)
    nxt = frame["change_bp"].astype(float).shift(-1)
    last = last_moves(frame, tpm)
    moved = tone.notna() & nxt.notna() & (nxt != 0) & last.notna()
    return int(((last[moved] > 0) == (nxt[moved] > 0)).sum()), int(moved.sum())


def turns(frame: pd.DataFrame, column: str = "tone", tpm: pd.Series | None = None) -> tuple[int, int, list]:
    """(right, turns, dates): at each change of direction (a move whose sign differs from the last move before it), whether
    the tone of the meeting before already pointed that way. The plain rule of repeating the last move misses them all."""
    tone = pd.to_numeric(frame[column], errors="coerce") if column in frame else pd.Series(dtype=float)
    change = frame["change_bp"].astype(float)
    before = last_moves(frame, tpm, including=False)  # the last move before this meeting's decision
    # The meeting before, when the data have it (a gap of more than GAP_DAYS means meetings are missing).
    gap = pd.Series(frame.index, index=frame.index).diff().dt.days
    prior = tone.shift(1).where(gap <= GAP_DAYS)
    turn = (change != 0) & before.notna() & (change.apply(sign) != before) & prior.notna()
    right = ((prior[turn] > 0) == (change[turn] > 0)) & (prior[turn] != 0)
    return int(right.sum()), int(turn.sum()), list(frame.index[turn])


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


EXAMPLES = 2  # phrases quoted for each sign
EXAMPLE_WORDS = 8  # the longest phrase quoted


def examples(phrases: pd.DataFrame | None, when: pd.Timestamp, source: str = "statement") -> tuple[list, list]:
    """(hawkish, dovish): up to EXAMPLES phrases of each sign from one document, in the order of the text, short ones
    within one clause (no comma) first, no repeats."""
    out: dict[int, list[str]] = {1: [], -1: []}
    if phrases is None:
        return [], []
    rows = phrases[(phrases["date"] == when) & (phrases["source"] == source)]
    candidates = [(str(r.phrase).strip().rstrip(",.:"), int(r.sign)) for r in rows.itertuples(index=False)
                  if isinstance(r.phrase, str) and ";" not in r.phrase and len(r.phrase.split()) <= EXAMPLE_WORDS]
    for clean_only in (True, False):
        for phrase, sign in candidates:
            if sign not in out or len(out[sign]) >= EXAMPLES or (clean_only and "," in phrase):
                continue
            if phrase.lower() not in (q.lower() for q in out[sign]):
                out[sign].append(phrase)
    return out[1], out[-1]


def quote(f: F, phrase: str) -> str:
    """«la inflación ha aumentado» in Spanish, “la inflación ha aumentado” in English, the sentence's capital dropped."""
    if len(phrase) > 1 and phrase[0].isupper() and phrase[1].islower():
        phrase = phrase[0].lower() + phrase[1:]
    return f"«{phrase}»" if f.lang.code == "es" else f"“{phrase}”"


def quotes(f: F, items: list[str]) -> str:
    marked = [quote(f, p) for p in items]
    joiner = " y " if f.lang.code == "es" else " and "
    return joiner.join([", ".join(marked[:-1]), marked[-1]]) if len(marked) > 1 else marked[0]


def support_grid(f: F, frame: pd.DataFrame, tpm: pd.Series | None = None) -> Grid | None:
    """The method's support, briefly: how each tone, and the options the minutes weighed, line up with the decisions."""
    t = f.t
    st, mi = record(frame, "tone"), record(frame, "minutes_tone")
    if st is None:
        return None
    leaned = with_lean(frame)
    op = lean_record(leaned)
    right, moves = persistence(frame, "tone", tpm)
    st_turns, n_turns, _ = turns(frame, "tone", tpm)
    mi_turns, _, _ = turns(frame, "minutes_tone", tpm) if mi is not None else (0, 0, [])
    op_turns, _, _ = turns(leaned, "options_lean", tpm) if op is not None else (0, 0, [])

    def three(get, fmt, options=None):
        return [fmt(get(st)), fmt(get(mi)) if mi is not None else DASH,
                (fmt(options(op)) if options and op is not None else DASH)]

    def share(r) -> str:  # the count alone: a fourth column has to fit on a phone
        return t(f"{r.matched} de {r.moves}", f"{r.matched} of {r.moves}")

    def bp(value: float) -> str:
        return (f"{f.num(value, 0, signed=True)} {t('pb', 'bp')}" if _ok(value) else DASH)

    def of(k: int) -> str:
        return t(f"{k} de {n_turns}", f"{k} of {n_turns}")

    rows = [
        [t("Correlación con el cambio de la TPM en la misma reunión", "Correlation with the TPM change at the same meeting"),
         *three(lambda r: r.same, lambda v: f.num(v, 2))],
        [t("Correlación con el cambio en la reunión siguiente", "Correlation with the change at the next meeting"),
         *three(lambda r: r.next, lambda v: f.num(v, 2), lambda r: r.next)],
        [t("Signo correcto en las reuniones siguientes que movieron la tasa",
           "Right sign at the next meetings that moved the rate"), share(st), share(mi) if mi is not None else DASH,
         share(op) if op is not None else DASH],
        [t("Cambio medio en la reunión siguiente, señal restrictiva", "Average change at the next meeting, hawkish signal"),
         *three(lambda r: r.up_avg, bp, lambda r: r.up_avg)],
        [t("Cambio medio en la reunión siguiente, señal expansiva", "Average change at the next meeting, dovish signal"),
         *three(lambda r: r.down_avg, bp, lambda r: r.down_avg)],
        [t("Cambios de dirección anticipados por la reunión anterior", "Turns the meeting before pointed to"),
         of(st_turns), of(mi_turns) if mi is not None else DASH, of(op_turns) if op is not None else DASH],
    ]
    note = t(
        f"Desde {f.period(frame.index[0], 'MONTHLY')}, {st.meetings} comunicados y "
        f"{mi.meetings if mi is not None else 0} minutas. Como referencia, repetir la dirección del último cambio acierta "
        f"en {right} de {moves} reuniones siguientes que movieron la tasa, porque los ciclos de la TPM duran varias "
        f"reuniones, pero falla en los {n_turns} cambios de dirección. Un cambio de dirección es un alza tras una baja o "
        "una baja tras un alza. Las minutas se publican después de su reunión y antes de la siguiente. Opciones: las que "
        "la minuta dice que se evaluaron (mantener, subir o bajar y cuánto), con la decisión y el voto disidente, "
        "inclinadas al alza o a la baja según su promedio"
        + (f". En {op.silent} de esas {op.moves} reuniones no se inclinaban a ningún lado." if op is not None and op.silent
           else "."),
        f"Since {f.period(frame.index[0], 'MONTHLY')}, {st.meetings} statements and {mi.meetings if mi is not None else 0} "
        f"minutes. For reference, repeating the direction of the last move is right at {right} of {moves} next meetings "
        f"that moved the rate, because TPM cycles last several meetings, but it misses all {n_turns} turns. A turn is a "
        "rise after a cut or a cut after a rise. Minutes come out after their meeting and before the next one. Options: "
        "those the minutes say were weighed (hold, raise or cut and by how much), with the decision and a dissenting vote, "
        "leaning up or down by their average"
        + (f". At {op.silent} of those {op.moves} meetings they leaned neither way." if op is not None and op.silent
           else "."))
    return Grid(t("El tono frente a las decisiones", "The tone against the decisions"),
                [t("Medida", "Measure"), t("Comunicados", "Statements"), t("Minutas", "Minutes"),
                 t("Opciones", "Options")], rows, note)


def holds_grid(f: F, frame: pd.DataFrame) -> Grid | None:
    """What came after the meetings that held the rate, by what else their minutes weighed."""
    t = f.t
    rows_in = after_holds(frame)
    if not any(n for _, n, *_ in rows_in):
        return None
    labels = {"up": t("Mantener o subir", "Hold or raise"), "down": t("Mantener o bajar", "Hold or cut"),
              "none": t("Solo mantener", "Hold only")}
    rows = [[labels[kind], f.num(n, 0), f.num(up, 0), f.num(hold, 0), f.num(down, 0)] for kind, n, up, hold, down in rows_in
            if n]
    return Grid(t("Después de mantener la tasa", "After holding the rate"),
                [t("Opciones en la minuta", "Options in the minutes"), t("Reuniones", "Meetings"),
                 t("La siguiente subió", "Next raised"), t("Mantuvo", "Held"), t("Bajó", "Cut")], rows,
                t("Reuniones que mantuvieron la TPM desde 2015, según lo que su minuta evaluó además de mantener, y lo que "
                  "decidió la reunión siguiente.",
                  "Meetings since 2015 that held the TPM, by what else their minutes weighed, and what the next meeting "
                  "decided."))


def tone_section(d: Data, f: F) -> Section | None:
    t = f.t
    frame = checked(d)
    if frame is None or len(frame) < 8:
        return None
    start = frame.index[0].strftime("%Y-%m-01")
    opens = (frame.index[-1] - pd.DateOffset(years=OPEN_YEARS)).strftime("%Y-%m-01")
    tone = frame["tone"].astype(float)
    lines = [(t("Comunicado", "Statement"), tone, 1, "bars")]
    if "minutes_tone" in frame and pd.to_numeric(frame["minutes_tone"], errors="coerce").notna().sum() >= 8:
        lines.append((t("Minuta", "Minutes"), pd.to_numeric(frame["minutes_tone"], errors="coerce").dropna(), 2))
    views = [chart(f, "chart-rpm-tone", t("Tono de cada reunión, de −1 (expansivo) a +1 (restrictivo)",
                                          "Tone of each meeting, from −1 (dovish) to +1 (hawkish)"),
                   lines, since=opens, start=start, unit="", decimals=2, signed=True, xfmt="day", frequency="DAILY",
                   refs=[{"name": "", "value": 0}], view_years=OPEN_YEARS)]
    labels = [t("Tono", "Tone")]
    if all(col in frame for col, *_ in THEMES):
        parts = [(t(es, en), frame[col].astype(float), slot, "stack") for col, slot, es, en in THEMES]
        parts.append((t("Tono del comunicado", "Statement's tone"), tone, 1, "total"))
        views.append(chart(f, "chart-rpm-themes", t("Tono del comunicado por tema, aporte de cada tema",
                                                    "Statement's tone by theme, each theme's part"),
                           parts, since=opens, start=start, unit="", decimals=2, signed=True, xfmt="day",
                           frequency="DAILY", view_years=OPEN_YEARS))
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
    hawkish, dovish = examples(d.rpm_phrases(), when)
    latest_options = parse_options(last.get("options"))
    weighed = options_text(f, latest_options) if latest_options else ""
    weighed = weighed[0].lower() + weighed[1:] if weighed else ""
    reading = t(
        f"El comunicado del {f.day(when)} tuvo un tono de {signed(f, last['tone'])}, con {int(last['hawkish'])} "
        f"{'palabra' if int(last['hawkish']) == 1 else 'palabras'} en sentido restrictivo y {int(last['dovish'])} en "
        f"sentido expansivo"
        + (f", frente a un promedio de {signed(f, avg)} en las {len(before)} reuniones anteriores" if _ok(avg) else "")
        + "."
        + (f" El tema que más pesó fue {lead_es} ({signed(f, themes[lead])})." if lead else "")
        + (f" Frases restrictivas: {quotes(f, hawkish)}." if hawkish else "")
        + (f" Expansivas: {quotes(f, dovish)}." if dovish else "")
        + (f" Su minuta tuvo un tono de {signed(f, minutes_now)}" if _ok(minutes_now) else "")
        + (f" y dice que se evaluó {weighed}." if _ok(minutes_now) and weighed else "." if _ok(minutes_now) else ""),
        f"The statement of {f.day(when)} had a tone of {signed(f, last['tone'])}, with {int(last['hawkish'])} hawkish "
        f"{'word' if int(last['hawkish']) == 1 else 'words'} and {int(last['dovish'])} dovish ones"
        + (f", against an average of {signed(f, avg)} over the previous {len(before)} meetings" if _ok(avg) else "")
        + "."
        + (f" The theme that weighed most was {lead_en} ({signed(f, themes[lead])})." if lead else "")
        + (f" Hawkish phrases: {quotes(f, hawkish)}." if hawkish else "")
        + (f" Dovish: {quotes(f, dovish)}." if dovish else "")
        + (f" Its minutes had a tone of {signed(f, minutes_now)}" if _ok(minutes_now) else "")
        + (f" and say the options weighed were to {weighed}." if _ok(minutes_now) and weighed else "."
           if _ok(minutes_now) else ""))
    note = t(
        "Se cuentan las palabras de subida (aumento, alza, mayor, subir) y de bajada (disminución, baja, menor) con un tema "
        "a no más de cuatro palabras en la misma oración: inflación, actividad, salarios, crédito o la TPM, donde un alza es "
        "restrictiva, y holguras, desempleo o el impulso monetario, donde un alza es expansiva. Restrictiva y expansiva "
        "cuentan junto a política monetaria. Una negación antes de la palabra la invierte («no sería necesario aumentar "
        "la TPM») y dos se anulan, «no muestra mayores cambios» no cuenta y «PIB no minero» es un nombre. "
        "Tono = (restrictivas − expansivas) / (restrictivas + expansivas). En el "
        "comunicado no se cuenta la frase de la decisión ni la votación, y en la minuta solo la discusión del Consejo y "
        "el análisis de las opciones. Por tema, cada barra es el saldo de palabras de ese tema sobre el total, y las "
        "barras suman el tono. Adaptado de Apel y Blix Grimaldi (2012, Riksbank). Comunicados y minutas de la página de "
        "documentación del Banco Central." + gap_text(f, frame, "es") + " La tasa de cada comunicado se compara con la "
        "TPM de la BDE.",
        "Counts words for a rise (aumento, alza, mayor, subir) or a fall (disminución, baja, menor) within four words of a "
        "subject in the same sentence: inflation, activity, wages, credit or the TPM, where a rise is hawkish, and slack, "
        "unemployment or the monetary impulse, where a rise is dovish. Restrictive and expansionary count next to "
        "monetary policy. A negation before the word turns it around (“no sería necesario aumentar la TPM”) and two "
        "cancel, “no muestra mayores cambios” does not count and “PIB no minero” is a name. "
        "Tone = (hawkish − dovish) / (hawkish + dovish). The statement's decision sentence and vote are "
        "not counted, and in the minutes only the Consejo's discussion and its analysis of the options. By theme, each "
        "bar is that theme's net words over the total, and the bars add up to the tone. Adapted from Apel and Blix "
        "Grimaldi (2012, Riksbank). Statements and minutes from the Banco Central's documentation page."
        + gap_text(f, frame, "en") + " Each statement's rate is checked against the BDE's TPM.")
    rows = []
    for meeting, row in frame.iloc[::-1].head(TABLE_ROWS).iterrows():
        rows.append([f.day(meeting), decision_text(f, row["action"], int(row["change_bp"]), float(row["level"])),
                     vote_text(f, row), options_text(f, parse_options(row.get("options"))), signed(f, row["tone"]),
                     signed(f, row["minutes_tone"]) if "minutes_tone" in frame else DASH])
    meetings = Grid(t("Últimas reuniones", "Latest meetings"),
                    [t("Reunión", "Meeting"), t("Decisión", "Decision"), t("Votación", "Vote"),
                     t("Opciones en la minuta", "Options in the minutes"), t("Tono del comunicado", "Statement's tone"),
                     t("Tono de la minuta", "Minutes' tone")], rows, wide=True)
    grids = [g for g in (support_grid(f, frame, d("tpm")), holds_grid(f, frame), meetings) if g is not None]
    return Section("tono", t("Tono del Consejo", "The Consejo's tone"), t(
        "Qué tan restrictivo o expansivo es el lenguaje de los comunicados y las minutas de cada reunión de política "
        "monetaria, medido con un diccionario de palabras.",
        "How hawkish or dovish the language of each monetary policy meeting's statement and minutes is, measured with a "
        "dictionary of words."),
        [Panel(t("Comunicados y minutas", "Statements and minutes"), reading, [Switch(views, labels, 0)], note)],
        grids=grids)
