"""Mercados, Reglas de política: the TPM against Taylor-type rules, monthly since September 2016.

A rule prescribes i = TPMN + 1.5 (π − 3) + b × brecha:

- TPMN: the Banco Central's own estimate of the neutral nominal TPM at each date, the midpoint of the range each
  IPoM set (`registry/neutral_rate.csv`, one row per revision with its document): 4.25% from September 2016, 4.0%
  from June 2019, 3.5% from June 2021, 3.75% from December 2022, 4.0% from December 2023 and 4.25% from December
  2025. The rules start with the first of these.
- π: inflation, in two versions: what economists expect 11 months ahead (EEE, the month's survey), and the CPI
  excluding volatile items over 12 months (the BCCh's 2023-basket splice). The target is 3%.
- brecha: the activity gap, 100 × the log of the seasonally adjusted non-mining IMACEC over its Hodrick–Prescott
  trend (λ = 129,600, the monthly value), each month's gap from the filter run on the data up to that month only, as
  an analyst would have computed it then (with today's revised data). The Banco Central does not publish its own
  estimate as a series.
- b = 0.5 is Taylor's (1993) rule, b = 1.0 the version that weighs activity more (Taylor 1999, Yellen's "balanced
  approach").

The survey comes out in the month it is about, the CPI about a week after the month and the IMACEC a month later, so
the gap and core inflation carry their last value for up to CARRY months and the rules reach the survey's month. The
TPM is the rate in force at the end of each month (the latest one for the current month).

measures/policy_rules rebuilds the latest values independently (its own Hodrick–Prescott filter, in numpy).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from chilelatido.site.charts import Switch, chart
from chilelatido.site.data import Data
from chilelatido.site.fmt import DASH, F, _ok
from chilelatido.site.home import Panel
from chilelatido.site.sections import Grid, Section

ROOT = Path(__file__).resolve().parents[2]
NEUTRAL_FILE = ROOT / "registry" / "neutral_rate.csv"
TARGET = 3.0
INFLATION_WEIGHT = 1.5
LAMBDA = 129_600  # Hodrick–Prescott smoothing for monthly data
CARRY = 2  # months the gap and core inflation carry their last value
RULES = (("taylor", 0.5), ("balanced", 1.0))
MEASURES = ("expected", "core")


def read_neutral(path: Path = NEUTRAL_FILE) -> pd.DataFrame | None:
    """The Banco Central's neutral TPM estimates, one row per revision (from, low, high, point, document, url)."""
    if not Path(path).exists():
        return None
    table = pd.read_csv(path, parse_dates=["from"]).sort_values("from")
    return table if not table.empty else None


def neutral_by_month(table: pd.DataFrame, months: pd.DatetimeIndex) -> pd.DataFrame:
    """The estimate in force each month (low, high, point), from the first revision on."""
    frame = table.set_index("from")[["low", "high", "point"]]
    out = frame.reindex(frame.index.union(months)).ffill().reindex(months)
    return out[months >= frame.index[0]]


def hp_trend(y: np.ndarray, lamb: float = LAMBDA) -> np.ndarray:
    """The Hodrick–Prescott trend of y: minimizes the squared gaps plus lamb times the squared second differences."""
    from statsmodels.tsa.filters.hp_filter import hpfilter

    return np.asarray(hpfilter(y, lamb=lamb)[1])


def one_sided_gap(level: pd.Series, start: pd.Timestamp, lamb: float = LAMBDA) -> pd.Series:
    """100 × log(level / HP trend) for each month from ``start``, the filter run on the data up to that month only."""
    ly = 100 * np.log(level.dropna().sort_index())
    out = {}
    for i, when in enumerate(ly.index):
        if when < start:
            continue
        window = ly.iloc[: i + 1].to_numpy()
        out[when] = float(window[-1] - hp_trend(window, lamb)[-1])
    return pd.Series(out, dtype=float)


