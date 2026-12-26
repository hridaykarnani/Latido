"""Mercados, Condiciones financieras: a monthly financial conditions index for Chile since 1997.

Twelve indicators in four channels, each signed so that a higher value means tighter conditions:

- Política monetaria: the TPM less the TPM economists expect 23 months ahead (EEE), and the ex-ante real TPM less the
  long real rate (the Banco Central's 8-year PRC until August 2002, then the 10-year BCU/BTU). The TPM was an
  indexed, real rate until July 2001; after that its real value subtracts the EEE's inflation expected 11 months ahead.
- Crédito bancario: banks' approval standards from the Banco Central's lending survey (banks tightening less banks
  easing, the average of its four segments, quarterly), and the mortgage rate (UF) less the 10-year BCU.
- Mercados locales: the EMBIG Chile spread (log), the 5-year peso bond (BCP/BTP) less the 5-year US Treasury (the
  IMF's local-currency sovereign spread, from September 2002), the IPSA's real change over 12 months (a fall is
  tighter), the peso's realized volatility (log, from the float in September 1999) and the multilateral exchange
  rate's change over 12 months (a weaker peso is tighter).
- Condiciones externas: the US excess bond premium (Federal Reserve Board), the OFR financial stress index and the
  Fed's broad dollar index, change over 12 months.

Each indicator is a z-score over its months since 1997 (each from its own start). A channel is the average of its
indicators observed in the month, scaled to unit standard deviation over the full months. The index is the average of
the channels observed (at least three), scaled to unit standard deviation. Nothing is re-centered: zero means every
indicator at its average, and an indicator's contribution is its z-score times its weight that month,
1 / (S x channels observed x S_c x indicators of its channel observed), so the contributions add up to the index.

The latest month is the month to date: daily series are averaged up to ``market_day`` (the last day of the EMBIG,
the 10-year BCU and the OFR index, never a day dated ahead), and it is shown once it has MIN_DAYS market days. An
indicator not yet published for the latest months carries its last value (CARRY: three months, five for the quarterly
survey). The indicators' averages and standard deviations use the full months and no carried values, and the
channels' and the index's scales use the full months.

Why equal weights (research/fci/README.md and research/fci/weights.py, the user asked on December 26, 2026): estimated
weights either measure what the indicators have in common, which in Chile is market stress (a one-factor model gives
monetary policy 5% of the weight and the EMBIG alone 33%), or their effect on activity, which Chilean data cannot pin
down (the external channel gets the wrong sign, and credit's weight moves between 12% and 49% with the sample's end),
and both rewrite the index's history as data arrive. Equal channels also keep the weights from depending on how many
public series each channel happens to have. A stable estimated alternative, principal components with equal noise,
correlates 0.98 with this index.

The indicators were chosen by rules that never look at activity, and the index was tested in real time against
activity: research/fci/README.md. The sovereign spread in pesos joined on December 26, 2026, from the review of the
Federal Reserve's and the IMF's indices (the README maps each of their variables to Chile and says why the others are
not here). measures/financial_conditions rebuilds the index independently. The IMF's own index for Chile (GFSR April 2017, 1999 to 2016, Data.imf_fci) is a
second view of the chart.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import numpy as np
import pandas as pd

from chilelatido.site.charts import Switch, chart
from chilelatido.site.data import Data
from chilelatido.site.fmt import DASH, F, _ok
from chilelatido.site.home import Panel
from chilelatido.site.sections import Section, bar_table

START = pd.Timestamp("1997-01-01")  # the first month of the index's statistics
FLOAT = pd.Timestamp("1999-09-01")  # the peso floated freely from September 1999 (a crawling band before)
NOMINAL_TPM = pd.Timestamp("2001-08-01")  # the TPM was an indexed (real) rate until July 2001
MIN_CHANNELS = 3  # of four
CARRY = {"monthly": 3, "quarterly": 5}  # months an unpublished indicator carries its last value, at the ragged edge
MIN_DAYS = 5  # market days the month to date needs before it is shown
VOL_DAYS = 10  # daily changes a month needs for the peso's realized volatility
CPI_CARRY = 2  # months the CPI deflator carries its last value (the IPSA's real change for the latest months)
PEAK_GAP = 18  # months between two episodes named in the reading


# ---------------------------------------------------------------- monthly series from the data


def monthly_mean(s: pd.Series | None) -> pd.Series | None:
    """Each month's average, dated on its first day."""
    if s is None:
        return None
    s = s.dropna().sort_index()
    if s.empty:
        return None
    out = s.groupby(s.index.to_period("M")).mean()
    out.index = out.index.to_timestamp()
    return out


def monthly_last(s: pd.Series | None) -> pd.Series | None:
    if s is None:
        return None
    s = s.dropna().sort_index()
    if s.empty:
        return None
    out = s.groupby(s.index.to_period("M")).last()
    out.index = out.index.to_timestamp()
    return out


def quarter_months(s: pd.Series | None) -> pd.Series | None:
    """A quarterly series dated on its quarter's first day, repeated in the quarter's three months."""
    if s is None:
        return None
    s = s.dropna().sort_index()
    rows = {when + pd.DateOffset(months=k): value for when, value in s.items() for k in range(3)}
    return pd.Series(rows, dtype=float).sort_index() if rows else None


