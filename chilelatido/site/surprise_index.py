"""Mercados, Sorpresas: how inflation, activity and the Consejo's decisions compared with what the Banco Central's
surveys expected.

- Data surprises (`chilelatido.surprises`): the CPI's monthly change against the last traders' survey (EOF) of the
  month, and the IMACEC's 12-month change against the economists' survey (EEE) that asks about it. Each surprise is
  divided by the standard deviation of that series' surprises without March 2020 to December 2021, capped at ±CAP,
  and the index is their exponentially weighted average with a half-life of HALF_LIFE months, as the market's
  economic surprise indices do with many more releases. Chile's surveys cover only these two, so each index rests on
  one series. The IMACEC's actual figures are today's, revisions included.
- Policy surprises: each meeting's decision (data/bcch/rpm.csv) against the median of the last EOF taken in the
  MAX_DAYS before it (`eof_tpm`, "Próxima RPM"), in basis points. As support, the 90-day swap's change from the
  meeting day to the next trading day (decisions come out after the market closes).

measures/surprise_index rebuilds the latest values independently.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from chilelatido.site.charts import chart
from chilelatido.site.data import Data
from chilelatido.site.fmt import DASH, F, _ok
from chilelatido.site.home import Panel, cpi_surprise_table, imacec_surprise_table
from chilelatido.site.sections import Grid, Section, moved

HALF_LIFE = 3  # months
MIN_MONTHS = 6  # an index starts once its series has this many surprises
CAP = 3.0  # standard deviations
COVID = (pd.Timestamp("2020-03-01"), pd.Timestamp("2021-12-01"))
SHOW_FROM = "2010-01-01"  # the chart opens where the CPI surprises start
HISTORY_FROM = "2000-01-01"  # the IMACEC's reach back to 2000 behind the range bar
MAX_DAYS = 21  # a meeting counts when an EOF was taken in the three weeks before it
GAP_DAYS = 80  # a longer stretch between listed meetings means the list misses some
SWAP = "spc_90d"
SWAP_DAYS = 5  # the swap's last value on or before the meeting and its first after, each within this many days
NEAR, CLEAR = 0.2, 0.6  # wording of the indices, in standard deviations: in line, somewhat above or below, above or below


def standardized(surprise: pd.Series) -> pd.Series:
    """Each surprise over the standard deviation of the series' surprises outside COVID, capped at ±CAP."""
    s = surprise.dropna().sort_index()
    calm = s[(s.index < COVID[0]) | (s.index > COVID[1])]
    return (s / calm.std()).clip(-CAP, CAP)


def decayed(z: pd.Series) -> pd.Series:
    return z.ewm(halflife=HALF_LIFE, min_periods=MIN_MONTHS).mean()


@dataclass
class Policy:
    frame: pd.DataFrame  # by meeting: level, expected, survey, surprise_bp
    skipped: list = field(default_factory=list)  # meetings with no EOF in the MAX_DAYS before
    gaps: list = field(default_factory=list)  # (last listed meeting, next listed meeting) more than GAP_DAYS apart


@dataclass
class Surprises:
    frame: pd.DataFrame  # by month: z_cpi, z_imacec and the indices cpi, imacec
    cpi: pd.DataFrame  # chilelatido.surprises tables
    imacec: pd.DataFrame
    policy: Policy | None


def policy_surprises(d: Data) -> Policy | None:
    meetings, survey = d.rpm(), d("eof_tpm")
    if meetings is None or survey is None or meetings.empty:
        return None
    survey = survey.dropna().sort_index()
    meetings = meetings.sort_index()
    rows, skipped = [], []
    for day, meeting in meetings.iterrows():
        if not _ok(float(meeting["level"])):
            continue
        before = survey[(survey.index < day) & (survey.index >= day - pd.Timedelta(days=MAX_DAYS))]
        if before.empty:
            skipped.append(day)
            continue
        rows.append({"date": day, "level": float(meeting["level"]), "expected": float(before.iloc[-1]),
                     "survey": before.index[-1]})
    if not rows:
        return None
    frame = pd.DataFrame(rows).set_index("date")
    frame["surprise_bp"] = ((frame["level"] - frame["expected"]) * 100).round(1)
    dates = list(meetings.index)
    gaps = [(a, b) for a, b in zip(dates, dates[1:]) if (b - a).days > GAP_DAYS]
    return Policy(frame, skipped, gaps)