def monthly(s: pd.Series | None, how: str = "last") -> pd.Series | None:
    if s is None or s.dropna().empty:
        return None
    s = s.dropna().sort_index()
    g = s.groupby(s.index.to_period("M"))
    out = g.last() if how == "last" else g.mean()
    out.index = out.index.to_timestamp()
    return out


def carried(s: pd.Series, months: pd.DatetimeIndex, limit: int = CARRY) -> tuple[pd.Series, pd.Series]:
    """The series on ``months`` with its last value carried up to ``limit`` months past it, and where it was."""
    out = s.reindex(months)
    last = s.dropna().index.max()
    tail = (months > last) & (months <= last + pd.DateOffset(months=limit))
    out[tail] = s.loc[last]
    return out, pd.Series(tail, index=months)


@dataclass
class Rules:
    frame: pd.DataFrame  # by month: tpm, neutral, neutral_low, neutral_high, expected, core, gap, <rule>_<measure>
    latest: pd.Timestamp  # the latest month with every input (some carried)
    carried: dict  # input -> month of its last own value, for inputs carried into the latest month
    tpm_day: pd.Timestamp  # the day the current TPM took effect
    tpm_now: float
    neutral_row: pd.Series  # the revision in force in the latest month


def prescribe(neutral: pd.Series, inflation: pd.Series, gap: pd.Series, b: float) -> pd.Series:
    return neutral + INFLATION_WEIGHT * (inflation - TARGET) + b * gap


def policy_rules(d: Data, neutral_path: Path = NEUTRAL_FILE) -> Rules | None:
    key = f"_rules_{neutral_path}"
    if key not in d._cache:
        d._cache[key] = _policy_rules(d, neutral_path)
    return d._cache[key]


def _policy_rules(d: Data, neutral_path: Path) -> Rules | None:
    table = read_neutral(neutral_path)
    tpm_daily, expected, core = d("tpm"), monthly(d("eee_infl_11m")), monthly(d("cpi_core_sv_yoy"))
    level = d("imacec_nonmining_sa")
    if table is None or tpm_daily is None or expected is None or core is None or level is None:
        return None
    start = table["from"].iloc[0]
    level = level.dropna()
    level.index = level.index.to_period("M").to_timestamp()
    gap = one_sided_gap(level, start)
    latest = expected.index.max()
    months = pd.date_range(start, latest, freq="MS")
    tpm = monthly(tpm_daily)
    frame = neutral_by_month(table, months).rename(columns={"low": "neutral_low", "high": "neutral_high",
                                                            "point": "neutral"})
    frame.insert(0, "tpm", tpm.reindex(months))
    frame["expected"] = expected.reindex(months)
    frame["core"], core_tail = carried(core, months)
    frame["gap"], gap_tail = carried(gap, months)
    for name, b in RULES:
        for measure in MEASURES:
            frame[f"{name}_{measure}"] = prescribe(frame["neutral"], frame[measure], frame["gap"], b)
    frame = frame.dropna(subset=["tpm", "neutral"])
    if frame.empty or latest not in frame.index or frame.loc[latest].isna().any():
        return None
    held = {}
    if bool(core_tail.get(latest, False)):
        held["core"] = core.dropna().index.max()
    if bool(gap_tail.get(latest, False)):
        held["gap"] = gap.dropna().index.max()
    steps = tpm_daily.dropna()
    steps = steps[steps.index <= latest + pd.offsets.MonthEnd(0)]
    changed = steps[steps.diff().fillna(0) != 0]
    day = changed.index[-1] if len(changed) else steps.index[0]
    row = table[table["from"] <= latest].iloc[-1]
    return Rules(frame, latest, held, day, float(steps.iloc[-1]), row)


# ---------------------------------------------------------------- the section


def _pp(f: F, value: float) -> str:
    return f.num(abs(value), 1)