def realized_vol(s: pd.Series | None) -> pd.Series | None:
    """Annualized standard deviation of daily log changes within each month, %, for months with VOL_DAYS changes."""
    if s is None:
        return None
    r = np.log(s.dropna().sort_index()).diff().dropna()
    g = r.groupby(r.index.to_period("M"))
    vol = (g.std() * np.sqrt(252) * 100)[g.count() >= VOL_DAYS]
    vol.index = vol.index.to_timestamp()
    return vol


def change12(s: pd.Series | None) -> pd.Series | None:
    """% change over 12 months of a monthly series."""
    if s is None:
        return None
    before = s.copy()
    before.index = before.index + pd.DateOffset(months=12)
    return (100 * (s / before.reindex(s.index) - 1)).dropna()


def spread(a: pd.Series | None, b: pd.Series | None) -> pd.Series | None:
    if a is None or b is None:
        return None
    return (a - b.reindex(a.index)).dropna()


class Inputs:
    """The site's data with every daily series cut at the market day, so the month to date is the same for all."""

    def __init__(self, d: Data, day: pd.Timestamp):
        self.d, self.day = d, day

    def daily(self, s: pd.Series | None) -> pd.Series | None:
        return None if s is None else s[s.index <= self.day]

    def __call__(self, key: str) -> pd.Series | None:
        return self.daily(self.d(key))

    def embig(self, column: str) -> pd.Series | None:
        frame = self.d.embig()
        return None if frame is None or column not in frame else self.daily(frame[column])

    def global_series(self, name: str, column: str) -> pd.Series | None:
        return self.daily(self.d.global_series(name, column))

    def fred(self, name: str) -> pd.Series | None:
        return self.daily(self.d.fred(name))

    def us_yield(self, name: str) -> pd.Series | None:
        return self.daily(self.d.us_yield(name))


def market_day(d: Data) -> pd.Timestamp | None:
    """The last day the month-to-date averages reach: the latest day of the EMBIG Chile spread, the 10-year BCU and
    the OFR stress index (none of them dated ahead, as the Banco Central dates the observed dollar)."""
    frame = d.embig()
    days = [s.dropna().index.max() for s in (frame["chile"] if frame is not None and "chile" in frame else None,
                                              d("bcu_10y"), d.global_series("ofr_fsi", "fsi"))
            if s is not None and not s.dropna().empty]
    return max(days) if days else None


def cpi_index(x: Inputs) -> pd.Series | None:
    """The CPI as an index from its monthly changes (cpi_var_hist), carried CPI_CARRY months past its last month."""
    var = x.d("cpi_var_hist")
    if var is None:
        return None
    idx = (1 + var.dropna() / 100).cumprod()
    idx.index = idx.index.to_period("M").to_timestamp()
    ahead = pd.date_range(idx.index[-1], periods=CPI_CARRY + 1, freq="MS")
    return idx.reindex(idx.index.union(ahead)).ffill()


def ipsa_monthly(x: Inputs) -> pd.Series | None:
    """The IPSA's monthly average: the Banco Central's (BDE), and after its last month the average of the CMF
    index-fund estimate (chilelatido.cmf, scaled to the Banco Central's months) up to the market day."""
    official = x.d("ipsa")
    if official is None:
        return None
    official = official.dropna()
    official.index = official.index.to_period("M").to_timestamp()
    from chilelatido.cmf import scale_to_monthly
    from chilelatido.markets import read_closes

    fund = read_closes(x.d.root.parent / "cmf" / "ipsa_fund.csv", column="value")
    if fund is None:
        return official
    estimate = monthly_mean(x.daily(scale_to_monthly(fund, official)[0]))
    if estimate is None:
        return official
    later = estimate[estimate.index > official.index[-1]]
    return pd.concat([official, later]).sort_index()


def real_policy_rate(x: Inputs) -> pd.Series | None:
    tpm, expected = monthly_mean(x("tpm")), monthly_last(x("eee_infl_11m"))
    if tpm is None or expected is None:
        return None
    real = tpm.copy()
    after = real.index >= NOMINAL_TPM
    real[after] = tpm[after] - expected.reindex(tpm.index).ffill()[after]
    return real.dropna()


def long_real_rate(x: Inputs) -> pd.Series | None:
    """The 8-year PRC (UF) until the 10-year BCU starts in September 2002, then the BCU's monthly average."""
    bcu, prc = monthly_mean(x("bcu_10y")), x("prc_8y")
    if bcu is None:
        return None
    if prc is None:
        return bcu
    prc = prc.dropna()
    prc.index = prc.index.to_period("M").to_timestamp()
    return pd.concat([prc[prc.index < bcu.index[0]], bcu]).sort_index()


def broad_dollar(x: Inputs) -> pd.Series | None:
    """The Fed's broad dollar index, monthly: DTWEXBGS from 2006, DTWEXB (goods) before, scaled to meet in its first
    month."""
    new, old = monthly_mean(x.fred("dtwexbgs")), monthly_mean(x.fred("dtwexb"))
    if new is None or old is None:
        return new if new is not None else old
    first = new.index[0]
    return pd.concat([old[old.index < first] * (new.loc[first] / old.loc[first]), new]).sort_index()