def surprises(d: Data) -> Surprises | None:
    if "_surprises" not in d._cache:
        cpi, imacec = cpi_surprise_table(d), imacec_surprise_table(d)
        if cpi is None or imacec is None or cpi.empty or imacec.empty:
            d._cache["_surprises"] = None
        else:
            z_cpi, z_imacec = standardized(cpi["surprise"]), standardized(imacec["surprise"])
            frame = pd.DataFrame({"z_cpi": z_cpi, "z_imacec": z_imacec, "cpi": decayed(z_cpi),
                                  "imacec": decayed(z_imacec)})
            d._cache["_surprises"] = Surprises(frame, cpi, imacec, policy_surprises(d))
    return d._cache["_surprises"]


def swap_reaction(d: Data, policy: pd.DataFrame) -> dict | None:
    """The 90-day swap's change from the meeting day to the next trading day, in bp: its average size after meetings
    that differed from the EOF and after the rest, and its correlation with the surprise."""
    swap = d(SWAP)
    if swap is None:
        return None
    swap = swap.dropna().sort_index()
    moves = {}
    for day in policy.index:
        before, after = swap[swap.index <= day], swap[swap.index > day]
        if before.empty or after.empty:
            continue
        if (day - before.index[-1]).days > SWAP_DAYS or (after.index[0] - day).days > SWAP_DAYS:
            continue
        moves[day] = (float(after.iloc[0]) - float(before.iloc[-1])) * 100
    if len(moves) < 20:
        return None
    move = pd.Series(moves)
    surprise = policy["surprise_bp"].reindex(move.index)
    hit = surprise != 0
    if hit.sum() < 3 or (~hit).sum() < 3:
        return None
    return {"meetings": len(move), "hits": int(hit.sum()), "after_hit": float(move[hit].abs().mean()),
            "after_rest": float(move[~hit].abs().mean()), "corr": float(np.corrcoef(surprise, move)[0, 1])}


def since_text(f: F, series: pd.Series, frequency: str = "MONTHLY") -> str:
    """' Es el más alto desde mar 2023.' when the latest value is the highest (or lowest) in more than a year."""
    s = series.dropna()
    if len(s) < 13:
        return ""
    when, value = s.index[-1], float(s.iloc[-1])
    earlier = s.iloc[:-1]
    high = value >= 0
    beyond = earlier[earlier >= value] if high else earlier[earlier <= value]
    if len(beyond):
        last = beyond.index[-1]
        if (when - last).days < 365:
            return ""
        word = f.t("el más alto" if high else "el más bajo", "the highest" if high else "the lowest")
        return f.t(f" El índice es {word} desde {f.period(last, frequency)}.",
                   f" The index is {word} since {f.period(last, frequency)}.")
    word = f.t("el más alto" if high else "el más bajo", "the highest" if high else "the lowest")
    return f.t(f" El índice es {word} desde que hay datos ({f.period(s.index[0], frequency)}).",
               f" The index is {word} on record (since {f.period(s.index[0], frequency)}).")


def leaning(f: F, value: float, who_es: str, who_en: str) -> str:
    """'han quedado algo sobre lo que esperaban los operadores' and the like, by the index's size."""
    if abs(value) < NEAR:
        return f.t(f"han quedado en línea con lo que esperaban {who_es}", f"have come in line with what {who_en} expected")
    side_es, side_en = ("sobre", "above") if value > 0 else ("bajo", "below")
    if abs(value) < CLEAR:
        side_es, side_en = f"algo {side_es}", f"somewhat {side_en}"
    return f.t(f"han quedado {side_es} lo que esperaban {who_es}", f"have come in {side_en} what {who_en} expected")