def reading(f: F, r: Rules) -> str:
    row, now = r.frame.loc[r.latest], r.latest
    month = f.period(now, "MONTHLY")
    core_when = r.carried.get("core", now)
    gap_when = r.carried.get("gap", now)
    values = {f"{n}_{m}": float(row[f"{n}_{m}"]) for n, _ in RULES for m in MEASURES}
    low, high = min(values.values()), max(values.values())
    if r.tpm_now > high:
        where_es = (f"Las cuatro versiones quedan bajo la TPM, entre {_pp(f, r.tpm_now - high)} y "
                    f"{_pp(f, r.tpm_now - low)} puntos.")
        where_en = (f"All four versions sit below the TPM, by {_pp(f, r.tpm_now - high)} to "
                    f"{_pp(f, r.tpm_now - low)} points.")
    elif r.tpm_now < low:
        where_es = (f"Las cuatro versiones quedan sobre la TPM, entre {_pp(f, low - r.tpm_now)} y "
                    f"{_pp(f, high - r.tpm_now)} puntos.")
        where_en = (f"All four versions sit above the TPM, by {_pp(f, low - r.tpm_now)} to "
                    f"{_pp(f, high - r.tpm_now)} points.")
    else:
        where_es = "La TPM queda dentro del rango de las cuatro versiones."
        where_en = "The TPM sits within the range of the four versions."
    gap = float(row["gap"])
    return f.t(
        f"La TPM está en {f.pct(r.tpm_now, 2)} desde el {f.day(r.tpm_day)}. Con la TPM neutral que estima el Banco "
        f"Central ({f.pct(row['neutral'], 2)}, punto medio de su rango de {f.num(row['neutral_low'], 2)} a "
        f"{f.pct(row['neutral_high'], 2)}), la inflación esperada a 11 meses ({f.pct(row['expected'])}, EEE de "
        f"{month}) y una brecha de actividad estimada de {f.pct(gap, 1, signed=True)} (Imacec no minero, "
        f"{f.period(gap_when, 'MONTHLY')}), la regla de Taylor da {f.pct(values['taylor_expected'], 1)} y la que pesa "
        f"más la actividad, {f.pct(values['balanced_expected'], 1)}. Con el IPC sin volátiles en 12 meses "
        f"({f.pct(row['core'])}, {f.period(core_when, 'MONTHLY')}) dan {f.pct(values['taylor_core'], 1)} y "
        f"{f.pct(values['balanced_core'], 1)}. " + where_es,
        f"The TPM has been {f.pct(r.tpm_now, 2)} since {f.day(r.tpm_day)}. With the neutral TPM the Banco Central "
        f"estimates ({f.pct(row['neutral'], 2)}, the midpoint of its {f.num(row['neutral_low'], 2)} to "
        f"{f.pct(row['neutral_high'], 2)} range), inflation expected 11 months ahead ({f.pct(row['expected'])}, "
        f"{month} EEE) and an estimated activity gap of {f.pct(gap, 1, signed=True)} (non-mining IMACEC, "
        f"{f.period(gap_when, 'MONTHLY')}), the Taylor rule gives {f.pct(values['taylor_expected'], 1)} and the one "
        f"that weighs activity more {f.pct(values['balanced_expected'], 1)}. With the CPI excluding volatile items over "
        f"12 months ({f.pct(row['core'])}, {f.period(core_when, 'MONTHLY')}) they give "
        f"{f.pct(values['taylor_core'], 1)} and {f.pct(values['balanced_core'], 1)}. " + where_en)


def history_sentence(f: F, r: Rules) -> str:
    """When the TPM sat furthest from the Taylor rule with expected inflation, each way."""
    full = r.frame.loc[: r.latest]
    diff = (full["tpm"] - full["taylor_expected"]).dropna()
    if diff.empty:
        return ""
    lo_when, hi_when = diff.idxmin(), diff.idxmax()
    return f.t(
        f" Desde {f.period(full.index[0], 'MONTHLY')}, la TPM estuvo más lejos bajo esa regla en "
        f"{f.period(lo_when, 'MONTHLY')} ({_pp(f, diff[lo_when])} puntos) y más lejos sobre ella en "
        f"{f.period(hi_when, 'MONTHLY')} ({_pp(f, diff[hi_when])} puntos).",
        f" Since {f.period(full.index[0], 'MONTHLY')}, the TPM sat furthest below that rule in "
        f"{f.period(lo_when, 'MONTHLY')} ({_pp(f, diff[lo_when])} points) and furthest above it in "
        f"{f.period(hi_when, 'MONTHLY')} ({_pp(f, diff[hi_when])} points).")