def lending_standards(x: Inputs) -> pd.Series | None:
    """Banks tightening less banks easing, %, the average of the survey's four segments (the Banco Central's
    indicator is easing less tightening, so its sign is flipped)."""
    parts = [x.d(f"bls_standards_{g}") for g in ("consumer", "mortgage", "large", "sme")]
    if any(p is None for p in parts):
        return None
    avg = pd.concat(parts, axis=1).mean(axis=1, skipna=False).dropna()
    return quarter_months(-avg)


# ---------------------------------------------------------------- the indicators


@dataclass(frozen=True)
class Indicator:
    key: str
    channel: str
    es: str  # short name, for the table
    en: str
    unit: str  # how its natural value reads: "pp", "bp", "pct", "index"
    frequency: str  # "monthly" or "quarterly": how long it carries at the ragged edge
    natural: Callable[[Inputs], pd.Series | None]  # monthly, in natural units
    tight: Callable[[pd.Series], pd.Series]  # natural units to "higher is tighter"


def _same(s: pd.Series) -> pd.Series:
    return s


def _log(s: pd.Series) -> pd.Series:
    return np.log(s)


def _flip(s: pd.Series) -> pd.Series:
    return -s


INDICATORS = (
    Indicator("policy_gap", "stance", "TPM frente a la esperada en 23 meses", "Policy rate against the expected one",
              "pp", "monthly", lambda x: spread(monthly_mean(x("tpm")), monthly_last(x("eee_tpm_23m"))), _same),
    Indicator("real_slope", "stance", "TPM real menos tasa real larga", "Real policy rate less long real rate",
              "pp", "monthly", lambda x: spread(real_policy_rate(x), long_real_rate(x)), _same),
    Indicator("lending_standards", "credit", "Estándares de crédito (encuesta)", "Lending standards (survey)",
              "net", "quarterly", lending_standards, _same),
    Indicator("mortgage_spread", "credit", "Tasa hipotecaria menos BCU 10 años", "Mortgage rate less 10-year BCU",
              "pp", "monthly", lambda x: spread(monthly_mean(x("rate_housing_rm")), monthly_mean(x("bcu_10y"))), _same),
    Indicator("embig", "local", "EMBIG Chile", "EMBIG Chile", "bp", "monthly", lambda x: monthly_mean(x.embig("chile")),
              _log),
    Indicator("sov_spread", "local", "Bono en pesos 5 años menos Tesoro EE.UU.", "5-year peso bond less US Treasury",
              "pp", "monthly",
              lambda x: spread(monthly_mean(x("bcp_5y")), monthly_mean(x.us_yield("dgs5"))), _same),
    Indicator("ipsa", "local", "IPSA real, 12 meses", "IPSA in real terms, 12 months", "pct", "monthly",
              lambda x: (lambda p, c: None if p is None or c is None else change12(p / c.reindex(p.index)))(
                  ipsa_monthly(x), cpi_index(x)), _flip),
    Indicator("fx_vol", "local", "Volatilidad del peso", "Peso volatility", "pct", "monthly",
              lambda x: (lambda v: None if v is None else v[v.index >= FLOAT])(realized_vol(x("usd_observed"))), _log),
    Indicator("fx_change", "local", "Tipo de cambio multilateral, 12 meses", "Multilateral exchange rate, 12 months",
              "pct", "monthly",
              lambda x: change12(monthly_mean(x("tcm"))), _same),
    Indicator("ebp", "external", "Prima de bonos de empresas de EE.UU.", "US excess bond premium",
              "pp", "monthly", lambda x: monthly_mean(x.global_series("ebp", "ebp")), _same),
    Indicator("ofr", "external", "Estrés financiero (OFR)", "Financial stress (OFR)", "index", "monthly",
              lambda x: monthly_mean(x.global_series("ofr_fsi", "fsi")), _same),
    Indicator("dollar", "external", "Dólar global, 12 meses", "Broad dollar, 12 months", "pct",
              "monthly", lambda x: change12(broad_dollar(x)), _same),
)
BY_KEY = {i.key: i for i in INDICATORS}
CHANNELS = (("stance", "Política monetaria", "Monetary policy", 1), ("credit", "Crédito bancario", "Bank credit", 2),
            ("local", "Mercados locales", "Local markets", 3), ("external", "Condiciones externas", "External conditions", 4))


# ---------------------------------------------------------------- the index


@dataclass
class Conditions:
    day: pd.Timestamp  # the market day the month to date reaches
    latest: pd.Timestamp  # the latest month shown
    partial: bool  # whether the latest month is the month to date
    natural: pd.DataFrame  # indicators in natural units, as published (no carried values)
    z: pd.DataFrame  # z-scores, carried at the ragged edge
    carried: pd.DataFrame  # True where a z-score is carried
    index: pd.Series
    channels: pd.DataFrame  # each channel's contribution
    contributions: pd.DataFrame  # each indicator's contribution
    observed: pd.Series  # channels observed each month
    first_full: pd.Timestamp  # the first month with all four channels

    def value(self, when) -> float:
        return float(self.index.get(pd.Timestamp(when), float("nan")))

    def full_months(self) -> pd.Series:
        """The index without the month to date."""
        return self.index[self.index.index < self.latest] if self.partial else self.index