def data_reading(f: F, s: Surprises) -> str:
    cpi, imacec = s.frame["cpi"].dropna(), s.frame["imacec"].dropna()
    c_when, c_val = cpi.index[-1], float(cpi.iloc[-1])
    i_when, i_val = imacec.index[-1], float(imacec.iloc[-1])
    c_row, i_row = s.cpi.loc[c_when], s.imacec.loc[i_when]
    eee_month = i_when + pd.DateOffset(months=1)
    c_moved, i_moved = moved(f, float(c_row["actual"])), moved(f, float(i_row["actual"]))
    return f.t(
        f"Con el IPC de {f.period(c_when, 'MONTHLY')}, el índice de sorpresas de inflación está en "
        f"{f.num(c_val, 2, signed=True)}: los últimos IPC {leaning(f, c_val, 'los operadores', 'traders')}."
        f"{since_text(f, cpi)} En {f.period(c_when, 'MONTHLY')} el IPC {c_moved}, frente a "
        f"{f.pct(float(c_row['expected']), signed=True)} en la EOF del {f.day(c_row['survey'])}. Con el Imacec de "
        f"{f.period(i_when, 'MONTHLY')}, el índice de actividad está en {f.num(i_val, 2, signed=True)}: los últimos "
        f"Imacec {leaning(f, i_val, 'los economistas', 'economists')}.{since_text(f, imacec)} En "
        f"{f.period(i_when, 'MONTHLY')} el Imacec {i_moved} en 12 meses, frente a "
        f"{f.pct(float(i_row['expected']), signed=True)} en la EEE de {f.period(eee_month, 'MONTHLY')}.",
        f"With the CPI for {f.period(c_when, 'MONTHLY')}, the inflation surprise index stands at "
        f"{f.num(c_val, 2, signed=True)}: recent CPI figures {leaning(f, c_val, 'los operadores', 'traders')}."
        f"{since_text(f, cpi)} In {f.period(c_when, 'MONTHLY')} the CPI {c_moved}, against "
        f"{f.pct(float(c_row['expected']), signed=True)} in the EOF of {f.day(c_row['survey'])}. With the IMACEC for "
        f"{f.period(i_when, 'MONTHLY')}, the activity index stands at {f.num(i_val, 2, signed=True)}: recent IMACEC "
        f"figures {leaning(f, i_val, 'los economistas', 'economists')}.{since_text(f, imacec)} In "
        f"{f.period(i_when, 'MONTHLY')} the IMACEC {i_moved} on a year earlier, against "
        f"{f.pct(float(i_row['expected']), signed=True)} in the {f.period(eee_month, 'MONTHLY')} EEE.")


def bp_text(f: F, value: float) -> str:
    """'+25 pb', '+12,5 pb' (a median between two moves), '−50 pb'."""
    decimals = 0 if float(value).is_integer() else 1
    return f.num(value, decimals, signed=True) + f.t(" pb", " bp")


def policy_reading(f: F, policy: Policy) -> str:
    frame = policy.frame
    day, last = frame.index[-1], frame.iloc[-1]
    if last["surprise_bp"] == 0:
        now_es = (f"En la reunión del {f.day(day)}, la TPM quedó en {f.pct(last['level'], 2)}, lo que esperaba la mediana "
                  f"de la EOF del {f.day(last['survey'])}.")
        now_en = (f"At the meeting of {f.day(day)}, the TPM was set at {f.pct(last['level'], 2)}, what the median of the "
                  f"EOF of {f.day(last['survey'])} expected.")
    else:
        size = f.num(abs(last["surprise_bp"]), 0 if float(last["surprise_bp"]).is_integer() else 1)
        side_es, side_en = ("sobre", "above") if last["surprise_bp"] > 0 else ("bajo", "below")
        now_es = (f"En la reunión del {f.day(day)}, la TPM quedó en {f.pct(last['level'], 2)}, {size} pb {side_es} la "
                  f"mediana de la EOF del {f.day(last['survey'])} ({f.pct(last['expected'], 2)}).")
        now_en = (f"At the meeting of {f.day(day)}, the TPM was set at {f.pct(last['level'], 2)}, {size} bp {side_en} the "
                  f"median of the EOF of {f.day(last['survey'])} ({f.pct(last['expected'], 2)}).")
    hits = frame[frame["surprise_bp"] != 0]
    before = hits[hits.index < day]
    prev_es = prev_en = ""
    if len(before):
        p_day, p_val = before.index[-1], float(before["surprise_bp"].iloc[-1])
        prev_es = f" La vez anterior en que la decisión difirió de la EOF fue el {f.day(p_day)} ({bp_text(f, p_val)})."
        prev_en = f" The last time before that a decision differed from the EOF was {f.day(p_day)} ({bp_text(f, p_val)})."
    up, down = int((hits["surprise_bp"] > 0).sum()), int((hits["surprise_bp"] < 0).sum())
    first = frame.index[0]
    return f.t(
        now_es + prev_es + f" De las {len(frame)} reuniones desde {f.period(first, 'MONTHLY')} con una EOF en las tres "
        f"semanas previas, la decisión difirió de su mediana en {len(hits)}: {up} con una TPM más alta que la esperada y "
        f"{down} con una más baja.",
        now_en + prev_en + f" Of the {len(frame)} meetings since {f.period(first, 'MONTHLY')} with an EOF in the three "
        f"weeks before, the decision differed from its median at {len(hits)}: {up} with a higher rate than expected and "
        f"{down} with a lower one.")