def rules_chart(f: F, r: Rules, measure: str, cid: str):
    t = f.t
    frame = r.frame
    label = t("inflación esperada a 11 meses (EEE)", "inflation expected 11 months ahead (EEE)") if measure == "expected" \
        else t("IPC sin volátiles en 12 meses", "CPI excluding volatile items over 12 months")
    return chart(f, cid, t(f"TPM y reglas de política con {label}, %", f"TPM and policy rules with {label}, %"),
                 [(t("TPM (fin de mes)", "TPM (end of month)"), frame["tpm"], 1, "step"),
                  (t("Regla de Taylor", "Taylor rule"), frame[f"taylor_{measure}"], 2),
                  (t("Regla que pesa más la actividad", "Rule weighing activity more"), frame[f"balanced_{measure}"], 3),
                  (t("TPM neutral (Banco Central)", "Neutral TPM (Banco Central)"), frame["neutral"], 4, "dashed")],
                 since=frame.index[0].strftime("%Y-%m-%d"), start=frame.index[0].strftime("%Y-%m-%d"), decimals=2,
                 refs=[{"name": "", "value": 0}])


def inputs_grid(f: F, r: Rules) -> Grid:
    t = f.t
    row, now = r.frame.loc[r.latest], r.latest
    core_when, gap_when = r.carried.get("core", now), r.carried.get("gap", now)
    rows = [
        [t("TPM", "TPM"), f.pct(r.tpm_now, 2), f.t(f"desde el {f.short_day(r.tpm_day)}", f"since {f.short_day(r.tpm_day)}")],
        [t("TPM neutral (punto medio del rango)", "Neutral TPM (midpoint of the range)"), f.pct(row["neutral"], 2),
         f"{f.num(row['neutral_low'], 2)}–{f.pct(row['neutral_high'], 2)}"],
        [t("Inflación esperada a 11 meses (EEE)", "Inflation expected 11 months ahead (EEE)"), f.pct(row["expected"]),
         f.period(now, "MONTHLY")],
        [t("IPC sin volátiles, 12 meses", "CPI excluding volatile items, 12 months"), f.pct(row["core"]),
         f.period(core_when, "MONTHLY")],
        [t("Brecha de actividad estimada", "Estimated activity gap"), f.pct(row["gap"], 1, signed=True),
         f.period(gap_when, "MONTHLY")],
    ]
    for name, title_es, title_en in (("taylor", "Regla de Taylor", "Taylor rule"),
                                     ("balanced", "Regla que pesa más la actividad", "Rule weighing activity more")):
        for measure, m_es, m_en in (("expected", "con expectativas", "with expectations"),
                                    ("core", "con IPC sin volátiles", "with core CPI")):
            value = float(row[f"{name}_{measure}"])
            rows.append([t(f"{title_es}, {m_es}", f"{title_en}, {m_en}"), f.pct(value, 1),
                         t(f"{f.num(value - r.tpm_now, 1, signed=True)} pp frente a la TPM",
                           f"{f.num(value - r.tpm_now, 1, signed=True)} pp against the TPM")])
    return Grid(t(f"Reglas e insumos, {f.period(now, 'MONTHLY')}", f"Rules and inputs, {f.period(now, 'MONTHLY')}"),
                [t("Concepto", "Item"), t("Valor", "Value"), t("Referencia", "Reference")], rows)