def carry(z: pd.DataFrame, latest: pd.Timestamp) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Each indicator's last value carried over the latest months it is not yet published (never inside its
    history), up to CARRY months by its frequency. Returns the carried z-scores and where they were carried."""
    months = pd.date_range(z.index[0], latest, freq="MS")
    z = z.reindex(months)
    out, flags = z.copy(), pd.DataFrame(False, index=months, columns=z.columns)
    for col in z.columns:
        last = z[col].last_valid_index()
        if last is None:
            continue
        limit = CARRY[BY_KEY[col].frequency]
        tail = (months > last) & (months <= last + pd.DateOffset(months=limit))
        out.loc[tail, col] = z.loc[last, col]
        flags.loc[tail, col] = True
    return out, flags


def conditions(d: Data) -> Conditions | None:
    """The index and its parts, computed once per Data."""
    if "_fci" not in d._cache:
        d._cache["_fci"] = _conditions(d)
    return d._cache["_fci"]


def _conditions(d: Data) -> Conditions | None:
    day = market_day(d)
    if day is None:
        return None
    x = Inputs(d, day)
    natural = {}
    for ind in INDICATORS:
        s = ind.natural(x)
        if s is not None and not s.dropna().empty:
            natural[ind.key] = s.dropna()
    if len(natural) < len(INDICATORS):
        return None  # an input is missing: show nothing rather than a different index
    frame = pd.DataFrame(natural).sort_index()
    this_month = pd.Timestamp(day.year, day.month, 1)
    frame = frame[(frame.index >= START) & (frame.index <= this_month)]
    embig = d.embig()["chile"].dropna()
    days_in = int(((embig.index >= this_month) & (embig.index <= day)).sum())
    latest = this_month if days_in >= MIN_DAYS else this_month - pd.DateOffset(months=1)
    last_weekday = pd.bdate_range(this_month, this_month + pd.offsets.MonthEnd(0))[-1]
    partial = latest == this_month and day < last_weekday
    frame = frame[frame.index <= latest]
    tight = pd.DataFrame({k: BY_KEY[k].tight(frame[k]) for k in frame.columns}, index=frame.index)
    full = tight[tight.index < latest] if partial else tight
    z_raw = (tight - full.mean()) / full.std()
    z, flags = carry(z_raw, latest)
    full_rows = z.index < latest if partial else np.ones(len(z), dtype=bool)
    scaled, counts, scales = {}, {}, {}
    for name, *_ in CHANNELS:
        cols = [i.key for i in INDICATORS if i.channel == name]
        n = z[cols].notna().sum(axis=1)
        avg = z[cols].sum(axis=1, min_count=1) / n.replace(0, np.nan)
        scales[name] = float(avg[full_rows].std())
        scaled[name] = avg / scales[name]
        counts[name] = n
    channel_frame = pd.DataFrame(scaled)
    observed = channel_frame.notna().sum(axis=1)
    mean = channel_frame.sum(axis=1, min_count=1) / observed.replace(0, np.nan)
    mean[observed < MIN_CHANNELS] = np.nan
    s = float(mean[full_rows].std())
    index = (mean / s).dropna()
    contributions = pd.DataFrame(index=z.index)
    channels = pd.DataFrame(index=z.index)
    for name, *_ in CHANNELS:
        cols = [i.key for i in INDICATORS if i.channel == name]
        weight = 1.0 / (s * observed.replace(0, np.nan) * scales[name] * counts[name].replace(0, np.nan))
        for col in cols:
            contributions[col] = (z[col] * weight).where(mean.notna())
        channels[name] = contributions[cols].sum(axis=1, min_count=1).where(mean.notna())
    keep = index.index
    full_four = observed[observed == len(CHANNELS)]
    return Conditions(day, latest, bool(partial), frame, z.loc[keep], flags.loc[keep], index,
                      channels.loc[keep], contributions.loc[keep], observed.loc[keep], full_four.index[0])


def peaks(s: pd.Series, n: int = 4, gap: int = PEAK_GAP, highest: bool = True) -> list[tuple[pd.Timestamp, float]]:
    """The n most extreme months, each at least ``gap`` months from those already picked (one per episode)."""
    picked: list[tuple[pd.Timestamp, float]] = []
    for when, value in s.sort_values(ascending=not highest).items():
        if all(abs((when.year - p.year) * 12 + when.month - p.month) >= gap for p, _ in picked):
            picked.append((when, float(value)))
        if len(picked) == n:
            break
    return picked


# ---------------------------------------------------------------- the section


def describe(f: F, value: float) -> str:
    """How tight conditions are against their average, in words."""
    size = abs(value)
    if size < 0.25:
        return f.t("cerca de su promedio", "close to their average")
    tight = value > 0
    if size < 0.75:
        return f.t("algo más estrechas que su promedio" if tight else "algo más holgadas que su promedio",
                   "somewhat tighter than average" if tight else "somewhat looser than average")
    if size < 1.5:
        return f.t("más estrechas que su promedio" if tight else "más holgadas que su promedio",
                   "tighter than average" if tight else "looser than average")
    return f.t("mucho más estrechas que su promedio" if tight else "mucho más holgadas que su promedio",
               "much tighter than average" if tight else "much looser than average")


UNSIGNED = {"mortgage_spread", "embig", "fx_vol", "sov_spread"}  # levels that are always positive: no plus sign


def natural_text(f: F, ind: Indicator, value: float) -> str:
    if not _ok(value):
        return DASH
    signed = ind.key not in UNSIGNED
    if ind.unit == "bp":
        return f.num(value, 0) + f.t(" pb", " bp")
    if ind.unit == "pct":
        return f.pct(value, 1, signed=signed)
    if ind.unit == "net":
        return f.pct(value, 0, signed=signed)
    if ind.unit == "pp":
        return f.num(value, 2, signed=signed) + " pp"
    return f.num(value, 2, signed=signed)


def phrase(f: F, ind: Indicator, then: float, now: float) -> str:
    """'el EMBIG Chile pasó de 92 a 117 pb' / 'the EMBIG Chile spread went from 92 to 117 bp'."""
    name_es, name_en = PHRASES[ind.key]
    return f.t(f"{name_es} pasó de {natural_text(f, ind, then)} a {natural_text(f, ind, now)}",
               f"{name_en} went from {natural_text(f, ind, then)} to {natural_text(f, ind, now)}")


PHRASES = {
    "policy_gap": ("la diferencia entre la TPM y la esperada en 23 meses", "the gap between the policy rate and the one expected in 23 months"),
    "real_slope": ("la diferencia entre la TPM real y la tasa real larga", "the gap between the real policy rate and the long real rate"),
    "lending_standards": ("los estándares de la encuesta de crédito bancario", "the bank lending survey's standards"),
    "mortgage_spread": ("la diferencia entre la tasa hipotecaria y el BCU a 10 años", "the gap between the mortgage rate and the 10-year BCU"),
    "embig": ("el EMBIG Chile", "the EMBIG Chile spread"),
    "sov_spread": ("la diferencia entre el bono en pesos a 5 años y el del Tesoro de EE.UU.",
                   "the gap between the 5-year peso bond and the US Treasury"),
    "ipsa": ("la variación real del IPSA en 12 meses", "the IPSA's real change over 12 months"),
    "fx_vol": ("la volatilidad del peso", "the peso's volatility"),
    "fx_change": ("la variación en 12 meses del tipo de cambio multilateral", "the multilateral exchange rate's change over 12 months"),
    "ebp": ("la prima de riesgo de los bonos de empresas de Estados Unidos", "the US excess bond premium"),
    "ofr": ("el índice de estrés de la OFR", "the OFR stress index"),
    "dollar": ("la variación del dólar global en 12 meses", "the broad dollar's change over 12 months"),
}


def month_label(f: F, c: Conditions, when: pd.Timestamp) -> str:
    """'dic 2026' or, for the month to date, 'dic 2026 (hasta el 24)'."""
    label = f.period(when, "MONTHLY")
    if c.partial and when == c.latest:
        label += f.t(f" (hasta el {c.day.day})", f" (to the {ordinal(c.day.day)})")
    return label


def join(items: list[str], word: str) -> str:
    """'a, b y c' / 'a, b and c'."""
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + f" {word} " + items[-1]


def ordinal(n: int) -> str:
    return f"{n}{'th' if 11 <= n % 100 <= 13 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def last_published(f: F, c: Conditions, key: str) -> tuple[pd.Timestamp | None, str]:
    """The month of an indicator's last published value, and how to name it (the survey by quarter)."""
    s = c.natural[key].dropna()
    if s.empty:
        return None, DASH
    when = s.index[-1]
    if BY_KEY[key].frequency == "quarterly":
        start = pd.Timestamp(when.year, (when.month - 1) // 3 * 3 + 1, 1)
        return when, f.period(start, "QUARTERLY")
    return when, month_label(f, c, when)


def driver_sentence(f: F, c: Conditions, months: int = 3) -> str:
    """Which channel moved the index most over the last ``months`` months, and its indicator that moved most."""
    now = c.latest
    then = now - pd.DateOffset(months=months)
    if then not in c.channels.index:
        return ""
    moves = (c.channels.loc[now] - c.channels.loc[then]).dropna()
    if moves.empty:
        return ""
    total = c.value(now) - c.value(then)
    if abs(total) < 0.1:
        return f.t(f" Desde {f.period(then, 'MONTHLY')} casi no cambió.",
                   f" It has barely moved since {f.period(then, 'MONTHLY')}.")
    name = moves.abs().idxmax()
    es, en = next((e, n) for k, e, n, _ in CHANNELS if k == name)
    cols = [i.key for i in INDICATORS if i.channel == name]
    inner = (c.contributions.loc[now, cols] - c.contributions.loc[then, cols]).dropna()
    detail = ""
    if not inner.empty:
        key = inner.abs().idxmax()
        a = c.natural[key].get(then, float("nan"))
        b_when, _ = last_published(f, c, key)
        b = c.natural[key].get(b_when, float("nan")) if b_when is not None else float("nan")
        if _ok(a) and _ok(b):
            detail = ": " + phrase(f, BY_KEY[key], a, b)
    return f.t(f" Del cambio de {f.num(total, 2, signed=True)} desde {f.period(then, 'MONTHLY')}, el canal de "
               f"{es.lower()} aportó {f.num(moves[name], 2, signed=True)}{detail}.",
               f" Of the change of {f.num(total, 2, signed=True)} since {f.period(then, 'MONTHLY')}, "
               f"{en.lower()} accounted for {f.num(moves[name], 2, signed=True)}{detail}.")


def reading(f: F, c: Conditions) -> str:
    now = c.value(c.latest)
    full = c.full_months()
    share = float((full <= now).mean() * 100)
    ago3, ago12 = c.value(c.latest - pd.DateOffset(months=3)), c.value(c.latest - pd.DateOffset(months=12))
    first = f.period(c.index.index[0], "MONTHLY")
    tight = peaks(full, 4)
    loose = peaks(full, 1, highest=False)
    names = [f"{f.period(w, 'MONTHLY')} ({f.num(v, 1)})" for w, v in tight]
    listing_es, listing_en = join(names, "y"), join(names, "and")
    loose_text = f"{f.period(loose[0][0], 'MONTHLY')} ({f.num(loose[0][1], 1)})" if loose else DASH
    if now > full.max() or now < full.min():
        rank_es = f"las {'más estrechas' if now > full.max() else 'más holgadas'} desde {first}"
        rank_en = f"the {'tightest' if now > full.max() else 'loosest'} since {first}"
    else:
        rank_es = f"más estrechas que en el {f.num(share, 0)}% de los meses desde {first}"
        rank_en = f"tighter than in {f.num(share, 0)}% of months since {first}"
    return f.t(
        f"En {month_label(f, c, c.latest)}, el índice marcó {f.num(now, 2, signed=True)}: condiciones financieras "
        f"{describe(f, now)}, {rank_es}. Tres meses antes "
        f"marcaba {f.num(ago3, 2, signed=True)} y un año antes, {f.num(ago12, 2, signed=True)}."
        + driver_sentence(f, c)
        + f" Las lecturas más estrechas fueron las de {listing_es}, y la más holgada, la de {loose_text}.",
        f"In {month_label(f, c, c.latest)}, the index stood at {f.num(now, 2, signed=True)}: financial conditions "
        f"{describe(f, now)}, {rank_en}. Three months earlier it was "
        f"{f.num(ago3, 2, signed=True)} and a year earlier {f.num(ago12, 2, signed=True)}."
        + driver_sentence(f, c)
        + f" The tightest readings were {listing_en}, and the loosest {loose_text}.")


def channels_reading(f: F, c: Conditions) -> str:
    row = c.channels.loc[c.latest]
    parts = [(es.lower(), en.lower(), float(row[k])) for k, es, en, _ in CHANNELS if _ok(float(row[k]))]
    items_es = join([f"{es} {f.num(v, 2, signed=True)}" for es, _, v in parts], "y")
    items_en = join([f"{en} {f.num(v, 2, signed=True)}" for _, en, v in parts], "and")
    carried = [i for i in INDICATORS if bool(c.carried.loc[c.latest, i.key])]
    carry_es = carry_en = ""
    if carried:
        names_es = join([PHRASES[i.key][0] for i in carried], "y")
        names_en = join([PHRASES[i.key][1] for i in carried], "and")
        month = f.period(c.latest, "MONTHLY")
        carry_es = f" Aún no se publican para {month}, así que el índice repite su último valor: {names_es}."
        carry_en = f" Not yet out for {month}, so the index carries their last value: {names_en}."
    return f.t(
        f"Los aportes de los canales suman el índice. En {month_label(f, c, c.latest)}: {items_es}." + carry_es,
        f"The channels' contributions add up to the index. In {month_label(f, c, c.latest)}: {items_en}." + carry_en)


def fci_section(d: Data, f: F) -> Section | None:
    t = f.t
    c = conditions(d)
    if c is None or not _ok(c.value(c.latest)):
        return None
    start = c.index.index[0].strftime("%Y-%m-%d")
    full_from = f.period(c.first_full, "MONTHLY")
    partial_es = partial_en = ""
    if c.partial:
        partial_es = (f" El último mes es parcial: promedia los días hasta el {f.day(c.day)}, y su tramo del gráfico "
                      "va punteado.")
        partial_en = (f" The latest month is partial: it averages the days up to {f.day(c.day)}, and its stretch of the "
                      "chart is dotted.")
    line = chart(f, "chart-fci", t("Índice de condiciones financieras, desviaciones estándar (positivo: más estrechas)",
                                   "Financial conditions index, standard deviations (positive: tighter)"),
                 [(t("Índice", "Index"), c.index, 1)], since=start, start=start, unit="", decimals=2, signed=True,
                 refs=[{"name": "", "value": 0}])
    if c.partial:
        line.spec["dashFrom"] = c.latest.strftime("%Y-%m-%d")
        line.spec["projected"] = t("parcial", "partial")
    imf = imf_comparison(d, c)
    figures = [line]
    imf_es = imf_en = ""
    if imf is not None:
        series, corr, corr12 = imf
        compare = chart(f, "chart-fci-imf", t("Este índice y el del FMI para Chile, desviaciones estándar (positivo: más "
                                              "estrechas)", "This index and the IMF's for Chile, standard deviations "
                                              "(positive: tighter)"),
                        [(t("Latido", "Latido"), c.index, 1), (t("FMI", "IMF"), series, 2)],
                        since=series.index[0].strftime("%Y-%m-%d"), start=start, unit="", decimals=2, signed=True,
                        refs=[{"name": "", "value": 0}])
        if c.partial:
            compare.spec["dashFrom"] = c.latest.strftime("%Y-%m-%d")
            compare.spec["projected"] = t("parcial", "partial")
        figures = [Switch([line, compare], [t("Índice", "Index"), t("Frente al FMI", "Against the IMF")], 0)]
        first, last = f.period(series.index[0], "MONTHLY"), f.period(series.index[-1], "MONTHLY")
        imf_es = (f" Frente al FMI: el índice que el FMI publicó para Chile en su Global Financial Stability Report de "
                  f"abril de 2017 (gráfico 3.2), de {first} a {last}, un modelo de factores sobre indicadores financieros "
                  f"al que se le quita lo que explican la producción industrial y la inflación. Correlación con este "
                  f"índice en esos meses: {f.num(corr, 2)} en niveles y {f.num(corr12, 2)} en sus cambios en 12 meses.")
        imf_en = (f" Against the IMF: the index the IMF published for Chile in its April 2017 Global Financial Stability "
                  f"Report (Figure 3.2), from {first} to {last}, a factor model on financial indicators with what "
                  f"industrial production and inflation explain taken out. Correlation with this index over those "
                  f"months: {f.num(corr, 2)} in levels and {f.num(corr12, 2)} in 12-month changes.")
    stack = chart(f, "chart-fci-channels", t("Aporte de cada canal al índice, desviaciones estándar",
                                             "Each channel's contribution to the index, standard deviations"),
                  [(t(es, en), c.channels[k], slot, "stack") for k, es, en, slot in CHANNELS]
                  + [(t("Índice", "Index"), c.index, 0, "total")],
                  since=(c.latest - pd.DateOffset(years=3)).strftime("%Y-%m-%d"), start=start, unit="", decimals=2,
                  signed=True)
    if c.partial:
        stack.spec["dashFrom"] = c.latest.strftime("%Y-%m-%d")
        stack.spec["projected"] = t("parcial", "partial")
    items = []
    for ind in INDICATORS:
        when, label = last_published(f, c, ind.key)
        value = c.natural[ind.key].get(when, float("nan")) if when is not None else float("nan")
        # The title names the latest month: a row names its own period only when it is older (carried).
        text = natural_text(f, ind, value) if when == c.latest else f"{natural_text(f, ind, value)}, {label}"
        items.append((t(ind.es, ind.en), float(c.contributions.loc[c.latest, ind.key]), text, False))
    table = bar_table(f, t(f"Aporte de cada indicador, {month_label(f, c, c.latest)}",
                           f"Each indicator's contribution, {month_label(f, c, c.latest)}"), items,
                      head=[t("Indicador", "Indicator"), t("Aporte", "Contribution"), t("Último dato", "Latest")],
                      fmt=lambda v: f.num(v, 2, signed=True),
                      note=t("Aporte en desviaciones estándar del índice. Último dato en sus propias unidades: la "
                             "encuesta de crédito, bancos que endurecen menos los que relajan, y la prima de bonos de "
                             "empresas de EE.UU. (excess bond premium), en puntos porcentuales.",
                             "Contribution in standard deviations of the index. Latest value in its own units: the "
                             "lending survey, banks tightening less banks easing, and the US excess bond premium, in "
                             "percentage points."), wide=True)
    index_panel = Panel(
        t("El índice", "The index"), reading(f, c), figures,
        t("Doce indicadores en cuatro canales: política monetaria (la TPM frente a la que esperan los economistas en 23 "
          "meses, y la TPM real menos la tasa real larga), crédito bancario (los estándares de la encuesta de crédito del "
          "Banco Central y la tasa hipotecaria menos el BCU a 10 años), mercados locales (el EMBIG Chile, el bono en "
          "pesos a 5 años menos el del Tesoro de Estados Unidos, la variación real del IPSA en 12 meses, la volatilidad "
          "del peso y la variación en 12 meses del tipo de cambio multilateral) "
          "y condiciones externas (la prima de riesgo de los bonos de empresas de Estados Unidos, el índice de estrés "
          "financiero de la OFR y la variación en 12 meses del dólar global). Cada indicador se mide en desviaciones "
          "estándar respecto de su promedio desde 1997, con el signo que hace que un alza sea más estrecha. Cada canal "
          "promedia sus indicadores y los cuatro canales pesan lo mismo. Cero: todos los indicadores en su promedio. "
          f"El índice tiene sus cuatro canales desde {full_from}, y antes se calcula sin el de crédito. Un indicador aún "
          "no publicado repite su último valor (hasta tres meses, cinco la encuesta trimestral), y el índice se "
          "recalcula con cada dato nuevo, así que su historia puede cambiar levemente." + partial_es + imf_es
          + " Métodos explica cómo se eligieron los indicadores, por qué pesan lo mismo y cómo se probó el índice frente "
          "a la actividad.",
          "Twelve indicators in four channels: monetary policy (the policy rate against the one economists expect 23 "
          "months ahead, and the real policy rate less the long real rate), bank credit (lending standards from the "
          "Banco Central's lending survey and the mortgage rate less the 10-year BCU), local markets (the EMBIG Chile "
          "spread, the 5-year peso bond less the US Treasury, the IPSA's real change over 12 months, the peso's "
          "volatility and the multilateral exchange rate's change over 12 months) and "
          "external conditions (the US excess bond premium, the OFR financial stress index "
          "and the broad dollar's change over 12 months). Each indicator is measured in standard deviations from its "
          "average since 1997, signed so that a rise is tighter. Each channel averages its indicators and the four "
          "channels weigh the same. Zero: every indicator at its average. The index has all four channels from "
          f"{full_from}, and before that it is computed without credit. An indicator not yet published carries its "
          "last value (up to three months, five for the quarterly survey), and the index is recomputed with every new "
          "figure, so its history can change slightly." + partial_en + imf_en
          + " Methods explains how the indicators were chosen, why they weigh the same and how the index was tested "
          "against activity."))
    channels_panel = Panel(
        t("Qué lo mueve", "What moves it"), channels_reading(f, c), [stack],
        t("Fuentes: Banco Central de Chile (TPM, Encuesta de Expectativas Económicas, tasas, encuesta de crédito "
          "bancario, IPSA, IPC y tipos de cambio), CMF (fondo que replica el IPSA, para sus meses más recientes), Banco "
          "Central de Reserva del Perú (EMBIG de JP Morgan), Reserva Federal (prima de riesgo de bonos, dólar global y "
          "tasa del Tesoro a 5 años, estos dos por medio de FRED), Departamento del Tesoro de Estados Unidos (la tasa "
          "a 5 años de los días que FRED aún no publica), Office of Financial Research de Estados Unidos (índice de "
          "estrés financiero) y Fondo Monetario Internacional (su índice para Chile, en la vista Frente al FMI).",
          "Sources: Banco Central de Chile (policy rate, Economic Expectations Survey, yields, bank lending survey, IPSA, "
          "CPI and exchange rates), CMF (the fund that tracks the IPSA, for its latest months), Banco Central de Reserva "
          "del Perú (JP Morgan's EMBIG), the Federal Reserve (excess bond premium, broad dollar and 5-year Treasury "
          "yield, the latter two through FRED), the US Treasury (the 5-year yield on days FRED does not have yet), the "
          "US Office of Financial Research (financial stress index) and the International Monetary Fund (its index for "
          "Chile, in the Against the IMF view)."))
    return Section("condiciones", t("Condiciones financieras", "Financial conditions"), t(
        "Un índice mensual de qué tan estrechas u holgadas están las condiciones financieras en Chile, desde 1997.",
        "A monthly index of how tight or loose financial conditions are in Chile, since 1997."),
        [index_panel, channels_panel], bars=[table])


def imf_comparison(d: Data, c: Conditions) -> tuple[pd.Series, float, float] | None:
    """The IMF's index for Chile (Data.imf_fci) and its correlation with this one over their common months, in levels
    and in 12-month changes. None without the IMF's file or with fewer than five years in common."""
    imf = d.imf_fci()
    if imf is None:
        return None
    both = pd.concat([c.full_months().rename("latido"), imf.rename("imf")], axis=1, sort=True).dropna()
    if len(both) < 60:
        return None
    changes = (both - both.shift(12)).dropna()
    return imf, float(both.corr().iloc[0, 1]), float(changes.corr().iloc[0, 1])


def fci_measures(d: Data) -> dict:
    """The index's values for the replication check (measures/financial_conditions)."""
    c = conditions(d)
    if c is None:
        return {}

    def entry(when, value):
        return {"date": pd.Timestamp(when).strftime("%Y-%m-%d"), "value": float(value)} if _ok(value) else None

    latest = c.latest
    out = {"fci_latest": entry(latest, c.value(latest))}
    for name, *_ in CHANNELS:
        out[f"fci_{name}"] = entry(latest, float(c.channels.loc[latest, name]))
    for when in ("1998-10-01", "2008-12-01", "2020-04-01", "2022-11-01"):
        out[f"fci_{when[:7].replace('-', '_')}"] = entry(when, c.value(when))
    full = c.full_months()
    out["fci_full_months_mean"] = entry(full.index[-1], float(full.mean()))
    imf = imf_comparison(d, c)
    if imf is not None:
        series, corr, corr12 = imf
        out["fci_imf_corr"] = entry(series.index[-1], corr)
        out["fci_imf_corr_12m"] = entry(series.index[-1], corr12)
    return {k: v for k, v in out.items() if v is not None}