def policy_note(f: F, d: Data, policy: Policy) -> str:
    t = f.t
    note_es = ("Positivo: una TPM más alta que la mediana de la EOF. La EOF pregunta por la TPM de la próxima reunión, y "
               "cuenta la última tomada en las tres semanas previas.")
    note_en = ("Positive: a higher rate than the EOF's median. The EOF asks about the rate to be set at the next meeting, "
               "and the last one taken in the three weeks before counts.")
    reaction = swap_reaction(d, policy.frame)
    if reaction is not None:
        note_es += (f" El día hábil siguiente a las {reaction['hits']} reuniones que difirieron de la EOF, la tasa swap "
                    f"a 90 días cambió en promedio {f.num(reaction['after_hit'], 0)} pb, en una u otra dirección, frente "
                    f"a {f.num(reaction['after_rest'], 0)} pb tras las demás (correlación entre la sorpresa y ese cambio: "
                    f"{f.num(reaction['corr'], 2)}).")
        note_en += (f" On the trading day after the {reaction['hits']} meetings that differed from the EOF, the 90-day "
                    f"swap rate moved {f.num(reaction['after_hit'], 0)} bp on average, one way or the other, against "
                    f"{f.num(reaction['after_rest'], 0)} bp after the rest (correlation between the surprise and that "
                    f"move: {f.num(reaction['corr'], 2)}).")
    left_es, left_en = [], []
    for start, end in policy.gaps:
        left_es.append(f"las reuniones entre el {f.day(start)} y el {f.day(end)}, que la página de documentos del Banco "
                       "Central no lista")
        left_en.append(f"the meetings between {f.day(start)} and {f.day(end)}, which the Banco Central's documents page "
                       "does not list")
    if policy.skipped:
        days_es = " y del ".join(f.day(x) for x in policy.skipped)
        days_en = " and ".join(f.day(x) for x in policy.skipped)
        one = len(policy.skipped) == 1
        left_es.append(f"{'la' if one else 'las'} del {days_es}, sin una EOF en las tres semanas previas" if left_es else
                       f"{'la reunión' if one else 'las reuniones'} del {days_es}, sin una EOF en las tres semanas previas")
        left_en.append(f"{'the meeting' if one else 'the meetings'} of {days_en}, with no EOF in the three weeks before")
    if left_es:
        note_es += " Quedan fuera " + ", y ".join(left_es) + "."
        note_en += " Left out: " + ", and ".join(left_en) + "."
    return t(note_es, note_en)


def policy_grid(f: F, policy: Policy) -> Grid:
    t = f.t
    hits = policy.frame[policy.frame["surprise_bp"] != 0]
    body = [[f.day(day), f.pct(row["level"], 2), f.pct(row["expected"], 2), bp_text(f, row["surprise_bp"])]
            for day, row in hits.iloc[::-1].iterrows()]
    odd = hits[hits["surprise_bp"] % 25 != 0]
    note = ""
    if len(odd):
        o_day, o_row = odd.index[-1], odd.iloc[-1]
        note = t(f"La mediana puede quedar entre dos movimientos, como el {f.day(o_day)} ({f.pct(o_row['expected'], 2)}).",
                 f"The median can fall between two moves, as it did on {f.day(o_day)} ({f.pct(o_row['expected'], 2)}).")
    return Grid(t("Reuniones en que la decisión difirió de la EOF", "Meetings where the decision differed from the EOF"),
                [t("Reunión", "Meeting"), t("TPM decidida", "Rate set"), t("Mediana EOF", "EOF median"),
                 t("Sorpresa", "Surprise")], body, note)