def rules_section(d: Data, f: F, neutral_path: Path = NEUTRAL_FILE) -> Section | None:
    t = f.t
    r = policy_rules(d, neutral_path)
    if r is None:
        return None
    views = [rules_chart(f, r, "expected", "chart-rules-expected"), rules_chart(f, r, "core", "chart-rules-core")]
    switch = Switch(views, [t("Con expectativas", "With expectations"), t("Con IPC sin volátiles", "With core CPI")], 0)
    note = t(
        "Cada regla es TPM neutral + 1,5 × (inflación − 3) + b × brecha, con b = 0,5 en la regla de Taylor (1993) y "
        "b = 1 en la que pesa más la actividad (Taylor 1999). La TPM neutral es la que estima el Banco Central en cada "
        "momento, el punto medio del rango de cada IPoM que la revisó (septiembre de 2016, junio de 2019, junio de "
        "2021, diciembre de 2022, diciembre de 2023 y diciembre de 2025). La brecha de actividad es la distancia, en %, "
        "entre el Imacec no minero desestacionalizado y su tendencia de Hodrick-Prescott, calculada cada mes solo con "
        "los datos hasta ese mes. Es una estimación estadística: el Banco Central no publica la suya como serie, y en "
        "2020 y 2021 la pandemia la vuelve muy inestable. El último IPC y el último Imacec llegan después de la "
        "encuesta, así que la brecha y el IPC sin volátiles repiten su último dato hasta dos meses. Las reglas son una "
        "referencia: no consideran el tipo de cambio, los riesgos ni el horizonte de dos años en que el Banco Central "
        "busca la meta. Métodos da las fuentes.",
        "Each rule is neutral TPM + 1.5 × (inflation − 3) + b × gap, with b = 0.5 in Taylor's (1993) rule and b = 1 in "
        "the one weighing activity more (Taylor 1999). The neutral TPM is the one the Banco Central estimated at each "
        "time, the midpoint of the range of each IPoM that revised it (September 2016, June 2019, June 2021, December "
        "2022, December 2023 and December 2025). The activity gap is the distance, in %, between the seasonally "
        "adjusted non-mining IMACEC and its Hodrick-Prescott trend, computed each month with the data up to that month "
        "only. It is a statistical estimate: the Banco Central does not publish its own as a series, and in 2020 and "
        "2021 the pandemic makes it very unstable. The latest CPI and IMACEC come after the survey, so the gap and core "
        "CPI carry their last value for up to two months. The rules are a reference: they leave out the exchange rate, "
        "the risks and the two-year horizon over which the Banco Central aims at the target. Methods gives the sources.")
    panel = Panel(t("La TPM frente a reglas de política", "The TPM against policy rules"),
                  reading(f, r) + history_sentence(f, r), [switch], note)
    return Section("reglas", t("Reglas de política", "Policy rules"), t(
        "Dónde quedaría la TPM según reglas simples de política monetaria, con los parámetros del Banco Central.",
        "Where simple monetary policy rules would put the TPM, with the Banco Central's own parameters."),
        [panel], grids=[inputs_grid(f, r)])


def rules_measures(d: Data, neutral_path: Path = NEUTRAL_FILE) -> dict:
    """The latest values, for the replication check (measures/policy_rules)."""
    r = policy_rules(d, neutral_path)
    if r is None:
        return {}
    day = r.latest.strftime("%Y-%m-%d")
    row = r.frame.loc[r.latest]
    out = {"rules_gap": row["gap"], "rules_neutral": row["neutral"]}
    for name, _ in RULES:
        for measure in MEASURES:
            out[f"rules_{name}_{measure}"] = row[f"{name}_{measure}"]
    values = {k: {"date": day, "value": float(v)} for k, v in out.items() if _ok(float(v))}
    for when in ("2021-10-01", "2023-06-01"):
        stamp = pd.Timestamp(when)
        if stamp in r.frame.index and _ok(float(r.frame.loc[stamp, "taylor_expected"])):
            values[f"rules_taylor_expected_{when[:7].replace('-', '_')}"] = {
                "date": when, "value": float(r.frame.loc[stamp, "taylor_expected"])}
    return values