def surprises_section(d: Data, f: F) -> Section | None:
    t = f.t
    s = surprises(d)
    if s is None:
        return None
    lines = chart(f, "chart-surprise-index", t("Índices de sorpresas, desviaciones estándar (positivo: sobre lo esperado)",
                                               "Surprise indices, standard deviations (positive: above expectations)"),
                  [(t("Inflación: IPC frente a la EOF", "Inflation: CPI against the EOF"), s.frame["cpi"], 2),
                   (t("Actividad: Imacec frente a la EEE", "Activity: IMACEC against the EEE"), s.frame["imacec"], 1)],
                  since=SHOW_FROM, start=HISTORY_FROM, unit="", decimals=2, signed=True,
                  refs=[{"name": "", "value": 0}])
    panels = [Panel(
        t("Datos frente a las encuestas", "Data against the surveys"), data_reading(f, s), [lines],
        t(f"Cada sorpresa es la cifra publicada menos la mediana de la encuesta del Banco Central: la variación mensual "
          f"del IPC del INE frente a la última EOF del mes, y la variación en 12 meses del Imacec frente a la EEE del mes "
          f"siguiente. Se divide por la desviación estándar de las sorpresas de esa serie sin marzo de 2020 a diciembre "
          f"de 2021, con un tope de {f.num(CAP, 0)}. El índice las promedia con pesos que se reducen a la mitad cada "
          f"{HALF_LIFE} meses. Las encuestas solo preguntan por el IPC y el Imacec, así que cada índice descansa en una "
          "serie. El Imacec usa las cifras de hoy, con sus revisiones, no las primeras publicadas.",
          f"Each surprise is the published figure less the median of the Banco Central's survey: INE's monthly CPI change "
          f"against the month's last EOF, and the IMACEC's 12-month change against the next month's EEE. It is divided by "
          f"the standard deviation of that series' surprises without March 2020 to December 2021, capped at "
          f"{f.num(CAP, 0)}. The index averages them with weights that halve every {HALF_LIFE} months. The surveys only "
          "ask about the CPI and the IMACEC, so each index rests on one series. The IMACEC uses today's figures, "
          "revisions included, not the first ones published."))]
    grids = []
    policy = s.policy
    if policy is not None and not policy.frame.empty:
        first = policy.frame.index[0].strftime("%Y-%m-%d")
        bars = chart(f, "chart-policy-surprise", t("TPM decidida menos la mediana de la EOF previa, pb",
                                                   "Policy rate set less the median of the EOF before it, bp"),
                     [(t("Sorpresa", "Surprise"), policy.frame["surprise_bp"], 1, "bars")], since=first, start=first,
                     unit=t(" pb", " bp"), decimals=0, signed=True, xfmt="day", frequency="DAILY",
                     fmt=lambda x: bp_text(f, x))
        panels.append(Panel(t("Decisiones frente a la EOF", "Decisions against the EOF"), policy_reading(f, policy),
                            [bars], policy_note(f, d, policy)))
        grids.append(policy_grid(f, policy))
    return Section("sorpresas", t("Sorpresas", "Surprises"), t(
        "Cómo se han comparado la inflación, la actividad y las decisiones de TPM con lo que esperaban las encuestas del "
        "Banco Central.",
        "How inflation, activity and policy rate decisions have compared with what the Banco Central's surveys "
        "expected."), panels, grids=grids)


def surprise_measures(d: Data) -> dict:
    """The latest values, for the replication check (measures/surprise_index)."""
    s = surprises(d)
    if s is None:
        return {}
    out = {}
    for name in ("cpi", "imacec"):
        series = s.frame[name].dropna()
        out[f"surprise_index_{name}"] = {"date": series.index[-1].strftime("%Y-%m-%d"), "value": float(series.iloc[-1])}
    if s.policy is not None and not s.policy.frame.empty:
        frame = s.policy.frame
        day = frame.index[-1].strftime("%Y-%m-%d")
        out["surprise_policy_last_bp"] = {"date": day, "value": float(frame["surprise_bp"].iloc[-1])}
        out["surprise_policy_count"] = {"date": day, "value": float((frame["surprise_bp"] != 0).sum())}
        out["surprise_policy_sum_bp"] = {"date": day, "value": float(frame["surprise_bp"].sum())}
    return out
